/* The input bridge: a port's pad state, as the core's retro_input_state callback sees it. */
#include <errno.h>
#include <stdlib.h>
#include <string.h>

#include "lgp/lgp.h"

/* The libretro joypad ids in order. The ids are part of libretro's ABI; the test checks them against libretro.h. */
static const char *const NAMES[16] = {"b", "y", "select", "start", "up", "down", "left", "right",
                                      "a", "x", "l",      "r",     "l2", "r2",   "l3",   "r3"};

int lgp_button_id(const char *name)
{
    unsigned i;
    if (!name) {
        return -1;
    }
    for (i = 0; i < 16; ++i) {
        if (strcmp(name, NAMES[i]) == 0) {
            return (int)i;
        }
    }
    return -1;
}

int lgp_map_parse(const char *text, LgpButtonMap *entry)
{
    char name[16];
    const char *eq = text ? strchr(text, '=') : NULL;
    char *end;
    unsigned long mask;
    int id;

    if (!eq || (size_t)(eq - text) >= sizeof(name) || eq == text) {
        return 0;
    }
    memcpy(name, text, (size_t)(eq - text));
    name[eq - text] = '\0';
    id = lgp_button_id(name);
    if (id < 0 || !eq[1]) {
        return 0;
    }
    errno = 0;
    mask = strtoul(eq + 1, &end, 0);
    if (*end || eq[1] == '-' || mask == 0 || mask > 0xffffffffu || errno == ERANGE) {
        return 0;
    }
    entry->retro_id = (unsigned)id;
    entry->mask = (uint32_t)mask;
    return 1;
}

void lgp_pads_init(LgpPads *pads, const LgpButtonMap *map, size_t map_count, unsigned ports)
{
    unsigned i;
    memset(pads, 0, sizeof(*pads));
    pads->map_count = (unsigned)(map_count < LGP_MAX_MAP ? map_count : LGP_MAX_MAP);
    if (map && pads->map_count) {
        memcpy(pads->map, map, pads->map_count * sizeof(LgpButtonMap));
    }
    pads->ports = ports > LGP_MAX_PORTS ? LGP_MAX_PORTS : ports;
    for (i = 0; i < LGP_MAX_PORTS; ++i) {
        pads->pad[i] = padr_neutral(PADR_ABSENT);
    }
}

/* How far a joypad button is pressed, 0 to 0x7fff: the analog trigger for L2 (12) and R2 (13), or the hardest pressure of
 * the bits mapped to it, or all the way when it is down and the pad says neither. */
static int16_t analog_button(const LgpPads *pads, const PadrSample *pad, unsigned id)
{
    unsigned value = id == 12u ? pad->lt : id == 13u ? pad->rt : 0u, i, bit;
    int down = 0;

    for (i = 0; i < pads->map_count; ++i) {
        if (pads->map[i].retro_id != id) {
            continue;
        }
        down |= (pad->buttons & pads->map[i].mask) != 0;
        for (bit = 0; bit < PADR_PRESS_COUNT; ++bit) {
            if (pads->map[i].mask >> bit & 1u && pad->press[bit] > value) {
                value = pad->press[bit];
            }
        }
    }
    return (int16_t)(value ? value * 0x7fffu / 255u : down ? 0x7fff : 0);
}

/* The device and index numbers are libretro's: RETRO_DEVICE_JOYPAD 1, RETRO_DEVICE_ANALOG 5, index 0 the left stick, 1 the
 * right one, 2 the buttons, ids 0 and 1 a stick's X and Y axes, id 256 the whole joypad as a mask. */
int16_t lgp_pads_state(const LgpPads *pads, unsigned port, unsigned device, unsigned index, unsigned id)
{
    const PadrSample *pad;
    unsigned mask = 0, i;

    if (port >= pads->ports || port >= LGP_MAX_PORTS) {
        return 0;
    }
    pad = &pads->pad[port];
    if (pad->connected != PADR_FRESH) {
        return 0;
    }
    if (device == 5u) {
        if (index == 2u) {
            return analog_button(pads, pad, id);
        }
        if (index > 1u || id > 1u) {
            return 0;
        }
        return (int16_t)(((int)(index ? (id ? pad->ry : pad->rx) : (id ? pad->ly : pad->lx)) - 128) * 256);
    }
    if (device != 1u) {
        return 0;
    }
    for (i = 0; i < pads->map_count; ++i) {
        if (pad->buttons & pads->map[i].mask) {
            mask |= 1u << pads->map[i].retro_id;
        }
    }
    if (id == 256u) {
        return (int16_t)mask;
    }
    return id < 16u && (mask & (1u << id)) ? 1 : 0;
}

unsigned lgp_script_lost(const PadrScript *script, const LgpButtonMap *map, size_t map_count, FILE *out)
{
    /* what lgp_pads_state gives, and the rows whose count or on flag has a row of its own */
    static const char *const NOT_LOST[] = {"held",         "left_x",        "left_y", "right_x", "right_y",
                                           "left_trigger", "right_trigger", "press",  "axes",    "aim_x",
                                           "aim_y",        "touch_x",       "touch_y"};
    size_t rows, r, k;
    const PadrControl *table = padr_controls(&rows);
    uint32_t bits = padr_buttons_used(script);
    unsigned lost = 0;

    for (k = 0; k < map_count; ++k) {
        bits &= ~map[k].mask;
    }
    if (bits) {
        ++lost;
        if (out) {
            fprintf(out, "INPUT_LOST held=0x%lx\n", (unsigned long)bits);
        }
    }
    for (r = 0; r < rows; ++r) {
        for (k = 0; k < sizeof(NOT_LOST) / sizeof(NOT_LOST[0]) && strcmp(table[r].name, NOT_LOST[k]) != 0; ++k) {
        }
        if (k == sizeof(NOT_LOST) / sizeof(NOT_LOST[0]) && padr_uses(script, &table[r])) {
            ++lost;
            if (out) {
                fprintf(out, "INPUT_LOST %s\n", table[r].token);
            }
        }
    }
    if (padr_boot_count(script)) {
        ++lost;
        if (out) {
            fprintf(out, "INPUT_LOST boot\n");
        }
    }
    return lost;
}

/* A port driven by the frame hook: one bit per joypad id. Analog index 2 is RETRO_DEVICE_INDEX_ANALOG_BUTTON, which
 * cores such as Flycast read for the L2 and R2 triggers: a pressed button reads fully pressed. */
int16_t lgp_joypad_state(uint16_t joypad, unsigned device, unsigned index, unsigned id)
{
    if (device == 1u) {
        if (id == 256u) {
            return (int16_t)joypad;
        }
        return id < 16u && (joypad & (1u << id)) ? 1 : 0;
    }
    if (device == 5u && index == 2u && id < 16u) {
        return (joypad & (1u << id)) ? 0x7fff : 0;
    }
    return 0;
}
