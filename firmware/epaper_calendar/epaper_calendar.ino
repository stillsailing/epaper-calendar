#include <Arduino.h>
#include <SPI.h>
#include <driver/rtc_io.h>
#include <esp_partition.h>
#include <esp_sleep.h>
#include <esp_task_wdt.h>
#include <esp_timer.h>

#include "Display_EPD_W21.h"
#include "Display_EPD_W21_spi.h"
#include "basic_page.h"
#include "calendar_store.h"
#include "net_sync.h"
#include "page_cache.h"
#include "provision.h"
#include "rtc_ds3231.h"

// ESP32-L + DESPI-C73 + GDEP073E01. Select WEMOS LOLIN32 in Arduino IDE.
// Pages come from the "calendar" flash partition (see partitions.csv and
// scripts/pack_calendar.py), and day pages downloaded over Wi-Fi (PNG, in the
// "cache" partition) take precedence; the vendor image.h is kept but not
// compiled in.
#if !defined(CONFIG_IDF_TARGET_ESP32)
#error "This sketch targets the classic ESP32. Select WEMOS LOLIN32, not ESP32-S3."
#endif

// Keep the vendor driver's A14-A17 aliases tied to the verified GPIOs.
static_assert(A14 == 13 && A15 == 12 && A16 == 14 && A17 == 27,
              "Unexpected board pin mapping. Select WEMOS LOLIN32.");

constexpr uint8_t kBusyPin = A14;   // GPIO13
constexpr uint8_t kResetPin = A15;  // GPIO12
constexpr uint8_t kDcPin = A16;     // GPIO14
constexpr uint8_t kCsPin = A17;     // GPIO27
constexpr uint8_t kSckPin = 18;
constexpr uint8_t kMosiPin = 23;

// DS3231 on I2C: the SDA/SCL pins of the ESP32-L header (LOLIN32 defaults),
// confirmed on hardware. Change both here if the module is wired elsewhere.
constexpr uint8_t kRtcSdaPin = 21;
constexpr uint8_t kRtcSclPin = 22;

// Buttons, active high: a key connects its pin to 3.3 V. The HS-KEY7P module
// has a resistor from each key pin to its V pin, so its G goes to 3V3 and its V
// to GND, which turns those resistors into pull-downs (internal pull-downs are
// on too). Never put 5 V on the module. Any key wakes the chip from deep sleep
// (ext1, "any high"; the classic ESP32 has no "any low", which is why the keys
// are active high) and then acts as if pressed, so every pin is an RTC GPIO with
// an internal pull-down. Every pin is on the ESP32-L headers (silkscreen alias
// in the comments). GPIO2 and GPIO15 are strapping pins: a pulled-down GPIO2 is
// the default, and a pulled-down GPIO15 only silences the ROM boot messages.
// Seen from the front, the module's keys run from its silkscreen 1 (left) to 7
// (right), matching the cable order gray to red (checked with the board on
// 2026-11-30). The pins follow the cable so its wires reach the headers without
// crossing (see preview/wiring.html). The rightmost key starts Wi-Fi setup when
// held (docs/connectivity.md).
constexpr uint8_t kMonthViewPin = 26;     // A19, gray
constexpr uint8_t kPrevFestivalPin = 25;  // A18, purple
constexpr uint8_t kPrevDayPin = 32;       // A4, blue
constexpr uint8_t kTodayPin = 33;         // A5, green
constexpr uint8_t kNextDayPin = 4;        // T0, yellow
constexpr uint8_t kNextFestivalPin = 2;   // T2, orange
constexpr uint8_t kWifiSetupPin = 15;     // T3, red; hold for Wi-Fi setup
constexpr int kKeyDown = HIGH;
// Declared up here, before the prototypes the Arduino preprocessor inserts.
enum class Action : uint8_t { MonthView, PrevFestival, PrevDay, Today, NextDay, NextFestival, WifiSetup };
constexpr uint32_t kDebounceMs = 30;
constexpr uint32_t kSettleMs = 1500;        // Wait for further presses before drawing.
constexpr int64_t kBrowseSeconds = 120;     // Then return to today.
constexpr uint32_t kSessionIdleMs = 30000;  // DS3231 mode: stay awake after a key wakes the chip.
constexpr uint32_t kSyncHoldMs = 2000;      // Holding the today key this long fetches the latest pages.
// Wi-Fi setup: hold the setup key this long; the hotspot then stays up at most
// kPortalMs (it draws about 100 mA), and the today key cancels it.
constexpr uint32_t kSetupHoldMs = 3000;
constexpr uint32_t kPortalMs = 5 * 60 * 1000;
constexpr uint32_t kNtpTimeoutMs = 10000;
// Daily sync (docs/connectivity.md): join the saved Wi-Fi, set the clock from
// NTP and download the day pages for today and the next kSyncDays - 1 days. On
// the midnight wake today's page is checked before the refresh, so a page
// changed on the server is drawn once, new; the other days follow the refresh.
// Holding the today key (kSyncHoldMs) syncs at any time. kPageUrl is a printf
// format taking year, month and day; an unchanged page costs only an HTTP 304.
// Cached pages outside the window (kKeepPastDays back, kSyncDays ahead) are
// deleted. The server's pages average 35-66 KB (up to 110 KB), so the 896 KB
// cache holds the window's 8 pages plus one being downloaded.
constexpr const char *kPageUrl =
    "https://img.framepop.site/rishu2027-8df8b8ffbbb8/pages/%04u-%02u-%02u.png";
constexpr int kSyncDays = 7;  // At most 32 (downloadPages' bit mask).
constexpr int kKeepPastDays = 1;
constexpr uint32_t kJoinTimeoutMs = 15000;
// Downloads; join and NTP come on top. A page of the server's runs at about
// 4-7 KB/s (10-20 s each, 2026-12-04), so 120 s fills an empty cache.
constexpr uint32_t kSyncBudgetMs = 120000;
constexpr uint32_t kSyncRetryMs = 3600000;  // Internal-clock mode, clock still unset.

// Battery: planned as a Li-ion cell behind a charge + 3.3 V power module
// (docs/hardware.md), measured at the cell's + through a 1 MΩ + 1 MΩ divider (100 nF across the lower resistor) on an ADC1 pin. GPIO34 has no
// pull resistors, so an unwired pin floats and may read anything: the check
// stays off until kBatterySense is set. Below kBatteryLowMv the firmware shows
// the battery page once and sleeps until a key or a restart.
constexpr bool kBatterySense = false;       // Set true once the divider is wired.
constexpr uint8_t kBatteryPin = 34;
constexpr uint32_t kBatteryDivider = 2;     // Battery voltage / pin voltage.
constexpr uint32_t kBatteryLowMv = 3400;    // A Li-ion cell is nearly empty here.
constexpr uint32_t kBatteryAbsentMv = 2500; // Below this: no battery, running from USB.
constexpr int kBatterySamples = 16;

// Month view: pages are drawn on the Mac; the firmware turns today's cell into
// a red rounded block with white text while streaming the page out. The grid area mirrors MONTH_GRID_*
// in scripts/generate_pages.py (scripts/test_pack_calendar.py checks them).
constexpr int kPanelWidth = 800;
constexpr int kMonthGridLeft = 40;
constexpr int kMonthGridRight = 760;
constexpr int kMonthGridTop = 116;
constexpr int kMonthGridBottom = 436;
constexpr int kTodayRadius = 6;  // Corner radius of today's block, pixels.
// Panel codes, as in the vendor Color_get() (vendor/ESP32-GDEP073E01.zip).
constexpr uint8_t kWhiteNibble = 0x1;
constexpr uint8_t kYellowNibble = 0x2;
constexpr uint8_t kRedNibble = 0x3;

// Two clock modes, chosen at boot by whether the DS3231 answers:
//  - DS3231: refresh, then deep sleep until shortly after local midnight. The
//    ESP32 sleep timer runs from an internal RC oscillator that can drift by a
//    few percent, so long sleeps are cut short and the remainder is re-measured
//    against the DS3231. Suitable for battery power.
//  - Internal (no DS3231): stay awake and count time on the 40 MHz crystal via
//    esp_timer; serial stays open for "SET" at any time. Requires continuous
//    USB power; any reset or power loss forgets the time.
constexpr uint32_t kRefreshOffsetSeconds = 30;
constexpr uint32_t kShortSleepSeconds = 600;
constexpr uint32_t kRetrySeconds = 6 * 3600;  // Clock missing or unset.

// A refresh normally finishes well inside this; if a vendor BUSY wait hangs,
// the task watchdog resets the chip and the next boot skips the panel.
constexpr uint32_t kWatchdogMs = 120000;
constexpr uint32_t kTimeSetWindowMs = 5000;

// Survives deep sleep (not power loss): the page last sent to the panel.
constexpr uint32_t kNothingShown = UINT32_MAX;
constexpr uint32_t kShownFallback = UINT32_MAX - 1;  // Not a page key.
// Keys of the special entries (*_KEY in scripts/pack_calendar.py;
// test_pack_calendar.py checks they match): the Wi-Fi setup page with the
// hotspot's name, password and QR code, the "Wi-Fi saved" page, the battery
// page, and the hotspot's name and password as text ("name\npassword"). Key 3
// is unused.
constexpr uint32_t kWifiSetupKey = 1;
constexpr uint32_t kWifiOkKey = 2;
constexpr uint32_t kBatteryKey = 4;
constexpr uint32_t kHotspotKey = 5;
RTC_DATA_ATTR uint32_t gShownKey = kNothingShown;
// Browsing with the buttons: days from today, whether the month view (page
// key YYYYMM00) is shown, when to return to today (local epoch seconds), and
// the date the offset counts from (browsing ends when the date changes). A
// status page (kWifiOkKey) is held the same way, then today comes back.
RTC_DATA_ATTR int32_t gViewOffset = 0;
RTC_DATA_ATTR bool gMonthView = false;
RTC_DATA_ATTR int64_t gBrowseUntil = 0;
RTC_DATA_ATTR uint32_t gBrowseDay = 0;
RTC_DATA_ATTR uint32_t gStatusKey = 0;
// The date of the last sync attempt (0: none since power-on, or due again).
RTC_DATA_ATTR uint32_t gSyncedDay = 0;

// A page found and verified: downloaded (cache), from the calendar partition,
// or the basic page drawn from the date alone (basic_page.cpp). Declared before
// the prototypes the Arduino preprocessor inserts.
enum class From { Cache, Partition, Basic };
struct PageSource {
  From from;
  uint32_t key;
  PageRef ref;  // Calendar partition only.
};

const esp_partition_t *gPartition = nullptr;

bool readPartition(uint32_t offset, void *dst, size_t len) {
  return esp_partition_read(gPartition, offset, dst, len) == ESP_OK;
}

bool findPartition() {
  if (!gPartition) {
    gPartition = esp_partition_find_first(
        ESP_PARTITION_TYPE_DATA, static_cast<esp_partition_subtype_t>(0x40), "calendar");
  }
  return gPartition != nullptr;
}

// Day pages (YYYYMMDD) may be downloaded; month views and special pages are
// only in the calendar partition.
bool isDayKey(uint32_t key) { return key > 19000000 && key < kFestivalBase && key % 100; }

// Every day has a page: without a downloaded or local one, the basic page.
bool pageExists(uint32_t date) {
  if (isDayKey(date) && !basicDecode(date, nullptr)) return true;
  PageRef page;
  return findPartition() && !storeFind(readPartition, gPartition->size, date, page);
}

// Today's cell on the month view; recolored while the page streams out.
struct Frame {
  bool on;
  int x0, y0, x1, y1;  // Inclusive; covers the generator's yellow festival box.
};
Frame gFrame = {false, 0, 0, 0, 0};
uint32_t gSent = 0;  // Bytes of the current page sent so far.

// Inside the rounded block: background (white or festival yellow) turns red and
// text turns white. In the cut-off corners, festival yellow turns white.
uint8_t framed(int x, int y, uint8_t nibble) {
  if (x < gFrame.x0 || x > gFrame.x1 || y < gFrame.y0 || y > gFrame.y1) return nibble;
  const int cx = x < gFrame.x0 + kTodayRadius ? gFrame.x0 + kTodayRadius
               : x > gFrame.x1 - kTodayRadius ? gFrame.x1 - kTodayRadius : x;
  const int cy = y < gFrame.y0 + kTodayRadius ? gFrame.y0 + kTodayRadius
               : y > gFrame.y1 - kTodayRadius ? gFrame.y1 - kTodayRadius : y;
  const bool background = nibble == kWhiteNibble || nibble == kYellowNibble;
  if ((x - cx) * (x - cx) + (y - cy) * (y - cy) > kTodayRadius * kTodayRadius) {
    return nibble == kYellowNibble ? kWhiteNibble : nibble;
  }
  return background ? kRedNibble : kWhiteNibble;
}

void sendToPanel(const uint8_t *data, size_t len) {
  for (size_t i = 0; i < len; i++, gSent++) {
    uint8_t b = data[i];
    if (gFrame.on) {  // Two pixels per byte, left one in the high nibble.
      const int y = gSent / (kPanelWidth / 2), x = gSent % (kPanelWidth / 2) * 2;
      b = framed(x, y, b >> 4) << 4 | framed(x + 1, y, b & 0x0F);
    }
    EPD_W21_WriteDATA(b);
  }
}

bool panelBegin() {
  pinMode(kBusyPin, INPUT);
  pinMode(kResetPin, OUTPUT);
  pinMode(kDcPin, OUTPUT);
  pinMode(kCsPin, OUTPUT);
  digitalWrite(kResetPin, HIGH);
  digitalWrite(kDcPin, HIGH);
  digitalWrite(kCsPin, HIGH);
  // Start the bus before opening a transaction. This display only needs MOSI.
  if (!SPI.begin(kSckPin, -1, kMosiPin, kCsPin)) {
    Serial.println("[calendar] SPI could not start; display update skipped");
    return false;
  }
  SPI.beginTransaction(SPISettings(10000000, MSBFIRST, SPI_MODE0));
  return true;
}

// Refreshes from the data already sent, then powers off the display driver.
void panelRefreshAndOff(bool refresh) {
  if (refresh) {
    Serial.println("[calendar] Waiting for refresh");
    EPD_W21_WriteCMD(0x12);  // Display refresh.
    EPD_W21_WriteDATA(0x00);
    delay(1);  // Vendor: at least 200 us before polling BUSY.
    lcd_chkstatus();
  }
  Serial.println("[calendar] Powering off display driver");
  EPD_sleep();
  SPI.endTransaction();
}

const char *decodePage(const PageSource &source, ChunkSink sink) {
  switch (source.from) {
    case From::Cache: return cacheDecode(source.key, sink);
    case From::Partition: return storeDecode(readPartition, source.ref, sink);
    case From::Basic: break;
  }
  return basicDecode(source.key, sink);
}

// Downloaded page first, then the calendar partition, then (day keys only) the
// basic page. Each is verified by a full decode before the panel is touched.
const char *findPage(uint32_t key, PageSource &source) {
  if (isDayKey(key) && cacheHas(key)) {
    source = {From::Cache, key, {}};
    const char *error = cacheDecode(key, nullptr);
    if (!error) return nullptr;
    Serial.printf("[calendar] Downloaded page %lu: %s; dropped, using the local page\n",
                  (unsigned long)key, error);
    cacheRemove(key);
  }
  const char *error = "no calendar partition; flash partitions.csv with the firmware";
  if (findPartition()) {
    source = {From::Partition, key, {}};
    error = storeFind(readPartition, gPartition->size, key, source.ref);
    if (!error) error = storeDecode(readPartition, source.ref, nullptr);
    if (!error) return nullptr;
  }
  if (!isDayKey(key) || basicDecode(key, nullptr)) return error;
  Serial.printf("[calendar] Page %lu: %s; drawing the basic page\n", (unsigned long)key, error);
  source = {From::Basic, key, {}};
  return nullptr;
}

// Finds the page for `date` (a day without one gets the basic page; anything
// else missing falls back to the fallback page, which says to set the clock),
// verifies it, then performs one full refresh and powers off the display driver.
bool showPage(uint32_t date) {
  PageSource source;
  const char *error = findPage(date, source);
  if (error && date != kFallbackDate && date != kBatteryKey) {
    Serial.printf("[calendar] Page %lu: %s; trying fallback page\n", (unsigned long)date, error);
    error = findPage(kFallbackDate, source);
    gFrame.on = false;
  }
  if (error) {
    Serial.printf("[calendar] Nothing to show: %s\n", error);
    return false;
  }

  if (!panelBegin()) return false;

  // Same sequence as the vendor PIC_display() (vendor/ESP32-GDEP073E01.zip), fed
  // from flash instead of its image.h.
  if (source.from == From::Cache) {
    Serial.printf("[calendar] Showing downloaded page %lu\n", (unsigned long)source.key);
  } else if (source.from == From::Basic) {
    Serial.printf("[calendar] Showing the basic page for %lu\n", (unsigned long)source.key);
  } else {
    Serial.printf("[calendar] Showing page %lu (%lu bytes compressed)%s\n",
                  (unsigned long)source.ref.date, (unsigned long)source.ref.length,
                  gFrame.on ? ", today marked" : "");
  }
  EPD_init();
  EPD_W21_WriteCMD(0x10);
  gSent = 0;
  error = decodePage(source, sendToPanel);
  if (error) Serial.printf("[calendar] Page changed while drawing (%s); refresh skipped\n", error);
  panelRefreshAndOff(!error);
  return !error;
}

enum class ClockSource { Ds3231, Internal };
ClockSource gClock = ClockSource::Ds3231;

// Internal clock: local time = base + crystal-timed microseconds since base.
bool gInternalSet = false;
int64_t gInternalBaseSeconds = 0;
int64_t gInternalBaseMicros = 0;
int64_t gLastSetSeconds = -1;  // Previous SET this power cycle, for drift rate.

bool readClock(LocalTime &now) {
  if (gClock == ClockSource::Ds3231) return rtcRead(now) == RtcStatus::Ok;
  if (!gInternalSet) return false;
  now = fromEpochSeconds(gInternalBaseSeconds +
                         (esp_timer_get_time() - gInternalBaseMicros) / 1000000);
  return true;
}

// Sets the active clock and reports how far it had drifted since the last SET.
void setClock(const LocalTime &time) {
  const int64_t target = toEpochSeconds(time);
  LocalTime before;
  const bool hadTime = readClock(before);
  if (gClock == ClockSource::Ds3231) {
    if (!rtcWrite(time)) {
      Serial.println("[calendar] Clock write failed");
      return;
    }
  } else {
    gInternalBaseSeconds = target;
    gInternalBaseMicros = esp_timer_get_time();
    gInternalSet = true;
  }
  Serial.printf("[calendar] Clock set to %04u-%02u-%02u %02u:%02u:%02u (%s)\n", time.year,
                time.month, time.day, time.hour, time.minute, time.second,
                gClock == ClockSource::Ds3231 ? "DS3231" : "internal");
  if (hadTime) {
    const long error = static_cast<long>(toEpochSeconds(before) - target);
    Serial.printf("[calendar] Clock was %+ld s off", error);
    if (gLastSetSeconds >= 0 && target - gLastSetSeconds >= 3600) {
      const double hours = (target - gLastSetSeconds) / 3600.0;
      Serial.printf(" after %.1f h (%+.1f s/day)", hours, error * 24 / hours);
    }
    Serial.println();
  }
  gLastSetSeconds = target;
}

void handleCommand(String line) {
  line.trim();
  if (!line.startsWith("SET ")) return;
  LocalTime time;
  if (parseLocalTime(line.c_str() + 4, time)) {
    setClock(time);
  } else {
    Serial.println("[calendar] Invalid time; expected SET YYYY-MM-DD HH:MM:SS");
  }
}

// On a cold start, wait briefly for "SET YYYY-MM-DD HH:MM:SS" from scripts/set_rtc.py.
void offerTimeSet() {
  Serial.printf("[calendar] Send 'SET YYYY-MM-DD HH:MM:SS' within %lu s to set the clock\n",
                (unsigned long)(kTimeSetWindowMs / 1000));
  Serial.setTimeout(kTimeSetWindowMs);
  handleCommand(Serial.readStringUntil('\n'));
}

// Internal mode: commands may arrive at any time.
void pollSerial() {
  static String line;
  while (Serial.available()) {
    const char c = Serial.read();
    if (c == '\n') {
      handleCommand(line);
      line = "";
    } else if (line.length() < 64) {
      line += c;
    }
  }
}

void logClock(bool clockOk, const LocalTime &now) {
  if (clockOk) {
    Serial.printf("[calendar] Now %04u-%02u-%02u %02u:%02u:%02u\n", now.year, now.month, now.day,
                  now.hour, now.minute, now.second);
  } else if (gClock == ClockSource::Internal) {
    Serial.println("[calendar] Internal clock not set; run scripts/set_rtc.py");
  } else {
    Serial.println("[calendar] RTC time lost; run scripts/set_rtc.py");
  }
}

uint32_t daysFrom(const LocalTime &now, int32_t days) {
  return dateKey(fromEpochSeconds(toEpochSeconds(now) + days * 86400LL));
}

uint32_t monthKey(uint32_t date) { return date / 100 * 100; }

bool browsing() { return gViewOffset != 0 || gMonthView || gStatusKey; }

void endBrowsing() {
  gViewOffset = 0;
  gMonthView = false;
  gStatusKey = 0;
}

// The page that belongs on the panel: today's (or the day or month being
// browsed), or the fallback page when the clock is unset.
uint32_t wantedKey(bool clockOk, const LocalTime &now) {
  if (!clockOk) return kShownFallback;
  // A new day ends browsing too: the offset counts from the old date, so
  // "tomorrow" browsed at 23:59 would otherwise turn into the day after.
  if (browsing() && dateKey(now) != gBrowseDay) {
    Serial.println("[calendar] New day; browsing ended");
    endBrowsing();
  }
  if (browsing() && toEpochSeconds(now) >= gBrowseUntil) {
    Serial.println("[calendar] Browsing timed out; back to today");
    endBrowsing();
  }
  if (gStatusKey) return gStatusKey;
  const uint32_t date = daysFrom(now, gViewOffset);
  return gMonthView ? monthKey(date) : date;
}

// Marks today's cell when `key` is the month view of the current month, using
// the same grid as render_month() in scripts/generate_pages.py.
void markToday(uint32_t key, const LocalTime &now) {
  gFrame.on = false;
  if (key % 100 != 0 || key != monthKey(dateKey(now))) return;
  const LocalTime first = {now.year, now.month, 1, 0, 0, 0};
  const int64_t firstDay = toEpochSeconds(first) / 86400;
  const int days = static_cast<int>(toEpochSeconds(addMonths(first, 1)) / 86400 - firstDay);
  const int firstCol = static_cast<int>((firstDay + 3) % 7);  // 1970-01-01 was a Thursday.
  const int index = firstCol + now.day - 1;
  const int rows = (firstCol + days + 6) / 7;
  const float cellW = (kMonthGridRight - kMonthGridLeft) / 7.0f;
  const float rowH = static_cast<float>(kMonthGridBottom - kMonthGridTop) / rows;
  const int col = index % 7, row = index / 7;
  gFrame = {true, static_cast<int>(kMonthGridLeft + col * cellW) + 3,
            static_cast<int>(kMonthGridTop + row * rowH) + 2,
            static_cast<int>(kMonthGridLeft + (col + 1) * cellW) - 3,
            static_cast<int>(kMonthGridTop + (row + 1) * rowH) - 2};
}

// Shows the wanted page unless it is already on the panel (or `force`).
void updateDisplay(bool clockOk, const LocalTime &now, bool force = false) {
  const uint32_t wanted = wantedKey(clockOk, now);
  if (wanted == gShownKey && !force) return;
  if (clockOk) markToday(wanted, now);
  else gFrame.on = false;
  showPage(clockOk ? wanted : kFallbackDate);
  gShownKey = wanted;  // Recorded even on failure so a bad page is not retried.
}

// A member function, so the Arduino preprocessor does not hoist a prototype
// above the struct.
struct Button {
  uint8_t pin;
  Action action;
  bool down;  // Debounced state.
  bool raw;
  uint32_t changedAt;
  bool held;  // held() already reported this press.

  // True once per debounced press.
  bool pressed() {
    const bool now = digitalRead(pin) == kKeyDown;
    if (now != raw) {
      raw = now;
      changedAt = millis();
      return false;
    }
    if (now == down || millis() - changedAt < kDebounceMs) return false;
    down = now;
    held = false;
    return now;
  }

  // True once per press, when the key has been down for `ms`.
  bool heldFor(uint32_t ms) {
    if (!down || held || millis() - changedAt < ms) return false;
    held = true;
    return true;
  }
};
// Left to right on the enclosure, seen from the front.
Button gButtons[] = {
    {kMonthViewPin, Action::MonthView}, {kPrevFestivalPin, Action::PrevFestival},
    {kPrevDayPin, Action::PrevDay},     {kTodayPin, Action::Today},
    {kNextDayPin, Action::NextDay},     {kNextFestivalPin, Action::NextFestival},
    {kWifiSetupPin, Action::WifiSetup}};

bool gForceRefresh = false;
uint32_t gQuietUntil = 0;  // millis(); drawing waits while presses keep coming.

// `wakePin`: the key that woke the chip (held on purpose), or 0.
void beginButtons(uint8_t wakePin) {
  for (Button &b : gButtons) {
    rtc_gpio_deinit(static_cast<gpio_num_t>(b.pin));  // Back from deep-sleep wake config.
    pinMode(b.pin, INPUT_PULLDOWN);
    b.down = b.raw = digitalRead(b.pin) == kKeyDown;  // A key already held is not a new press.
    b.changedAt = millis();
    // A pin that reads high with no key pressed never reports a press: say so.
    if (b.down && b.pin != wakePin) {
      Serial.printf("[calendar] Key on GPIO%u is down at start (held, stuck or miswired)\n", b.pin);
    }
  }
}

// Days from today to the same day `months` away from the viewed date, with the
// day clamped to the month's length (31 March - 1 month = 28/29 February).
int32_t monthStep(const LocalTime &now, int months) {
  const int64_t today = toEpochSeconds(now);
  const LocalTime target = addMonths(fromEpochSeconds(today + gViewOffset * 86400LL), months);
  return static_cast<int32_t>((toEpochSeconds(target) - today) / 86400);
}

// Days from today to the date key `date`.
int32_t daysUntil(const LocalTime &now, uint32_t date) {
  const LocalTime today = {now.year, now.month, now.day, 0, 0, 0};
  const LocalTime target = {static_cast<uint16_t>(date / 10000), static_cast<uint8_t>(date / 100 % 100),
                            static_cast<uint8_t>(date % 100), 0, 0, 0};
  return static_cast<int32_t>((toEpochSeconds(target) - toEpochSeconds(today)) / 86400);
}

void onButton(Action action, bool clockOk, const LocalTime &now) {
  if (action == Action::WifiSetup) {  // Acts only when held: see service().
    Serial.printf("[calendar] Hold the setup key %lu s for Wi-Fi setup\n",
                  (unsigned long)(kSetupHoldMs / 1000));
    return;
  }
  gStatusKey = 0;  // Any other key leaves a status page.
  if (action == Action::Today) {
    Serial.println("[calendar] Today key: redrawing today");
    endBrowsing();
    gForceRefresh = true;
    return;
  }
  if (!clockOk) {
    Serial.println("[calendar] Clock not set; browsing disabled");
    return;
  }
  // Day keys step a day, or a month in the month view; festival keys jump to the
  // nearest festival day page; the month view key toggles the view.
  int32_t offset = gViewOffset;
  bool monthView = gMonthView;
  if (action == Action::PrevDay || action == Action::NextDay) {
    const int step = action == Action::PrevDay ? -1 : 1;
    offset = monthView ? monthStep(now, step) : offset + step;
  }
  if (action == Action::PrevFestival || action == Action::NextFestival) {
    const bool forward = action == Action::NextFestival;
    const uint32_t from = daysFrom(now, offset);
    uint32_t festival = 0;
    if (!findPartition() ||
        storeFestival(readPartition, gPartition->size, from, forward, festival)) {
      Serial.printf("[calendar] No festival %s %lu\n", forward ? "after" : "before",
                    (unsigned long)from);
      return;
    }
    offset = daysUntil(now, festival);
    monthView = false;
  }
  if (action == Action::MonthView) monthView = !monthView;
  const uint32_t date = daysFrom(now, offset);
  const uint32_t key = monthView ? monthKey(date) : date;
  if (!pageExists(key)) {
    Serial.printf("[calendar] No page for %lu\n", (unsigned long)key);
    return;
  }
  gViewOffset = offset;
  gMonthView = monthView;
  gBrowseUntil = toEpochSeconds(now) + kBrowseSeconds;
  gBrowseDay = dateKey(now);
  gQuietUntil = millis() + kSettleMs;
  Serial.printf("[calendar] Viewing %lu (%+ld days)\n", (unsigned long)key, (long)offset);
}

bool todayKeyDown() { return digitalRead(kTodayPin) == kKeyDown; }
void feedWatchdog() { esp_task_wdt_reset(); }

// Shows the setup page and runs the hotspot (provision.cpp). On success the
// clock is set from NTP and the "Wi-Fi saved" page stays up like a browsed
// page; otherwise today's page comes back.
void wifiSetup() {
  char hotspot[100];
  const char *error = findPartition()
      ? storeText(readPartition, gPartition->size, kHotspotKey, hotspot, sizeof(hotspot))
      : "no calendar partition";
  char *password = error ? nullptr : strchr(hotspot, '\n');
  if (!password) {
    Serial.printf("[calendar] Wi-Fi setup needs the hotspot entry (%s); rerun generate_pages.py, "
                  "pack_calendar.py and flash_data.sh\n", error ? error : "bad format");
    return;
  }
  *password++ = '\0';
  Serial.printf("[calendar] Wi-Fi setup: join hotspot %s, password %s\n", hotspot, password);
  endBrowsing();
  gFrame.on = false;
  if (pageExists(kWifiSetupKey)) showPage(kWifiSetupKey);
  else Serial.println("[calendar] No Wi-Fi setup page; the hotspot details are only in this log");
  gShownKey = kWifiSetupKey;  // Anything else on the panel is redrawn afterwards.

  const PortalResult result = runWifiPortal(hotspot, password, kPortalMs, todayKeyDown, feedWatchdog);
  LocalTime now;
  if (result == PortalResult::Saved) {
    if (networkTime(now, kNtpTimeoutMs)) setClock(now);
  }
  wifiOff();
  if (result != PortalResult::Saved || !readClock(now) || !pageExists(kWifiOkKey)) return;
  showPage(kWifiOkKey);
  gShownKey = gStatusKey = kWifiOkKey;
  gBrowseUntil = toEpochSeconds(now) + kBrowseSeconds;
  gBrowseDay = dateKey(now);
  gSyncedDay = 0;  // Download the pages before going back to sleep.
}

// Starts a sync: joins the saved Wi-Fi, sets the clock from NTP (which also
// sets a DS3231 that lost its time) and prunes old pages. Once a day unless
// `force`; a failed attempt counts. False, with the radio off, when there is
// nothing to do or no network (nothing is done without a saved one); otherwise
// the caller downloads with syncDays() and ends with wifiOff().
bool syncBegin(LocalTime &now, bool force) {
  bool clockOk = readClock(now);
  if (!force && clockOk && dateKey(now) == gSyncedDay) return false;
  if (clockOk) gSyncedDay = dateKey(now);
  if (!wifiJoinSaved(kJoinTimeoutMs, feedWatchdog)) {
    wifiOff();
    return false;
  }
  LocalTime network;
  if (networkTime(network, kNtpTimeoutMs)) setClock(network);
  if (!readClock(now)) {
    wifiOff();
    return false;
  }
  gSyncedDay = dateKey(now);
  cachePrune(daysFrom(now, -kKeepPastDays), daysFrom(now, kSyncDays - 1));
  return true;
}

// Downloads the day pages `from` to `to` - 1 days after today. True if the
// page that belongs on the panel was among those that changed.
bool syncDays(const LocalTime &now, int from, int to) {
  uint32_t dates[kSyncDays];
  const int count = to - from;
  for (int i = 0; i < count; i++) dates[i] = daysFrom(now, from + i);
  const uint32_t changed = downloadPages(kPageUrl, dates, count, kSyncBudgetMs, feedWatchdog);
  const uint32_t wanted = wantedKey(true, now);
  for (int i = 0; i < count; i++) {
    if ((changed >> i & 1) && dates[i] == wanted) return true;
  }
  return false;
}

// Once a day (or whenever `force`): download the coming day pages, then redraw
// if the page on the panel changed.
void syncPages(bool force = false) {
  LocalTime now;
  if (!syncBegin(now, force)) return;
  const bool changed = syncDays(now, 0, kSyncDays);
  wifiOff();
  if (changed || wantedKey(true, now) != gShownKey) {
    logClock(true, now);
    updateDisplay(true, now, true);
  }
}

// One pass of the awake loop: serial, buttons, and any refresh that is due.
// Returns true if a button was pressed or the panel was redrawn.
bool service() {
  esp_task_wdt_reset();
  pollSerial();
  LocalTime now;
  const bool clockOk = readClock(now);
  bool active = false;
  for (Button &b : gButtons) {
    if (b.pressed()) {
      onButton(b.action, clockOk, now);
      active = true;
    }
    if (b.action == Action::WifiSetup && b.heldFor(kSetupHoldMs)) {
      wifiSetup();
      return true;
    }
    // The press already asked for today; the latest pages come first, then
    // today is redrawn (or stays, if the sync redrew it).
    if (b.action == Action::Today && b.heldFor(kSyncHoldMs)) {
      Serial.println("[calendar] Today key held: fetching the latest pages");
      gForceRefresh = false;
      syncPages(true);
      if (readClock(now) && wantedKey(true, now) != gShownKey) gForceRefresh = true;
      return true;
    }
  }
  // While the today key is down it may yet be held, so its redraw waits.
  for (const Button &b : gButtons) {
    if (b.action == Action::Today && b.down && !b.held) return active;
  }
  if (static_cast<int32_t>(millis() - gQuietUntil) < 0) return active;
  if (gForceRefresh || wantedKey(clockOk, now) != gShownKey) {
    logClock(clockOk, now);
    updateDisplay(clockOk, now, gForceRefresh);
    gForceRefresh = false;
    active = true;
  }
  return active;
}

// Lets any key wake the chip. A key held down (or stuck, or a loose wire that
// reads high) would wake it again immediately, so it is left out until the
// next sleep.
void enableButtonWake() {
  uint64_t mask = 0;
  for (const Button &b : gButtons) {
    if (digitalRead(b.pin) == kKeyDown) {
      Serial.printf("[calendar] Key on GPIO%u is down; not a wake source this time\n", b.pin);
      continue;
    }
    const gpio_num_t pin = static_cast<gpio_num_t>(b.pin);
    rtc_gpio_pulldown_en(pin);
    rtc_gpio_pullup_dis(pin);
    mask |= 1ULL << b.pin;
  }
  if (!mask) return;
  esp_sleep_enable_ext1_wakeup(mask, ESP_EXT1_WAKEUP_ANY_HIGH);
  // Keeps the internal pull-downs on, in case the module's own are missing.
  esp_sleep_pd_config(ESP_PD_DOMAIN_RTC_PERIPH, ESP_PD_OPTION_ON);
}

// Index in gButtons of the key that woke the chip from deep sleep, or -1. (An
// index, not a Button *, so the Arduino preprocessor's hoisted prototype
// compiles.)
int wakeButton() {
  if (esp_sleep_get_wakeup_cause() != ESP_SLEEP_WAKEUP_EXT1) return -1;
  const uint64_t pins = esp_sleep_get_ext1_wakeup_status();
  for (size_t i = 0; i < sizeof(gButtons) / sizeof(gButtons[0]); i++) {
    if (pins & (1ULL << gButtons[i].pin)) return static_cast<int>(i);
  }
  return -1;
}

// Battery voltage in millivolts, or 0 when the check is off or no battery is
// connected (USB power only).
uint32_t batteryMillivolts() {
  if (!kBatterySense) return 0;
  uint32_t sum = 0;
  for (int i = 0; i < kBatterySamples; i++) sum += analogReadMilliVolts(kBatteryPin);
  const uint32_t mv = sum / kBatterySamples * kBatteryDivider;
  Serial.printf("[calendar] Battery %lu mV\n", (unsigned long)mv);
  return mv < kBatteryAbsentMv ? 0 : mv;
}

// Does not return: deep sleep ends in a reset.
void sleepFor(uint32_t seconds) {
  Serial.printf("[calendar] Deep sleep for %lu s\n", (unsigned long)seconds);
  Serial.flush();
  esp_sleep_enable_timer_wakeup(static_cast<uint64_t>(seconds) * 1000000ULL);
  enableButtonWake();
  esp_deep_sleep_start();
}

// Low battery: no timer, so only a key or a restart (a cold start) wakes the
// chip. Does not return.
void sleepUntilWakeKey() {
  Serial.println("[calendar] Battery low; sleeping until a key or a restart");
  Serial.flush();
  enableButtonWake();
  esp_deep_sleep_start();
}

// Until shortly after midnight (cut short against RC drift), or until browsing
// times out.
uint32_t sleepSeconds(const LocalTime &now) {
  const uint32_t remaining = secondsUntilNextDay(now, kRefreshOffsetSeconds);
  uint32_t seconds = remaining > kShortSleepSeconds ? remaining / 10 * 9 : remaining;
  if (browsing()) {
    const int64_t browse = gBrowseUntil - toEpochSeconds(now);
    seconds = browse < 1 ? 1 : (browse < seconds ? static_cast<uint32_t>(browse) : seconds);
  }
  return seconds;
}

void setup() {
  Serial.begin(115200);
  const esp_reset_reason_t reason = esp_reset_reason();
  const bool coldStart = reason != ESP_RST_DEEPSLEEP;
  const int wokeIndex = wakeButton();
  const bool buttonWake = wokeIndex >= 0;
  const Button *const woke = buttonWake ? &gButtons[wokeIndex] : nullptr;
  if (coldStart) delay(1000);  // Give a USB serial monitor time to attach.
  Serial.println();
  Serial.printf("[calendar] Boot, reset reason %d\n", static_cast<int>(reason));

  esp_task_wdt_config_t wdt = {
      .timeout_ms = kWatchdogMs, .idle_core_mask = 1 << 0, .trigger_panic = true};
  esp_task_wdt_reconfigure(&wdt);
  esp_task_wdt_add(nullptr);

  // After a watchdog/panic/brownout reset, leave the panel alone until the
  // next scheduled day instead of retrying a refresh that just failed.
  const bool faulted = reason == ESP_RST_TASK_WDT || reason == ESP_RST_INT_WDT ||
                       reason == ESP_RST_WDT || reason == ESP_RST_PANIC ||
                       reason == ESP_RST_BROWNOUT;

  beginButtons(buttonWake ? woke->pin : 0);
  rtcBegin(kRtcSdaPin, kRtcSclPin);
  LocalTime now;
  if (rtcRead(now) == RtcStatus::NotFound) {
    gClock = ClockSource::Internal;
    Serial.println("[calendar] DS3231 not found; using the internal clock. "
                   "Keep USB power connected: no deep sleep in this mode");
  }
  if (coldStart && !faulted) offerTimeSet();

  bool clockOk = readClock(now);
  logClock(clockOk, now);

  // Measured before the refresh, while the cells are unloaded. Once the battery
  // page is up it stays (the voltage recovers a little at rest) until a cold
  // start, which is what new batteries cause.
  const uint32_t battery = batteryMillivolts();
  if ((!coldStart && gShownKey == kBatteryKey) || (battery && battery < kBatteryLowMv)) {
    if (gShownKey != kBatteryKey && !faulted) {
      gFrame.on = false;
      showPage(kBatteryKey);
    }
    gShownKey = kBatteryKey;
    sleepUntilWakeKey();
  }

  // The first timer wake of a new day: check today's page on the server before
  // drawing, so a changed page is drawn once instead of the old one first. The
  // radio is off during the refresh (it would add to the load on the battery's
  // regulator) and joins again for the other days. No network: the cached page
  // shows after at most the join timeout.
  bool synced = false, todayChanged = false;
  if (!faulted && !coldStart && !buttonWake && clockOk && dateKey(now) != gSyncedDay &&
      wantedKey(clockOk, now) == dateKey(now) && syncBegin(now, false)) {
    synced = true;
    todayChanged = syncDays(now, 0, 1);
    wifiOff();
    feedWatchdog();
  }

  if (faulted) {
    Serial.println("[calendar] Previous run faulted; display update skipped");
    gShownKey = wantedKey(clockOk, now);
  } else {
    if (gShownKey == wantedKey(clockOk, now) && !todayChanged) Serial.println("[calendar] Page already current");
    updateDisplay(clockOk, now, todayChanged);
  }
  if (synced) {
    feedWatchdog();
    if (wifiJoinSaved(kJoinTimeoutMs, feedWatchdog)) syncDays(now, 1, kSyncDays);
    wifiOff();
  }
  // A key woke the chip and now acts as if pressed. The panel normally shows
  // today already, so the today key redraws only when a browsed page is up.
  if (buttonWake) {
    Serial.printf("[calendar] Key on GPIO%u woke the chip\n", woke->pin);
    if (woke->action != Action::Today) onButton(woke->action, clockOk, now);
    else if (browsing()) onButton(Action::Today, clockOk, now);
  }

  if (gClock == ClockSource::Internal) return;  // loop() takes over.

  // Stay awake while the buttons are in use after a key wake or power-on.
  if (!faulted && (coldStart || buttonWake)) {
    uint32_t lastActive = millis();
    while (millis() - lastActive < kSessionIdleMs) {
      if (service()) lastActive = millis();
      delay(20);
    }
  }
  if (!faulted) syncPages();
  // Re-read so time spent refreshing is accounted for.
  if (!readClock(now)) sleepFor(kRetrySeconds);
  // A sync that ran past midnight chose its page by the old date, and the long
  // sleep would leave yesterday up until tomorrow: wake at once instead, which
  // runs the usual first-wake-of-the-day check and draws the new day.
  if (!faulted && wantedKey(true, now) != gShownKey) {
    Serial.println("[calendar] The page on the panel is no longer current; waking again now");
    sleepFor(1);
  }
  sleepFor(sleepSeconds(now));
}

// Only reached in internal-clock mode; DS3231 mode always ends setup() in deep sleep.
void loop() {
  service();
  // Daily sync; while the clock is unset, retried at most once an hour.
  static uint32_t lastTry = 0;
  LocalTime now;
  if (readClock(now) ? dateKey(now) != gSyncedDay : !lastTry || millis() - lastTry > kSyncRetryMs) {
    lastTry = millis() | 1;
    syncPages();
  }
  delay(20);
}
