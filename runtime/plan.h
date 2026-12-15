// Checked #evals execute once each in source order. A tuning profile may
// select an existing backend, never grant eligibility for an optimization.
#pragma once
#include <stdint.h>
#include <time.h>

const char *fire_backend(void);

static inline uint64_t fire_clock(void) {
    return clock_gettime_nsec_np(CLOCK_MONOTONIC_RAW);
}
