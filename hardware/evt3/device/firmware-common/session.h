#pragma once
#include <stdbool.h>
#include <stdint.h>

// Unsigned elapsed time remains valid across a single 32-bit clock wrap.
// Readers retire an expired sample, so a stale frame cannot return on a later wrap.
static inline bool link_fresh(bool connected, bool seen_frame, uint32_t now, uint32_t at) {
    return connected && seen_frame && now - at < 4000u;
}
static inline bool override_expired(uint32_t now, uint32_t at) {
    return now - at >= 120000u;
}
static inline int display_target(int local_id, bool connected, int remote_id) {
    if (local_id >= 0 && local_id < 7) return local_id;
    return connected && remote_id >= 0 && remote_id < 7 ? remote_id : 0;
}
