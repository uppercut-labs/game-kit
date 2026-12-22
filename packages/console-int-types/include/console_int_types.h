/* console-int-types: u8..u64 and i8..i64, matched to the console SDK. Part of console-int-types 1.0.0 (MIT). */
#ifndef CONSOLE_INT_TYPES_H
#define CONSOLE_INT_TYPES_H

#include <stddef.h>
#include <stdint.h>

/* The package version, also read by CMakeLists.txt. */
#define CONSOLE_INT_TYPES_VERSION "1.0.0"

/*
 * A C99 compile-time assert. `name` must be a valid identifier that is unique in its scope, because the assert
 * declares a typedef of that name with a negative array size when the condition is false.
 *
 *   CONSOLE_INT_TYPES_STATIC_ASSERT(FitsInOneByte, sizeof(my_flags) == 1u);
 */
#define CONSOLE_INT_TYPES_STATIC_ASSERT(name, condition) typedef char name[(condition) ? 1 : -1]

/*
 * Short names for the exact-width types (u8 i8 u16 i16 u32 i32 u64 i64). They are opt-in because a project that
 * already has its own typedefs would collide with them. Define one of these before the first include:
 *
 *   CONSOLE_INT_TYPES_FROM_STDINT  every short name is the <stdint.h> type (u32 is uint32_t, i32 is int32_t).
 *   CONSOLE_INT_TYPES_FROM_SDK     the short names follow the console SDK, so they match the types in the SDK's own
 *                                  headers and a hardware interface type-checks. It implies
 *                                  CONSOLE_INT_TYPES_FROM_STDINT.
 *
 * With CONSOLE_INT_TYPES_FROM_SDK:
 *
 *   PlayStation 2 EE (_EE)   u8..u64 and s8..s64 come from <tamtypes.h>; i8..i64 are s8..s64.
 *   GameCube and Wii (GEKKO) u8..u64 come from <gctypes.h>; i8..i64 are the <stdint.h> types.
 *   PSP (__PSP__ or __psp__) u8..u64 come from <psptypes.h>; i8..i64 are the <stdint.h> types.
 *   anything else            every short name is the <stdint.h> type, as with CONSOLE_INT_TYPES_FROM_STDINT.
 *
 * On those consoles the SDK header defines the unsigned names itself, so a file that also includes that header sees
 * one definition, not two.
 */
#if defined(CONSOLE_INT_TYPES_FROM_SDK) && !defined(CONSOLE_INT_TYPES_FROM_STDINT)
#define CONSOLE_INT_TYPES_FROM_STDINT 1
#endif

#ifdef CONSOLE_INT_TYPES_FROM_STDINT
#if defined(CONSOLE_INT_TYPES_FROM_SDK) && defined(_EE)
#include <tamtypes.h>
typedef s8 i8;
typedef s16 i16;
typedef s32 i32;
typedef s64 i64;
#elif defined(CONSOLE_INT_TYPES_FROM_SDK) && defined(GEKKO)
#include <gctypes.h>
typedef int8_t i8;
typedef int16_t i16;
typedef int32_t i32;
typedef int64_t i64;
#elif defined(CONSOLE_INT_TYPES_FROM_SDK) && (defined(__PSP__) || defined(__psp__))
#include <psptypes.h>
typedef int8_t i8;
typedef int16_t i16;
typedef int32_t i32;
typedef int64_t i64;
#else
typedef uint8_t u8;
typedef int8_t i8;
typedef uint16_t u16;
typedef int16_t i16;
typedef uint32_t u32;
typedef int32_t i32;
typedef uint64_t u64;
typedef int64_t i64;
#endif

CONSOLE_INT_TYPES_STATIC_ASSERT(ConsoleIntTypesU8MustBe8Bits, sizeof(u8) == 1u);
CONSOLE_INT_TYPES_STATIC_ASSERT(ConsoleIntTypesI8MustBe8Bits, sizeof(i8) == 1u);
CONSOLE_INT_TYPES_STATIC_ASSERT(ConsoleIntTypesU16MustBe16Bits, sizeof(u16) == 2u);
CONSOLE_INT_TYPES_STATIC_ASSERT(ConsoleIntTypesI16MustBe16Bits, sizeof(i16) == 2u);
CONSOLE_INT_TYPES_STATIC_ASSERT(ConsoleIntTypesU32MustBe32Bits, sizeof(u32) == 4u);
CONSOLE_INT_TYPES_STATIC_ASSERT(ConsoleIntTypesI32MustBe32Bits, sizeof(i32) == 4u);
CONSOLE_INT_TYPES_STATIC_ASSERT(ConsoleIntTypesU64MustBe64Bits, sizeof(u64) == 8u);
CONSOLE_INT_TYPES_STATIC_ASSERT(ConsoleIntTypesI64MustBe64Bits, sizeof(i64) == 8u);
#endif

#endif
