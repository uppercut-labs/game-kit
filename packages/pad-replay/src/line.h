/* pad-replay, private: one parsed line, and the number readers it shares with the button names. */
#ifndef PADR_LINE_H
#define PADR_LINE_H

#include "padr/padr.h"

typedef struct PadrLine {
    unsigned fields; /* 6 or 10; 0 for a line that is not an event (blank, comment, `event`) */
    int boot;        /* a boot line: `frame` is its poll */
    unsigned frame;
    uint8_t slot;
    PadrSample sample;
} PadrLine;

/* Read one line, NUL-terminated and without its line break. The text is cut up in place. */
PadrStatus padr_read_line(char *line, unsigned slots, PadrLine *out);

/* The whole of `text` as a plain number: digits only, and for hex an optional 0x. 1, or 0 when it is not one. */
int padr_read_decimal(const char *text, uint32_t maximum, uint32_t *value);
int padr_read_hex(const char *text, unsigned max_digits, uint32_t maximum, uint32_t *value);

#endif
