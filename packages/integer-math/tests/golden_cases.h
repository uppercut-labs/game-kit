/* Every case behind golden_values.h, in the table's order. golden_run calls emit once per 32-bit result. */
#ifndef GOLDEN_CASES_H
#define GOLDEN_CASES_H

#include <string.h>
#include "integer_math/integer_math.h"

typedef void (*golden_emit)(const char* operation, uint32_t value);

#define COUNT(array) (sizeof(array) / sizeof((array)[0]))

static void golden_run(golden_emit emit) {
    /* zero, the smallest steps, both sides of a half and of one, plain values, and both ends of the range */
    static const int32_t values[] = { 0, 1, -1, 32767, 32768, -32768, -32769, 65535, 65536, -65536, -65537,
                                      205887, -123456789, 1073741824, INT32_MAX, -INT32_MAX, INT32_MIN };
    static const int32_t bounds[] = { 0, -65537, 98304, INT32_MAX, INT32_MIN };
    static const int32_t rates[] = { 1, 7, 50, 60, -60 };
    static const uint64_t squares[] = { 0u, 1u, 3u, 4u, 65535u, 65536u, 4294967295u, 4294967296u, 1000000007u,
                                        123456789012345678u, 18446744065119617024u, 18446744065119617025u,
                                        9223372036854775808u, UINT64_MAX };
    static const uint32_t seeds[] = { 0u, 1u, 2u, 1234u, 0x6d2b79f5u, 0x80000000u, 0xffffffffu };
    static const char* const texts[] = { "", "a", "b", "foobar", "The quick brown fox jumps over the lazy dog" };
    size_t i, j, k;

    emit("Q16_ constants", (uint32_t)Q16_SHIFT);
    emit("Q16_ constants", (uint32_t)Q16_ONE);
    emit("Q16_ constants", (uint32_t)Q16_HALF);
    emit("Q16_ constants", (uint32_t)Q16_PI);
    emit("Q16_ constants", (uint32_t)Q16_TWO_PI);
    emit("XORSHIFT32_FALLBACK", (uint32_t)XORSHIFT32_FALLBACK);

#define UNARY(function) for (i = 0u; i < COUNT(values); i++) emit(#function, (uint32_t)function(values[i]))
    UNARY(q16_from_int);
    UNARY(q16_to_int);
    UNARY(q16_round_to_int);
    UNARY(q16_abs);
    UNARY(q16_sign);
    UNARY(q16_sqrt);
#undef UNARY
    for (i = 0u; i < COUNT(values); i++) {
        emit("q16_saturate_i64", (uint32_t)q16_saturate_i64((int64_t)values[i] * 3));
        emit("q16_saturate_i64", (uint32_t)q16_saturate_i64((int64_t)values[i] * 4294967296));
    }

#define BINARY(function) \
    for (i = 0u; i < COUNT(values); i++) \
        for (j = 0u; j < COUNT(values); j++) emit(#function, (uint32_t)function(values[i], values[j]))
    BINARY(q16_mul);
    BINARY(q16_div);
    BINARY(q16_from_ratio);
    BINARY(q16_min);
    BINARY(q16_max);
    BINARY(q16_hypot);
#undef BINARY
    for (i = 0u; i < COUNT(values); i++)
        for (j = 0u; j < COUNT(rates); j++) emit("q16_per_tick", (uint32_t)q16_per_tick(values[i], rates[j]));

#define TERNARY(function) \
    for (i = 0u; i < COUNT(bounds); i++) \
        for (j = 0u; j < COUNT(bounds); j++) \
            for (k = 0u; k < COUNT(bounds); k++) \
                emit(#function, (uint32_t)function(bounds[i], bounds[j], bounds[k]))
    TERNARY(q16_clamp);
    TERNARY(integer_math_i32_clamp);
    TERNARY(q16_lerp);
#undef TERNARY

    for (i = 0u; i < COUNT(squares); i++) emit("integer_math_isqrt_u64", integer_math_isqrt_u64(squares[i]));

    for (i = 0u; i < COUNT(seeds); i++) {
        xorshift32_state state = xorshift32_seed(seeds[i]);
        emit("xorshift32_seed", state);
        emit("xorshift32_next", xorshift32_next(seeds[i]));
        for (j = 0u; j < 8u; j++) {
            state = xorshift32_next(state);
            emit("xorshift32_next", state);
        }
        for (j = 0u; j < 4u; j++) emit("xorshift32_bounded", xorshift32_bounded(&state, (uint32_t)(10u + 1000u * j)));
        emit("xorshift32_bounded", xorshift32_bounded(&state, 0u));
        emit("xorshift32_bounded", xorshift32_bounded(&state, UINT32_MAX));
        for (j = 0u; j < COUNT(bounds); j++)
            for (k = 0u; k < COUNT(bounds); k++)
                emit("xorshift32_range_i32", (uint32_t)xorshift32_range_i32(&state, bounds[j], bounds[k]));
        for (j = 0u; j < 5u; j++) emit("xorshift32_chance", xorshift32_chance(&state, (uint32_t)j, 4u));
        emit("xorshift32_chance", xorshift32_chance(&state, 1u, 0u));
        emit("the state after every draw", state);
    }

    emit("fnv1a32_begin", fnv1a32_begin());
    for (i = 0u; i < COUNT(texts); i++) emit("fnv1a32_buffer", fnv1a32_buffer((const uint8_t*)texts[i], strlen(texts[i])));
    for (i = 0u; i < COUNT(values); i++) {
        const uint32_t bits = (uint32_t)values[i];
        const uint8_t bytes[5] = { (uint8_t)(bits >> 24), 0u, (uint8_t)bits, 255u, (uint8_t)(bits >> 8) };
        emit("fnv1a32_u8", fnv1a32_u8(fnv1a32_begin(), (uint8_t)bits));
        emit("fnv1a32_u16", fnv1a32_u16(fnv1a32_begin(), (uint16_t)bits));
        emit("fnv1a32_u32", fnv1a32_u32(fnv1a32_begin(), bits));
        emit("fnv1a32_i32", fnv1a32_i32(fnv1a32_begin(), values[i]));
        emit("fnv1a32_bytes", fnv1a32_bytes(bits, bytes, i % 6u));
    }
}

#endif
