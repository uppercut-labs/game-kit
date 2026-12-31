/* padr_test: the reader, the player, the line writer, the button names and the recorder, with made-up files in a
 * scratch folder. No display, no hardware, no game data. padr_coverage_test.c carries every control through all of them.
 *
 *   padr_test <scratch dir>
 */
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "padr/padr.h"

static int checks, failures;

#define CHECK(cond, ...)                                 \
    do {                                                 \
        checks++;                                        \
        if (!(cond)) {                                   \
            failures++;                                  \
            fprintf(stderr, "FAIL line %d: ", __LINE__); \
            fprintf(stderr, __VA_ARGS__);                \
            fputc('\n', stderr);                         \
        }                                                \
    } while (0)

static char scratch[1024];

static const char *path_of(const char *name)
{
    static char path[1200];
    snprintf(path, sizeof(path), "%s/%s", scratch, name);
    return path;
}

static void write_bytes(const char *name, const char *bytes, size_t length)
{
    FILE *f = fopen(path_of(name), "wb");
    if (!f || fwrite(bytes, 1, length, f) != length || fclose(f) != 0) {
        fprintf(stderr, "cannot write %s\n", path_of(name));
        exit(2);
    }
}

static void write_text(const char *name, const char *text)
{
    write_bytes(name, text, strlen(text));
}

static int same(PadrSample a, PadrSample b)
{
    return padr_same(&a, &b);
}

static PadrSample mk(unsigned buttons, unsigned lx, unsigned ly, unsigned connected)
{
    PadrSample s = padr_neutral((uint8_t)connected);
    s.buttons = buttons;
    s.lx = (uint8_t)lx;
    s.ly = (uint8_t)ly;
    return s;
}

/* ---- the reader and the player --------------------------------------------------------------------------------- */

static void test_playback(void)
{
    PadrError err;
    PadrScript *s;
    PadrSample out[8];
    unsigned slot;
    const PadrSample neutral = mk(0, 128, 128, 0);

    write_text("play.input", "  # first frame includes both physical ports\r\n"
                             "\n"
                             "0 0 0008 0 255 1\r\n"
                             "0 7 0x4000 240 30 1\n"
                             "3 0 0000 128 128 1\n"
                             "5 7 4000 12 245 0\n"
                             "6 4 0080 128 128 1");
    s = padr_load_file(path_of("play.input"), NULL, &err);
    CHECK(s != NULL && err.status == PADR_OK, "a valid file loads");
    if (!s) {
        return;
    }
    CHECK(padr_event_count(s) == 5, "event count is %u", padr_event_count(s));
    CHECK(padr_slots(s) == 8, "default slots is 8");
    CHECK(padr_last_frame(s) == 6, "last frame is %u", padr_last_frame(s));

    padr_sample(s, 0, out, 8);
    CHECK(same(out[0], mk(0x0008, 0, 255, 1)), "slot 0 at frame 0");
    CHECK(same(out[7], mk(0x4000, 240, 30, 1)), "slot 7 at frame 0 (0x prefix accepted)");
    for (slot = 1; slot < 7; ++slot) {
        CHECK(same(out[slot], neutral), "untouched slot %u is neutral and absent", slot);
    }
    padr_sample(s, 2, out, 8);
    CHECK(same(out[0], mk(0x0008, 0, 255, 1)), "a frame with no event keeps the state");
    padr_sample(s, 3, out, 8);
    CHECK(same(out[0], mk(0, 128, 128, 1)), "one slot is released at frame 3");
    CHECK(same(out[7], mk(0x4000, 240, 30, 1)), "the other is not");
    padr_sample(s, 6, out, 8);
    CHECK(same(out[7], neutral), "a disconnect line gives a neutral absent pad whatever its other fields say");
    CHECK(same(out[4], mk(0x0080, 128, 128, 1)), "a later slot connects");

    /* a frame that goes down keeps what was reached */
    padr_sample(s, 1, out, 8);
    CHECK(same(out[4], mk(0x0080, 128, 128, 1)), "a lower frame does not undo events");
    padr_rewind(s);
    padr_sample(s, 0, out, 8);
    CHECK(same(out[4], neutral) && same(out[0], mk(0x0008, 0, 255, 1)), "rewind starts again");

    /* the caller asks for fewer or more slots than the script has */
    padr_sample(s, 100, out, 2);
    CHECK(same(out[0], mk(0, 128, 128, 1)), "two slots out of eight");
    {
        PadrSample wide[12];
        padr_sample(s, 100, wide, 12);
        CHECK(same(wide[4], mk(0x0080, 128, 128, 1)) && same(wide[11], neutral), "slots past the script's are absent");
    }
    padr_free(s);

    /* no script: every slot absent */
    padr_sample(NULL, 5, out, 8);
    CHECK(same(out[0], neutral) && same(out[7], neutral), "a NULL script gives absent pads");
    CHECK(padr_slots(NULL) == 0 && padr_event_count(NULL) == 0 && padr_last_frame(NULL) == 0, "NULL queries");
    padr_boot_sample(NULL, 5, out, 8);
    CHECK(same(out[0], neutral) && padr_boot_count(NULL) == 0 && !padr_uses(NULL, padr_control("mouse")), "NULL boot");
    padr_free(NULL);
}

static PadrScript *load(const char *text, PadrError *err)
{
    return padr_load_text(text, strlen(text), NULL, err);
}

static void test_ten_fields_and_tokens(void)
{
    PadrError err;
    PadrSample out[8], want = PADR_SAMPLE_INIT;
    PadrScript *s = load("# a wheel, a gun and what a cabinet has\n"
                         "event match-start\n"
                         "2 1 0x00000810 1 2 3 4 5 6 1 kind=wheel read=unreadable press=00000000Ff000000000000ff00000000 "
                         "axes=32768,0,65535 motion=-32768,32767,0,0,0,-1 aim=0,65535 mouse=-5,6,-1 touch=1,2;3,4 "
                         "keys=04,e0 switch=5\r\n"
                         "3 1 00000000 128 128 128 128 0 0 1 kind=pad read=ok aim=off\n"
                         "4 1 ffffffff 1 1 1 1 1 1 0\n",
                         &err);
    CHECK(s != NULL, "every token in one line (%s, line %u)", padr_status_text(err.status), err.line);
    if (!s) {
        return;
    }
    want.buttons = 0x810;
    want.lx = 1, want.ly = 2, want.rx = 3, want.ry = 4, want.lt = 5, want.rt = 6;
    want.kind = PADR_KIND_WHEEL;
    want.connected = PADR_UNREADABLE;
    want.press[4] = 255;
    want.press[11] = 255;
    want.axis_count = 3;
    want.axes[PADR_AXIS_WHEEL] = 32768;
    want.axes[PADR_AXIS_GAS] = 65535;
    want.motion[0] = -32768, want.motion[1] = 32767, want.motion[5] = -1;
    want.aim_on = 1;
    want.aim_y = 65535;
    want.mouse[0] = -5, want.mouse[1] = 6, want.mouse[2] = -1;
    want.touch_count = 2;
    want.touch_x[0] = 1, want.touch_y[0] = 2, want.touch_x[1] = 3, want.touch_y[1] = 4;
    want.keys[0] = 0xe0, want.keys[5] = 0x04; /* any order, with holes */
    want.switches = PADR_SWITCH_COIN | PADR_SWITCH_TEST;
    padr_sample(s, 2, out, 8);
    CHECK(same(out[1], want), "and every one arrives");
    CHECK(out[1].keys[0] == 0x04 && out[1].keys[1] == 0xe0 && out[1].keys[2] == 0, "the reader gives keys rising");
    CHECK(padr_axis(&out[1], PADR_AXIS_GAS, 0) == 65535 && padr_axis(&out[1], PADR_AXIS_CLUTCH, 7) == 7,
          "a channel the device lacks reads as the caller's rest");
    CHECK(padr_uses(s, padr_control("mouse")) && padr_uses(s, padr_control("connected")) &&
              padr_buttons_used(s) == 0x810 && padr_control("nothing") == NULL,
          "what a script uses; an absent pad uses nothing");
    padr_sample(s, 3, out, 8);
    CHECK(same(out[1], mk(0, 128, 128, 1)), "groups spelled out at rest are at rest");
    padr_sample(s, 4, out, 8);
    CHECK(same(out[1], padr_neutral(PADR_ABSENT)), "a ten-field disconnect is at rest whatever its fields say");
    padr_free(s);
}

static void test_mouse_counts_once(void)
{
    PadrError err;
    PadrSample out[1];
    PadrScript *s = load("5 0 00000010 128 128 128 128 0 0 1 motion=1,2,3,4,5,6 mouse=7,-8,9\n", &err);
    CHECK(s != NULL, "loads");
    if (!s) {
        return;
    }
    padr_sample(s, 5, out, 1);
    CHECK(out[0].mouse[0] == 7 && out[0].mouse[1] == -8 && out[0].mouse[2] == 9, "movement at its own frame");
    padr_sample(s, 5, out, 1);
    CHECK(out[0].mouse[0] == 7, "asking for the frame again gives the same answer");
    padr_sample(s, 6, out, 1);
    CHECK(out[0].mouse[0] == 0 && out[0].mouse[1] == 0 && out[0].mouse[2] == 0, "and none at the next");
    CHECK(out[0].buttons == 0x10 && out[0].motion[5] == 6, "the button and the motion stay");
    padr_free(s);
}

static void test_boot_lines(void)
{
    PadrError err;
    PadrSample out[2];
    PadrScript *s = load("0 0 00000001 128 128 128 128 0 0 1\n"
                         "boot 0 0 00000000 128 128 128 128 0 0 1\n"
                         "9 0 00000002 128 128 128 128 0 0 1\n"
                         "boot 3 0 00004000 128 128 128 128 0 0 1 mouse=1,0,0\n",
                         &err);
    CHECK(s != NULL, "boot lines have an order of their own (%s)", padr_status_text(err.status));
    if (!s) {
        return;
    }
    CHECK(padr_event_count(s) == 2 && padr_boot_count(s) == 2 && padr_last_frame(s) == 9 && padr_last_poll(s) == 3,
          "counted apart");
    padr_boot_sample(s, 2, out, 2);
    CHECK(out[0].connected == PADR_FRESH && out[0].buttons == 0 && out[1].connected == PADR_ABSENT, "poll 2");
    padr_sample(s, 9, out, 2);
    CHECK(out[0].buttons == 2, "the frames do not see the boot's pad");
    padr_boot_sample(s, 3, out, 2);
    CHECK(out[0].buttons == 0x4000 && out[0].mouse[0] == 1, "poll 3");
    padr_boot_sample(s, 40, out, 2);
    CHECK(out[0].buttons == 0x4000 && out[0].mouse[0] == 0, "the last boot state stays");
    padr_rewind(s);
    padr_boot_sample(s, 0, out, 2);
    CHECK(out[0].buttons == 0, "rewind starts the polls again");
    padr_free(s);

    s = load("0 0 0008 128 128 1\n", &err);
    padr_boot_sample(s, 0, out, 2);
    CHECK(s && out[0].connected == PADR_ABSENT, "no boot lines: absent pads, not the first frame's");
    padr_free(s);
    s = load("boot 4 0 0008 1 2 1\n", &err);
    padr_boot_sample(s, 4, out, 2);
    CHECK(s && padr_event_count(s) == 0 && out[0].buttons == 8 && out[0].lx == 1, "only a six-field boot line");
    padr_free(s);
}

#define REST "128 128 128 128 0 0 1"

static void test_ten_field_rejections(void)
{
    static const struct {
        const char *line;
        PadrStatus status;
        unsigned at;
    } bad[] = {
        {"0 0 0 " REST " colour=3\n", PADR_ERR_TOKEN, 1},
        {"0 0 0 " REST " switch=1 switch=1\n", PADR_ERR_TOKEN, 1},
        {"0 0 0 " REST " switch=1 kind=pad\n", PADR_ERR_TOKEN, 1},
        {"0 0 0 " REST " Kind=pad\n", PADR_ERR_TOKEN, 1},
        {"0 0 0 " REST " kinds=pad\n", PADR_ERR_TOKEN, 1},
        {"0 0 0 " REST " =1\n", PADR_ERR_TOKEN, 1},
        {"0 0 0 128 128 128 128 0 0 0 kind=pad\n", PADR_ERR_TOKEN, 1},
        {"0 0 0 128 128 1 kind=pad\n", PADR_ERR_TOKEN, 1},
        {"0 0 0 " REST " # note\n", PADR_ERR_TRAILING, 1},
        {"0 0 0 " REST " kind=pad note\n", PADR_ERR_TRAILING, 1},
        {"0 0 0 " REST " 1\n", PADR_ERR_TRAILING, 1},
        {"0 0 0 128 128 128 128 0 0\n", PADR_ERR_FIELD, 1},
        {"0 0 0 128 128 128 128 0 256 1\n", PADR_ERR_FIELD, 1},
        {"0 0 0 128 128 128 128 0 0 2\n", PADR_ERR_FIELD, 1},
        {"0 0 123456789 " REST "\n", PADR_ERR_FIELD, 1},
        {"00000000000 0 0 " REST "\n", PADR_ERR_FIELD, 1},
        {"0 0 0 " REST " kind=\n", PADR_ERR_FIELD, 1},
        {"0 0 0 " REST " kind=joystick\n", PADR_ERR_FIELD, 1},
        {"0 0 0 " REST " read=absent\n", PADR_ERR_FIELD, 1},
        {"0 0 0 " REST " press=00\n", PADR_ERR_FIELD, 1},
        {"0 0 0 " REST " press=0000000000000000000000000000000g\n", PADR_ERR_FIELD, 1},
        {"0 0 0 " REST " press=000000000000000000000000000000000\n", PADR_ERR_FIELD, 1},
        {"0 0 0 " REST " axes=\n", PADR_ERR_FIELD, 1},
        {"0 0 0 " REST " axes=1,,2\n", PADR_ERR_FIELD, 1},
        {"0 0 0 " REST " axes=1,\n", PADR_ERR_FIELD, 1},
        {"0 0 0 " REST " axes=65536\n", PADR_ERR_FIELD, 1},
        {"0 0 0 " REST " axes=-1\n", PADR_ERR_FIELD, 1},
        {"0 0 0 " REST " axes=1,2,3,4,5,6,7,8,9\n", PADR_ERR_FIELD, 1},
        {"0 0 0 " REST " motion=1,2,3,4,5\n", PADR_ERR_FIELD, 1},
        {"0 0 0 " REST " motion=1,2,3,4,5,32768\n", PADR_ERR_FIELD, 1},
        {"0 0 0 " REST " motion=1,2,3,4,5,-32769\n", PADR_ERR_FIELD, 1},
        {"0 0 0 " REST " motion=1,2,3,4,5,+6\n", PADR_ERR_FIELD, 1},
        {"0 0 0 " REST " aim=1\n", PADR_ERR_FIELD, 1},
        {"0 0 0 " REST " aim=on\n", PADR_ERR_FIELD, 1},
        {"0 0 0 " REST " aim=1,2,3\n", PADR_ERR_FIELD, 1},
        {"0 0 0 " REST " mouse=1,2\n", PADR_ERR_FIELD, 1},
        {"0 0 0 " REST " mouse=1,2,--3\n", PADR_ERR_FIELD, 1},
        {"0 0 0 " REST " touch=1,2;\n", PADR_ERR_FIELD, 1},
        {"0 0 0 " REST " touch=1,2;3\n", PADR_ERR_FIELD, 1},
        {"0 0 0 " REST " touch=1,2;3,4;5,6\n", PADR_ERR_FIELD, 1},
        {"0 0 0 " REST " keys=00\n", PADR_ERR_FIELD, 1},
        {"0 0 0 " REST " keys=4\n", PADR_ERR_FIELD, 1},
        {"0 0 0 " REST " keys=05,04\n", PADR_ERR_FIELD, 1},
        {"0 0 0 " REST " keys=04,04\n", PADR_ERR_FIELD, 1},
        {"0 0 0 " REST " keys=01,02,03,04,05,06,07,08,09,0a,0b,0c,0d,0e,0f\n", PADR_ERR_FIELD, 1},
        {"0 0 0 " REST " switch=10\n", PADR_ERR_FIELD, 1},
        {"boot 0 0 " REST "\n", PADR_ERR_FIELD, 1},
        {"boot 1 0 0 " REST "\nboot 0 0 0 " REST "\n", PADR_ERR_ORDER, 2},
        {"0 0 0 " REST "\n1 0 0 128 128 1\n", PADR_ERR_MIXED, 2},
        {"0 0 0 128 128 1\nboot 1 0 0 " REST "\n", PADR_ERR_MIXED, 2},
        {"event only\n", PADR_ERR_EMPTY, 0},
    };
    unsigned i;
    PadrError err;

    for (i = 0; i < sizeof(bad) / sizeof(bad[0]); ++i) {
        PadrScript *s = load(bad[i].line, &err);
        CHECK(!s && err.status == bad[i].status && err.line == bad[i].at, "%s gives %s at line %u, wanted %s", bad[i].line,
              padr_status_text(err.status), err.line, padr_status_text(bad[i].status));
        padr_free(s);
    }
}

static void test_rejections(void)
{
    static const struct {
        const char *label;
        const char *contents;
        PadrStatus status;
    } invalid[] = {
        {"zero events", "# nothing to apply\n\n", PADR_ERR_EMPTY},
        {"missing field", "0 0 0000 128 128\n", PADR_ERR_FIELD},
        {"out of order", "1 0 0008 128 128 1\n0 7 4000 128 128 1\n", PADR_ERR_ORDER},
        {"unknown trailing token", "0 0 0000 128 128 1 extra\n", PADR_ERR_FIELD},
        {"trailing comment", "0 0 0000 128 128 1 # note\n", PADR_ERR_FIELD},
        {"slot out of range", "0 8 0000 128 128 1\n", PADR_ERR_FIELD},
        {"button mask out of range", "0 0 10000 128 128 1\n", PADR_ERR_FIELD},
        {"axis out of range", "0 0 0000 256 128 1\n", PADR_ERR_FIELD},
        {"connection flag out of range", "0 0 0000 128 128 2\n", PADR_ERR_FIELD},
        {"negative frame", "-1 0 0000 128 128 1\n", PADR_ERR_FIELD},
        {"explicit plus sign", "+0 0 0000 128 128 1\n", PADR_ERR_FIELD},
        {"frame overflow", "4294967296 0 0000 128 128 1\n", PADR_ERR_FIELD},
        {"button mask overflow", "0 0 100000000 128 128 1\n", PADR_ERR_FIELD},
        {"digits glued to letters", "0 0 0000 128abc 128 1\n", PADR_ERR_FIELD},
        {"hex prefix without digits", "0 0 0x 128 128 1\n", PADR_ERR_FIELD},
    };
    unsigned i;
    PadrError err;

    for (i = 0; i < sizeof(invalid) / sizeof(invalid[0]); ++i) {
        write_text("bad.input", invalid[i].contents);
        err.status = PADR_OK;
        CHECK(padr_load_file(path_of("bad.input"), NULL, &err) == NULL, "%s is rejected", invalid[i].label);
        CHECK(err.status == invalid[i].status, "%s: status %s, wanted %s", invalid[i].label,
              padr_status_text(err.status), padr_status_text(invalid[i].status));
    }

    /* the line number of the problem */
    write_text("bad.input", "0 0 0008 0 255 1\n# c\ninvalid\n");
    CHECK(padr_load_file(path_of("bad.input"), NULL, &err) == NULL && err.status == PADR_ERR_FIELD && err.line == 3,
          "a valid prefix does not save a bad third line (line %u)", err.line);

    /* an embedded NUL: in a file and in memory */
    write_bytes("nul.input", "0 0 0008 0 255 1\0junk\n", 22);
    CHECK(padr_load_file(path_of("nul.input"), NULL, &err) == NULL && err.status == PADR_ERR_NUL && err.line == 1,
          "a NUL byte in a file is rejected (%s)", padr_status_text(err.status));
    CHECK(padr_load_text("0 0 0008 0 255 1\0junk\n", 22, NULL, &err) == NULL && err.status == PADR_ERR_NUL,
          "a NUL byte in text is rejected too");
    {
        /* a C string stops at its NUL, so the length decides, not strlen */
        PadrScript *s = padr_load_text("0 0 0008 0 255 1\n\0", 17, NULL, &err);
        CHECK(s != NULL, "length 17 stops before the NUL");
        padr_free(s);
    }

    /* line length: 511 bytes is fine, 512 is not (file and text), and the line break counts in neither spelling */
    {
        char line[600];
        PadrScript *s;
        memset(line, ' ', sizeof(line));
        memcpy(line, "0 0 0000 128 128 1", 18);
        line[511] = '\r';
        line[512] = '\n';
        line[513] = '\0';
        write_text("long.input", line);
        s = padr_load_file(path_of("long.input"), NULL, &err);
        CHECK(s != NULL, "a 511 byte line loads (%s)", padr_status_text(err.status));
        padr_free(s);
        s = padr_load_text(line, 513, NULL, &err);
        CHECK(s != NULL, "a 511 byte line loads from text");
        padr_free(s);
        s = padr_load_text(line, 511, NULL, &err);
        CHECK(s != NULL, "and with no line break at all");
        padr_free(s);
        line[511] = ' ';
        write_text("long.input", line);
        CHECK(padr_load_file(path_of("long.input"), NULL, &err) == NULL && err.status == PADR_ERR_LINE_LONG,
              "a 512 byte line is rejected");
        CHECK(padr_load_text(line, 513, NULL, &err) == NULL && err.status == PADR_ERR_LINE_LONG,
              "a 512 byte line is rejected from text");
        CHECK(padr_load_text(line, 512, NULL, &err) == NULL && err.status == PADR_ERR_LINE_LONG && err.line == 1,
              "and with no line break");
    }

    CHECK(padr_load_file(path_of("missing.input"), NULL, &err) == NULL && err.status == PADR_ERR_OPEN, "missing file");
    CHECK(padr_load_file(NULL, NULL, &err) == NULL && err.status == PADR_ERR_ARGUMENT, "NULL path");
    CHECK(padr_load_text(NULL, 0, NULL, NULL) == NULL, "NULL text and NULL error are fine");
    CHECK(padr_load_text("", 0, NULL, &err) == NULL && err.status == PADR_ERR_EMPTY, "empty text");
}

static char *many_events(unsigned count, unsigned slots, size_t *length)
{
    char *text = (char *)malloc((size_t)count * 24u + 1u);
    size_t used = 0;
    unsigned i;
    if (!text) {
        exit(2);
    }
    for (i = 0; i < count; ++i) {
        used += (size_t)sprintf(text + used, "%u %u 0001 128 128 1\n", i, i % slots);
    }
    *length = used;
    return text;
}

static void test_event_cap_and_slots(void)
{
    PadrError err;
    PadrScript *s;
    PadrOptions opt;
    size_t length;
    char *text;

    /* the cap is configurable: the labs ran at 4096, uphill at 32768 */
    memset(&opt, 0, sizeof(opt));
    opt.max_events = 4096;
    text = many_events(4096, 8, &length);
    s = padr_load_text(text, length, &opt, &err);
    CHECK(s != NULL && padr_event_count(s) == 4096, "4096 events at a cap of 4096");
    padr_free(s);
    free(text);
    text = many_events(4097, 8, &length);
    s = padr_load_text(text, length, &opt, &err);
    CHECK(s == NULL && err.status == PADR_ERR_TOO_MANY && err.line == 4097, "4097 events at a cap of 4096 (line %u)",
          err.line);
    padr_free(s);
    s = padr_load_text(text, length, NULL, &err);
    CHECK(s != NULL && padr_event_count(s) == 4097, "the default cap takes 4097");
    padr_free(s);
    free(text);

    text = many_events(PADR_DEFAULT_MAX_EVENTS, 8, &length);
    s = padr_load_text(text, length, NULL, &err);
    CHECK(s != NULL && padr_event_count(s) == PADR_DEFAULT_MAX_EVENTS, "the default cap is %u", PADR_DEFAULT_MAX_EVENTS);
    padr_free(s);
    free(text);
    text = many_events(PADR_DEFAULT_MAX_EVENTS + 1, 8, &length);
    s = padr_load_text(text, length, NULL, &err);
    CHECK(s == NULL && err.status == PADR_ERR_TOO_MANY, "one over the default cap");
    free(text);

    opt.max_events = 3;
    {
        static const char three[] = "0 0 0001 128 128 1\n1 0 0001 128 128 1\n2 0 0001 128 128 1\n";
        PadrScript *t3 = padr_load_text(three, sizeof(three) - 1, &opt, &err);
        CHECK(t3 != NULL && padr_event_count(t3) == 3, "three at a cap of three");
        padr_free(t3);
    }

    /* slots */
    memset(&opt, 0, sizeof(opt));
    opt.slots = 2;
    CHECK(padr_load_text("0 2 0000 128 128 1\n", 19, &opt, &err) == NULL && err.status == PADR_ERR_FIELD,
          "slot 2 with two slots");
    s = padr_load_text("0 1 0001 128 128 1\n", 19, &opt, &err);
    CHECK(s != NULL && padr_slots(s) == 2, "slot 1 with two slots");
    padr_free(s);
    opt.slots = 16;
    s = padr_load_text("0 15 0001 128 128 1\n", 20, &opt, &err);
    CHECK(s != NULL && padr_slots(s) == 16, "slot 15 with sixteen slots");
    if (s) {
        PadrSample out[16];
        padr_sample(s, 0, out, 16);
        CHECK(out[15].buttons == 1 && out[15].connected == PADR_FRESH, "slot 15 plays");
    }
    padr_free(s);
    opt.slots = PADR_MAX_SLOTS + 1;
    CHECK(padr_load_text("0 0 0000 128 128 1\n", 19, &opt, &err) == NULL && err.status == PADR_ERR_ARGUMENT,
          "too many slots");
}

static void test_format_and_buttons(void)
{
    char buf[256];
    size_t n;
    PadrSample pad;
    uint32_t mask = 0xffff;
    static const PadrButton table[] = {{"Select", 0x0001}, {"Start", 0x0008}, {"Left", 0x0080}, {"Cross", 0x4000},
                                       {"Square", 0x8000}};
    const size_t count = sizeof(table) / sizeof(table[0]);

    pad = mk(0x4080, 33, 201, PADR_FRESH);
    pad.rx = 7;
    pad.rt = 255;
    n = padr_format_event(buf, sizeof(buf), 12, 3, &pad);
    CHECK(n == strlen(buf) && strcmp(buf, "12 3 00004080 33 201 7 128 0 255 1\n") == 0, "a fresh sample: %s", buf);
    pad = mk(0x00ff, 1, 2, PADR_ABSENT);
    padr_format_event(buf, sizeof(buf), 7, 0, &pad);
    CHECK(strcmp(buf, "7 0 00000000 128 128 128 128 0 0 0\n") == 0, "an absent sample is written at rest: %s", buf);
    n = padr_format_event(buf, sizeof(buf), 7, 0, NULL);
    CHECK(n > 0 && strcmp(buf, "7 0 00000000 128 128 128 128 0 0 0\n") == 0, "NULL is an absent pad");
    CHECK(padr_format_event(buf, 8, 1, 1, NULL) == 0, "a buffer too small gives 0");
    pad = mk(0x810, 128, 128, PADR_FRESH);
    pad.press[4] = pad.press[11] = 255;
    pad.keys[3] = 0xe1, pad.keys[7] = 0x1a, pad.keys[9] = 0x1a;
    pad.axis_count = 2;
    pad.axes[0] = 32768;
    n = padr_format_boot(buf, sizeof(buf), 3, 0, &pad);
    CHECK(strcmp(buf, "boot 3 0 00000810 128 128 128 128 0 0 1 press=00000000ff000000000000ff00000000 axes=32768,0 "
                      "keys=1a,e1\n") == 0 && n == strlen(buf),
          "a boot line with tokens: %s", buf);
    pad.kind = PADR_KIND_COUNT;
    CHECK(padr_format_event(buf, sizeof(buf), 0, 0, &pad) == 0, "a kind that is none is not written");
    memset(&pad, 0, sizeof(pad));
    CHECK(same(pad, padr_neutral(PADR_ABSENT)), "all zeroes is an absent pad");

    CHECK(padr_buttons_parse(table, count, "Left+Cross", &mask) && mask == 0x4080, "Left+Cross");
    CHECK(padr_buttons_parse(table, count, "  circle-less ", &mask) == 0, "an unknown name");
    CHECK(padr_buttons_parse(table, count, "start + square", &mask) && mask == 0x8008, "case and spaces");
    CHECK(padr_buttons_parse(table, count, "none", &mask) && mask == 0, "none");
    CHECK(padr_buttons_parse(table, count, "0x0100+Start", &mask) && mask == 0x0108, "a hex literal");
    CHECK(padr_buttons_parse(table, count, "Start+", &mask) == 0, "a dangling plus");
    CHECK(padr_buttons_parse(table, count, "", &mask) == 0, "an empty string");
    CHECK(padr_buttons_parse(NULL, 0, "Start", &mask) == 0, "no table, no names");

    n = padr_buttons_format(table, count, 0x4080, buf, sizeof(buf));
    CHECK(strcmp(buf, "Left+Cross") == 0 && n == 10, "format Left+Cross: %s", buf);
    padr_buttons_format(table, count, 0, buf, sizeof(buf));
    CHECK(strcmp(buf, "none") == 0, "format none");
    padr_buttons_format(table, count, 0x0108, buf, sizeof(buf));
    CHECK(strcmp(buf, "Start+0x100") == 0, "unnamed bits in hex: %s", buf);
    CHECK(padr_buttons_format(table, count, 0x4080, buf, 5) == 0, "format into a buffer too small");

    /* the default names: 26 of 32 bits, each its own, and the rest as hex */
    CHECK(padr_buttons_parse(padr_default_buttons, PADR_DEFAULT_BUTTON_COUNT, "South+RightTrigger+touchclick", &mask) &&
              mask == ((1u << 4) | (1u << 11) | (1u << 25)),
          "default names");
    n = padr_buttons_format(padr_default_buttons, PADR_DEFAULT_BUTTON_COUNT, 0xffffffffu, buf, sizeof(buf));
    CHECK(n && padr_buttons_parse(padr_default_buttons, PADR_DEFAULT_BUTTON_COUNT, buf, &mask) && mask == 0xffffffffu &&
              strstr(buf, "+0xfc000000") != NULL,
          "all 32 bits there and back: %s", buf);
    CHECK(!padr_buttons_parse(table, count, "0x100000000", &mask), "33 bits");
    for (n = 0; n < PADR_DEFAULT_BUTTON_COUNT; ++n) {
        CHECK(padr_default_buttons[n].mask == 1u << n, "%s is bit %u", padr_default_buttons[n].name, (unsigned)n);
    }
}

/* ---- the recorder ---------------------------------------------------------------------------------------------- */

static unsigned count_lines(const char *name)
{
    FILE *f = fopen(path_of(name), "rb");
    unsigned lines = 0;
    int c;
    if (!f) {
        return 0;
    }
    while ((c = fgetc(f)) != EOF) {
        lines += c == '\n';
    }
    fclose(f);
    return lines;
}

static void test_trace_round_trip(void)
{
    PadrTrace *t;
    PadrSample in[2], out[8];
    PadrScript *s;
    PadrError err;
    unsigned slot;

    remove(path_of("rt.input"));
    t = padr_trace_open(path_of("rt.input"), 2, NULL);
    CHECK(t != NULL, "a new trace opens");
    if (!t) {
        return;
    }
    in[0] = mk(0x0008, 128, 128, PADR_FRESH);
    in[1] = mk(0, 128, 128, PADR_ABSENT);
    CHECK(padr_trace_sample(t, 0, in, 2), "frame 0");
    in[0].connected = PADR_UNREADABLE;
    CHECK(padr_trace_sample(t, 1, in, 2), "an unreadable pad is not an error");
    CHECK(padr_trace_boot(t, 0, in, 2), "a boot poll beside the frames");
    in[0] = mk(0x4000, 33, 201, PADR_FRESH);
    CHECK(padr_trace_sample(t, 2, in, 2), "frame 2");
    CHECK(padr_trace_sample(t, 60, in, 2), "frame 60, nothing changed");
    in[0].mouse[0] = 5;
    CHECK(padr_trace_sample(t, 61, in, 2) && padr_trace_sample(t, 62, in, 2), "the same movement twice");
    in[0].mouse[0] = 0;
    CHECK(padr_trace_sample(t, 63, in, 2), "and then none");
    CHECK(padr_trace_records(t) == 8, "two first sightings, unreadable, fresh, two movements and two boot lines, got %u",
          padr_trace_records(t));
    CHECK(padr_trace_close(t), "close");
    CHECK(count_lines("rt.input") == 8, "no line is written for a pad left alone (60) or a mouse that stopped (63)");

    {
        PadrTrace *again;
        errno = 0;
        again = padr_trace_open(path_of("rt.input"), 2, NULL);
        CHECK(again == NULL && errno == EEXIST, "exclusive create: an earlier trace is never overwritten");
        padr_trace_close(again);
    }

    s = padr_load_file(path_of("rt.input"), NULL, &err);
    CHECK(s != NULL, "the trace reads back (%s)", padr_status_text(err.status));
    if (s) {
        padr_sample(s, 0, out, 8);
        CHECK(same(out[0], mk(0x0008, 128, 128, 1)), "frame 0 replays");
        padr_sample(s, 1, out, 8);
        CHECK(same(out[0], mk(0x0008, 128, 128, PADR_UNREADABLE)), "the unreadable frame replays as one");
        padr_boot_sample(s, 0, out, 8);
        CHECK(same(out[0], mk(0x0008, 128, 128, PADR_UNREADABLE)), "and so does the boot poll");
        padr_sample(s, 2, out, 8);
        CHECK(same(out[0], mk(0x4000, 33, 201, 1)), "frame 2 replays");
        padr_sample(s, 60, out, 8);
        CHECK(same(out[0], mk(0x4000, 33, 201, 1)) && out[1].connected == PADR_ABSENT, "frame 60 replays");
        padr_sample(s, 62, out, 8);
        CHECK(out[0].mouse[0] == 5, "the second movement replays");
        padr_sample(s, 63, out, 8);
        CHECK(out[0].mouse[0] == 0 && out[0].buttons == 0x4000, "and ends");
        for (slot = 2; slot < 8; ++slot) {
            CHECK(out[slot].connected == PADR_ABSENT, "slot %u was never sampled", slot);
        }
    }
    padr_free(s);
}

static void test_trace_empty_and_errors(void)
{
    PadrTrace *t;
    PadrError err;
    FILE *f;
    PadrSample in[3];

    remove(path_of("empty.input"));
    t = padr_trace_open(path_of("empty.input"), 2, NULL);
    CHECK(t && padr_trace_close(t), "open and close with no sample");
    f = fopen(path_of("empty.input"), "rb");
    CHECK(f && fgetc(f) == EOF, "an empty trace is an empty file");
    if (f) {
        fclose(f);
    }
    CHECK(padr_load_file(path_of("empty.input"), NULL, &err) == NULL && err.status == PADR_ERR_EMPTY,
          "an empty trace does not load as a replay");

    remove(path_of("over.input"));
    t = padr_trace_open(path_of("over.input"), 2, NULL);
    memset(in, 0, sizeof(in));
    CHECK(t && !padr_trace_sample(t, 0, in, 3) && errno == EINVAL, "more samples than slots");
    CHECK(!padr_trace_sample(t, 1, in, 1), "a failed trace stays failed");
    CHECK(!padr_trace_close(t), "and close says so");

    remove(path_of("over.input"));
    t = padr_trace_open(path_of("over.input"), 1, NULL);
    in[0] = padr_neutral(PADR_FRESH);
    in[0].touch_count = PADR_TOUCH_MAX + 1;
    errno = 0;
    CHECK(t && !padr_trace_sample(t, 0, in, 1) && errno == EINVAL, "a sample out of range is refused, not cut down");
    CHECK(!padr_trace_close(t), "and close says so");

    errno = 0;
    CHECK(padr_trace_open(path_of("x.input"), 0, NULL) == NULL && errno == EINVAL, "no slots");
    CHECK(padr_trace_open(path_of("x.input"), PADR_MAX_SLOTS + 1, NULL) == NULL, "too many slots");
    CHECK(padr_trace_open(NULL, 2, NULL) == NULL, "no path");
    CHECK(padr_trace_close(NULL) == 1, "closing NULL is fine");
    CHECK(padr_trace_records(NULL) == 0, "records of NULL");
}

/* The labs' recorder wrote a line per slot per second even when nothing changed, so a long session with eight pads
 * passed the reader's old cap of 4096 events and could no longer be replayed. */
static void test_trace_idle_session_stays_replayable(void)
{
    PadrTrace *t;
    PadrSample pads[8];
    PadrScript *s;
    PadrOptions opt;
    PadrError err;
    unsigned frame, slot;
    const unsigned frames = 60u * 60u * 10u; /* ten minutes at 60 fps */

    remove(path_of("idle.input"));
    t = padr_trace_open(path_of("idle.input"), 8, NULL);
    CHECK(t != NULL, "open");
    if (!t) {
        return;
    }
    for (slot = 0; slot < 8; ++slot) {
        pads[slot] = mk(0, 128, 128, slot < 4 ? PADR_FRESH : PADR_ABSENT);
    }
    for (frame = 0; frame < frames; ++frame) {
        if (frame == 20000) {
            pads[3].buttons = 0x0008;
        }
        if (frame == 20002) {
            pads[3].buttons = 0;
        }
        if (!padr_trace_sample(t, frame, pads, 8)) {
            CHECK(0, "frame %u failed", frame);
            break;
        }
    }
    CHECK(padr_trace_records(t) == 8 + 2, "an idle ten minutes costs one line per slot plus the changes, got %u",
          padr_trace_records(t));
    CHECK(padr_trace_close(t), "close");
    CHECK(count_lines("idle.input") == 10, "ten lines in the file, got %u", count_lines("idle.input"));

    memset(&opt, 0, sizeof(opt));
    opt.max_events = 4096; /* the labs' old cap */
    s = padr_load_file(path_of("idle.input"), &opt, &err);
    CHECK(s != NULL, "the trace replays under the labs' cap of 4096 (%s)", padr_status_text(err.status));
    if (s) {
        PadrSample out[8];
        padr_sample(s, 20001, out, 8);
        CHECK(out[3].buttons == 0x0008 && out[0].connected == PADR_FRESH && out[5].connected == PADR_ABSENT,
              "and plays what was recorded");
        padr_sample(s, frames, out, 8);
        CHECK(out[3].buttons == 0, "released again");
    }
    padr_free(s);
}

static void test_trace_flush(void)
{
    PadrTraceOptions opt;
    PadrTrace *t;
    PadrSample in = mk(0x0001, 128, 128, PADR_FRESH);
    FILE *f;
    char buf[64];

    opt.flush_every = 5;
    remove(path_of("flush.input"));
    t = padr_trace_open(path_of("flush.input"), 1, &opt);
    CHECK(t != NULL, "open");
    if (!t) {
        return;
    }
    CHECK(padr_trace_sample(t, 3, &in, 1), "frame 3 is not a flush frame");
    f = fopen(path_of("flush.input"), "rb");
    CHECK(f && fread(buf, 1, sizeof(buf), f) == 0, "nothing is on disk yet");
    if (f) {
        fclose(f);
    }
    in.buttons = 0x0002;
    CHECK(padr_trace_sample(t, 5, &in, 1), "frame 5 flushes");
    f = fopen(path_of("flush.input"), "rb");
    CHECK(f && fread(buf, 1, sizeof(buf), f) > 0, "the file is on disk before the close");
    if (f) {
        fclose(f);
    }
    CHECK(padr_trace_close(t), "close");
}

int main(int argc, char **argv)
{
    snprintf(scratch, sizeof(scratch), "%s", argc > 1 ? argv[1] : ".");
    test_playback();
    test_ten_fields_and_tokens();
    test_mouse_counts_once();
    test_boot_lines();
    test_rejections();
    test_ten_field_rejections();
    test_event_cap_and_slots();
    test_format_and_buttons();
    test_trace_round_trip();
    test_trace_empty_and_errors();
    test_trace_idle_session_stays_replayable();
    test_trace_flush();
    printf("padr_test: %d checks, %d failures\n", checks, failures);
    return failures ? 1 : 0;
}
