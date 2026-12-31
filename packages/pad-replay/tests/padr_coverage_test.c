/* padr_coverage_test: every control of PADR_FOR_EACH_CONTROL, at its lowest, rest and highest value and one off rest,
 * through the line writer, the reader, the recorder and the player, as a frame's line and as a boot line.
 *
 *   padr_coverage_test <scratch dir>     check
 *   padr_coverage_test --table           print the table, for the Python package's test
 *   padr_coverage_test --copy <in> <out> read a replay and write every line again, for the same test
 */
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

/* A pad at rest whose device has everything, so that a value set in it is one the file keeps: the count and the on flag of
 * its group are set when `control` is a value they govern. */
static PadrSample holder(const PadrControl *control)
{
    PadrSample s = PADR_SAMPLE_INIT;
    if (strcmp(control->name, "axes") == 0) {
        s.axis_count = PADR_AXES_MAX;
    }
    if (strncmp(control->name, "touch_", 6) == 0 && strcmp(control->name, "touch_count") != 0) {
        s.touch_count = PADR_TOUCH_MAX;
    }
    if (strncmp(control->name, "aim_", 4) == 0 && strcmp(control->name, "aim_on") != 0) {
        s.aim_on = 1;
    }
    return s;
}

/* Where a value set at `index` is found again: keys come back rising, so a lone key is the first. */
static unsigned found_at(const PadrControl *control, unsigned index)
{
    return strcmp(control->name, "keys") == 0 ? 0 : index;
}

typedef size_t (*FormatLine)(char *buf, size_t cap, unsigned frame, unsigned slot, const PadrSample *sample);
typedef void (*Play)(PadrScript *script, unsigned frame, PadrSample *out, unsigned out_slots);
typedef int (*Record)(PadrTrace *trace, unsigned frame, const PadrSample *samples, unsigned count);

static void carry(const char *scratch, const PadrControl *c, unsigned index, int64_t value, int boot)
{
    const FormatLine format = boot ? padr_format_boot : padr_format_event;
    const Play play = boot ? padr_boot_sample : padr_sample;
    const Record record = boot ? padr_trace_boot : padr_trace_sample;
    PadrSample in = holder(c), rest = holder(c), out[8];
    char line[PADR_LINE_BUFFER], path[1200];
    PadrScript *s;
    PadrTrace *t;
    size_t n;

    padr_control_set(&in, c, index, value);
    if (in.connected == PADR_ABSENT) {
        in = padr_neutral(PADR_ABSENT);
    }

    /* the writer, the reader and the player */
    n = format(line, sizeof(line), 7, 3, &in);
    CHECK(n > 0 && n <= PADR_MAX_LINE + 1u, "%s[%u]=%lld is written", c->name, index, (long long)value);
    s = padr_load_text(line, n, NULL, NULL);
    CHECK(s != NULL, "%s[%u]=%lld is read: %s", c->name, index, (long long)value, line);
    play(s, 7, out, 8);
    CHECK(padr_control_get(&out[3], c, found_at(c, index)) == value, "%s[%u]=%lld played as %lld from: %s", c->name, index,
          (long long)value, (long long)padr_control_get(&out[3], c, found_at(c, index)), line);
    CHECK(padr_same(&out[3], &in), "%s[%u]=%lld changes nothing else: %s", c->name, index, (long long)value, line);
    padr_free(s);

    /* the recorder: at rest, then the value, then at rest again */
    snprintf(path, sizeof(path), "%s/coverage.input", scratch);
    remove(path);
    t = padr_trace_open(path, 1, NULL);
    CHECK(t && record(t, 1, &rest, 1) && record(t, 2, &in, 1) && record(t, 3, &rest, 1) && padr_trace_close(t),
          "%s[%u]=%lld is recorded", c->name, index, (long long)value);
    s = padr_load_file(path, NULL, NULL);
    CHECK(s != NULL, "%s[%u]=%lld: the recording loads", c->name, index, (long long)value);
    play(s, 1, out, 1);
    CHECK(padr_same(&out[0], &rest), "%s: at rest before", c->name);
    play(s, 2, out, 1);
    CHECK(padr_control_get(&out[0], c, found_at(c, index)) == value && padr_same(&out[0], &in), "%s[%u]=%lld is replayed",
          c->name, index, (long long)value);
    play(s, 3, out, 1);
    CHECK(padr_same(&out[0], &rest), "%s: at rest after", c->name);
    padr_free(s);
}

static void test_every_control(const char *scratch)
{
    size_t rows, r;
    const PadrControl *table = padr_controls(&rows);
    const PadrSample neutral = padr_neutral(PADR_FRESH);

    for (r = 0; r < rows; ++r) {
        const PadrControl *c = &table[r];
        const int64_t edges[] = {c->lowest, c->rest, c->highest, c->rest + 1, c->rest - 1};
        unsigned i, e;
        int boot;

        CHECK(padr_control(c->name) == c, "%s is found by name", c->name);
        for (i = 0; i < c->count; ++i) {
            CHECK(padr_control_get(&neutral, c, i) == c->rest, "%s[%u] starts at rest", c->name, i);
            for (e = 0; e < sizeof(edges) / sizeof(edges[0]); ++e) {
                for (boot = 0; boot < 2 && edges[e] >= c->lowest && edges[e] <= c->highest; ++boot) {
                    carry(scratch, c, i, edges[e], boot);
                }
            }
        }
    }
}

/* All of it at once, at the highest values: the longest line there is, and it fits. */
static void test_everything_at_once(void)
{
    size_t rows, r;
    const PadrControl *table = padr_controls(&rows);
    PadrSample in = PADR_SAMPLE_INIT, out[PADR_MAX_SLOTS];
    char line[PADR_LINE_BUFFER];
    PadrOptions opt = {PADR_MAX_SLOTS, 0};
    PadrScript *s;
    unsigned i;
    size_t n;

    for (r = 0; r < rows; ++r) {
        for (i = 0; i < table[r].count; ++i) {
            padr_control_set(&in, &table[r], i, table[r].lowest < 0 ? table[r].lowest : table[r].highest);
        }
    }
    in.kind = PADR_KIND_KEYBOARD; /* the longest name */
    for (i = 0; i < PADR_KEYS_MAX; ++i) {
        in.keys[i] = (uint8_t)(0xff - i);
    }
    n = padr_format_boot(line, sizeof(line), UINT32_MAX, PADR_MAX_SLOTS - 1u, &in);
    CHECK(n > 0 && n <= PADR_MAX_LINE, "the longest line is %u bytes", (unsigned)n);
    s = padr_load_text(line, n, &opt, NULL);
    CHECK(s != NULL, "and it is read: %s", line);
    padr_boot_sample(s, UINT32_MAX, out, PADR_MAX_SLOTS);
    CHECK(padr_same(&out[PADR_MAX_SLOTS - 1u], &in), "with nothing lost");
    for (r = 0; r < rows; ++r) {
        CHECK(padr_uses(s, &table[r]), "%s is in use", table[r].name);
    }
    padr_free(s);
}

static int print_table(void)
{
    size_t rows, r;
    const PadrControl *table = padr_controls(&rows);
    for (r = 0; r < rows; ++r) {
        printf("%s %s %u %lld %lld %lld\n", table[r].name, table[r].token[0] ? table[r].token : "-", table[r].count,
               (long long)table[r].lowest, (long long)table[r].rest, (long long)table[r].highest);
    }
    for (r = 0; r < PADR_DEFAULT_BUTTON_COUNT; ++r) {
        printf("button %s %lu\n", padr_default_buttons[r].name, (unsigned long)padr_default_buttons[r].mask);
    }
    for (r = 0; r < PADR_KIND_COUNT; ++r) {
        printf("kind %s\n", padr_kind_name((unsigned)r));
    }
    printf("limits %u %u %u %u\n", PADR_MAX_LINE, PADR_MAX_SLOTS, PADR_DEFAULT_SLOTS, PADR_DEFAULT_MAX_EVENTS);
    return 0;
}

/* Play `in` and record what comes out: each boot poll, then each frame, up to the last one that has a line. */
static int copy(const char *in, const char *out)
{
    PadrError err;
    PadrScript *s = padr_load_file(in, NULL, &err);
    PadrTrace *t;
    PadrSample pads[PADR_DEFAULT_SLOTS];
    unsigned frame;

    if (!s) {
        printf("REFUSED %s line %u\n", padr_status_text(err.status), err.line);
        return 0;
    }
    remove(out);
    t = padr_trace_open(out, PADR_DEFAULT_SLOTS, NULL);
    if (!t) {
        return 2;
    }
    for (frame = 0; padr_boot_count(s) && frame <= padr_last_poll(s); ++frame) {
        padr_boot_sample(s, frame, pads, PADR_DEFAULT_SLOTS);
        padr_trace_boot(t, frame, pads, PADR_DEFAULT_SLOTS);
    }
    for (frame = 0; padr_event_count(s) && frame <= padr_last_frame(s); ++frame) {
        padr_sample(s, frame, pads, PADR_DEFAULT_SLOTS);
        padr_trace_sample(t, frame, pads, PADR_DEFAULT_SLOTS);
    }
    printf("OK %u %u\n", padr_event_count(s), padr_boot_count(s));
    padr_free(s);
    return padr_trace_close(t) ? 0 : 2;
}

int main(int argc, char **argv)
{
    if (argc == 2 && strcmp(argv[1], "--table") == 0) {
        return print_table();
    }
    if (argc == 4 && strcmp(argv[1], "--copy") == 0) {
        return copy(argv[2], argv[3]);
    }
    test_every_control(argc > 1 ? argv[1] : ".");
    test_everything_at_once();
    printf("padr_coverage_test: %d checks, %d failures\n", checks, failures);
    return failures ? 1 : 0;
}
