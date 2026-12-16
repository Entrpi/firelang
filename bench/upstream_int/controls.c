// Matched-algorithm controls: build as both C and C++ with Apple Clang.
// No floating log10: large integers immediately below powers of ten can
// round up in binary64. Correct the bit-length estimate in integer space.
#include <stdint.h>
#ifdef __cplusplus
#include <bit>
#include <cmath>
extern "C" {
#define LOG_FN cpp_log
#define ROOT_FN cpp_root
#else
#include <math.h>
#define LOG_FN c_log
#define ROOT_FN c_root
#endif

uint64_t LOG_FN(uint64_t x) {
    static const uint64_t powers[] = {
        1, 10, 100, 1000, 10000, 100000, 1000000, 10000000, 100000000, 1000000000,
        10000000000, 100000000000, 1000000000000, 10000000000000, 100000000000000,
        1000000000000000, 10000000000000000, 100000000000000000,
        1000000000000000000, 10000000000000000000ULL
    };
#ifdef __cplusplus
    unsigned bits = std::bit_width(x);
#else
    unsigned bits = 64 - __builtin_clzll(x); // nonzero by contract
#endif
    unsigned k = (bits * 1233) >> 12;
    return k - (x < powers[k]);
}

uint64_t ROOT_FN(uint64_t x) {
#ifdef __cplusplus
    uint64_t y = (uint64_t)std::sqrt((double)x);
#else
    uint64_t y = (uint64_t)sqrt((double)x);
#endif
    return y - ((__uint128_t)y * y > x);
}

#ifdef __cplusplus
}
#endif
