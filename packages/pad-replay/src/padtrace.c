/* pad-replay: the recorder. It writes the ten-field format the reader takes. */
#include <errno.h>
#include <stdlib.h>
#include <string.h>

#include "padr/padr.h"

/* What was last written for each slot, once for the frames and once for the boot polls. */
typedef struct Written {
    PadrSample *last;
    unsigned char *seen;
} Written;

struct PadrTrace {
    FILE *file;
    unsigned slots;
    unsigned flush_every;
    unsigned records;
    int failed;
    Written frames, boot;
};

static int written_ready(Written *w, unsigned slots)
{
    w->last = (PadrSample *)calloc(slots, sizeof(PadrSample));
    w->seen = (unsigned char *)calloc(slots, 1);
    return w->last && w->seen;
}

static void trace_free(PadrTrace *t)
{
    free(t->frames.last);
    free(t->frames.seen);
    free(t->boot.last);
    free(t->boot.seen);
    free(t);
}

PadrTrace *padr_trace_open(const char *path, unsigned slots, const PadrTraceOptions *opt)
{
    PadrTrace *t;
    int error = ENOMEM;

    if (!path || slots == 0 || slots > PADR_MAX_SLOTS) {
        errno = EINVAL;
        return NULL;
    }
    t = (PadrTrace *)calloc(1, sizeof(*t));
    if (!t) {
        return NULL;
    }
    t->slots = slots;
    t->flush_every = opt && opt->flush_every ? opt->flush_every : 60u;
    if (written_ready(&t->frames, slots) && written_ready(&t->boot, slots)) {
        /* "x" is C11's exclusive create: it fails with EEXIST instead of overwriting an earlier trace. "b" keeps the line
         * break one byte on Windows, so a trace is the same file everywhere. */
        t->file = fopen(path, "wbx");
        error = errno;
    }
    if (!t->file) {
        trace_free(t);
        errno = error;
        return NULL;
    }
    return t;
}

typedef size_t (*FormatLine)(char *buf, size_t cap, unsigned frame, unsigned slot, const PadrSample *sample);

static int record(PadrTrace *t, Written *w, FormatLine format, unsigned frame, const PadrSample *samples, unsigned count)
{
    unsigned i;

    if (!t || !t->file || t->failed) {
        return 0;
    }
    if (count > t->slots || (count && !samples)) {
        errno = EINVAL;
        t->failed = 1;
        return 0;
    }
    for (i = 0; i < count; ++i) {
        char line[PADR_LINE_BUFFER];
        size_t n;

        if (w->seen[i] && padr_same(&samples[i], &w->last[i])) {
            continue;
        }
        n = format(line, sizeof(line), frame, i, &samples[i]);
        if (n == 0) {
            errno = EINVAL; /* the buffer fits every valid sample */
        }
        if (n == 0 || fwrite(line, 1, n, t->file) != n) {
            t->failed = 1;
            return 0;
        }
        w->last[i] = samples[i];
        memset(w->last[i].mouse, 0, sizeof(w->last[i].mouse)); /* movement is over after its frame, so any more is news */
        w->seen[i] = 1;
        t->records++;
    }
    if (frame % t->flush_every == 0 && fflush(t->file) != 0) {
        t->failed = 1;
        return 0;
    }
    return 1;
}

int padr_trace_sample(PadrTrace *t, unsigned frame, const PadrSample *samples, unsigned count)
{
    return record(t, t ? &t->frames : NULL, padr_format_event, frame, samples, count);
}

int padr_trace_boot(PadrTrace *t, unsigned poll, const PadrSample *samples, unsigned count)
{
    return record(t, t ? &t->boot : NULL, padr_format_boot, poll, samples, count);
}

unsigned padr_trace_records(const PadrTrace *t)
{
    return t ? t->records : 0;
}

int padr_trace_close(PadrTrace *t)
{
    int ok;
    if (!t) {
        return 1;
    }
    ok = fclose(t->file) == 0 && !t->failed;
    trace_free(t);
    return ok;
}
