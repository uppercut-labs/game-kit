/* mpad_padr_test: the pad-replay name table and the sample conversions in mpad/padr.h, through pad-replay itself. */
#include "mpad/padr.h"

#include <stdio.h>
#include <string.h>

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

static uint32_t parse(const char *text)
{
    uint32_t mask = 0xdead;
    return padr_buttons_parse(mpad_padr_buttons, MPAD_PADR_BUTTON_COUNT, text, &mask) ? mask : 0xdead;
}

static int same_sample(const MpadSample *a, const MpadSample *b)
{
    return a->held == b->held && a->lx == b->lx && a->ly == b->ly && a->rx == b->rx && a->ry == b->ry &&
           a->status == b->status && a->mode == b->mode && memcmp(a->pressure, b->pressure, sizeof(a->pressure)) == 0;
}

/* a poll's sample to a replay line, back through the reader, and to a poll's sample again */
static MpadSample there_and_back(const MpadSample *in, int bits, PadrSample *played)
{
    char line[PADR_LINE_BUFFER];
    PadrSample sample = mpad_to_padr(in, bits);
    PadrScript *script = padr_load_text(line, padr_format_event(line, sizeof line, 3, 5, &sample), NULL, NULL);
    PadrSample out[8];

    padr_sample(script, 3, out, 8);
    padr_free(script);
    *played = out[5];
    return mpad_from_padr(played, bits);
}

static void test_samples(void)
{
    static const uint32_t defaults[MPAD_BUTTON_COUNT] = {
        PADR_BUTTON_SELECT, PADR_BUTTON_LEFT_STICK, PADR_BUTTON_RIGHT_STICK, PADR_BUTTON_START,
        PADR_BUTTON_UP, PADR_BUTTON_RIGHT, PADR_BUTTON_DOWN, PADR_BUTTON_LEFT,
        PADR_BUTTON_LEFT_TRIGGER, PADR_BUTTON_RIGHT_TRIGGER, PADR_BUTTON_LEFT_SHOULDER, PADR_BUTTON_RIGHT_SHOULDER,
        PADR_BUTTON_NORTH, PADR_BUTTON_EAST, PADR_BUTTON_SOUTH, PADR_BUTTON_WEST
    };
    const MpadSample full = { MPAD_X | MPAD_L3 | MPAD_R2, 0, 255, 1, 254, MPAD_FRESH, MPAD_MODE_PRESSURE,
                              { 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 255 } };
    const MpadSample analog = { 0xffff, 0, 1, 2, 3, MPAD_FRESH, MPAD_MODE_ANALOG, { 0 } };
    const MpadSample digital = { MPAD_UP, 128, 128, 128, 128, MPAD_FRESH, MPAD_MODE_DIGITAL, { 0 } };
    const MpadSample unreadable = { 0, 128, 128, 128, 128, MPAD_UNREADABLE, MPAD_MODE_NONE, { 0 } };
    const MpadSample absent = { 0, 128, 128, 128, 128, MPAD_ABSENT, MPAD_MODE_NONE, { 0 } };
    const MpadSample *all[] = { &full, &analog, &digital, &unreadable, &absent };
    PadrSample p;
    MpadSample back;
    unsigned i, bits, bit;

    for (bits = MPAD_BITS_OWN; bits <= MPAD_BITS_DEFAULT; bits++) {
        for (i = 0; i < sizeof(all) / sizeof(all[0]); i++) {
            back = there_and_back(all[i], (int)bits, &p);
            CHECK(same_sample(&back, all[i]), "sample %u with bits %u goes through a replay unchanged", i, bits);
            CHECK(p.connected == all[i]->status, "sample %u keeps its status", i);
        }
        for (bit = 0; bit < MPAD_BUTTON_COUNT; bit++) {
            MpadSample one = digital;
            one.held = (uint16_t)(1u << bit);
            back = there_and_back(&one, (int)bits, &p);
            CHECK(p.buttons == (bits == MPAD_BITS_DEFAULT ? defaults[bit] : 1u << bit) && back.held == one.held,
                  "button %u is replay bit %08lx", bit, (unsigned long)p.buttons);
        }
    }
    p = mpad_to_padr(&full, MPAD_BITS_DEFAULT);
    CHECK(p.press[4] == 11 && p.press[0] == 1 && p.press[6] == 255, "pressures sit at the bit of their button");
    CHECK(p.lt == 5 && p.rt == 6, "L2 and R2 are the analog triggers: %u %u", p.lt, p.rt);
    p = mpad_to_padr(&analog, MPAD_BITS_DEFAULT);
    CHECK(p.lt == 0 && p.rt == 0 && p.kind == PADR_KIND_PAD, "a pad with no pressure has its triggers at rest");
    p.rt = 77;
    back = mpad_from_padr(&p, MPAD_BITS_DEFAULT);
    CHECK(back.pressure[5] == 77, "another console's trigger is R2's pressure");
}

int main(void)
{
    char text[160];
    unsigned i;

    CHECK(MPAD_PADR_BUTTON_COUNT == MPAD_BUTTON_COUNT + 1, "every button and the Cross spelling");
    CHECK(parse("R1+Down+Left") == (MPAD_R1 | MPAD_DOWN | MPAD_LEFT), "a capture-script line");
    CHECK(parse("x") == MPAD_X && parse("Cross") == MPAD_X && parse("cross+square") == (MPAD_X | MPAD_SQUARE),
          "X, and the older Cross spelling");
    CHECK(parse("L3+R3+Select+Start") == (MPAD_L3 | MPAD_R3 | MPAD_SELECT | MPAD_START), "sticks and select");
    CHECK(parse("none") == 0 && parse("Triangle+Circle") == (MPAD_TRIANGLE | MPAD_CIRCLE), "none, and the rest");
    CHECK(parse("Mode") == 0xdead, "an unknown name is refused");

    CHECK(padr_buttons_format(mpad_padr_buttons, MPAD_PADR_BUTTON_COUNT, (uint16_t)(MPAD_LEFT | MPAD_X), text,
                              sizeof text) > 0 &&
              strcmp(text, "Left+X") == 0,
          "formats in bit order with X: %s", text);
    CHECK(padr_buttons_format(mpad_padr_buttons, MPAD_PADR_BUTTON_COUNT, 0xffffu, text, sizeof text) > 0 &&
              strcmp(text, "Select+L3+R3+Start+Up+Right+Down+Left+L2+R2+L1+R1+Triangle+Circle+X+Square") == 0,
          "every button, no Cross and no hex: %s", text);
    for (i = 0; i < MPAD_BUTTON_COUNT; i++) {
        uint32_t bit = (uint32_t)1u << i;
        CHECK(padr_buttons_format(mpad_padr_buttons, MPAD_PADR_BUTTON_COUNT, bit, text, sizeof text) > 0 &&
                  parse(text) == bit,
              "bit %04lx round-trips through %s", (unsigned long)bit, text);
    }
    test_samples();

    printf("mpad_padr_test: %d checks, %d failures\n", checks, failures);
    return failures ? 1 : 0;
}
