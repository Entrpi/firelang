#ifndef FIRE_FLOAT_H
#define FIRE_FLOAT_H

#include <stdint.h>
#include "os.h"

/* Pure IEEE-754 binary64 operations encoded as uint64_t bit patterns. */
uint64_t fire_f64_from_i64(uint64_t x);
uint64_t fire_f64_from_u64(uint64_t x);
uint64_t fire_f64_to_i64(uint64_t bits);
uint64_t fire_f64_add(uint64_t a, uint64_t b);
uint64_t fire_f64_sub(uint64_t a, uint64_t b);
uint64_t fire_f64_mul(uint64_t a, uint64_t b);
uint64_t fire_f64_div(uint64_t a, uint64_t b);
uint64_t fire_f64_mod(uint64_t a, uint64_t b);
uint64_t fire_f64_pow(uint64_t a, uint64_t b);
uint64_t fire_f64_neg(uint64_t a);
uint64_t fire_f64_sqrt(uint64_t a);
uint64_t fire_f64_floor(uint64_t a);
uint64_t fire_f64_cmp(uint64_t a, uint64_t b);
uint64_t fire_f64_parse(const FireBytes *s);
uint64_t fire_f64_format(uint64_t bits, const FireBytes *fmt, FireByteBuf *dst);

#endif
