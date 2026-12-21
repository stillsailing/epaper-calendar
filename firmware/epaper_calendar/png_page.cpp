#include "png_page.h"

#include <stdlib.h>
#include <string.h>

// On ESP32 this is the ROM copy of miniz's inflater (esp_rom/include/miniz.h).
#include "miniz.h"

namespace {

constexpr uint32_t kWidth = 800;
constexpr uint32_t kHeight = 480;
constexpr size_t kInputChunk = 1024;
constexpr uint32_t kMaxRowBytes = kWidth * 4;  // RGBA, 8 bits per channel.

uint32_t be32(const uint8_t *p) {
  return static_cast<uint32_t>(p[0]) << 24 | p[1] << 16 | p[2] << 8 | p[3];
}

// Standard CRC-32, bitwise to avoid a table (as in calendar_store.cpp).
uint32_t crc32Update(uint32_t crc, const uint8_t *data, size_t len) {
  crc = ~crc;
  while (len--) {
    crc ^= *data++;
    for (int bit = 0; bit < 8; bit++) crc = (crc >> 1) ^ (0xEDB88320u & (0u - (crc & 1u)));
  }
  return ~crc;
}

// The panel's colors with their codes, as in the vendor Color_get() (vendor/ESP32-GDEP073E01.zip) and the
// idealized RGB values of PALETTE in scripts/convert_image.py.
struct PanelColor {
  uint8_t r, g, b, nibble;
};
constexpr PanelColor kColors[] = {{0, 0, 0, 0x0},     {255, 255, 255, 0x1}, {255, 255, 0, 0x2},
                                  {255, 0, 0, 0x3},   {0, 0, 255, 0x5},     {0, 255, 0, 0x6}};

uint8_t nearest(uint8_t r, uint8_t g, uint8_t b) {
  uint32_t best = UINT32_MAX;
  uint8_t nibble = 0;
  for (const PanelColor &c : kColors) {
    const int dr = r - c.r, dg = g - c.g, db = b - c.b;
    const uint32_t d = dr * dr + dg * dg + db * db;
    if (d < best) best = d, nibble = c.nibble;
  }
  return nibble;
}

// Alpha over white.
uint8_t overWhite(uint8_t value, uint8_t alpha) {
  return static_cast<uint8_t>((value * alpha + 255 * (255 - alpha) + 127) / 255);
}

uint8_t paeth(int a, int b, int c) {
  const int p = a + b - c, pa = abs(p - a), pb = abs(p - b), pc = abs(p - c);
  return pa <= pb && pa <= pc ? a : pb <= pc ? b : c;
}

struct Decoder {
  ChunkSink sink;
  uint8_t colorType, depth;
  uint32_t bpp;       // Bytes per pixel for the filters, at least 1.
  uint32_t rowBytes;  // Without the filter byte.
  uint8_t palette[256][4];  // RGBA.
  uint16_t paletteSize;
  uint8_t paletteNibble[256];
  bool paletteReady;
  tinfl_decompressor *inflator;
  uint8_t *dict;
  size_t dictOfs;
  bool inflated;  // The zlib stream has ended.
  uint8_t *cur, *prev;  // Filter byte, then the row.
  uint32_t filled, rows;
  uint8_t out[kWidth / 2];
  uint32_t lastRgb;
  uint8_t lastNibble;
};

uint8_t sample(const uint8_t *line, uint32_t x, uint8_t depth) {
  if (depth == 8) return line[x];
  const uint32_t bit = x * depth;
  return (line[bit >> 3] >> (8 - depth - (bit & 7))) & ((1 << depth) - 1);
}

uint8_t colorNibble(Decoder &d, uint8_t r, uint8_t g, uint8_t b) {
  const uint32_t rgb = static_cast<uint32_t>(r) << 16 | g << 8 | b;
  if (rgb != d.lastRgb) {
    d.lastRgb = rgb;
    d.lastNibble = nearest(r, g, b);
  }
  return d.lastNibble;
}

const char *emitRow(Decoder &d) {
  uint8_t *line = d.cur + 1;
  const uint8_t *up = d.prev + 1;
  const uint32_t n = d.rowBytes, bpp = d.bpp;
  switch (d.cur[0]) {
    case 0:
      break;
    case 1:
      for (uint32_t i = bpp; i < n; i++) line[i] += line[i - bpp];
      break;
    case 2:
      for (uint32_t i = 0; i < n; i++) line[i] += up[i];
      break;
    case 3:
      for (uint32_t i = 0; i < n; i++) line[i] += ((i >= bpp ? line[i - bpp] : 0) + up[i]) >> 1;
      break;
    case 4:
      for (uint32_t i = 0; i < n; i++) {
        line[i] += paeth(i >= bpp ? line[i - bpp] : 0, up[i], i >= bpp ? up[i - bpp] : 0);
      }
      break;
    default:
      return "corrupt PNG filter";
  }

  const uint8_t maxSample = (1 << d.depth) - 1;
  for (uint32_t x = 0; x < kWidth; x++) {
    uint8_t nibble;
    switch (d.colorType) {
      case 0: {
        const uint8_t v = d.depth == 8 ? line[x] : sample(line, x, d.depth) * 255 / maxSample;
        nibble = colorNibble(d, v, v, v);
        break;
      }
      case 2:
        nibble = colorNibble(d, line[3 * x], line[3 * x + 1], line[3 * x + 2]);
        break;
      case 3: {
        const uint8_t index = sample(line, x, d.depth);
        if (index >= d.paletteSize) return "corrupt PNG palette index";
        nibble = d.paletteNibble[index];
        break;
      }
      case 4: {
        const uint8_t v = overWhite(line[2 * x], line[2 * x + 1]);
        nibble = colorNibble(d, v, v, v);
        break;
      }
      default: {  // 6
        const uint8_t *p = line + 4 * x;
        nibble = colorNibble(d, overWhite(p[0], p[3]), overWhite(p[1], p[3]), overWhite(p[2], p[3]));
        break;
      }
    }
    if (x & 1) d.out[x / 2] |= nibble;
    else d.out[x / 2] = nibble << 4;
  }
  if (d.sink) d.sink(d.out, sizeof(d.out));

  uint8_t *swap = d.prev;
  d.prev = d.cur;
  d.cur = swap;
  d.filled = 0;
  d.rows++;
  return nullptr;
}

// Inflated bytes: filter byte + row, repeated.
const char *consume(Decoder &d, const uint8_t *data, size_t len) {
  while (len) {
    if (d.rows == kHeight) return "too much PNG data";
    size_t take = d.rowBytes + 1 - d.filled;
    if (take > len) take = len;
    memcpy(d.cur + d.filled, data, take);
    d.filled += take;
    data += take;
    len -= take;
    if (d.filled == d.rowBytes + 1) {
      if (const char *error = emitRow(d)) return error;
    }
  }
  return nullptr;
}

// Compressed bytes from one IDAT chunk; the stream may continue in the next.
const char *feed(Decoder &d, const uint8_t *in, size_t len) {
  while (len) {
    if (d.inflated) return "data after the end of the PNG image";
    size_t inBytes = len, outBytes = TINFL_LZ_DICT_SIZE - d.dictOfs;
    const tinfl_status status =
        tinfl_decompress(d.inflator, in, &inBytes, d.dict, d.dict + d.dictOfs, &outBytes,
                         TINFL_FLAG_PARSE_ZLIB_HEADER | TINFL_FLAG_HAS_MORE_INPUT);
    in += inBytes;
    len -= inBytes;
    if (outBytes) {
      if (const char *error = consume(d, d.dict + d.dictOfs, outBytes)) return error;
      d.dictOfs = (d.dictOfs + outBytes) & (TINFL_LZ_DICT_SIZE - 1);
    }
    if (status == TINFL_STATUS_DONE) d.inflated = true;
    else if (status < 0 || (!inBytes && !outBytes)) return "corrupt PNG data";
    // Otherwise more output is waiting, or the rest of `in` is still to come.
  }
  // The last input may leave output pending in the inflater.
  while (!d.inflated) {
    size_t inBytes = 0, outBytes = TINFL_LZ_DICT_SIZE - d.dictOfs;
    const tinfl_status status =
        tinfl_decompress(d.inflator, in, &inBytes, d.dict, d.dict + d.dictOfs, &outBytes,
                         TINFL_FLAG_PARSE_ZLIB_HEADER | TINFL_FLAG_HAS_MORE_INPUT);
    if (outBytes) {
      if (const char *error = consume(d, d.dict + d.dictOfs, outBytes)) return error;
      d.dictOfs = (d.dictOfs + outBytes) & (TINFL_LZ_DICT_SIZE - 1);
    }
    if (status == TINFL_STATUS_DONE) d.inflated = true;
    else if (status < 0) return "corrupt PNG data";
    else if (status != TINFL_STATUS_HAS_MORE_OUTPUT) break;
  }
  return nullptr;
}

const char *readHeader(Decoder &d, const uint8_t *h) {
  if (be32(h) != kWidth || be32(h + 4) != kHeight) return "PNG is not 800 x 480";
  d.depth = h[8];
  d.colorType = h[9];
  if (h[10] != 0 || h[11] != 0) return "corrupt PNG header";
  if (h[12] != 0) return "interlaced PNG not supported";
  const uint8_t depth = d.depth;
  uint8_t channels;
  switch (d.colorType) {
    case 0: channels = 1; break;
    case 2: channels = 3; break;
    case 3: channels = 1; break;
    case 4: channels = 2; break;
    case 6: channels = 4; break;
    default: return "corrupt PNG header";
  }
  const bool lowDepth = depth == 1 || depth == 2 || depth == 4;
  if (!(depth == 8 || (lowDepth && (d.colorType == 0 || d.colorType == 3)))) {
    return "PNG bit depth not supported (use 8 bits)";
  }
  d.bpp = channels * depth >= 8 ? channels * depth / 8 : 1;
  d.rowBytes = (kWidth * channels * depth + 7) / 8;
  return nullptr;
}

void preparePalette(Decoder &d) {
  for (uint16_t i = 0; i < d.paletteSize; i++) {
    const uint8_t *c = d.palette[i];
    d.paletteNibble[i] = nearest(overWhite(c[0], c[3]), overWhite(c[1], c[3]), overWhite(c[2], c[3]));
  }
  d.paletteReady = true;
}

}  // namespace

const char *pngDecode(StoreRead read, uint32_t length, ChunkSink sink) {
  static const uint8_t kSignature[8] = {0x89, 'P', 'N', 'G', '\r', '\n', 0x1A, '\n'};
  auto *d = static_cast<Decoder *>(calloc(1, sizeof(Decoder)));
  auto *inflator = static_cast<tinfl_decompressor *>(malloc(sizeof(tinfl_decompressor)));
  auto *dict = static_cast<uint8_t *>(malloc(TINFL_LZ_DICT_SIZE));
  auto *input = static_cast<uint8_t *>(malloc(kInputChunk));
  auto *rows = static_cast<uint8_t *>(calloc(2, kMaxRowBytes + 1));
  const char *error = nullptr;
  if (!d || !inflator || !dict || !input || !rows) error = "out of memory";

  uint8_t buf[13];
  if (!error && (length < 8 || !read(0, buf, 8))) error = "read failed";
  if (!error && memcmp(buf, kSignature, 8) != 0) error = "not a PNG";
  if (!error) {
    tinfl_init(inflator);
    d->sink = sink;
    d->inflator = inflator;
    d->dict = dict;
    d->cur = rows;
    d->prev = rows + kMaxRowBytes + 1;
    d->lastRgb = UINT32_MAX;
  }

  bool header = false, ended = false;
  for (uint32_t pos = 8; !error && !ended;) {
    if (length - pos < 12 || !read(pos, buf, 8)) {
      error = length - pos < 12 ? "truncated PNG" : "read failed";
      break;
    }
    const uint32_t len = be32(buf);
    char type[5] = {static_cast<char>(buf[4]), static_cast<char>(buf[5]),
                    static_cast<char>(buf[6]), static_cast<char>(buf[7]), 0};
    if (len > length - pos - 12) { error = "truncated PNG"; break; }
    uint32_t crc = crc32Update(0, buf + 4, 4);
    const bool isHeader = !strcmp(type, "IHDR"), isPalette = !strcmp(type, "PLTE");
    const bool isAlpha = !strcmp(type, "tRNS"), isData = !strcmp(type, "IDAT");
    if (isHeader != !header) { error = "corrupt PNG"; break; }
    if ((isHeader && len != 13) || (isPalette && (len % 3 || len > 768)) ||
        (isAlpha && d->colorType == 3 && len > d->paletteSize)) {
      error = "corrupt PNG";
      break;
    }

    // Small chunks the decoder needs are read whole; the rest stream through
    // `input` (IDAT into the inflater, anything else only for its CRC).
    // A palette image's colors are fixed once its data starts (PLTE and tRNS
    // come before IDAT).
    if (isData && d->colorType == 3 && !d->paletteReady) {
      if (!d->paletteSize) { error = "PNG palette missing"; break; }
      preparePalette(*d);
    }

    uint8_t small[768];
    const bool whole = isHeader || isPalette || (isAlpha && d->colorType == 3);
    if (whole) {
      if (len && !read(pos + 8, small, len)) { error = "read failed"; break; }
      crc = crc32Update(crc, small, len);
    } else {
      for (uint32_t done = 0; done < len && !error;) {
        const size_t n = len - done < kInputChunk ? len - done : kInputChunk;
        if (!read(pos + 8 + done, input, n)) { error = "read failed"; break; }
        crc = crc32Update(crc, input, n);
        done += n;
        if (isData) error = feed(*d, input, n);
      }
      if (error) break;
    }
    if (!read(pos + 8 + len, buf, 4)) { error = "read failed"; break; }
    if (be32(buf) != crc) { error = "PNG CRC mismatch"; break; }

    if (isHeader) {
      error = readHeader(*d, small);
      header = true;
    } else if (isPalette) {
      d->paletteSize = len / 3;
      for (uint16_t i = 0; i < d->paletteSize; i++) {
        memcpy(d->palette[i], small + 3 * i, 3);
        d->palette[i][3] = 255;
      }
    } else if (isAlpha && d->colorType == 3) {
      for (uint32_t i = 0; i < len; i++) d->palette[i][3] = small[i];
    } else if (!strcmp(type, "IEND")) {
      ended = true;
    }
    pos += 12 + len;
  }
  if (!error && !ended) error = "truncated PNG";
  if (!error && (!d->inflated || d->rows != kHeight)) error = "truncated PNG data";

  free(rows);
  free(input);
  free(dict);
  free(inflator);
  free(d);
  return error;
}
