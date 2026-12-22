/* A tiny assert for the console-int-types tests: prints the failing line and makes main return 1. */
#ifndef TEST_CHECK_H
#define TEST_CHECK_H

#include <stdio.h>

static int test_failures;

#define CHECK(condition) \
    do { \
        if (!(condition)) { \
            fprintf(stderr, "%s:%d: check failed: %s\n", __FILE__, __LINE__, #condition); \
            test_failures++; \
        } \
    } while (0)

#define TEST_RESULT(name) \
    (test_failures ? (fprintf(stderr, "%s: %d failure(s)\n", (name), test_failures), 1) \
                       : (printf("%s: passed\n", (name)), 0))

#endif
