# A game's test project using console-int-types from game-kit, pinned to a release tag. This is also what the kit's
# check builds, with the package's own source standing in for the download (tools/check-c.sh and check-c.ps1):
#
#   cmake -S examples/consumer -B build-consumer -G Ninja -DFETCHCONTENT_SOURCE_DIR_CONSOLE_INT_TYPES=<game-kit checkout>
#
# A real project leaves that option off; CMake clones game-kit at GIT_TAG into the build folder (needs git and network
# at configure time). Put FETCHCONTENT_SOURCE_DIR_CONSOLE_INT_TYPES in a cache file for an offline build.
cmake_minimum_required(VERSION 3.20)
project(my_game_tests LANGUAGES C)

include(FetchContent)
FetchContent_Declare(console_int_types
  GIT_REPOSITORY https://github.com/uppercut-labs/game-kit.git
  GIT_TAG        console-int-types@1.0.0
  GIT_SHALLOW    TRUE
  SOURCE_SUBDIR  packages/console-int-types)
FetchContent_MakeAvailable(console_int_types)

add_executable(tile-test main.c)
target_link_libraries(tile-test PRIVATE console_int_types::console_int_types)
# one definition for the whole project, so every file sees the same names
target_compile_definitions(tile-test PRIVATE CONSOLE_INT_TYPES_FROM_SDK)

enable_testing()
add_test(NAME tile-fits-the-hardware COMMAND tile-test)
