#ifndef PROVISION_H
#define PROVISION_H

#include <stdint.h>

#include "rtc_ds3231.h"

// Wi-Fi setup from a phone browser (docs/connectivity.md): the device opens its
// own hotspot, every DNS name points at it so the phone pops up the setup page,
// and a network is saved to NVS only after a test connection succeeds.

enum class PortalResult { Saved, TimedOut, Cancelled, Failed };

// Runs the hotspot and setup page until a network is saved, `timeoutMs` passes
// or `cancelled()` returns true. `idle()` runs on every pass (feed the watchdog
// there). On Saved the station stays connected, so networkTime() can follow;
// call wifiOff() afterwards in every case.
PortalResult runWifiPortal(const char *apSsid, const char *apPassword, uint32_t timeoutMs,
                           bool (*cancelled)(), void (*idle)());

// Joins the network saved by the setup page (station only), feeding `idle()`
// while it waits. False when none is saved or it does not connect in time;
// call wifiOff() afterwards in every case.
bool wifiJoinSaved(uint32_t timeoutMs, void (*idle)());

// China time (UTC+8, no DST) from NTP over the connected station.
bool networkTime(LocalTime &time, uint32_t timeoutMs);

// Stops the hotspot and station and turns the radio off.
void wifiOff();

#endif
