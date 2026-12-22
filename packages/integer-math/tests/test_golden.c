/* Compares every operation with golden_values.h, bit for bit, so saves, replays and hashes made before still match. */
#include "golden_cases.h"
#include "golden_values.h"
#include "check.h"

static size_t position;

static void compare(const char* operation, uint32_t value) {
    if (position < COUNT(golden_values) && golden_values[position] != value) {
        fprintf(stderr, "%s: value %u is 0x%08x, not 0x%08x\n", operation, (unsigned)position, (unsigned)value,
                (unsigned)golden_values[position]);
        test_failures++;
    }
    position++;
}

int main(void) {
    golden_run(compare);
    CHECK(position == COUNT(golden_values));
    return TEST_RESULT("golden values");
}
