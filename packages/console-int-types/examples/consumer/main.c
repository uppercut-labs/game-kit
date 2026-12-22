/* A game's test using console-int-types: a sprite record keeps the layout the hardware reads. */
#include <stdio.h>
#include "console_int_types.h"

typedef struct Sprite {
    i16 x;
    i16 y;
    u8 tile;
    u8 palette;
} Sprite;

CONSOLE_INT_TYPES_STATIC_ASSERT(SpriteIsSixBytes, sizeof(Sprite) == 6u);

int main(void) {
    Sprite sprite = { -8, 240, 255u, 3u };
    sprite.tile++; /* a u8 wraps, on every target */
    printf("sprite at %d,%d tile %u palette %u\n", sprite.x, sprite.y, (unsigned)sprite.tile, (unsigned)sprite.palette);
    if (sprite.x != -8 || sprite.tile != 0u) {
        fprintf(stderr, "a short name has the wrong width or sign\n");
        return 1;
    }
    return 0;
}
