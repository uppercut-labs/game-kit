/* pad-replay: the reader, the player and the button names. One line is read and written in line.c, the coverage table is
 * in controls.c, the recorder in padtrace.c. */
#include "padr/padr.h"

#include <ctype.h>
#include <stdlib.h>
#include <string.h>

#include "line.h"

typedef struct Event {
    unsigned frame; /* the poll, for a boot line */
    uint8_t slot;
    PadrSample sample;
} Event;

/* A row of events in rising order and how far it was played: one for the frames, one for the boot polls. */
typedef struct Track {
    Event *events;
    unsigned count, capacity;
    unsigned position;
    PadrSample *state; /* one per slot */
    unsigned *moved;   /* the frame of the line each slot's state came from: its mouse movement counts there only */
} Track;

struct PadrScript {
    Track frames, boot;
    unsigned slots;
};

const char *padr_status_text(PadrStatus status)
{
    switch (status) {
    case PADR_OK: return "ok";
    case PADR_ERR_OPEN: return "cannot open the file";
    case PADR_ERR_READ: return "read error";
    case PADR_ERR_NUL: return "NUL byte in the input";
    case PADR_ERR_LINE_LONG: return "line too long";
    case PADR_ERR_FIELD: return "invalid field";
    case PADR_ERR_TRAILING: return "extra text after the last field";
    case PADR_ERR_ORDER: return "frames out of order";
    case PADR_ERR_TOO_MANY: return "too many events";
    case PADR_ERR_EMPTY: return "no events";
    case PADR_ERR_MEMORY: return "out of memory";
    case PADR_ERR_ARGUMENT: return "bad argument";
    case PADR_ERR_TOKEN: return "a name=value that does not belong there";
    case PADR_ERR_MIXED: return "six-field and ten-field lines in one file";
    }
    return "unknown status";
}

/* ---- parsing ------------------------------------------------------------------------------------------------- */

typedef struct Parser {
    PadrScript *script;
    unsigned max_events;
    unsigned fields; /* 6 or 10 once an event was read: a file holds one kind */
    unsigned line_number;
    PadrError err;
} Parser;

static int fail(Parser *p, PadrStatus status)
{
    p->err.status = status;
    p->err.line = p->line_number;
    return 0;
}

static int append(Track *t, unsigned max_events, const PadrLine *line)
{
    Event *e;
    if (t->count == t->capacity) {
        unsigned grown = t->capacity ? t->capacity * 2u : 64u;
        Event *bigger;
        if (grown > max_events || grown < t->capacity) {
            grown = max_events;
        }
        bigger = (Event *)realloc(t->events, (size_t)grown * sizeof(Event));
        if (!bigger) {
            return 0;
        }
        t->events = bigger;
        t->capacity = grown;
    }
    e = &t->events[t->count++];
    e->frame = line->frame;
    e->slot = line->slot;
    e->sample = line->sample;
    return 1;
}

/* `line` is NUL-terminated and holds no line break. Returns 1 to go on, 0 on an error (recorded in p->err). */
static int parse_line(Parser *p, char *line)
{
    PadrScript *s = p->script;
    PadrLine read;
    PadrStatus status = padr_read_line(line, s->slots, &read);
    Track *track = read.boot ? &s->boot : &s->frames;

    if (status != PADR_OK) {
        return fail(p, status);
    }
    if (!read.fields) {
        return 1;
    }
    if (p->fields && p->fields != read.fields) {
        return fail(p, PADR_ERR_MIXED);
    }
    p->fields = read.fields;
    if (track->count && read.frame < track->events[track->count - 1].frame) {
        return fail(p, PADR_ERR_ORDER);
    }
    if (s->frames.count + s->boot.count == p->max_events) {
        return fail(p, PADR_ERR_TOO_MANY);
    }
    return append(track, p->max_events, &read) ? 1 : fail(p, PADR_ERR_MEMORY);
}

static void track_free(Track *t)
{
    free(t->events);
    free(t->state);
    free(t->moved);
}

void padr_free(PadrScript *script)
{
    if (script) {
        track_free(&script->frames);
        track_free(&script->boot);
        free(script);
    }
}

static int track_ready(Track *t, unsigned slots)
{
    t->state = (PadrSample *)calloc(slots, sizeof(PadrSample));
    t->moved = (unsigned *)calloc(slots, sizeof(unsigned));
    return t->state && t->moved;
}

/* Returns 1 with an empty script to fill, 0 when the arguments are bad or there is no memory. */
static int parser_init(Parser *p, const void *input, const PadrOptions *opt)
{
    memset(p, 0, sizeof(*p));
    if (!input || (opt && opt->slots > PADR_MAX_SLOTS)) {
        return fail(p, PADR_ERR_ARGUMENT);
    }
    p->max_events = opt && opt->max_events ? opt->max_events : PADR_DEFAULT_MAX_EVENTS;
    p->script = (PadrScript *)calloc(1, sizeof(*p->script));
    if (!p->script) {
        return fail(p, PADR_ERR_MEMORY);
    }
    p->script->slots = opt && opt->slots ? opt->slots : PADR_DEFAULT_SLOTS;
    if (!track_ready(&p->script->frames, p->script->slots) || !track_ready(&p->script->boot, p->script->slots)) {
        return fail(p, PADR_ERR_MEMORY);
    }
    padr_rewind(p->script);
    return 1;
}

/* `good` is what the reading came to; the script is handed over only when it holds something. */
static PadrScript *finish(Parser *p, int good, PadrError *err)
{
    if (good && !p->script->frames.count && !p->script->boot.count) {
        p->line_number = 0;
        good = fail(p, PADR_ERR_EMPTY);
    }
    if (err) {
        *err = p->err;
    }
    if (good) {
        return p->script;
    }
    padr_free(p->script);
    return NULL;
}

/* A line being collected. One place over the limit is kept, for the '\r' of a line of the full length. */
typedef struct Line {
    char text[PADR_MAX_LINE + 2];
    size_t length;
} Line;

/* The next byte of the input, or -1 at its end. Returns 1 to go on, 0 when the input failed. */
static int take_byte(Parser *p, Line *line, int byte)
{
    if (byte == '\n' || byte == -1) {
        if (byte == -1 && line->length == 0) {
            return 1; /* no unfinished last line */
        }
        ++p->line_number;
        if (line->length && line->text[line->length - 1] == '\r') {
            --line->length;
        }
        if (line->length > PADR_MAX_LINE) {
            return fail(p, PADR_ERR_LINE_LONG);
        }
        line->text[line->length] = '\0';
        line->length = 0;
        return parse_line(p, line->text);
    }
    if (byte == '\0' || line->length > PADR_MAX_LINE) {
        ++p->line_number;
        return fail(p, byte == '\0' ? PADR_ERR_NUL : PADR_ERR_LINE_LONG);
    }
    line->text[line->length++] = (char)byte;
    return 1;
}

PadrScript *padr_load_file(const char *path, const PadrOptions *opt, PadrError *err)
{
    Parser p;
    Line line;
    FILE *file;
    int good, byte;

    line.length = 0;
    if (!parser_init(&p, path, opt)) {
        return finish(&p, 0, err);
    }
    file = fopen(path, "rb");
    if (!file) {
        return finish(&p, fail(&p, PADR_ERR_OPEN), err);
    }
    do {
        byte = fgetc(file);
        if (byte == EOF && ferror(file)) {
            good = fail(&p, PADR_ERR_READ);
            break;
        }
        good = take_byte(&p, &line, byte == EOF ? -1 : byte);
    } while (good && byte != EOF);
    fclose(file);
    return finish(&p, good, err);
}

PadrScript *padr_load_text(const char *text, size_t length, const PadrOptions *opt, PadrError *err)
{
    Parser p;
    Line line;
    size_t i;
    int good;

    line.length = 0;
    good = parser_init(&p, text, opt);
    for (i = 0; good && i < length; ++i) {
        good = take_byte(&p, &line, (unsigned char)text[i]);
    }
    good = good && take_byte(&p, &line, -1);
    return finish(&p, good, err);
}

/* ---- playing ------------------------------------------------------------------------------------------------- */

unsigned padr_slots(const PadrScript *script)
{
    return script ? script->slots : 0;
}

unsigned padr_event_count(const PadrScript *script)
{
    return script ? script->frames.count : 0;
}

unsigned padr_boot_count(const PadrScript *script)
{
    return script ? script->boot.count : 0;
}

static unsigned track_last(const Track *t)
{
    return t->count ? t->events[t->count - 1].frame : 0;
}

unsigned padr_last_frame(const PadrScript *script)
{
    return script ? track_last(&script->frames) : 0;
}

unsigned padr_last_poll(const PadrScript *script)
{
    return script ? track_last(&script->boot) : 0;
}

static int track_uses(const Track *t, const PadrControl *control)
{
    unsigned i, k;
    for (i = 0; i < t->count; ++i) {
        const PadrSample *s = &t->events[i].sample;
        for (k = 0; s->connected != PADR_ABSENT && k < control->count; ++k) {
            if (padr_control_get(s, control, k) != control->rest) {
                return 1;
            }
        }
    }
    return 0;
}

int padr_uses(const PadrScript *script, const PadrControl *control)
{
    return script && control && (track_uses(&script->frames, control) || track_uses(&script->boot, control));
}

uint32_t padr_buttons_used(const PadrScript *script)
{
    uint32_t used = 0;
    unsigned i;
    for (i = 0; script && i < script->frames.count; ++i) {
        used |= script->frames.events[i].sample.buttons;
    }
    for (i = 0; script && i < script->boot.count; ++i) {
        used |= script->boot.events[i].sample.buttons;
    }
    return used;
}

static void track_rewind(Track *t, unsigned slots)
{
    unsigned i;
    t->position = 0;
    for (i = 0; i < slots; ++i) {
        t->state[i] = padr_neutral(PADR_ABSENT);
        t->moved[i] = 0;
    }
}

void padr_rewind(PadrScript *script)
{
    if (script) {
        track_rewind(&script->frames, script->slots);
        track_rewind(&script->boot, script->slots);
    }
}

static void track_sample(Track *t, unsigned slots, unsigned frame, PadrSample *out, unsigned out_slots)
{
    unsigned i;
    while (t->position < t->count && t->events[t->position].frame <= frame) {
        const Event *e = &t->events[t->position++];
        t->state[e->slot] = e->sample;
        t->moved[e->slot] = e->frame;
    }
    for (i = 0; i < out_slots; ++i) {
        out[i] = i < slots ? t->state[i] : padr_neutral(PADR_ABSENT);
        if (i < slots && t->moved[i] != frame) {
            memset(out[i].mouse, 0, sizeof(out[i].mouse));
        }
    }
}

void padr_sample(PadrScript *script, unsigned frame, PadrSample *out, unsigned out_slots)
{
    static Track none;
    track_sample(script ? &script->frames : &none, script ? script->slots : 0, frame, out, out_slots);
}

void padr_boot_sample(PadrScript *script, unsigned poll, PadrSample *out, unsigned out_slots)
{
    static Track none;
    track_sample(script ? &script->boot : &none, script ? script->slots : 0, poll, out, out_slots);
}

/* ---- button names -------------------------------------------------------------------------------------------- */

static int same_name(const char *a, size_t a_len, const char *b)
{
    size_t i;
    if (strlen(b) != a_len) {
        return 0;
    }
    for (i = 0; i < a_len; ++i) {
        if (tolower((unsigned char)a[i]) != tolower((unsigned char)b[i])) {
            return 0;
        }
    }
    return 1;
}

/* One word of a button list: "none", a hex number with 0x, or a name of the table. 1, or 0 for anything else. */
static int parse_button(const PadrButton *table, size_t count, const char *word, size_t length, uint32_t *mask)
{
    size_t i;

    *mask = 0;
    if (same_name(word, length, "none")) {
        return 1;
    }
    if (length > 2 && word[0] == '0' && (word[1] == 'x' || word[1] == 'X')) {
        char digits[12];
        if (length >= sizeof(digits)) {
            return 0;
        }
        memcpy(digits, word, length);
        digits[length] = '\0';
        return padr_read_hex(digits, 8, UINT32_MAX, mask);
    }
    for (i = 0; i < count; ++i) {
        if (same_name(word, length, table[i].name)) {
            *mask = table[i].mask;
            return 1;
        }
    }
    return 0;
}

int padr_buttons_parse(const PadrButton *table, size_t count, const char *text, uint32_t *mask)
{
    uint32_t total = 0;

    if (!text || !mask || (count && !table)) {
        return 0;
    }
    for (;;) {
        const char *end;
        size_t length;
        uint32_t one;

        while (isspace((unsigned char)*text)) {
            ++text;
        }
        for (end = text; *end && *end != '+'; ++end) {
        }
        for (length = (size_t)(end - text); length && isspace((unsigned char)text[length - 1]); --length) {
        }
        if (!length || !parse_button(table, count, text, length, &one)) {
            return 0;
        }
        total |= one;
        if (!*end) {
            break;
        }
        text = end + 1;
    }
    *mask = total;
    return 1;
}

size_t padr_buttons_format(const PadrButton *table, size_t count, uint32_t mask, char *buf, size_t cap)
{
    size_t used = 0, i;
    uint32_t covered = 0;
    int n;

    if (!buf || !cap) {
        return 0;
    }
    buf[0] = '\0';
    if (mask == 0) {
        n = snprintf(buf, cap, "none");
        return n > 0 && (size_t)n < cap ? (size_t)n : 0;
    }
    for (i = 0; i < count; ++i) {
        if (table[i].mask && (mask & table[i].mask) == table[i].mask && (covered & table[i].mask) != table[i].mask) {
            n = snprintf(buf + used, cap - used, "%s%s", used ? "+" : "", table[i].name);
            if (n < 0 || (size_t)n >= cap - used) {
                buf[0] = '\0';
                return 0;
            }
            used += (size_t)n;
            covered |= table[i].mask;
        }
    }
    if (mask & ~covered) {
        n = snprintf(buf + used, cap - used, "%s0x%lx", used ? "+" : "", (unsigned long)(mask & ~covered));
        if (n < 0 || (size_t)n >= cap - used) {
            buf[0] = '\0';
            return 0;
        }
        used += (size_t)n;
    }
    return used;
}
