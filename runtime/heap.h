#ifndef FIRE_HEAP_H
#define FIRE_HEAP_H
#include <stdint.h>

// A returned error owns an empty buffer with a nonzero tag. Only generated
// result handling can inspect the tag; ordinary owners and views carry zero.
typedef struct FireBuffer {
    uint64_t length;
    uint64_t error;
    uint64_t words[];
} FireBuffer;
#endif
