/* With neither switch the header declares no short name, so a project's own typedefs do not collide with it. */
#include "console_int_types.h"
#include "check.h"

typedef struct u8 { char text[3]; } u8;
typedef struct i64 { char text[5]; } i64;

int main(void) {
#if defined(CONSOLE_INT_TYPES_FROM_STDINT) || defined(CONSOLE_INT_TYPES_FROM_SDK)
#error "this test is built with neither switch"
#endif
    CHECK(sizeof(u8) == 3u && sizeof(i64) == 5u);
    return TEST_RESULT("opt in");
}
