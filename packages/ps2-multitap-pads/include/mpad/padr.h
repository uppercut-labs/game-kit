/* ps2-multitap-pads: the DualShock 2 for pad-replay: its buttons as a name table, and its samples as replay samples and
 * back. Part of ps2-multitap-pads 1.2.0 (MIT).
 *
 * Needs pad-replay's include directory (padr/padr.h) and nothing else: no PS2SDK, and no code to link beyond
 * pad-replay itself. With it a replay or capture script line such as "R1+Down+Left" reads into the bits a poll
 * reports, and a sample's bits print the same way:
 *
 *   uint32_t mask;                                     (uint16_t with pad-replay 1.0.0)
 *   padr_buttons_parse(mpad_padr_buttons, MPAD_PADR_BUTTON_COUNT, "L1+X", &mask);
 *   padr_buttons_format(mpad_padr_buttons, MPAD_PADR_BUTTON_COUNT, sample.held, text, sizeof text);
 *
 * The table lists every button once in bit order (MPAD_FOR_EACH_BUTTON), so formatting writes "X" for the bottom face
 * button. One more entry, "Cross", comes last: older scripts spell the button that way and still parse, and formatting
 * never writes it because "X" has already covered the bit.
 */
#ifndef MPAD_PADR_H
#define MPAD_PADR_H

#include "mpad/sample.h"
#include "padr/padr.h"

#define MPAD_PADR_BUTTON_ENTRY(name, bit) { name, (uint16_t)(bit) },

static const PadrButton mpad_padr_buttons[] = {
    MPAD_FOR_EACH_BUTTON(MPAD_PADR_BUTTON_ENTRY)
    { "Cross", (uint16_t)MPAD_CROSS }
};

#undef MPAD_PADR_BUTTON_ENTRY

#define MPAD_PADR_BUTTON_COUNT (sizeof(mpad_padr_buttons) / sizeof(mpad_padr_buttons[0]))

#if defined(PADR_VERSION_MAJOR) && PADR_VERSION_MAJOR >= 2 /* pad-replay 1.0.0 has no place for most of this */

/* Which button bits the replay uses. */
enum {
    MPAD_BITS_OWN = 0, /* the MPAD_* bits, named by mpad_padr_buttons */
    MPAD_BITS_DEFAULT = 1 /* pad-replay's own (PADR_BUTTON_*), which other consoles' replays and Uppercut Engine use */
};

/* The replay bit of an MPAD_* bit number. */
static inline unsigned mpad_padr_bit(unsigned bit, int bits)
{
    static const uint8_t DEFAULT_BIT[MPAD_BUTTON_COUNT] = {
        15, 12, 13, 14, /* Select, L3, R3, Start */
        0, 3, 1, 2, /* Up, Right, Down, Left */
        10, 11, 8, 9, /* L2, R2, L1, R1: the triggers, then the shoulders */
        7, 5, 4, 6 /* Triangle, Circle, X, Square: north, east, south, west */
    };
    return bits == MPAD_BITS_DEFAULT ? DEFAULT_BIT[bit] : bit;
}

/* One poll's sample as a replay sample, for padr_trace_sample. Nothing of it is lost: the status, both sticks, the
 * pressures (in `press`, and L2 and R2 in the analog triggers too), and a digital pad as PADR_KIND_DIGITAL. */
static inline PadrSample mpad_to_padr(const MpadSample *sample, int bits)
{
    PadrSample out = PADR_SAMPLE_INIT;
    unsigned bit;

    out.connected = sample->status; /* the same three numbers */
    if (sample->status != MPAD_FRESH) {
        return out;
    }
    out.kind = sample->mode == MPAD_MODE_DIGITAL ? PADR_KIND_DIGITAL : PADR_KIND_PAD;
    out.lx = sample->lx;
    out.ly = sample->ly;
    out.rx = sample->rx;
    out.ry = sample->ry;
    for (bit = 0; bit < MPAD_BUTTON_COUNT; bit++) {
        unsigned to = mpad_padr_bit(bit, bits);
        if (sample->held & (1u << bit)) {
            out.buttons |= (uint32_t)1u << to;
        }
        if (bit >= MPAD_PRESSURE_FIRST_BIT) {
            out.press[to] = sample->pressure[bit - MPAD_PRESSURE_FIRST_BIT];
        }
    }
    out.lt = sample->pressure[8 - MPAD_PRESSURE_FIRST_BIT]; /* L2 */
    out.rt = sample->pressure[9 - MPAD_PRESSURE_FIRST_BIT]; /* R2 */
    return out;
}

/* A replay sample as the game's poll would have given it, for a replay played in place of the pads. A trigger that was
 * recorded without a pressure (another console's) is the pressure of L2 or R2. The mode is what the sample shows: pressure
 * when any is there, else digital for PADR_KIND_DIGITAL and analog for the rest. The controls a DualShock 2 does not have
 * (motion, mouse, keys and so on) have no place here: padr_uses tells whether a replay has them. */
static inline MpadSample mpad_from_padr(const PadrSample *sample, int bits)
{
    MpadSample out = { 0, 128, 128, 128, 128, 0, MPAD_MODE_NONE, { 0 } };
    unsigned bit;

    out.status = sample->connected;
    if (sample->connected != PADR_FRESH) {
        return out;
    }
    out.mode = sample->kind == PADR_KIND_DIGITAL ? MPAD_MODE_DIGITAL : MPAD_MODE_ANALOG;
    out.lx = sample->lx;
    out.ly = sample->ly;
    out.rx = sample->rx;
    out.ry = sample->ry;
    for (bit = 0; bit < MPAD_BUTTON_COUNT; bit++) {
        unsigned from = mpad_padr_bit(bit, bits);
        uint8_t hard = sample->press[from];
        if (sample->buttons & ((uint32_t)1u << from)) {
            out.held = (uint16_t)(out.held | 1u << bit);
        }
        if (!hard && (bit == 8 || bit == 9)) {
            hard = bit == 8 ? sample->lt : sample->rt;
        }
        if (hard && bit >= MPAD_PRESSURE_FIRST_BIT) {
            out.pressure[bit - MPAD_PRESSURE_FIRST_BIT] = hard;
            out.mode = MPAD_MODE_PRESSURE;
        }
    }
    return out;
}

#endif
#endif
