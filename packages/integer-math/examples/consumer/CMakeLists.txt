# A game's test project using integer-math from game-kit, pinned to a release tag. This is also what the kit's check
# builds, with the package's own source standing in for the download (tools/check-c.sh and check-c.ps1):
#
#   cmake -S examples/consumer -B build-consumer -G Ninja -DFETCHCONTENT_SOURCE_DIR_INTEGER_MATH=<game-kit checkout>
#
# A real project leaves that option off; CMake clones game-kit at GIT_TAG into the build folder (needs git and network
# at configure time). Put FETCHCONTENT_SOURCE_DIR_INTEGER_MATH in a cache file for an offline build.
#
# integer-math includes console-int-types. The clone of game-kit holds both, and integer-math finds console-int-types
# next to itself. A project that takes console-int-types at another tag declares it first; integer-math then uses that
# one.
cmake_minimum_required(VERSION 3.20)
project(my_game_tests LANGUAGES C)

include(FetchContent)
FetchContent_Declare(integer_math
  GIT_REPOSITORY https://github.com/uppercut-labs/game-kit.git
  GIT_TAG        integer-math@1.0.0
  GIT_SHALLOW    TRUE
  SOURCE_SUBDIR  packages/integer-math)
FetchContent_MakeAvailable(integer_math)

add_executable(replay-test main.c)
target_link_libraries(replay-test PRIVATE integer_math::integer_math)

enable_testing()
add_test(NAME replay-repeats COMMAND replay-test)
