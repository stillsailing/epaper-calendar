#pragma once

#include <stdint.h>

#include "calendar_store.h"

// The basic page: a plain calendar for any date (big day number, weekday, the
// month's grid with the day marked), drawn from the glyphs in basic_font.h
// without any page data. Shown when neither the cache nor the calendar
// partition has a page for the day. The layout is mirrored in
// scripts/basic_page.py, which the tests compare against pixel for pixel.
//
// Streams the 192,000 panel bytes (two pixels per byte, left one in the high
// nibble) for `date` (YYYYMMDD, 2000..2099) to `sink`. Returns an error for a
// date that does not exist; with a null sink it only checks the date.
const char *basicDecode(uint32_t date, ChunkSink sink);
