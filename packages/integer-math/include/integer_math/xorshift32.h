/* integer-math: xorshift32 random numbers. Part of integer-math 1.0.0 (MIT). */
#ifndef INTEGER_MATH_XORSHIFT32_H
#define INTEGER_MATH_XORSHIFT32_H

#include <stdint.h>
#include "console_int_types.h"

/*
 * xorshift32 (shifts 13, 17, 5) with its whole state in one uint32_t, so a generator can be copied, compared and
 * hashed like any integer, and a replay needs only the seed. The state is never zero, because zero is the one value
 * xorshift cannot leave: xorshift32_seed(0) and every step map zero to XORSHIFT32_FALLBACK.
 *
 *   xorshift32_state rng = xorshift32_seed(1234u);
 *   int32_t die = xorshift32_range_i32(&rng, 1, 6);
 *
 * The sequence for a given seed is fixed by this file and will not change within a major version. Do not mix it with
 * another generator when replays must match.
 */
typedef uint32_t xorshift32_state;

#define XORSHIFT32_FALLBACK 0x6d2b79f5u

/* The generator for a seed. A zero seed gives XORSHIFT32_FALLBACK. */
static inline xorshift32_state xorshift32_seed(uint32_t seed) {
    return seed ? seed : XORSHIFT32_FALLBACK;
}

/* The state after one step. xorshift32_next(xorshift32_seed(1)) is 270369. */
static inline xorshift32_state xorshift32_next(xorshift32_state rng) {
    rng ^= rng << 13;
    rng ^= rng >> 17;
    rng ^= rng << 5;
    return rng ? rng : XORSHIFT32_FALLBACK;
}

/*
 * A number in [0, upper_exclusive), taken from the high bits of the new state (a multiply and shift, so there is no
 * modulo bias worth the name and no division). Advances the generator. A NULL generator or a zero bound gives 0
 * and does not advance.
 */
static inline uint32_t xorshift32_bounded(xorshift32_state* rng, uint32_t upper_exclusive) {
    if (!rng || upper_exclusive == 0u) return 0u;
    *rng = xorshift32_next(*rng);
    return (uint32_t)(((uint64_t)*rng * upper_exclusive) >> 32);
}

/*
 * A number in [minimum, maximum_inclusive]. If maximum_inclusive <= minimum the result is minimum and the
 * generator is not advanced. The span is computed in unsigned arithmetic, so any pair of int32_t values works,
 * including INT32_MIN to INT32_MAX.
 */
static inline int32_t xorshift32_range_i32(xorshift32_state* rng, int32_t minimum, int32_t maximum_inclusive) {
    uint32_t span;
    uint32_t offset;
    if (!rng || maximum_inclusive <= minimum) return minimum;
    span = (uint32_t)maximum_inclusive - (uint32_t)minimum + 1u;
    if (span == 0u) {
        *rng = xorshift32_next(*rng);
        offset = *rng;
    } else {
        offset = xorshift32_bounded(rng, span);
    }
    return (int32_t)((uint32_t)minimum + offset);
}

/*
 * True with probability numerator / denominator. A zero numerator or denominator is false without advancing the
 * generator; numerator >= denominator is true without advancing it.
 */
static inline uint8_t xorshift32_chance(xorshift32_state* rng, uint32_t numerator, uint32_t denominator) {
    if (!rng || denominator == 0u || numerator == 0u) return 0u;
    if (numerator >= denominator) return 1u;
    return xorshift32_bounded(rng, denominator) < numerator ? 1u : 0u;
}

#endif
