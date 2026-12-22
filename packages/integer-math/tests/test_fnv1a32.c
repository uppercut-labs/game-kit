#include <string.h>
#include "integer_math/fnv1a32.h"
#include "check.h"

static uint32_t of_text(const char* text) {
    return fnv1a32_buffer((const uint8_t*)text, strlen(text));
}

int main(void) {
    /* published FNV-1a 32-bit test vectors */
    CHECK(fnv1a32_begin() == 0x811c9dc5u);
    CHECK(fnv1a32_buffer(NULL, 0u) == 0x811c9dc5u);
    CHECK(of_text("a") == 0xe40c292cu);
    CHECK(of_text("b") == 0xe70c2de5u);
    CHECK(of_text("foobar") == 0xbf9cf968u);

    {
        /* pieces give the same answer as the joined bytes */
        const uint8_t whole[] = { 1u, 2u, 3u, 4u, 5u, 6u, 7u };
        uint32_t split = fnv1a32_begin();
        split = fnv1a32_bytes(split, whole, 3u);
        split = fnv1a32_bytes(split, whole + 3, 4u);
        CHECK(split == fnv1a32_buffer(whole, sizeof(whole)));
    }
    {
        /* the multi-byte helpers fold little-endian, whatever the host is */
        const uint8_t le32[] = { 0x78u, 0x56u, 0x34u, 0x12u };
        const uint8_t le16[] = { 0x34u, 0x12u };
        CHECK(fnv1a32_u32(fnv1a32_begin(), 0x12345678u) == fnv1a32_buffer(le32, 4u));
        CHECK(fnv1a32_u16(fnv1a32_begin(), 0x1234u) == fnv1a32_buffer(le16, 2u));
        CHECK(fnv1a32_i32(fnv1a32_begin(), -1) == fnv1a32_u32(fnv1a32_begin(), 0xffffffffu));
        CHECK(fnv1a32_u8(fnv1a32_begin(), 0x61u) == of_text("a"));
    }
    {
        /* a pinned value for a 4-byte fold, so a change to the order is caught even if both sides move together */
        const uint8_t bytes[] = { 0x78u, 0x56u, 0x34u, 0x12u };
        CHECK(fnv1a32_buffer(bytes, sizeof(bytes)) == 0xa3649785u);
    }
    return TEST_RESULT("hash");
}
