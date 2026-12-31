/* pad-replay: the coverage table and what follows from it (the neutral sample, the normal form, the range check), and
 * the names of kinds and buttons. */
#include <string.h>

#include "padr/padr.h"

/* Every byte of PadrSample belongs to a row of PADR_FOR_EACH_CONTROL. A member added to the struct without a row stops the
 * build here, and so does padding it could hide in. */
#define MEMBER_SIZE(member) sizeof(((PadrSample *)0)->member)
#define ROW_BYTES(name, token, member, count, lowest, rest, highest) +MEMBER_SIZE(member)
_Static_assert(sizeof(PadrSample) == 0 PADR_FOR_EACH_CONTROL(ROW_BYTES),
               "a member of PadrSample has no row in PADR_FOR_EACH_CONTROL");
_Static_assert(sizeof(PadrSample) <= UINT8_MAX, "PadrControl.offset is a byte");

static const PadrControl CONTROLS[] = {
#define ROW(name, token, member, count, lowest, rest, highest)                                                     \
    {name,   token, (uint8_t)offsetof(PadrSample, member), (uint8_t)(MEMBER_SIZE(member) / (count)), count, lowest, \
     rest, highest},
    PADR_FOR_EACH_CONTROL(ROW)
#undef ROW
};
#define CONTROL_COUNT (sizeof(CONTROLS) / sizeof(CONTROLS[0]))

const PadrControl *padr_controls(size_t *count)
{
    if (count) {
        *count = CONTROL_COUNT;
    }
    return CONTROLS;
}

const PadrControl *padr_control(const char *name)
{
    size_t i;
    for (i = 0; name && i < CONTROL_COUNT; ++i) {
        if (strcmp(CONTROLS[i].name, name) == 0) {
            return &CONTROLS[i];
        }
    }
    return NULL;
}

int64_t padr_control_get(const PadrSample *sample, const PadrControl *control, unsigned index)
{
    const unsigned char *at = (const unsigned char *)sample + control->offset + (size_t)index * control->size;
    uint32_t whole;
    uint16_t half;

    if (index >= control->count) {
        return control->rest;
    }
    if (control->size == 4) {
        memcpy(&whole, at, sizeof(whole));
        return whole;
    }
    if (control->size == 2) {
        memcpy(&half, at, sizeof(half));
        return control->lowest < 0 && half > INT16_MAX ? (int64_t)half - 65536 : half;
    }
    return *at;
}

void padr_control_set(PadrSample *sample, const PadrControl *control, unsigned index, int64_t value)
{
    unsigned char *at = (unsigned char *)sample + control->offset + (size_t)index * control->size;
    uint32_t whole = (uint32_t)value;
    uint16_t half = (uint16_t)value;

    if (index >= control->count) {
        return;
    }
    if (control->size == 4) {
        memcpy(at, &whole, sizeof(whole));
    } else if (control->size == 2) {
        memcpy(at, &half, sizeof(half));
    } else {
        *at = (unsigned char)value;
    }
}

PadrSample padr_neutral(uint8_t connected)
{
    PadrSample s = PADR_SAMPLE_INIT;
    s.connected = connected;
    return s;
}

int padr_valid(const PadrSample *sample)
{
    size_t c;
    unsigned i;
    for (c = 0; c < CONTROL_COUNT; ++c) {
        for (i = 0; i < CONTROLS[c].count; ++i) {
            int64_t value = padr_control_get(sample, &CONTROLS[c], i);
            if (value < CONTROLS[c].lowest || value > CONTROLS[c].highest) {
                return 0;
            }
        }
    }
    return 1;
}

PadrSample padr_normal(const PadrSample *sample)
{
    PadrSample s = *sample;
    unsigned i, k, n = 0;

    if (s.connected == PADR_ABSENT) {
        return padr_neutral(PADR_ABSENT);
    }
    for (i = s.axis_count; i < PADR_AXES_MAX; ++i) {
        s.axes[i] = 0;
    }
    for (i = s.touch_count; i < PADR_TOUCH_MAX; ++i) {
        s.touch_x[i] = 0;
        s.touch_y[i] = 0;
    }
    if (!s.aim_on) {
        s.aim_x = 0;
        s.aim_y = 0;
    }
    memset(s.keys, 0, sizeof(s.keys));
    for (i = 0; i < PADR_KEYS_MAX; ++i) {
        uint8_t code = sample->keys[i];
        for (k = 0; k < n && s.keys[k] < code; ++k) {
        }
        if (code && (k == n || s.keys[k] != code)) {
            memmove(&s.keys[k + 1], &s.keys[k], n - k);
            s.keys[k] = code;
            ++n;
        }
    }
    return s;
}

int padr_same(const PadrSample *a, const PadrSample *b)
{
    PadrSample x = padr_normal(a), y = padr_normal(b);
    return memcmp(&x, &y, sizeof(x)) == 0; /* the assertion above leaves no padding to compare */
}

uint16_t padr_axis(const PadrSample *sample, unsigned channel, uint16_t rest)
{
    return channel < sample->axis_count && channel < PADR_AXES_MAX ? sample->axes[channel] : rest;
}

static const char *const KIND_NAMES[] = {"pad",      "digital", "stick",  "twin",  "wheel", "gun",
                                         "keyboard", "mouse",   "flight", "panel", "other"};
_Static_assert(sizeof(KIND_NAMES) / sizeof(KIND_NAMES[0]) == PADR_KIND_COUNT, "a kind has no name");

const char *padr_kind_name(unsigned kind)
{
    return kind < PADR_KIND_COUNT ? KIND_NAMES[kind] : NULL;
}

const PadrButton padr_default_buttons[PADR_DEFAULT_BUTTON_COUNT] = {
#define ROW(name, constant, bit) {name, (uint32_t)(constant)},
    PADR_FOR_EACH_BUTTON(ROW)
#undef ROW
};
