# integer-math: Q16.16 fixed point, xorshift32 and FNV-1a, integer only (README.md). Header-only, C99.
#
#   Standalone:   cmake -S packages/integer-math -B build-integer-math -G Ninja && cmake --build build-integer-math && ctest --test-dir build-integer-math
#   In a project: add_subdirectory(<path>/integer-math)   then   target_link_libraries(my-game PRIVATE integer_math::integer_math)
#                 or fetch it at a tag with FetchContent (examples/consumer/CMakeLists.txt).
#
# It includes console-int-types. That is found in this order: a console_int_types::console_int_types target the
# including project already made (for example from its own FetchContent of console-int-types at a tag), the sibling
# folder ../console-int-types (a checkout of game-kit, or a FetchContent clone of it, has one), then a FetchContent
# download of console-int-types@1.0.0 (a folder packed on its own, which needs git and network; set
# FETCHCONTENT_SOURCE_DIR_CONSOLE_INT_TYPES for an offline build).
#
# Variables it gives the including project:
#   INTEGER_MATH_VERSION  the package version
# Options: INTEGER_MATH_ENABLE_TESTS (ctest entries when included in another project; always on standalone).
cmake_minimum_required(VERSION 3.20)
if(NOT PROJECT_NAME)
  project(integer-math LANGUAGES C)
endif()

# the version, read from include/integer_math/integer_math.h so it is written once
file(STRINGS "${CMAKE_CURRENT_SOURCE_DIR}/include/integer_math/integer_math.h" INTEGER_MATH_VERSION_LINE REGEX "^#define INTEGER_MATH_VERSION ")
string(REGEX MATCH "\"([^\"]+)\"" INTEGER_MATH_VERSION_MATCH "${INTEGER_MATH_VERSION_LINE}")
set(INTEGER_MATH_VERSION "${CMAKE_MATCH_1}")
set(INTEGER_MATH_VERSION "${INTEGER_MATH_VERSION}" CACHE INTERNAL "the integer-math version")
message(STATUS "integer-math ${INTEGER_MATH_VERSION}")

if(NOT TARGET console_int_types::console_int_types)
  if(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/../console-int-types/CMakeLists.txt" AND NOT FETCHCONTENT_SOURCE_DIR_CONSOLE_INT_TYPES)
    add_subdirectory("${CMAKE_CURRENT_SOURCE_DIR}/../console-int-types" "${CMAKE_CURRENT_BINARY_DIR}/console-int-types")
  else()
    include(FetchContent)
    FetchContent_Declare(console_int_types
      GIT_REPOSITORY https://github.com/uppercut-labs/game-kit.git
      GIT_TAG        console-int-types@1.0.0
      GIT_SHALLOW    TRUE
      SOURCE_SUBDIR  packages/console-int-types)
    FetchContent_MakeAvailable(console_int_types)
  endif()
endif()

add_library(integer_math INTERFACE)
add_library(integer_math::integer_math ALIAS integer_math)
target_include_directories(integer_math INTERFACE "${CMAKE_CURRENT_SOURCE_DIR}/include")
target_link_libraries(integer_math INTERFACE console_int_types::console_int_types)
target_compile_features(integer_math INTERFACE c_std_99)

if(CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR OR INTEGER_MATH_ENABLE_TESTS)
  enable_testing()
  foreach(t q16 xorshift32 fnv1a32 golden)
    add_executable(integer-math-test-${t} tests/test_${t}.c)
    target_link_libraries(integer-math-test-${t} PRIVATE integer_math)
    # the tests are the strictest consumer: C99 with no extensions, and every warning an error
    set_target_properties(integer-math-test-${t} PROPERTIES C_STANDARD 99 C_STANDARD_REQUIRED ON C_EXTENSIONS OFF)
    if(MSVC)
      target_compile_options(integer-math-test-${t} PRIVATE /W4 /WX)
    else()
      target_compile_options(integer-math-test-${t} PRIVATE -Wall -Wextra -Wpedantic -Werror)
    endif()
    add_test(NAME integer-math-${t} COMMAND integer-math-test-${t})
  endforeach()
endif()
