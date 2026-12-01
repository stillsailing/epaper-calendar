#ifndef PNG_PAGE_H
#define PNG_PAGE_H

#include <stdint.h>

#include "calendar_store.h"

// Streams an 800 x 480 PNG (a downloaded page) to the panel as the same 4-bit
// codes storeDecode() produces, one row at a time, so it needs about 50 KB of
// heap and no frame buffer. Like calendar_store, no Arduino or ESP-IDF
// dependency: on the Mac it is tested by scripts/test_png_page.py.
//
// Supported: 8-bit gray, RGB, gray + alpha and RGBA, and palette images of any
// bit depth; not interlaced, not 16-bit. Each pixel goes to the nearest of the
// panel's six colors (alpha over white) without dithering, so pages should
// already be drawn in those six colors (scripts/convert_image.py can do that).

// Decodes `length` bytes read through `read`, passing panel bytes to `sink`
// (may be nullptr to only verify). Checks every chunk CRC. Returns nullptr on
// success or a short error message.
const char *pngDecode(StoreRead read, uint32_t length, ChunkSink sink);

#endif
