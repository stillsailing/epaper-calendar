#ifndef NET_SYNC_H
#define NET_SYNC_H

#include <stddef.h>
#include <stdint.h>

// Downloads day pages (PNG) over HTTPS into the page cache (page_cache.h).
// Call with the station connected (wifiJoinSaved() in provision.h).
//
// `urlFormat` is a printf format taking year, month and day. Each date is
// asked for with the ETag it was cached with, so an unchanged page costs only
// a 304; a 404 removes the cached page (the local one shows again). Stops
// early after a connection error or once `budgetMs` has passed. Returns a bit
// per entry of `dates` whose cached page changed (new, replaced or removed).
uint32_t downloadPages(const char *urlFormat, const uint32_t *dates, size_t count,
                       uint32_t budgetMs, void (*idle)());

#endif
