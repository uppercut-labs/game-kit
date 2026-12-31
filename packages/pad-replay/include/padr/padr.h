/* pad-replay: a plain-text replay of every input a game port can have (buttons, two sticks, triggers, pressure, extra
 * analog channels, motion, light gun, mouse, touch, keyboard, cabinet switches), a reader that is strict about it, and a
 * recorder that writes the same format. Nothing here knows a console or a game: the button bits mean what the caller says,
 * and a table of default names is there for a port that has none of its own.
 * See docs/format.md for the file format and README.md for the use.
 *
 * C11, no dependencies beyond the C library. Not thread safe: one object belongs to one thread at a time.
 */
#ifndef PADR_PADR_H
#define PADR_PADR_H

#include <stddef.h>
#include <stdint.h>
#include <stdio.h>

#ifdef __cplusplus
extern "C" {
#endif

#define PADR_VERSION "2.0.0"
#define PADR_VERSION_MAJOR 2 /* 1.0.0 did not define it */

/* Limits. A slot is a physical pad position (a port, a multitap leg); a replay file names slots by number. */
#define PADR_MAX_SLOTS 255u
#define PADR_DEFAULT_SLOTS 8u
#define PADR_DEFAULT_MAX_EVENTS 32768u
#define PADR_MAX_LINE 511u /* longest accepted line, not counting the line break; a longer one is an error */
#define PADR_LINE_BUFFER (PADR_MAX_LINE + 2u) /* room for any line padr_format_event writes, with its break and NUL */
#define PADR_NEUTRAL_AXIS 128u

#define PADR_PRESS_COUNT 16u /* button bits 0 to 15 have a pressure */
#define PADR_AXES_MAX 8u
#define PADR_TOUCH_MAX 2u
#define PADR_KEYS_MAX 14u

/* What a slot reports. Same numbers a console pad poll usually gives: absent, a fresh sample, or "there, but no sample
 * this time". All three are recorded and played. */
enum { PADR_ABSENT = 0, PADR_FRESH = 1, PADR_UNREADABLE = 2 };

/* What the device in a slot is. `digital` is a pad with no analog control, or one in its digital mode. */
enum {
    PADR_KIND_PAD = 0,
    PADR_KIND_DIGITAL,
    PADR_KIND_STICK, /* an arcade stick */
    PADR_KIND_TWIN,  /* twin sticks */
    PADR_KIND_WHEEL,
    PADR_KIND_GUN,
    PADR_KIND_KEYBOARD,
    PADR_KIND_MOUSE,
    PADR_KIND_FLIGHT, /* a flight stick */
    PADR_KIND_PANEL,  /* an arcade cabinet's panel */
    PADR_KIND_OTHER,
    PADR_KIND_COUNT
};

/* The channels of PadrSample.axes. A cabinet's analog channels take them from 0 in board order. */
enum {
    PADR_AXIS_WHEEL = 0,
    PADR_AXIS_BRAKE,
    PADR_AXIS_GAS,
    PADR_AXIS_CLUTCH,
    PADR_AXIS_THROTTLE,
    PADR_AXIS_TWIST,
    PADR_AXIS_HAT_X,
    PADR_AXIS_HAT_Y
};

/* The bits of PadrSample.switches: the cabinet switches of this player's side. */
enum { PADR_SWITCH_COIN = 1, PADR_SWITCH_SERVICE = 2, PADR_SWITCH_TEST = 4, PADR_SWITCH_TILT = 8 };

/* One pad at one moment. Start from PADR_SAMPLE_INIT or padr_neutral, never from zeroes: a zeroed stick is held hard up
 * and to the left. (An all-zero sample is an absent pad, and an absent pad is written at rest.)
 *
 * Every member has a row in PADR_FOR_EACH_CONTROL below, and controls.c does not compile when one has none. */
typedef struct PadrSample {
    uint32_t buttons;                /* the caller's own bit set, or the default one (PADR_BUTTON_*) */
    uint16_t axes[PADR_AXES_MAX];    /* PADR_AXIS_*, the first axis_count of them; see padr_axis */
    uint16_t aim_x, aim_y;           /* light gun or pointer, 0..65535 from the top left, while aim_on */
    uint16_t touch_x[PADR_TOUCH_MAX], touch_y[PADR_TOUCH_MAX]; /* the first touch_count of them, 0..65535 */
    int16_t motion[6];               /* acceleration x, y, z, then turn rate x, y, z */
    int16_t mouse[3];                /* movement x, y and wheel since the last frame: it counts in one frame only */
    uint8_t lx, ly, rx, ry;          /* sticks, 0..255: 0 left or up, 128 at rest, 255 right or down */
    uint8_t lt, rt;                  /* analog triggers, 0..255, 0 at rest */
    uint8_t connected;               /* PADR_ABSENT, PADR_FRESH or PADR_UNREADABLE */
    uint8_t kind;                    /* PADR_KIND_* */
    uint8_t press[PADR_PRESS_COUNT]; /* how hard button bit n is pressed; 0 where the pad does not say */
    uint8_t axis_count;              /* how many analog channels the device has, 0 to PADR_AXES_MAX */
    uint8_t aim_on;                  /* 1 while the gun points at the screen */
    uint8_t touch_count;             /* 0 to PADR_TOUCH_MAX */
    uint8_t keys[PADR_KEYS_MAX];     /* USB HID usage codes of the keys down, in any order; 0 is an empty place */
    uint8_t switches;                /* PADR_SWITCH_* */
} PadrSample;

/* The coverage table: X(name, token, member, count, lowest, rest, highest), one row for each member of PadrSample.
 * `token` is the name=value group that holds it in a line, or "" for one of the ten fields. */
#define PADR_FOR_EACH_CONTROL(X)                    \
    X("held", "", buttons, 1, 0, 0, 4294967295)     \
    X("left_x", "", lx, 1, 0, 128, 255)             \
    X("left_y", "", ly, 1, 0, 128, 255)             \
    X("right_x", "", rx, 1, 0, 128, 255)            \
    X("right_y", "", ry, 1, 0, 128, 255)            \
    X("left_trigger", "", lt, 1, 0, 0, 255)         \
    X("right_trigger", "", rt, 1, 0, 0, 255)        \
    X("connected", "read", connected, 1, 0, 1, 2)   \
    X("kind", "kind", kind, 1, 0, 0, 10)            \
    X("press", "press", press, 16, 0, 0, 255)       \
    X("axis_count", "axes", axis_count, 1, 0, 0, 8) \
    X("axes", "axes", axes, 8, 0, 0, 65535)         \
    X("motion", "motion", motion, 6, -32768, 0, 32767) \
    X("aim_on", "aim", aim_on, 1, 0, 0, 1)          \
    X("aim_x", "aim", aim_x, 1, 0, 0, 65535)        \
    X("aim_y", "aim", aim_y, 1, 0, 0, 65535)        \
    X("mouse", "mouse", mouse, 3, -32768, 0, 32767) \
    X("touch_count", "touch", touch_count, 1, 0, 0, 2) \
    X("touch_x", "touch", touch_x, 2, 0, 0, 65535)  \
    X("touch_y", "touch", touch_y, 2, 0, 0, 65535)  \
    X("keys", "keys", keys, 14, 0, 0, 255)          \
    X("switches", "switch", switches, 1, 0, 0, 15)

/* A row of that table at run time. */
typedef struct PadrControl {
    const char *name;
    const char *token;
    uint8_t offset, size, count; /* where it is in PadrSample: `count` values of `size` bytes */
    int64_t lowest, rest, highest;
} PadrControl;

const PadrControl *padr_controls(size_t *count);   /* every row, in the order above; `count` may be NULL */
const PadrControl *padr_control(const char *name); /* NULL for an unknown name */
int64_t padr_control_get(const PadrSample *sample, const PadrControl *control, unsigned index);
void padr_control_set(PadrSample *sample, const PadrControl *control, unsigned index, int64_t value);

/* A connected pad at rest, for an initialiser: `PadrSample pad = PADR_SAMPLE_INIT;` */
#define PADR_SAMPLE_INIT                                                                                             \
    {                                                                                                                \
        0, {0}, 0, 0, {0}, {0}, {0}, {0}, PADR_NEUTRAL_AXIS, PADR_NEUTRAL_AXIS, PADR_NEUTRAL_AXIS, PADR_NEUTRAL_AXIS, \
            0, 0, PADR_FRESH, PADR_KIND_PAD, {0}, 0, 0, 0, {0}, 0                                                    \
    }

/* The sample of a pad that is not there, or at rest: every control at the table's `rest`. */
PadrSample padr_neutral(uint8_t connected);

/* The same pad in the one form the file has: an absent pad all at rest, keys rising with none twice, and 0 in every place
 * past axis_count and touch_count and in the aim while it is off. */
PadrSample padr_normal(const PadrSample *sample);
int padr_same(const PadrSample *a, const PadrSample *b); /* 1 when both have the same normal form */
int padr_valid(const PadrSample *sample); /* 1 when every control is within its row's lowest and highest */

/* Channel `channel` of `axes`, or `rest` when the device does not have that many. */
uint16_t padr_axis(const PadrSample *sample, unsigned channel, uint16_t rest);

/* "pad", "digital" and the rest, as a file spells them; NULL for a number that is not a kind. */
const char *padr_kind_name(unsigned kind);

/* ---- reading --------------------------------------------------------------------------------------------------- */

typedef enum PadrStatus {
    PADR_OK = 0,
    PADR_ERR_OPEN,      /* the file could not be opened */
    PADR_ERR_READ,      /* a read error part way through */
    PADR_ERR_NUL,       /* a NUL byte in the file */
    PADR_ERR_LINE_LONG, /* a line longer than PADR_MAX_LINE */
    PADR_ERR_FIELD,     /* a wrong number of fields, or a value that is not plain or not in range */
    PADR_ERR_TRAILING,  /* something after the last field that is not name=value */
    PADR_ERR_ORDER,     /* a frame lower than the one before it, or a boot poll lower than the boot poll before it */
    PADR_ERR_TOO_MANY,  /* more events than PadrOptions.max_events */
    PADR_ERR_EMPTY,     /* no event at all */
    PADR_ERR_MEMORY,    /* out of memory */
    PADR_ERR_ARGUMENT,  /* a bad option (slots of 0 or over PADR_MAX_SLOTS) or a NULL where a value is needed */
    PADR_ERR_TOKEN,     /* a name=value that is unknown, repeated, out of order, on an absent pad or on a six-field line */
    PADR_ERR_MIXED      /* six-field and ten-field lines in one file */
} PadrStatus;

/* Where and why a load stopped. `line` is the 1-based line of the problem, 0 when it is not about one line. */
typedef struct PadrError {
    PadrStatus status;
    unsigned line;
} PadrError;

/* A short fixed name for a status ("invalid field", "too many events"), never NULL. */
const char *padr_status_text(PadrStatus status);

/* Both zero is fine: slots defaults to PADR_DEFAULT_SLOTS (8), max_events to PADR_DEFAULT_MAX_EVENTS (32768).
 * `slots` is how many slot numbers the file may use (0..slots-1). `max_events` is the most events a file may hold, boot
 * lines included; memory grows with the events read (about 100 bytes each), not with this number. */
typedef struct PadrOptions {
    unsigned slots;
    unsigned max_events;
} PadrOptions;

typedef struct PadrScript PadrScript;

/* Read a replay file, of ten-field lines or of the six-field lines of 1.0.0. Strict: the first bad line fails the whole
 * load and gives NULL (no partial replay). `opt` and `err` may be NULL. */
PadrScript *padr_load_file(const char *path, const PadrOptions *opt, PadrError *err);

/* Read a replay from memory (a file a platform without a file system embeds, a string a test builds). `length` bytes
 * are read, so a NUL byte inside them is an error, as in a file. */
PadrScript *padr_load_text(const char *text, size_t length, const PadrOptions *opt, PadrError *err);

void padr_free(PadrScript *script); /* NULL is fine */

unsigned padr_slots(const PadrScript *script);
unsigned padr_event_count(const PadrScript *script); /* the lines of frames, without the boot lines */
unsigned padr_boot_count(const PadrScript *script);  /* the boot lines */
unsigned padr_last_frame(const PadrScript *script);  /* the frame of the last event */
unsigned padr_last_poll(const PadrScript *script);   /* the poll of the last boot line */

/* Whether any line, boot lines included, has a connected pad with `control` away from rest (`connected` counts when a
 * reading was unreadable). A tool that cannot carry a control into another format asks this and says what is lost. */
int padr_uses(const PadrScript *script, const PadrControl *control);
uint32_t padr_buttons_used(const PadrScript *script); /* every button bit any line holds */

/* Fill out[0..out_slots) with every slot's state at `frame`: the last event at or before it for that slot, or neutral
 * and absent before a slot's first event. Mouse movement is the exception: it is given at the frame of its own line and
 * is 0 at every other, so a game with a mouse asks for each frame. Call with frames that do not go down; a lower frame
 * than the one before keeps the state already reached (use padr_rewind to start again). A slot the file never mentions,
 * and slots past the script's own, come back absent. With a NULL script every slot is absent, so a game can call this
 * unconditionally. */
void padr_sample(PadrScript *script, unsigned frame, PadrSample *out, unsigned out_slots);

/* The same for the boot lines: the pads as code sees them that reads before frame 0 or inside a cutscene. `poll` counts
 * those reads from 0 over the whole run. A replay without boot lines gives absent pads, never the live ones. */
void padr_boot_sample(PadrScript *script, unsigned poll, PadrSample *out, unsigned out_slots);

void padr_rewind(PadrScript *script); /* frames and boot polls */

/* ---- writing a line -------------------------------------------------------------------------------------------- */

/* The one line a file holds for an event, with a line break, into buf (PADR_LINE_BUFFER always fits). Returns the length
 * without the NUL, or 0 when buf (of `cap` bytes) is too small or the sample is not padr_valid. An absent sample is
 * written as `frame slot 00000000 128 128 128 128 0 0 0`. */
size_t padr_format_event(char *buf, size_t cap, unsigned frame, unsigned slot, const PadrSample *sample);
size_t padr_format_boot(char *buf, size_t cap, unsigned poll, unsigned slot, const PadrSample *sample);

/* ---- recording ------------------------------------------------------------------------------------------------- */

typedef struct PadrTrace PadrTrace;

typedef struct PadrTraceOptions {
    unsigned flush_every; /* flush the file on frames divisible by this; 0 means 60. Use a large number to rarely flush. */
} PadrTraceOptions;

/* Create a trace file. Exclusive: an existing file is never overwritten (NULL, errno EEXIST). `slots` is how many slots
 * will be sampled (1..PADR_MAX_SLOTS). `opt` may be NULL. */
PadrTrace *padr_trace_open(const char *path, unsigned slots, const PadrTraceOptions *opt);

/* Record the physical samples of a frame (before any replay replaces them), once per frame. Writes a line only for a
 * slot whose state changed since the last line, or that is seen for the first time, or whose mouse moved, so a pad left
 * alone costs nothing however long the session. A PADR_UNREADABLE sample is a state like any other: it is written, with
 * the controls the caller gave it, and so is the first fresh one after it. Returns 1, or 0 after a write error, a sample
 * that is not padr_valid, or a `count` over the slots given to padr_trace_open (errno set). */
int padr_trace_sample(PadrTrace *trace, unsigned frame, const PadrSample *samples, unsigned count);

/* Record what code read before frame 0 or inside a cutscene, once per read, as boot lines. */
int padr_trace_boot(PadrTrace *trace, unsigned poll, const PadrSample *samples, unsigned count);

unsigned padr_trace_records(const PadrTrace *trace); /* lines written so far */

/* Close and free. Returns 1 when every write and the close succeeded. NULL is fine (returns 1). */
int padr_trace_close(PadrTrace *trace);

/* ---- button names ---------------------------------------------------------------------------------------------- */

/* The default button bits, for a port with no bit set of its own. Named by position: SOUTH is X on a PlayStation pad and
 * A on an Xbox one. Bits 26 to 31 are free for a port's own. A mouse's left, right and middle buttons are SOUTH, EAST and
 * WEST, its fourth and fifth NORTH and LEFT_SHOULDER; a light gun's trigger is SOUTH. */
#define PADR_FOR_EACH_BUTTON(X)                       \
    X("Up", PADR_BUTTON_UP, 0)                        \
    X("Down", PADR_BUTTON_DOWN, 1)                    \
    X("Left", PADR_BUTTON_LEFT, 2)                    \
    X("Right", PADR_BUTTON_RIGHT, 3)                  \
    X("South", PADR_BUTTON_SOUTH, 4)                  \
    X("East", PADR_BUTTON_EAST, 5)                    \
    X("West", PADR_BUTTON_WEST, 6)                    \
    X("North", PADR_BUTTON_NORTH, 7)                  \
    X("LeftShoulder", PADR_BUTTON_LEFT_SHOULDER, 8)   \
    X("RightShoulder", PADR_BUTTON_RIGHT_SHOULDER, 9) \
    X("LeftTrigger", PADR_BUTTON_LEFT_TRIGGER, 10)    \
    X("RightTrigger", PADR_BUTTON_RIGHT_TRIGGER, 11)  \
    X("LeftStick", PADR_BUTTON_LEFT_STICK, 12)        \
    X("RightStick", PADR_BUTTON_RIGHT_STICK, 13)      \
    X("Start", PADR_BUTTON_START, 14)                 \
    X("Select", PADR_BUTTON_SELECT, 15)               \
    X("Extra", PADR_BUTTON_EXTRA, 16)                 \
    X("Home", PADR_BUTTON_HOME, 17)                   \
    X("C", PADR_BUTTON_C, 18)                         \
    X("Z", PADR_BUTTON_Z, 19)                         \
    X("D", PADR_BUTTON_D, 20)                         \
    X("Up2", PADR_BUTTON_UP2, 21)                     \
    X("Down2", PADR_BUTTON_DOWN2, 22)                 \
    X("Left2", PADR_BUTTON_LEFT2, 23)                 \
    X("Right2", PADR_BUTTON_RIGHT2, 24)               \
    X("TouchClick", PADR_BUTTON_TOUCH_CLICK, 25)

#define PADR_BUTTON_ENUM_ENTRY(name, constant, bit) constant = 1 << (bit),
enum { PADR_FOR_EACH_BUTTON(PADR_BUTTON_ENUM_ENTRY) PADR_BUTTON_NONE = 0 };
#undef PADR_BUTTON_ENUM_ENTRY

/* Names for the bits of PadrSample.buttons, for capture scripts and logs ("Left+Cross"). */
typedef struct PadrButton {
    const char *name;
    uint32_t mask;
} PadrButton;

#define PADR_DEFAULT_BUTTON_COUNT 26u
extern const PadrButton padr_default_buttons[PADR_DEFAULT_BUTTON_COUNT];

/* Parse "Circle", "Left+Cross" or "none" (case does not matter) into a mask. Returns 1, or 0 for an unknown name. */
int padr_buttons_parse(const PadrButton *table, size_t count, const char *text, uint32_t *mask);

/* Write "Left+Cross" (names in table order, "none" for 0). Bits that no entry names are written as "0x" and hex.
 * Returns the length without the NUL, or 0 when buf is too small. */
size_t padr_buttons_format(const PadrButton *table, size_t count, uint32_t mask, char *buf, size_t cap);

#ifdef __cplusplus
}
#endif

#endif
