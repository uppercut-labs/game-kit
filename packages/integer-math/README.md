# integer-math

Integer-only maths for C games: saturating Q16.16 fixed point, xorshift32 random numbers and 32-bit FNV-1a hashing. Each
header is named after the format or algorithm it implements. No function uses floating point, so the same inputs give the
same outputs on every compiler, CPU and console. Whether a whole game repeats exactly still depends on the rest of its
code.

Nothing in this package knows any game. It includes `<stddef.h>`, `<stdint.h>` and
[console-int-types](../console-int-types), whose short type names stay off unless the project turns them on.

Version 1.0.0. Header-only C (C99) with CMake. MIT licence.

## Install

This is a C library, so it is not on a package index. A project takes it at a release tag, with CMake `FetchContent`
(CMake 3.20 or later, git, and network at configure time):

```cmake
include(FetchContent)
FetchContent_Declare(integer_math
  GIT_REPOSITORY https://github.com/uppercut-labs/game-kit.git
  GIT_TAG        integer-math@1.0.0
  GIT_SHALLOW    TRUE
  SOURCE_SUBDIR  packages/integer-math)
FetchContent_MakeAvailable(integer_math)

target_link_libraries(my-game PRIVATE integer_math::integer_math)
```

`examples/consumer` is that, complete, with a replay test, and the kit's own check builds it. For an offline build set
`-DFETCHCONTENT_SOURCE_DIR_INTEGER_MATH=<a checkout of game-kit>`. A project that vendors the folder uses
`add_subdirectory(<path>/integer-math)`.

**console-int-types.** integer-math finds it in this order: a `console_int_types::console_int_types` target the project
already made (declare console-int-types first at the tag you want and integer-math uses that one); then the
`console-int-types` folder next to it (a clone or checkout of game-kit has both); then a download of
`console-int-types@1.0.0` (when the folder was packed on its own; needs git and network, or
`-DFETCHCONTENT_SOURCE_DIR_CONSOLE_INT_TYPES=<a checkout of game-kit>`). A build system other than CMake needs `include/`
of both packages on the include path.

## API

`#include "integer_math/integer_math.h"` for everything, or one header at a time. The umbrella header also has
`INTEGER_MATH_VERSION`, the package version as a string.

### `integer_math/q16.h`: Q16.16 in an `int32_t`

1.0 is `Q16_ONE` (65536). Operations clamp to `INT32_MIN`..`INT32_MAX` instead of overflowing.

| Function | Result |
| --- | --- |
| `q16_from_int(n)`, `q16_to_int(v)`, `q16_round_to_int(v)` | integer to fixed (saturating); fixed to integer by floor; by nearest, halves away from zero |
| `q16_from_ratio(n, d)`, `q16_mul(a, b)`, `q16_div(n, d)` | the quotient or product as fixed, truncated toward zero. A zero divisor gives `INT32_MAX` (`INT32_MIN` for a negative numerator) |
| `q16_abs`, `q16_min`, `q16_max`, `q16_clamp`, `q16_sign`, `integer_math_i32_clamp` | `q16_abs(INT32_MIN)` is `INT32_MAX`; `q16_sign` gives `Q16_ONE`, `-Q16_ONE` or 0 |
| `q16_lerp(a, b, t)` | `a + (b - a) * t`, with `t` a fixed-point fraction, not clamped |
| `integer_math_isqrt_u64(v)`, `q16_sqrt(v)`, `q16_hypot(x, y)` | floor square root of a 64-bit integer; of a fixed value (0 for zero or negative); `sqrt(x*x + y*y)` without overflow |
| `q16_saturate_i64(v)` | a 64-bit intermediate clamped to the `int32_t` range |
| `q16_per_tick(per_second, ticks_per_second)` | a rate per second as a rate per tick, integer division toward zero |
| `Q16_ONE`, `Q16_HALF`, `Q16_PI`, `Q16_TWO_PI`, `Q16_SHIFT` | constants (`Q16_TWO_PI` is 2*pi rounded: 411775, one more than twice `Q16_PI`) |

### `integer_math/fnv1a32.h`: 32-bit FNV-1a

A hash is a plain `uint32_t`: start it with `fnv1a32_begin()` (the offset basis 2166136261) and feed it through.
Pieces give the same answer as one call over the joined bytes. Multi-byte values are folded little-endian, so a
hash does not depend on the host's byte order or struct padding.

- `fnv1a32_u8`, `fnv1a32_u16`, `fnv1a32_u32`, `fnv1a32_i32`: fold one value.
- `fnv1a32_bytes(hash, data, length)`: fold a buffer.
- `fnv1a32_buffer(data, length)`: the hash of a whole buffer, from the start. `""` is `0x811c9dc5`, `"a"` is
  `0xe40c292c`, `"foobar"` is `0xbf9cf968`.

It is a checksum and a regression pin, not a cryptographic signature.

### `integer_math/xorshift32.h`: xorshift32

The generator is one `uint32_t` (`xorshift32_state`), so it copies, compares and hashes like an integer.

- `xorshift32_seed(seed)`: the generator for a seed. Zero would stick forever, so a zero seed gives `XORSHIFT32_FALLBACK`
  (`0x6d2b79f5`), and no step ever produces zero.
- `xorshift32_next(rng)`: the state after one step (shifts 13, 17, 5). From seed 1 the first state is 270369.
- `xorshift32_bounded(&rng, n)`: a number in `[0, n)` from the high bits (a multiply and shift, no division). A zero `n`
  or a NULL generator gives 0 and does not advance.
- `xorshift32_range_i32(&rng, min, max)`: a number in `[min, max]`; `max <= min` gives `min` without advancing. Any pair
  of `int32_t` values works, including the full range.
- `xorshift32_chance(&rng, numerator, denominator)`: true with probability `numerator / denominator`. The edges (a
  zero side, or `numerator >= denominator`) do not advance the generator.

The sequence for a seed is part of the package's contract: it does not change within major version 1, and the tests pin it.
A project that already has a generator with recorded replays should keep it, because switching would change them.

## Moving from det-core

integer-math and [console-int-types](../console-int-types) replace det-core 1.1.0. Each of its names maps to one new name,
with the same behaviour bit for bit: `tests/golden_values.h` holds det-core's own results, and the tests compare against
them. Replace only these exact names. A project may have names of its own that start with `DET_`.

| Header in det-core | Now |
| --- | --- |
| `det/det.h` | `integer_math/integer_math.h` |
| `det/types.h` | `console_int_types.h` |
| `det/fixed.h` | `integer_math/q16.h` |
| `det/hash.h` | `integer_math/fnv1a32.h` |
| `det/rng.h` | `integer_math/xorshift32.h` |

| Macro in det-core | Now |
| --- | --- |
| `DET_DET_H` | `INTEGER_MATH_INTEGER_MATH_H` |
| `DET_TYPES_H` | `CONSOLE_INT_TYPES_H` |
| `DET_FIXED_H` | `INTEGER_MATH_Q16_H` |
| `DET_HASH_H` | `INTEGER_MATH_FNV1A32_H` |
| `DET_RNG_H` | `INTEGER_MATH_XORSHIFT32_H` |
| `DET_SDK_TYPES` | `CONSOLE_INT_TYPES_FROM_SDK` |
| `DET_SHORT_TYPES` | `CONSOLE_INT_TYPES_FROM_STDINT` |
| `DET_VERSION` | `CONSOLE_INT_TYPES_VERSION` |
| `DET_STATIC_ASSERT` | `CONSOLE_INT_TYPES_STATIC_ASSERT` |
| `DET_FX_SHIFT` | `Q16_SHIFT` |
| `DET_FX_ONE` | `Q16_ONE` |
| `DET_FX_HALF` | `Q16_HALF` |
| `DET_FX_PI` | `Q16_PI` |
| `DET_FX_TWO_PI` | `Q16_TWO_PI` |
| `DET_RNG_FALLBACK` | `XORSHIFT32_FALLBACK` |

| Function or type in det-core | Now |
| --- | --- |
| `det_fx_saturate_i64` | `q16_saturate_i64` |
| `det_fx_from_int` | `q16_from_int` |
| `det_fx_to_int` | `q16_to_int` |
| `det_fx_round_to_int` | `q16_round_to_int` |
| `det_fx_from_ratio` | `q16_from_ratio` |
| `det_fx_mul` | `q16_mul` |
| `det_fx_div` | `q16_div` |
| `det_fx_abs` | `q16_abs` |
| `det_fx_min` | `q16_min` |
| `det_fx_max` | `q16_max` |
| `det_fx_clamp` | `q16_clamp` |
| `det_i32_clamp` | `integer_math_i32_clamp` |
| `det_fx_lerp` | `q16_lerp` |
| `det_fx_sign` | `q16_sign` |
| `det_isqrt_u64` | `integer_math_isqrt_u64` |
| `det_fx_sqrt` | `q16_sqrt` |
| `det_fx_hypot` | `q16_hypot` |
| `det_fx_per_tick` | `q16_per_tick` |
| `det_hash32_begin` | `fnv1a32_begin` |
| `det_hash32_u8` | `fnv1a32_u8` |
| `det_hash32_u16` | `fnv1a32_u16` |
| `det_hash32_u32` | `fnv1a32_u32` |
| `det_hash32_i32` | `fnv1a32_i32` |
| `det_hash32_bytes` | `fnv1a32_bytes` |
| `det_fnv1a32` | `fnv1a32_buffer` |
| `det_rng` | `xorshift32_state` |
| `det_rng_seed` | `xorshift32_seed` |
| `det_rng_next` | `xorshift32_next` |
| `det_rng_bounded` | `xorshift32_bounded` |
| `det_rng_range_i32` | `xorshift32_range_i32` |
| `det_rng_chance` | `xorshift32_chance` |

`xorshift32_state` is the type; the other 30 are functions. The CMake target `det_core::det_core` becomes
`integer_math::integer_math`, or `console_int_types::console_int_types` where only the type names are used.

## Layout

```
include/integer_math/q16.h            Q16.16 fixed point
include/integer_math/xorshift32.h     the random generator
include/integer_math/fnv1a32.h        the hash
include/integer_math/integer_math.h   all three, and console_int_types.h
tests/                                one test per header and the golden values, C99 -Wall -Wextra -Wpedantic -Werror
examples/consumer/                    a project using the package at a tag
```

## Tests

```bash
./build-and-test.sh          # macOS and Linux
.\build-and-test.ps1         # Windows
```

or `./tools/check-c.sh` from the game-kit root. The tests need no display, hardware or network. They pin the FNV-1a test
vectors, the xorshift32 sequence, saturation at every edge and a floor/round/truncate table, and compare 2777 recorded
results over every operation. The example consumer checks that a seeded run replays bit for bit.

## Tested

At 1.0.0:

| System | Toolchain | Result |
| --- | --- | --- |
| Windows 11 x64 | clang 22.1, CMake 4.3, Ninja 1.13, `build-and-test.ps1` and the example consumer | pass |
| Apple silicon macOS 27.0 | Apple clang 21.0.0, CMake 4.5.1, Ninja 1.13.2, `build-and-test.sh` and the example consumer | pass |
| Linux x86-64 (Ubuntu 24.04, in a container) | gcc 13.3 and clang 18.1, 64-bit and 32-bit builds; both under AddressSanitizer and UBSan | pass |
| Linux x86-64 (Debian 13, in a container) | gcc 14.2 and clang 19.1, 64-bit and 32-bit builds; both under AddressSanitizer and UBSan; `tools/check-c.sh` | pass |
| PlayStation 2: ps2dev 2.0.0, mips64r5900el-ps2-elf-gcc 15.2 | every header with the real `tamtypes.h`, and the golden test, `-std=c99 -Wpedantic -Werror` | compiles |
| GameCube: devkitPPC, powerpc-eabi-gcc 16.2, with libogc | every header with the real `gctypes.h`, and the golden test, `-std=c99 -Wpedantic -Werror` | compiles |

## Licence

MIT
