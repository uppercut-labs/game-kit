/* The short names, built eight times by CMakeLists.txt: once with each switch, as a PS2 EE, GameCube, PSP and plain
 * host build. The console builds see the stand-in SDK headers in tests/sdk-stub. */
#include "console_int_types.h"
#include "check.h"

#if defined(CONSOLE_INT_TYPES_FROM_SDK) && defined(_EE)
#ifndef STUB_TAMTYPES_INCLUDED
#error "an _EE build must take the short names from tamtypes.h"
#endif
#define TEST_SOURCE "ps2 sdk"
#elif defined(CONSOLE_INT_TYPES_FROM_SDK) && defined(GEKKO)
#ifndef STUB_GCTYPES_INCLUDED
#error "a GEKKO build must take the short names from gctypes.h"
#endif
#define TEST_SOURCE "gamecube sdk"
#elif defined(CONSOLE_INT_TYPES_FROM_SDK) && (defined(__PSP__) || defined(__psp__))
#ifndef STUB_PSPTYPES_INCLUDED
#error "a PSP build must take the short names from psptypes.h"
#endif
#define TEST_SOURCE "psp sdk"
#else
#if defined(STUB_TAMTYPES_INCLUDED) || defined(STUB_GCTYPES_INCLUDED) || defined(STUB_PSPTYPES_INCLUDED)
#error "only a console build with CONSOLE_INT_TYPES_FROM_SDK may include an SDK header"
#endif
#define TEST_SOURCE "stdint"
#endif

#ifndef CONSOLE_INT_TYPES_FROM_STDINT
#error "CONSOLE_INT_TYPES_FROM_SDK must imply CONSOLE_INT_TYPES_FROM_STDINT"
#endif

/* Two declarations of one object: a compile error unless both types are the same type, not only the same size. */
#define SAME_TYPE(object, name, expected) extern name object; extern expected object

#if defined(CONSOLE_INT_TYPES_FROM_SDK) && defined(_EE)
/* what the stand-in tamtypes.h declares: long long where <stdint.h> may say long */
SAME_TYPE(same_u8, u8, unsigned char);
SAME_TYPE(same_u16, u16, unsigned short);
SAME_TYPE(same_u32, u32, unsigned int);
SAME_TYPE(same_u64, u64, unsigned long long);
SAME_TYPE(same_i8, i8, s8);
SAME_TYPE(same_i16, i16, s16);
SAME_TYPE(same_i32, i32, s32);
SAME_TYPE(same_i64, i64, s64);
#else
SAME_TYPE(same_u8, u8, uint8_t);
SAME_TYPE(same_u16, u16, uint16_t);
SAME_TYPE(same_u32, u32, uint32_t);
SAME_TYPE(same_u64, u64, uint64_t);
SAME_TYPE(same_i8, i8, int8_t);
SAME_TYPE(same_i16, i16, int16_t);
SAME_TYPE(same_i32, i32, int32_t);
SAME_TYPE(same_i64, i64, int64_t);
#endif

CONSOLE_INT_TYPES_STATIC_ASSERT(TestAssertCompiles, sizeof(u32) == 4u);

int main(void) {
    u8 a = 255u;
    i8 b = -128;
    u16 c = 65535u;
    i16 d = -32768;
    u32 e = 4294967295u;
    i32 f = INT32_MIN;
    u64 g = UINT64_MAX;
    i64 h = INT64_MIN;
    CHECK(sizeof(a) == 1u && sizeof(b) == 1u && sizeof(c) == 2u && sizeof(d) == 2u);
    CHECK(sizeof(e) == 4u && sizeof(f) == 4u && sizeof(g) == 8u && sizeof(h) == 8u);
    CHECK((u8)(a + 1u) == 0u && (u16)(c + 1u) == 0u && (u32)(e + 1u) == 0u && (u64)(g + 1u) == 0u);
    CHECK(b == -128 && d == -32768 && f == INT32_MIN && h == INT64_MIN);
    CHECK(CONSOLE_INT_TYPES_VERSION[0] != '\0');
    return TEST_RESULT("types (" TEST_SOURCE ")");
}
