// Mac stand-in for the part of miniz's inflater that the firmware uses from the
// ESP32 ROM (esp_rom/include/miniz.h), built on the system zlib. Only for
// scripts/test_png_page.py; it follows tinfl's streaming contract (output into
// a caller's buffer, NEEDS_MORE_INPUT / HAS_MORE_OUTPUT / DONE) but keeps its
// own window instead of using the caller's 32 KB dictionary.
#ifndef HOST_MINIZ_H
#define HOST_MINIZ_H

#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include <zlib.h>

#define TINFL_LZ_DICT_SIZE 32768

typedef uint32_t mz_uint32;

enum { TINFL_FLAG_PARSE_ZLIB_HEADER = 1, TINFL_FLAG_HAS_MORE_INPUT = 2 };

typedef enum {
  TINFL_STATUS_FAILED = -1,
  TINFL_STATUS_DONE = 0,
  TINFL_STATUS_NEEDS_MORE_INPUT = 1,
  TINFL_STATUS_HAS_MORE_OUTPUT = 2
} tinfl_status;

struct tinfl_decompressor {
  z_stream z;
  bool started, done;
};

inline void tinfl_init(tinfl_decompressor *r) { memset(r, 0, sizeof(*r)); }

inline tinfl_status tinfl_decompress(tinfl_decompressor *r, const uint8_t *in, size_t *inSize,
                                     uint8_t *, uint8_t *outNext, size_t *outSize,
                                     mz_uint32 flags) {
  if (!r->started) {
    if (inflateInit2(&r->z, (flags & TINFL_FLAG_PARSE_ZLIB_HEADER) ? 15 : -15) != Z_OK) {
      return TINFL_STATUS_FAILED;
    }
    r->started = true;
  }
  if (r->done) {
    *inSize = *outSize = 0;
    return TINFL_STATUS_DONE;
  }
  r->z.next_in = const_cast<Bytef *>(in);
  r->z.avail_in = static_cast<uInt>(*inSize);
  r->z.next_out = outNext;
  r->z.avail_out = static_cast<uInt>(*outSize);
  const int ret = inflate(&r->z, Z_NO_FLUSH);
  *inSize -= r->z.avail_in;
  *outSize -= r->z.avail_out;
  if (ret == Z_STREAM_END) {
    r->done = true;
    inflateEnd(&r->z);
    return TINFL_STATUS_DONE;
  }
  if (ret != Z_OK && ret != Z_BUF_ERROR) return TINFL_STATUS_FAILED;
  if (r->z.avail_out == 0) return TINFL_STATUS_HAS_MORE_OUTPUT;
  if (!(flags & TINFL_FLAG_HAS_MORE_INPUT)) return TINFL_STATUS_FAILED;
  return TINFL_STATUS_NEEDS_MORE_INPUT;
}

#endif
