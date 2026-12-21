#ifndef PAGE_CACHE_H
#define PAGE_CACHE_H

#include <Arduino.h>
#include <FS.h>

#include "calendar_store.h"

// Downloaded day pages: PNG files in the "cache" partition (LittleFS), one per
// date (/YYYYMMDD.png) with its HTTP ETag beside it (/YYYYMMDD.tag). They come
// before the calendar partition's pages; see docs/connectivity.md.

// Mounts the partition, formatting it on first use. False without one.
bool cacheBegin();

bool cacheHas(uint32_t date);

// Decodes the cached page for `date` into panel bytes (see pngDecode()).
const char *cacheDecode(uint32_t date, ChunkSink sink);

// The ETag the cached page was downloaded with, or "".
String cacheTag(uint32_t date);

// A download goes to a staging file first; cacheCommit() checks it decodes,
// then makes it the page for `date`. `changed` tells whether it differs from
// the page cached before.
File cacheStage();
void cacheUnstage();  // Drops a failed download.
const char *cacheCommit(uint32_t date, const String &tag, bool &changed);

// True if a page was cached for `date`.
bool cacheRemove(uint32_t date);

// Deletes the pages outside `oldest`..`newest` (dates beyond the sync window
// would otherwise stay forever) and anything else left over.
void cachePrune(uint32_t oldest, uint32_t newest);

// Before staging a page of `bytes` for `date`: while the cache lacks the room,
// deletes the cached page furthest after `date` (a later day, fetched again
// later in the sync if it still fits), so nearer days come first.
void cacheMakeRoom(size_t bytes, uint32_t date);

#endif
