/* pad-replay: one line of the file, both ways. Reading and writing sit side by side, group by group, in the order of the
 * tokens in docs/format.md. */
#include <stdarg.h>
#include <string.h>

#include "line.h"

/* ---- reading ------------------------------------------------------------------------------------------------- */

/* Read digits from *cursor up to something that is not one, and leave *cursor there. 1 to max_digits of them, no sign. */
static int read_digits(const char **cursor, unsigned base, unsigned max_digits, uint64_t maximum, uint64_t *value)
{
    uint64_t total = 0;
    unsigned digits = 0;
    const char *at = *cursor;

    for (;; ++at, ++digits) {
        unsigned digit;
        if (*at >= '0' && *at <= '9') {
            digit = (unsigned)(*at - '0');
        } else if (base == 16 && *at >= 'a' && *at <= 'f') {
            digit = (unsigned)(*at - 'a') + 10u;
        } else if (base == 16 && *at >= 'A' && *at <= 'F') {
            digit = (unsigned)(*at - 'A') + 10u;
        } else {
            break;
        }
        if (digits == max_digits) {
            return 0;
        }
        total = total * base + digit;
    }
    if (digits == 0 || total > maximum) {
        return 0;
    }
    *cursor = at;
    *value = total;
    return 1;
}

int padr_read_decimal(const char *text, uint32_t maximum, uint32_t *value)
{
    uint64_t v;
    if (!read_digits(&text, 10, 10, maximum, &v) || *text) {
        return 0;
    }
    *value = (uint32_t)v;
    return 1;
}

int padr_read_hex(const char *text, unsigned max_digits, uint32_t maximum, uint32_t *value)
{
    uint64_t v;
    if (text[0] == '0' && (text[1] == 'x' || text[1] == 'X')) {
        text += 2;
    }
    if (!read_digits(&text, 16, max_digits, maximum, &v) || *text) {
        return 0;
    }
    *value = (uint32_t)v;
    return 1;
}

/* A comma separated list of 1 to `most` numbers from `lowest` to `highest`, ending at `end`. Returns how many, or 0. */
static unsigned read_list(const char **cursor, char end, int32_t lowest, int32_t highest, unsigned most, int32_t *out)
{
    unsigned n = 0;
    const char *at = *cursor;

    for (;;) {
        uint64_t v;
        int negative = lowest < 0 && *at == '-';
        at += negative;
        if (n == most || !read_digits(&at, 10, 10, negative ? (uint64_t)-(int64_t)lowest : (uint64_t)highest, &v)) {
            return 0;
        }
        out[n++] = negative ? (int32_t)-(int64_t)v : (int32_t)v;
        if (*at == ',') {
            ++at;
        } else if (*at == end || *at == '\0') {
            break;
        } else {
            return 0;
        }
    }
    *cursor = at;
    return n;
}

static int read_kind(const char *text, PadrSample *s)
{
    unsigned i;
    for (i = 0; i < PADR_KIND_COUNT; ++i) {
        if (strcmp(text, padr_kind_name(i)) == 0) {
            s->kind = (uint8_t)i;
            return 1;
        }
    }
    return 0;
}

static int read_state(const char *text, PadrSample *s)
{
    if (strcmp(text, "unreadable") == 0) {
        s->connected = PADR_UNREADABLE;
        return 1;
    }
    return strcmp(text, "ok") == 0;
}

static int read_press(const char *text, PadrSample *s)
{
    unsigned i;
    if (strlen(text) != 2u * PADR_PRESS_COUNT) {
        return 0;
    }
    for (i = 0; i < PADR_PRESS_COUNT; ++i) {
        char pair[3] = {text[2 * i], text[2 * i + 1], '\0'};
        const char *at = pair;
        uint64_t v;
        if (!read_digits(&at, 16, 2, 255, &v) || *at) {
            return 0;
        }
        s->press[i] = (uint8_t)v;
    }
    return 1;
}

static int read_axes(const char *text, PadrSample *s)
{
    int32_t v[PADR_AXES_MAX];
    unsigned i;
    s->axis_count = (uint8_t)read_list(&text, '\0', 0, 65535, PADR_AXES_MAX, v);
    for (i = 0; i < s->axis_count; ++i) {
        s->axes[i] = (uint16_t)v[i];
    }
    return s->axis_count > 0;
}

static int read_motion(const char *text, PadrSample *s)
{
    int32_t v[6];
    unsigned i;
    if (read_list(&text, '\0', -32768, 32767, 6, v) != 6) {
        return 0;
    }
    for (i = 0; i < 6; ++i) {
        s->motion[i] = (int16_t)v[i];
    }
    return 1;
}

static int read_aim(const char *text, PadrSample *s)
{
    int32_t v[2];
    if (strcmp(text, "off") == 0) {
        return 1;
    }
    if (read_list(&text, '\0', 0, 65535, 2, v) != 2) {
        return 0;
    }
    s->aim_on = 1;
    s->aim_x = (uint16_t)v[0];
    s->aim_y = (uint16_t)v[1];
    return 1;
}

static int read_mouse(const char *text, PadrSample *s)
{
    int32_t v[3];
    unsigned i;
    if (read_list(&text, '\0', -32768, 32767, 3, v) != 3) {
        return 0;
    }
    for (i = 0; i < 3; ++i) {
        s->mouse[i] = (int16_t)v[i];
    }
    return 1;
}

static int read_touch(const char *text, PadrSample *s)
{
    for (;;) {
        int32_t v[2];
        if (s->touch_count == PADR_TOUCH_MAX || read_list(&text, ';', 0, 65535, 2, v) != 2) {
            return 0;
        }
        s->touch_x[s->touch_count] = (uint16_t)v[0];
        s->touch_y[s->touch_count] = (uint16_t)v[1];
        s->touch_count++;
        if (!*text) {
            return 1;
        }
        ++text; /* the semicolon */
    }
}

static int read_keys(const char *text, PadrSample *s)
{
    unsigned n = 0;
    for (;;) {
        const char *start = text;
        uint64_t v;
        if (n == PADR_KEYS_MAX || !read_digits(&text, 16, 2, 255, &v) || text - start != 2 || v == 0 ||
            (n && v <= s->keys[n - 1])) {
            return 0;
        }
        s->keys[n++] = (uint8_t)v;
        if (!*text) {
            return 1;
        }
        if (*text++ != ',') {
            return 0;
        }
    }
}

static int read_switches(const char *text, PadrSample *s)
{
    uint32_t v;
    if (!padr_read_hex(text, 8, 15, &v)) {
        return 0;
    }
    s->switches = (uint8_t)v;
    return 1;
}

static const struct {
    const char *name;
    int (*read)(const char *text, PadrSample *s);
} TOKENS[] = {
    {"kind", read_kind},   {"read", read_state},   {"press", read_press}, {"axes", read_axes}, {"motion", read_motion},
    {"aim", read_aim},     {"mouse", read_mouse},  {"touch", read_touch}, {"keys", read_keys}, {"switch", read_switches},
};
#define TOKEN_COUNT (sizeof(TOKENS) / sizeof(TOKENS[0]))

static PadrStatus read_tokens(char *const *words, unsigned count, PadrSample *s)
{
    size_t next = 0; /* the first token that may still come */
    unsigned i;

    for (i = 0; i < count; ++i) {
        const char *equals = strchr(words[i], '=');
        size_t t, length;
        if (!equals) {
            return PADR_ERR_TRAILING;
        }
        length = (size_t)(equals - words[i]);
        for (t = next; t < TOKEN_COUNT; ++t) {
            if (strlen(TOKENS[t].name) == length && memcmp(TOKENS[t].name, words[i], length) == 0) {
                break;
            }
        }
        if (t == TOKEN_COUNT || s->connected == PADR_ABSENT) {
            return PADR_ERR_TOKEN;
        }
        if (!TOKENS[t].read(equals + 1, s)) {
            return PADR_ERR_FIELD;
        }
        next = t + 1;
    }
    return PADR_OK;
}

/* Cut `line` at its blanks. Returns how many words it has; the first `most` are in `words`. */
static unsigned split(char *line, char **words, unsigned most)
{
    unsigned n = 0;
    for (;;) {
        while (*line == ' ' || *line == '\t') {
            *line++ = '\0';
        }
        if (!*line) {
            return n;
        }
        if (n < most) {
            words[n] = line;
        }
        ++n;
        while (*line && *line != ' ' && *line != '\t') {
            ++line;
        }
    }
}

PadrStatus padr_read_line(char *line, unsigned slots, PadrLine *out)
{
    enum { WORDS_MAX = 1 + 10 + TOKEN_COUNT + 1 }; /* one more than a line can have, to see the surplus */
    char *words[WORDS_MAX];
    char **field = words;
    unsigned count = split(line, words, WORDS_MAX), fields = 0;
    uint32_t v[10];
    unsigned i;
    PadrSample *s = &out->sample;

    memset(out, 0, sizeof(*out));
    if (count == 0 || words[0][0] == '#' || strcmp(words[0], "event") == 0) {
        return PADR_OK;
    }
    if (count > WORDS_MAX) {
        count = WORDS_MAX;
    }
    if (strcmp(words[0], "boot") == 0) {
        out->boot = 1;
        ++field;
        --count;
    }
    while (fields < count && !strchr(field[fields], '=')) {
        ++fields;
    }
    if (fields > 10) {
        return PADR_ERR_TRAILING;
    }
    if (fields != 6 && fields != 10) {
        return PADR_ERR_FIELD;
    }
    out->fields = fields;
    for (i = 0; i < fields; ++i) {
        const uint32_t highest = i == 0 ? UINT32_MAX : i == 1 ? slots - 1u : i == fields - 1u ? 1u : 255u;
        if (i == 2 ? !padr_read_hex(field[i], fields == 6 ? 4 : 8, UINT32_MAX, &v[i])
                   : !padr_read_decimal(field[i], highest, &v[i])) {
            return PADR_ERR_FIELD;
        }
    }
    out->frame = v[0];
    out->slot = (uint8_t)v[1];
    if (!v[fields - 1u]) {
        *s = padr_neutral(PADR_ABSENT); /* a pad that is not there is at rest whatever else the line says */
    } else {
        *s = padr_neutral(PADR_FRESH);
        s->buttons = v[2];
        s->lx = (uint8_t)v[3];
        s->ly = (uint8_t)v[4];
        if (fields == 10) {
            s->rx = (uint8_t)v[5];
            s->ry = (uint8_t)v[6];
            s->lt = (uint8_t)v[7];
            s->rt = (uint8_t)v[8];
        }
    }
    if (fields == 6 && count > fields) {
        return PADR_ERR_TOKEN;
    }
    return read_tokens(field + fields, count - fields, s);
}

/* ---- writing ------------------------------------------------------------------------------------------------- */

typedef struct Writer {
    char *buf;
    size_t cap, used;
    int full;
} Writer;

#if defined(__GNUC__)
__attribute__((format(printf, 2, 3)))
#endif
static void
put(Writer *w, const char *format, ...)
{
    va_list args;
    int n;
    if (w->full) {
        return;
    }
    va_start(args, format);
    n = vsnprintf(w->buf + w->used, w->cap - w->used, format, args);
    va_end(args);
    if (n < 0 || (size_t)n >= w->cap - w->used) {
        w->full = 1;
        return;
    }
    w->used += (size_t)n;
}

static int any(const int16_t *values, unsigned count)
{
    unsigned i;
    for (i = 0; i < count; ++i) {
        if (values[i]) {
            return 1;
        }
    }
    return 0;
}

static size_t write_line(char *buf, size_t cap, const char *word, unsigned frame, unsigned slot, const PadrSample *sample)
{
    static const uint8_t NO_PRESS[PADR_PRESS_COUNT];
    Writer w = {buf, cap, 0, 0};
    PadrSample s = padr_neutral(PADR_ABSENT);
    unsigned i;

    if (!buf || !cap || (sample && !padr_valid(sample))) {
        return 0;
    }
    if (sample) {
        s = padr_normal(sample);
    }
    put(&w, "%s%u %u %08lx %u %u %u %u %u %u %u", word, frame, slot, (unsigned long)s.buttons, (unsigned)s.lx,
        (unsigned)s.ly, (unsigned)s.rx, (unsigned)s.ry, (unsigned)s.lt, (unsigned)s.rt,
        (unsigned)(s.connected != PADR_ABSENT));
    if (s.kind != PADR_KIND_PAD) {
        put(&w, " kind=%s", padr_kind_name(s.kind));
    }
    if (s.connected == PADR_UNREADABLE) {
        put(&w, " read=unreadable");
    }
    if (memcmp(s.press, NO_PRESS, sizeof(NO_PRESS)) != 0) {
        put(&w, " press=");
        for (i = 0; i < PADR_PRESS_COUNT; ++i) {
            put(&w, "%02x", (unsigned)s.press[i]);
        }
    }
    for (i = 0; i < s.axis_count; ++i) {
        put(&w, "%s%u", i ? "," : " axes=", (unsigned)s.axes[i]);
    }
    if (any(s.motion, 6)) {
        for (i = 0; i < 6; ++i) {
            put(&w, "%s%d", i ? "," : " motion=", (int)s.motion[i]);
        }
    }
    if (s.aim_on) {
        put(&w, " aim=%u,%u", (unsigned)s.aim_x, (unsigned)s.aim_y);
    }
    if (any(s.mouse, 3)) {
        put(&w, " mouse=%d,%d,%d", (int)s.mouse[0], (int)s.mouse[1], (int)s.mouse[2]);
    }
    for (i = 0; i < s.touch_count; ++i) {
        put(&w, "%s%u,%u", i ? ";" : " touch=", (unsigned)s.touch_x[i], (unsigned)s.touch_y[i]);
    }
    for (i = 0; i < PADR_KEYS_MAX && s.keys[i]; ++i) {
        put(&w, "%s%02x", i ? "," : " keys=", (unsigned)s.keys[i]);
    }
    if (s.switches) {
        put(&w, " switch=%x", (unsigned)s.switches);
    }
    put(&w, "\n");
    if (w.full) {
        buf[0] = '\0';
        return 0;
    }
    return w.used;
}

size_t padr_format_event(char *buf, size_t cap, unsigned frame, unsigned slot, const PadrSample *sample)
{
    return write_line(buf, cap, "", frame, slot, sample);
}

size_t padr_format_boot(char *buf, size_t cap, unsigned poll, unsigned slot, const PadrSample *sample)
{
    return write_line(buf, cap, "boot ", poll, slot, sample);
}
