# console-int-types

The exact-width integer names `u8 u16 u32 u64` and `i8 i16 i32 i64` for C on consoles, from one include. On a console
whose SDK declares such names itself (PlayStation 2, GameCube and Wii, PSP) they are the SDK's own types, so a pointer
passed to an SDK call type-checks. Everywhere else they come from `<stdint.h>`, so the same source builds in a host test
with no SDK. The size of every name is checked at compile time.

Version 1.0.0. Header-only C (C99) with CMake. MIT licence.

## Install

This is a C library, so it is not on a package index. A project takes it at a release tag, with CMake `FetchContent`
(CMake 3.20 or later, git, and network at configure time):

```cmake
include(FetchContent)
FetchContent_Declare(console_int_types
  GIT_REPOSITORY https://github.com/uppercut-labs/game-kit.git
  GIT_TAG        console-int-types@1.0.0
  GIT_SHALLOW    TRUE
  SOURCE_SUBDIR  packages/console-int-types)
FetchContent_MakeAvailable(console_int_types)

target_link_libraries(my-game PRIVATE console_int_types::console_int_types)
target_compile_definitions(my-game PRIVATE CONSOLE_INT_TYPES_FROM_SDK)
```

`examples/consumer` is that, complete, and the kit's own check builds it. For an offline build set
`-DFETCHCONTENT_SOURCE_DIR_CONSOLE_INT_TYPES=<a checkout of game-kit>`. A project that vendors the folder uses
`add_subdirectory(<path>/console-int-types)`. A build system other than CMake only needs `include/` on the include path
and the switch, for example in a PS2SDK Makefile:

```make
EE_INCS += -I$(GAME_KIT)/packages/console-int-types/include
EE_CFLAGS += -DCONSOLE_INT_TYPES_FROM_SDK
```

## Using it

```c
#include "console_int_types.h"
```

The names are opt-in, because a project with its own typedefs would collide with them. Define one switch for the whole
project, so every file sees the same names:

- `CONSOLE_INT_TYPES_FROM_SDK`: the names follow the console SDK, by the table below. This is the one to use in a game.
  It implies the other switch.
- `CONSOLE_INT_TYPES_FROM_STDINT`: every name is the `<stdint.h>` type, on every target.

With neither, the header declares no short names and includes no SDK header.

| Build | Detected by | `u8`..`u64` | `i8`..`i64` |
| --- | --- | --- | --- |
| PlayStation 2 EE (PS2SDK) | `_EE` | `<tamtypes.h>` | `s8`..`s64` from `<tamtypes.h>` |
| GameCube and Wii (libogc) | `GEKKO` | `<gctypes.h>` | `int8_t`..`int64_t` |
| PSP (PSPSDK) | `__PSP__` or `__psp__` | `<psptypes.h>` | `int8_t`..`int64_t` |
| anything else | | `uint8_t`..`uint64_t` | `int8_t`..`int64_t` |

Why the SDK's own types matter: two definitions of `u32` collide, and an SDK's `u32` can be `unsigned int` where
`uint32_t` is `unsigned long`, so a pointer to one is not a pointer to the other. A file that also includes the SDK header
sees one definition.

The header also gives:

- `CONSOLE_INT_TYPES_STATIC_ASSERT(name, condition)`: a C99 compile-time assert (a typedef with a negative array size).
- `CONSOLE_INT_TYPES_VERSION`: the package version as a string.

Fixed-point maths, random numbers and hashing on integers are a separate package, [integer-math](../integer-math).

## Layout

```
include/console_int_types.h   the whole package
tests/                        the names under each switch, and that they are opt-in; C99 -Wall -Wextra -Wpedantic -Werror
tests/sdk-stub/               stand-in tamtypes.h, gctypes.h and psptypes.h for those tests
examples/consumer/            a project using the package at a tag
```

## Tests

```bash
./build-and-test.sh          # macOS and Linux
.\build-and-test.ps1         # Windows
```

or `./tools/check-c.sh` from the game-kit root. The tests need no display, hardware or network. One test is built eight
times, with each switch as a PS2, GameCube, PSP and host build against the stand-in SDK headers. Each build fails to
compile if a name is not the exact type in the table, or came from the wrong header.

## Tested

At 1.0.0:

| System | Toolchain | Result |
| --- | --- | --- |
| Windows 11 x64 | clang 22.1, CMake 4.3, Ninja 1.13, `build-and-test.ps1` and the example consumer | pass |
| Apple silicon macOS 27.0 | Apple clang 21.0.0, CMake 4.5.1, Ninja 1.13.2, `build-and-test.sh` and the example consumer | pass |
| Linux x86-64 (Ubuntu 24.04, in a container) | gcc 13.3 and clang 18.1, 64-bit and 32-bit builds | pass |
| Linux x86-64 (Debian 13, in a container) | gcc 14.2 and clang 19.1, 64-bit and 32-bit builds; `tools/check-c.sh` | pass |
| PlayStation 2: ps2dev 2.0.0, mips64r5900el-ps2-elf-gcc 15.2 | `CONSOLE_INT_TYPES_FROM_SDK` with the real `tamtypes.h`, `-std=c99 -Wpedantic -Werror` | compiles |
| GameCube: devkitPPC, powerpc-eabi-gcc 16.2, with libogc | `CONSOLE_INT_TYPES_FROM_SDK` with the real `gctypes.h`, `-std=c99 -Wpedantic -Werror` | compiles |

## Licence

MIT
