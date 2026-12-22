/* gba-tile-ui: the core. Plain C, no console registers, no libgba. */
#include "gba_tile_ui/gba_tile_ui.h"

#include <string.h>

/* The inline functions of the header, as ordinary functions too. */
extern inline uint16_t gtu_entry(uint16_t tile, uint8_t palette, unsigned flags);
extern inline void gtu_set_entry(GtuUi *ui, unsigned bg, int x, int y, uint16_t entry);
extern inline void gtu_set_tile(GtuUi *ui, unsigned bg, int x, int y, uint16_t tile, uint8_t palette, unsigned flags);
extern inline void gtu_set_sprite(GtuUi *ui, unsigned index, int x, int y, uint16_t tile, uint8_t palette,
                                  GtuSpriteSize size, uint8_t priority, unsigned flags);

/* Two map entries, or half an OAM entry, at once. The arrays are word aligned wherever this is used. */
#if defined(__GNUC__)
#define GTU_WORDS 1
typedef uint32_t __attribute__((may_alias)) GtuWord;
#endif

void gtu_init(GtuUi *ui)
{
    memset(ui, 0, sizeof *ui);
#if defined(GTU_CLIP_COLUMNS)
    ui->clip_columns = GTU_CLIP_COLUMNS;
    ui->clip_rows = GTU_CLIP_ROWS;
#else
    ui->clip_columns = GTU_MAP_COLUMNS;
    ui->clip_rows = GTU_MAP_ROWS;
#endif
    ui->text_columns = GTU_VISIBLE_COLUMNS;
    ui->text_rows = GTU_VISIBLE_ROWS;
    gtu_hide_all_sprites(ui);
    gtu_mark_all_dirty(ui);
}

static void index_glyphs(GtuUi *ui)
{
    const char *glyphs = ui->glyphs;
    unsigned i;
    memset(ui->glyph_index, 0, sizeof ui->glyph_index);
    ui->indexed_glyphs = NULL;
    if (!glyphs) return;
    for (i = 0; glyphs[i] != '\0'; ++i) {
        const unsigned char ch = (unsigned char)glyphs[i];
        if (i >= 255) return; /* a place that does not fit a byte: leave this font to the search */
        if (ch < 128 && ui->glyph_index[ch] == 0) ui->glyph_index[ch] = (uint8_t)(i + 1);
    }
    ui->indexed_glyphs = glyphs;
}

void gtu_set_font(GtuUi *ui, const char *glyphs, uint16_t font_base, uint16_t unknown_tile)
{
    ui->glyphs = glyphs;
    ui->font_base = font_base;
    ui->unknown_tile = unknown_tile;
    index_glyphs(ui);
}

void gtu_set_clip(GtuUi *ui, uint8_t columns, uint8_t rows)
{
#if defined(GTU_CLIP_COLUMNS)
    (void)ui;
    (void)columns;
    (void)rows;
#else
    ui->clip_columns = columns > GTU_MAP_COLUMNS ? GTU_MAP_COLUMNS : columns;
    ui->clip_rows = rows > GTU_MAP_ROWS ? GTU_MAP_ROWS : rows;
#endif
}

void gtu_set_text_area(GtuUi *ui, uint8_t columns, uint8_t rows)
{
    ui->text_columns = columns > GTU_MAP_COLUMNS ? GTU_MAP_COLUMNS : columns;
    ui->text_rows = rows > GTU_MAP_ROWS ? GTU_MAP_ROWS : rows;
}

uint16_t gtu_glyph_tile(const GtuUi *ui, char ch)
{
    const char *found;
    if (!ui->glyphs || ch == '\0') return ui->unknown_tile;
    if (ui->glyphs == ui->indexed_glyphs && (unsigned char)ch < 128) {
        const unsigned place = ui->glyph_index[(unsigned char)ch];
        return place ? (uint16_t)(ui->font_base + place - 1u) : ui->unknown_tile;
    }
    found = strchr(ui->glyphs, ch);
    return found ? (uint16_t)(ui->font_base + (uint16_t)(found - ui->glyphs)) : ui->unknown_tile;
}

/* ---- maps ---- */

/* True if any of count cells differs from entry; then all of them are written. A run that is already right is only read. */
static bool store_run(uint16_t *cells, unsigned count, uint16_t entry)
{
    unsigned i = 0;
    while (i < count && cells[i] == entry) ++i;
    if (i == count) return false;
#if defined(GTU_WORDS)
    if (i & 1u) --i; /* the cell before is already right */
    if (((uintptr_t)cells & 3u) == 0) {
        const GtuWord pair = (GtuWord)entry << 16 | entry;
        GtuWord *word = (GtuWord *)(void *)(cells + i);
        unsigned pairs = (count - i) >> 1;
        for (; pairs >= 8; pairs -= 8, word += 8) {
            word[0] = pair; word[1] = pair; word[2] = pair; word[3] = pair;
            word[4] = pair; word[5] = pair; word[6] = pair; word[7] = pair;
        }
        for (; pairs; --pairs) *word++ = pair;
        i = count & ~1u;
    }
#endif
    for (; i < count; ++i) cells[i] = entry;
    return true;
}

void gtu_clear_map(GtuUi *ui, unsigned bg, uint16_t tile, uint8_t palette)
{
    if (bg < GTU_MAP_COUNT && store_run(ui->maps[bg], GTU_MAP_CELLS, gtu_entry(tile, palette, 0))) ui->map_dirty[bg] = true;
}

uint16_t gtu_get_entry(const GtuUi *ui, unsigned bg, int x, int y)
{
    if (bg >= GTU_MAP_COUNT || x < 0 || y < 0 || x >= GTU_MAP_COLUMNS || y >= GTU_MAP_ROWS) return 0;
    return ui->maps[bg][y * GTU_MAP_COLUMNS + x];
}

void gtu_fill(GtuUi *ui, unsigned bg, int x, int y, int width, int height, uint16_t tile, uint8_t palette)
{
    const uint16_t entry = gtu_entry(tile, palette, 0);
    const int columns = (int)GTU_CLIP_WIDTH(ui), rows = (int)GTU_CLIP_HEIGHT(ui);
    if (bg >= GTU_MAP_COUNT || width <= 0 || height <= 0) return;
    /* cut the rectangle to the clip; no step can overflow, since a negative start only shortens a positive size */
    if (x < 0) { width += x; x = 0; }
    if (y < 0) { height += y; y = 0; }
    if (width <= 0 || x >= columns || y >= rows) return;
    if (width > columns - x) width = columns - x;
    if (height > rows - y) height = rows - y;
    for (; height > 0; --height, ++y)
        if (store_run(&ui->maps[bg][y * GTU_MAP_COLUMNS + x], (unsigned)width, entry)) ui->map_dirty[bg] = true;
}

void gtu_load_map(GtuUi *ui, unsigned bg, const uint16_t *entries, size_t count)
{
    if (bg >= GTU_MAP_COUNT || !entries) return;
    if (count > GTU_MAP_CELLS) count = GTU_MAP_CELLS;
    if (memcmp(ui->maps[bg], entries, count * sizeof *entries) == 0) return;
    memcpy(ui->maps[bg], entries, count * sizeof *entries);
    ui->map_dirty[bg] = true;
}

/* ---- text ---- */

void gtu_text(GtuUi *ui, unsigned bg, int x, int y, const char *text, uint8_t palette)
{
    const int origin = x;
    const unsigned columns = ui->text_columns < GTU_CLIP_WIDTH(ui) ? ui->text_columns : GTU_CLIP_WIDTH(ui);
    const int rows = (int)(ui->text_rows < GTU_CLIP_HEIGHT(ui) ? ui->text_rows : GTU_CLIP_HEIGHT(ui));
    const uint16_t bank = gtu_entry(0, palette, 0);
    const uint8_t *const index = ui->glyphs && ui->glyphs == ui->indexed_glyphs ? ui->glyph_index : NULL;
    const unsigned before_font = ui->font_base - 1u;
    const char skipped = ui->skip_spaces ? ' ' : '\0';
    bool changed = false;
    unsigned char ch;
    if (!text || bg >= GTU_MAP_COUNT) return;
    for (; (ch = (unsigned char)*text) != '\0' && y < rows; ++text) {
        if (ch == '\n') {
            x = origin;
            ++y;
            continue;
        }
        if ((unsigned)x < columns && y >= 0 && (char)ch != skipped) {
            uint16_t *cell = &ui->maps[bg][y * GTU_MAP_COLUMNS + x];
            unsigned tile;
            uint16_t entry;
            if (index && ch < 128) {
                tile = index[ch];
                tile = tile ? before_font + tile : ui->unknown_tile;
            } else {
                tile = gtu_glyph_tile(ui, (char)ch);
            }
            entry = (uint16_t)(bank | (tile & 0x03ffu));
            if (*cell != entry) {
                *cell = entry;
                changed = true;
            }
        }
        ++x;
    }
    if (changed) ui->map_dirty[bg] = true;
}

void gtu_center(GtuUi *ui, unsigned bg, int y, const char *text, uint8_t palette)
{
    if (!text) return;
    gtu_text(ui, bg, ((int)ui->text_columns - (int)strlen(text)) / 2, y, text, palette);
}

void gtu_number(GtuUi *ui, unsigned bg, int x, int y, int value, int width, uint8_t palette)
{
    char digits[12];
    char text[24];
    int length = 0, i, pad;
    unsigned magnitude = value < 0 ? 0u - (unsigned)value : (unsigned)value;
    do {
        digits[length++] = (char)('0' + magnitude % 10u);
        magnitude /= 10u;
    } while (magnitude);
    if (value < 0) digits[length++] = '-';
    pad = width > length ? width - length : 0;
    if (pad > 12) pad = 12;
    for (i = 0; i < pad; ++i) text[i] = ' ';
    for (i = 0; i < length; ++i) text[pad + i] = digits[length - 1 - i];
    text[pad + length] = '\0';
    gtu_text(ui, bg, x, y, text, palette);
}

void gtu_clear_text_rect(GtuUi *ui, unsigned bg, int x, int y, int width, int height, uint8_t palette)
{
    gtu_fill(ui, bg, x, y, width, height, gtu_glyph_tile(ui, ' '), palette);
}

/* ---- sprites ---- */

void gtu_hide_sprite(GtuUi *ui, unsigned index)
{
    GtuObj *o;
    if (index >= GTU_OAM_COUNT) return;
    o = &ui->oam[index];
    if (o->attr0 != GTU_ATTR0_DISABLED || o->attr1 != 0 || o->attr2 != 0 || o->fill != 0) {
        o->attr0 = GTU_ATTR0_DISABLED;
        o->attr1 = 0;
        o->attr2 = 0;
        o->fill = 0;
        ui->oam_dirty = true;
    }
}

void gtu_hide_all_sprites(GtuUi *ui)
{
#if defined(GTU_WORDS)
    static const GtuObj hidden = {GTU_ATTR0_DISABLED, 0, 0, 0};
    const GtuWord low = ((const GtuWord *)(const void *)&hidden)[0]; /* attr0 and attr1; the other half is zero */
    GtuWord *word = (GtuWord *)(void *)ui->oam, *const end = word + GTU_OAM_COUNT * 2;
    bool changed = false;
    for (; word != end; word += 2) {
        if (word[0] != low || word[1] != 0) {
            word[0] = low;
            word[1] = 0;
            changed = true;
        }
    }
    if (changed) ui->oam_dirty = true;
#else
    unsigned i;
    for (i = 0; i < GTU_OAM_COUNT; ++i) gtu_hide_sprite(ui, i);
#endif
}

/* ---- dirty flags ---- */

bool gtu_take_map_dirty(GtuUi *ui, unsigned bg)
{
    bool was;
    if (bg >= GTU_MAP_COUNT) return false;
    was = ui->map_dirty[bg];
    ui->map_dirty[bg] = false;
    return was;
}

bool gtu_take_oam_dirty(GtuUi *ui)
{
    const bool was = ui->oam_dirty;
    ui->oam_dirty = false;
    return was;
}

void gtu_mark_all_dirty(GtuUi *ui)
{
    unsigned bg;
    for (bg = 0; bg < GTU_MAP_COUNT; ++bg) ui->map_dirty[bg] = true;
    ui->oam_dirty = true;
}
