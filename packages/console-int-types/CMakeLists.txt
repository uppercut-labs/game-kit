# console-int-types: the names u8..u64 and i8..i64, matched to the console SDK (README.md). Header-only, C99. No
# platform headers unless a console build sets CONSOLE_INT_TYPES_FROM_SDK.
#
#   Standalone:   cmake -S packages/console-int-types -B build-console-int-types -G Ninja && cmake --build build-console-int-types && ctest --test-dir build-console-int-types
#   In a project: add_subdirectory(<path>/console-int-types)   then   target_link_libraries(my-game PRIVATE console_int_types::console_int_types)
#                 or fetch it at a tag with FetchContent (examples/consumer/CMakeLists.txt).
#
# Variables it gives the including project:
#   CONSOLE_INT_TYPES_VERSION  the package version
# Options: CONSOLE_INT_TYPES_ENABLE_TESTS (ctest entries when included in another project; always on standalone).
cmake_minimum_required(VERSION 3.20)
if(NOT PROJECT_NAME)
  project(console-int-types LANGUAGES C)
endif()

# the version, read from include/console_int_types.h so it is written once
file(STRINGS "${CMAKE_CURRENT_SOURCE_DIR}/include/console_int_types.h" CONSOLE_INT_TYPES_VERSION_LINE REGEX "^#define CONSOLE_INT_TYPES_VERSION ")
string(REGEX MATCH "\"([^\"]+)\"" CONSOLE_INT_TYPES_VERSION_MATCH "${CONSOLE_INT_TYPES_VERSION_LINE}")
set(CONSOLE_INT_TYPES_VERSION "${CMAKE_MATCH_1}")
set(CONSOLE_INT_TYPES_VERSION "${CONSOLE_INT_TYPES_VERSION}" CACHE INTERNAL "the console-int-types version")
message(STATUS "console-int-types ${CONSOLE_INT_TYPES_VERSION}")

add_library(console_int_types INTERFACE)
add_library(console_int_types::console_int_types ALIAS console_int_types)
target_include_directories(console_int_types INTERFACE "${CMAKE_CURRENT_SOURCE_DIR}/include")
target_compile_features(console_int_types INTERFACE c_std_99)

if(CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR OR CONSOLE_INT_TYPES_ENABLE_TESTS)
  enable_testing()
  # the tests are the strictest consumer: C99 with no extensions, and every warning an error
  function(add_console_int_types_test name source)
    add_executable(console-int-types-test-${name} ${source})
    target_link_libraries(console-int-types-test-${name} PRIVATE console_int_types)
    target_include_directories(console-int-types-test-${name} PRIVATE tests/sdk-stub)
    target_compile_definitions(console-int-types-test-${name} PRIVATE ${ARGN})
    set_target_properties(console-int-types-test-${name} PROPERTIES C_STANDARD 99 C_STANDARD_REQUIRED ON C_EXTENSIONS OFF)
    if(MSVC)
      target_compile_options(console-int-types-test-${name} PRIVATE /W4 /WX)
    else()
      target_compile_options(console-int-types-test-${name} PRIVATE -Wall -Wextra -Wpedantic -Werror)
    endif()
    add_test(NAME console-int-types-${name} COMMAND console-int-types-test-${name})
  endfunction()

  add_console_int_types_test(opt-in tests/test_opt_in.c)
  # each switch as each console build sees it, against the stand-in SDK headers in tests/sdk-stub, and on the host
  foreach(switch SDK STDINT)
    string(TOLOWER "${switch}" suffix)
    add_console_int_types_test(${suffix}-host tests/test_types.c CONSOLE_INT_TYPES_FROM_${switch})
    add_console_int_types_test(${suffix}-ps2 tests/test_types.c CONSOLE_INT_TYPES_FROM_${switch} _EE)
    add_console_int_types_test(${suffix}-gamecube tests/test_types.c CONSOLE_INT_TYPES_FROM_${switch} GEKKO)
    add_console_int_types_test(${suffix}-psp tests/test_types.c CONSOLE_INT_TYPES_FROM_${switch} __PSP__)
  endforeach()
endif()
