#include "integer_math/q16.h"
#include "check.h"

/* a small fixed generator so the sweeps are the same everywhere */
static uint32_t lcg_state = 12345u;
static int32_t next_value(void) {
    lcg_state = lcg_state * 1664525u + 1013904223u;
    return (int32_t)lcg_state;
}

static int32_t floor_div_65536(int32_t v) {
    int32_t q = v / 65536;
    if (v % 65536 < 0) q -= 1;
    return q;
}

int main(void) {
    unsigned i;

    CHECK(Q16_ONE == 65536 && Q16_HALF == 32768 && Q16_SHIFT == 16);
    CHECK(Q16_PI == 205887 && Q16_TWO_PI == 411775);

    /* conversions */
    CHECK(q16_from_int(3) == 3 * 65536 && q16_from_int(-3) == -3 * 65536);
    CHECK(q16_from_int(40000) == INT32_MAX && q16_from_int(-40000) == INT32_MIN);
    CHECK(q16_to_int(3 * 65536 + 100) == 3 && q16_to_int(65535) == 0);
    CHECK(q16_to_int(-1) == -1 && q16_to_int(-65536) == -1 && q16_to_int(-65537) == -2);
    CHECK(q16_to_int(INT32_MIN) == -32768 && q16_to_int(INT32_MAX) == 32767);
    for (i = 0u; i < 20000u; i++) {
        const int32_t v = next_value();
        CHECK(q16_to_int(v) == floor_div_65536(v));
    }
    CHECK(q16_round_to_int(Q16_HALF) == 1 && q16_round_to_int(Q16_HALF - 1) == 0);
    CHECK(q16_round_to_int(-Q16_HALF) == -1 && q16_round_to_int(-Q16_HALF + 1) == 0);
    CHECK(q16_round_to_int(INT32_MAX) == 32768 && q16_round_to_int(INT32_MIN) == -32768);

    /* multiply and divide: truncating, saturating */
    CHECK(q16_mul(Q16_ONE, Q16_ONE) == Q16_ONE);
    CHECK(q16_mul(3 * Q16_ONE, Q16_HALF) == 3 * Q16_HALF);
    CHECK(q16_mul(1, 1) == 0);
    CHECK(q16_mul(-1, 1) == 0 && q16_mul(-3, Q16_HALF) == -1);
    CHECK(q16_mul(INT32_MAX, INT32_MAX) == INT32_MAX);
    CHECK(q16_mul(INT32_MIN, INT32_MAX) == INT32_MIN);
    CHECK(q16_mul(INT32_MIN, INT32_MIN) == INT32_MAX);
    CHECK(q16_div(Q16_ONE, 2 * Q16_ONE) == Q16_HALF);
    CHECK(q16_div(-Q16_ONE, 2 * Q16_ONE) == -Q16_HALF);
    CHECK(q16_div(1, 3 * Q16_ONE) == 0);
    CHECK(q16_div(Q16_ONE, 0) == INT32_MAX && q16_div(-Q16_ONE, 0) == INT32_MIN);
    CHECK(q16_div(0, 0) == INT32_MAX);
    CHECK(q16_div(INT32_MAX, 1) == INT32_MAX && q16_div(INT32_MIN, 1) == INT32_MIN);
    CHECK(q16_div(INT32_MIN, -1) == INT32_MAX);
    CHECK(q16_from_ratio(1, 4) == Q16_ONE / 4 && q16_from_ratio(-1, 4) == -Q16_ONE / 4);
    CHECK(q16_from_ratio(7, 0) == INT32_MAX && q16_from_ratio(-7, 0) == INT32_MIN);
    CHECK(q16_from_ratio(1, 3) == 21845);
    for (i = 0u; i < 20000u; i++) {
        const int32_t a = next_value() >> 8;
        const int32_t b = next_value() >> 8;
        const int64_t ref = ((int64_t)a * b) / 65536;
        const int32_t want = ref > INT32_MAX ? INT32_MAX : ref < INT32_MIN ? INT32_MIN : (int32_t)ref;
        CHECK(q16_mul(a, b) == want);
    }

    /* abs, min, max, clamp, sign */
    CHECK(q16_abs(-5) == 5 && q16_abs(5) == 5 && q16_abs(0) == 0);
    CHECK(q16_abs(INT32_MIN) == INT32_MAX && q16_abs(INT32_MAX) == INT32_MAX);
    CHECK(q16_min(1, 2) == 1 && q16_max(1, 2) == 2 && q16_min(-1, -2) == -2);
    CHECK(q16_clamp(5, 0, 3) == 3 && q16_clamp(-5, 0, 3) == 0 && q16_clamp(2, 0, 3) == 2);
    CHECK(integer_math_i32_clamp(5, 0, 3) == 3 && integer_math_i32_clamp(-5, 0, 3) == 0 && integer_math_i32_clamp(2, 0, 3) == 2);
    CHECK(q16_sign(9) == Q16_ONE && q16_sign(-9) == -Q16_ONE && q16_sign(0) == 0);

    /* lerp */
    CHECK(q16_lerp(0, 100 * Q16_ONE, 0) == 0);
    CHECK(q16_lerp(0, 100 * Q16_ONE, Q16_ONE) == 100 * Q16_ONE);
    CHECK(q16_lerp(0, 100 * Q16_ONE, Q16_HALF) == 50 * Q16_ONE);
    CHECK(q16_lerp(10 * Q16_ONE, 0, Q16_HALF) == 5 * Q16_ONE);
    CHECK(q16_lerp(INT32_MIN, INT32_MAX, Q16_ONE) == INT32_MAX);
    CHECK(q16_lerp(INT32_MIN, INT32_MAX, INT32_MIN) == INT32_MIN);
    CHECK(q16_lerp(INT32_MIN, INT32_MAX, INT32_MAX) == INT32_MAX);
    CHECK(q16_lerp(0, Q16_ONE, 2 * Q16_ONE) == 2 * Q16_ONE);

    /* integer and fixed-point square roots */
    CHECK(integer_math_isqrt_u64(0u) == 0u && integer_math_isqrt_u64(1u) == 1u && integer_math_isqrt_u64(3u) == 1u && integer_math_isqrt_u64(4u) == 2u);
    CHECK(integer_math_isqrt_u64(UINT64_MAX) == 4294967295u);
    CHECK(integer_math_isqrt_u64((uint64_t)4294967295u * 4294967295u) == 4294967295u);
    CHECK(integer_math_isqrt_u64((uint64_t)4294967295u * 4294967295u - 1u) == 4294967294u);
    for (i = 0u; i < 5000u; i++) {
        const uint64_t v = ((uint64_t)(uint32_t)next_value() << 32) | (uint32_t)next_value();
        const uint64_t r = integer_math_isqrt_u64(v);
        CHECK(r * r <= v);
        CHECK(r == 4294967295u || (r + 1u) * (r + 1u) > v);
    }
    CHECK(q16_sqrt(4 * Q16_ONE) == 2 * Q16_ONE && q16_sqrt(Q16_ONE) == Q16_ONE);
    CHECK(q16_sqrt(0) == 0 && q16_sqrt(-Q16_ONE) == 0 && q16_sqrt(INT32_MIN) == 0);
    CHECK(q16_sqrt(2 * Q16_ONE) == 92681);
    CHECK(q16_sqrt(INT32_MAX) == 11863283);
    CHECK(q16_hypot(3 * Q16_ONE, 4 * Q16_ONE) == 5 * Q16_ONE);
    CHECK(q16_hypot(-3 * Q16_ONE, 4 * Q16_ONE) == 5 * Q16_ONE);
    CHECK(q16_hypot(0, 0) == 0);
    CHECK(q16_hypot(INT32_MAX, INT32_MAX) == INT32_MAX);
    CHECK(q16_hypot(INT32_MIN, 0) == INT32_MAX);

    /* per tick */
    CHECK(q16_per_tick(60 * Q16_ONE, 60) == Q16_ONE);
    CHECK(q16_per_tick(-90, 60) == -1 && q16_per_tick(59, 60) == 0);
    return TEST_RESULT("fixed");
}
