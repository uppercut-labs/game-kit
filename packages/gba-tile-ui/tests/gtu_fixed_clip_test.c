/* gtu-fixed-clip-test: the library built with one map and GTU_CLIP_COLUMNS x GTU_CLIP_ROWS fixed at 30 x 20 (CMakeLists.txt
 * gives this program and its own copy of the source the same definitions, as a game's Makefile would). */
#include <stdio.h>

#include "gba_tile_ui/gba_tile_ui.h"

static GtuUi ui;
static int checks, failures;

static void check(int ok, const char *what)
{
    ++checks;
    if (!ok) {
        ++failures;
        fprintf(stderr, "FAIL: %s\n", what);
    }
}

int main(void)
{
    int x, y, inside = 0, outside = 0;
    gtu_init(&ui);
    check(GTU_MAP_COUNT == 1 && ui.clip_columns == 30 && ui.clip_rows == 20, "the fixed clip shows in the struct");
    gtu_set_clip(&ui, 32, 32);
    check(ui.clip_columns == 30 && ui.clip_rows == 20, "set_clip does not change it");
    for (y = -3; y < 40; ++y)
        for (x = -3; x < 40; ++x) gtu_set_tile(&ui, 0, x, y, 5, 1, 0);
    for (y = 0; y < 32; ++y)
        for (x = 0; x < 32; ++x) {
            const int set = gtu_get_entry(&ui, 0, x, y) == (1u << 12 | 5u);
            if (x < 30 && y < 20) inside += set; else outside += set;
        }
    check(inside == 600 && outside == 0, "tile writes are held to 30 x 20");
    gtu_fill(&ui, 0, 28, 18, 9, 9, 6, 0);
    check(gtu_get_entry(&ui, 0, 29, 19) == 6 && gtu_get_entry(&ui, 0, 30, 19) == 0 && gtu_get_entry(&ui, 0, 29, 20) == 0, "so is a fill");
    gtu_set_font(&ui, "AB", 9, 8);
    gtu_set_text_area(&ui, 32, 32);
    gtu_text(&ui, 0, 28, 3, "ABAB", 0);
    check(gtu_get_entry(&ui, 0, 29, 3) == 10 && gtu_get_entry(&ui, 0, 30, 3) == 0, "and text, even in a larger text area");
    gtu_clear_map(&ui, 0, 7, 0);
    check(gtu_get_entry(&ui, 0, 31, 31) == 7, "clear_map still covers the whole map");
    if (failures) {
        fprintf(stderr, "gtu-fixed-clip-test: %d of %d checks failed\n", failures, checks);
        return 1;
    }
    printf("gtu-fixed-clip-test: %d checks passed\n", checks);
    return 0;
}
