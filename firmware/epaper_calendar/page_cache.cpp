#include "page_cache.h"

#include <LittleFS.h>

#include <vector>

#include "png_page.h"

namespace {

constexpr const char *kPartitionLabel = "cache";  // partitions.csv
constexpr const char *kStaging = "/new.png";
constexpr size_t kCompareChunk = 512;
constexpr size_t kBlockBytes = 4096;  // LittleFS block size on the ESP32.

bool gTried = false, gMounted = false;
File gReading;  // The file pngDecode() reads through readOpen().

String pagePath(uint32_t date) {
  char path[16];
  snprintf(path, sizeof(path), "/%08lu.png", static_cast<unsigned long>(date));
  return path;
}

String tagPath(uint32_t date) {
  char path[16];
  snprintf(path, sizeof(path), "/%08lu.tag", static_cast<unsigned long>(date));
  return path;
}

bool readOpen(uint32_t offset, void *dst, size_t len) {
  return gReading.seek(offset) && gReading.read(static_cast<uint8_t *>(dst), len) == len;
}

const char *decodeFile(const String &path, ChunkSink sink) {
  gReading = LittleFS.open(path, "r");
  if (!gReading) return "not cached";
  const char *error = pngDecode(readOpen, gReading.size(), sink);
  gReading.close();
  return error;
}

bool sameContent(const String &a, const String &b) {
  File fa = LittleFS.open(a, "r"), fb = LittleFS.open(b, "r");
  bool same = fa && fb && fa.size() == fb.size();
  uint8_t ba[kCompareChunk], bb[kCompareChunk];
  while (same && fa.available()) {
    const size_t n = fa.read(ba, sizeof(ba));
    same = n > 0 && fb.read(bb, n) == n && !memcmp(ba, bb, n);
  }
  return same;
}

// "YYYYMMDD.png" or "YYYYMMDD.tag": the date, else 0.
uint32_t dateOf(const String &name) {
  if (name.length() != 12 || !(name.endsWith(".png") || name.endsWith(".tag"))) return 0;
  uint32_t date = 0;
  for (int i = 0; i < 8; i++) {
    if (!isdigit(static_cast<unsigned char>(name[i]))) return 0;
    date = date * 10 + (name[i] - '0');
  }
  return date;
}

}  // namespace

bool cacheBegin() {
  if (!gTried) {
    gTried = true;
    gMounted = LittleFS.begin(true, "/cache", 4, kPartitionLabel);
    if (!gMounted) Serial.println("[cache] No page cache partition; downloaded pages are off");
  }
  return gMounted;
}

bool cacheHas(uint32_t date) { return cacheBegin() && LittleFS.exists(pagePath(date)); }

const char *cacheDecode(uint32_t date, ChunkSink sink) {
  if (!cacheBegin()) return "no page cache";
  return decodeFile(pagePath(date), sink);
}

String cacheTag(uint32_t date) {
  if (!cacheBegin()) return "";
  File file = LittleFS.open(tagPath(date), "r");
  return file ? file.readString() : String();
}

File cacheStage() { return cacheBegin() ? LittleFS.open(kStaging, "w") : File(); }

void cacheUnstage() { LittleFS.remove(kStaging); }

const char *cacheCommit(uint32_t date, const String &tag, bool &changed) {
  changed = false;
  if (const char *error = decodeFile(kStaging, nullptr)) {
    LittleFS.remove(kStaging);
    return error;
  }
  const String path = pagePath(date);
  if (sameContent(kStaging, path)) {
    LittleFS.remove(kStaging);
  } else {
    LittleFS.remove(path);
    if (!LittleFS.rename(kStaging, path)) return "could not save the page";
    changed = true;
  }
  LittleFS.remove(tagPath(date));
  if (tag.length()) {
    File file = LittleFS.open(tagPath(date), "w");
    if (file) file.print(tag);
  }
  return nullptr;
}

bool cacheRemove(uint32_t date) {
  if (!cacheBegin()) return false;
  LittleFS.remove(tagPath(date));
  return LittleFS.remove(pagePath(date));
}

void cachePrune(uint32_t oldest, uint32_t newest) {
  if (!cacheBegin()) return;
  std::vector<String> stale;
  File root = LittleFS.open("/");
  for (File file = root.openNextFile(); file; file = root.openNextFile()) {
    const String name = file.name();
    const uint32_t date = dateOf(name);
    if (date < oldest || date > newest) stale.push_back("/" + name);
  }
  root.close();
  for (const String &path : stale) LittleFS.remove(path);
  Serial.printf("[cache] %u files removed; %u of %u KB used\n", static_cast<unsigned>(stale.size()),
                static_cast<unsigned>(LittleFS.usedBytes() / 1024),
                static_cast<unsigned>(LittleFS.totalBytes() / 1024));
}

void cacheMakeRoom(size_t bytes, uint32_t date) {
  if (!cacheBegin()) return;
  // Slack for LittleFS's own blocks and the page's .tag file.
  const size_t need = bytes + 4 * kBlockBytes;
  while (LittleFS.totalBytes() - LittleFS.usedBytes() < need) {
    uint32_t latest = 0;
    File root = LittleFS.open("/");
    for (File file = root.openNextFile(); file; file = root.openNextFile()) {
      const String name = file.name();
      const uint32_t d = dateOf(name);
      if (d > date && d > latest && name.endsWith(".png")) latest = d;
    }
    root.close();
    if (!latest) return;
    Serial.printf("[cache] Full; dropping %lu to make room for %lu\n", static_cast<unsigned long>(latest),
                  static_cast<unsigned long>(date));
    cacheRemove(latest);
  }
}
