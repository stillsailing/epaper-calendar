#include "basic_page.h"

#include "basic_font.h"

namespace {

constexpr int kWidth = 800;
constexpr int kHeight = 480;
constexpr uint8_t kBlack = 0x0, kWhite = 0x1, kRed = 0x3;  // Panel nibbles.

// The same numbers as scripts/basic_page.py.
constexpr int kCenterX = 210;  // Left column: big number and weekday.
constexpr int kNumberBaseline = 318, kWeekCnBaseline = 386, kWeekEnBaseline = 424;
constexpr int kGridLeft = 424, kGridCell = 48, kGridTop = 120, kGridBottom = 436;
constexpr int kTodayRadius = 6;
constexpr int kDayGap = 8;  // Between "DAY" and the day of the year.

// A filled rectangle (glyph < 0, optionally with rounded corners) or a glyph's
// bitmap, inclusive bounds. Painted in order; later ones cover earlier ones.
struct Op {
  int16_t x0, y0, x1, y1;
  int16_t glyph;
  uint8_t color, radius;
};
constexpr int kMaxOps = 128;
Op gOps[kMaxOps];
int gCount = 0;

void rect(int x0, int y0, int x1, int y1, uint8_t color, int radius = 0) {
  if (gCount < kMaxOps) {
    gOps[gCount++] = {int16_t(x0), int16_t(y0), int16_t(x1), int16_t(y1), -1, color, uint8_t(radius)};
  }
}

int advance(int g) { return kBasicGlyphs[g].advance; }

void glyph(int g, int pen, int baseline, uint8_t color) {
  const BasicGlyph &b = kBasicGlyphs[g];
  const int x0 = pen + b.dx, y0 = baseline + b.dy;
  if (gCount < kMaxOps) {
    gOps[gCount++] = {int16_t(x0), int16_t(y0), int16_t(x0 + b.w - 1), int16_t(y0 + b.h - 1),
                      int16_t(g), color, 0};
  }
}

// Digits of `text` from the group starting at glyph `first`.
int width(int first, const char *text) {
  int w = 0;
  for (; *text; text++) w += advance(first + (*text - '0'));
  return w;
}

void run(int first, const char *text, int x, int baseline, uint8_t color) {
  for (; *text; text++) {
    const int g = first + (*text - '0');
    glyph(g, x, baseline, color);
    x += advance(g);
  }
}

void digits(char *out, unsigned value, int minDigits) {
  char tmp[8];
  int n = 0;
  do {
    tmp[n++] = char('0' + value % 10);
    value /= 10;
  } while (value || n < minDigits);
  while (n) *out++ = tmp[--n];
  *out = '\0';
}

int64_t daysFromCivil(int y, int m, int d) {  // Days since 1970-01-01 (H. Hinnant).
  y -= m <= 2;
  const int era = (y >= 0 ? y : y - 399) / 400;
  const int yoe = y - era * 400;
  const int doy = (153 * (m + (m > 2 ? -3 : 9)) + 2) / 5 + d - 1;
  const int doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
  return int64_t(era) * 146097 + doe - 719468;
}

int daysInMonth(int y, int m) {
  static const uint8_t kDays[] = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
  const bool leap = (y % 4 == 0 && y % 100 != 0) || y % 400 == 0;
  return m == 2 && leap ? 29 : kDays[m - 1];
}

int weekday(int y, int m, int d) { return int((daysFromCivil(y, m, d) + 3) % 7); }  // Monday 0

void layout(int y, int m, int d) {
  gCount = 0;
  const int wd = weekday(y, m, d);
  const uint8_t accent = wd >= 5 ? kRed : kBlack;
  const int doy = int(daysFromCivil(y, m, d) - daysFromCivil(y, 1, 1)) + 1;
  char text[8];

  // Header: year, month, day of the year; double rule.
  digits(text, y, 1);
  run(kGlyphDigit, text, 40, 44, kBlack);
  const int month = kGlyphMonth + m - 1;
  glyph(month, 400 - advance(month) / 2, 44, kBlack);
  digits(text, doy, 3);
  const int x = 760 - advance(kGlyphDay) - kDayGap - width(kGlyphDigit, text);
  glyph(kGlyphDay, x, 44, kBlack);
  run(kGlyphDigit, text, x + advance(kGlyphDay) + kDayGap, 44, kBlack);
  rect(40, 60, 760, 63, kBlack);
  rect(40, 67, 760, 67, kBlack);

  // Left: the day and the weekday.
  digits(text, d, 1);
  run(kGlyphBigDigit, text, kCenterX - width(kGlyphBigDigit, text) / 2, kNumberBaseline, accent);
  const int cn = kGlyphWeekCn + wd, en = kGlyphWeekEn + wd;
  glyph(cn, kCenterX - advance(cn) / 2, kWeekCnBaseline, accent);
  glyph(en, kCenterX - advance(en) / 2, kWeekEnBaseline, accent);
  rect(400, 84, 400, 436, kBlack);

  // Right: the month, Monday first, today in a red block.
  for (int col = 0; col < 7; col++) {
    const int g = kGlyphGridHead + col;
    const int cx = kGridLeft + col * kGridCell + kGridCell / 2;
    glyph(g, cx - advance(g) / 2, 104, col >= 5 ? kRed : kBlack);
  }
  rect(kGridLeft, 112, kGridLeft + 7 * kGridCell, 112, kBlack);
  const int firstCol = weekday(y, m, 1), days = daysInMonth(y, m);
  const int rows = (firstCol + days + 6) / 7, span = kGridBottom - kGridTop;
  const int half = -kBasicGlyphs[kGlyphDigit].dy / 2;
  for (int n = 1; n <= days; n++) {
    const int index = firstCol + n - 1, col = index % 7, row = index / 7;
    const int x0 = kGridLeft + col * kGridCell, x1 = kGridLeft + (col + 1) * kGridCell - 1;
    const int y0 = kGridTop + row * span / rows, y1 = kGridTop + (row + 1) * span / rows - 1;
    uint8_t color = col >= 5 ? kRed : kBlack;
    if (n == d) {
      rect(x0 + 3, y0 + 2, x1 - 3, y1 - 2, kRed, kTodayRadius);
      color = kWhite;
    }
    digits(text, n, 1);
    run(kGlyphDigit, text, (x0 + x1 + 1) / 2 - width(kGlyphDigit, text) / 2, (y0 + y1 + 1) / 2 + half,
        color);
  }
}

bool covers(const Op &op, int x, int y) {
  if (op.glyph >= 0) {
    const BasicGlyph &b = kBasicGlyphs[op.glyph];
    const int i = x - op.x0, j = y - op.y0;
    return kBasicBits[b.offset + j * ((b.w + 7) / 8) + i / 8] >> (7 - i % 8) & 1;
  }
  const int r = op.radius;
  const int cx = x < op.x0 + r ? op.x0 + r : x > op.x1 - r ? op.x1 - r : x;
  const int cy = y < op.y0 + r ? op.y0 + r : y > op.y1 - r ? op.y1 - r : y;
  return (x - cx) * (x - cx) + (y - cy) * (y - cy) <= r * r;
}

}  // namespace

const char *basicDecode(uint32_t date, ChunkSink sink) {
  const int y = int(date / 10000), m = int(date / 100 % 100), d = int(date % 100);
  if (y < 2000 || y > 2099 || m < 1 || m > 12 || d < 1 || d > daysInMonth(y, m)) {
    return "not a date";
  }
  if (!sink) return nullptr;
  layout(y, m, d);
  uint8_t pixels[kWidth];
  uint8_t row[kWidth / 2];
  for (int py = 0; py < kHeight; py++) {
    for (int px = 0; px < kWidth; px++) pixels[px] = kWhite;
    for (int k = 0; k < gCount; k++) {
      const Op &op = gOps[k];
      if (py < op.y0 || py > op.y1) continue;
      const int from = op.x0 < 0 ? 0 : op.x0, to = op.x1 >= kWidth ? kWidth - 1 : op.x1;
      for (int px = from; px <= to; px++) {
        if (covers(op, px, py)) pixels[px] = op.color;
      }
    }
    for (int i = 0; i < kWidth / 2; i++) row[i] = uint8_t(pixels[2 * i] << 4 | pixels[2 * i + 1]);
    sink(row, sizeof(row));
  }
  return nullptr;
}
