/*
 * The search in codec.py's `_encode_block`, for sounds of more than a few seconds. native.py builds it with this
 * computer's own compiler, and names the integer types for it. It must choose exactly what the Python does, because
 * which of the two ran is not recorded anywhere: test_codec.py compares their bytes.
 */

/* The shape of a block, and the choices for each. */
enum {
    BLOCK_SAMPLES = 28,
    BLOCK_BYTES = 16,
    FILTER_COUNT = 5,
    SHIFT_COUNT = 13
};

/* One way to compress a block, and where it leaves the decoder. */
typedef struct {
    i64 error;
    i32 newest;
    i32 older;
    u8 filter;
    u8 shift;
    u8 nibbles[BLOCK_SAMPLES];
} Attempt;

static const i8 filters[FILTER_COUNT][2] = {{0, 0}, {60, 0}, {115, -52}, {98, -55}, {122, -60}};

static i32 clamp_to(i32 value, i32 least, i32 greatest) {
    if (value < least) {
        return least;
    }
    if (value > greatest) {
        return greatest;
    }
    return value;
}

/* Halves go away from zero. */
static i32 divide_to_nearest(i32 value, i32 step) {
    if (value >= 0) {
        return (value + step / 2) / step;
    }
    return -((-value + step / 2) / step);
}

/* Fills in the attempt from the choices and the decoder state it holds. Stops once it is no better than `limit`. */
static void try_block(Attempt* attempt_ptr, const i16 samples[BLOCK_SAMPLES], i64 limit) {
    const i32 step = 4096 >> attempt_ptr->shift;
    const i32 newest_part = filters[attempt_ptr->filter][0];
    const i32 older_part = filters[attempt_ptr->filter][1];
    attempt_ptr->error = 0;
    for (u8 i = 0; i < BLOCK_SAMPLES; ++i) {
        /* The chip's own rounding: a shift, which goes down. */
        const i32 guess = (newest_part * attempt_ptr->newest + older_part * attempt_ptr->older + 32) >> 6;
        const i32 nibble = clamp_to(divide_to_nearest(samples[i] - guess, step), -8, 7);
        const i32 value = clamp_to(nibble * step + guess, -32768, 32767);
        const i64 miss = samples[i] - value;
        attempt_ptr->error += miss * miss;
        if (attempt_ptr->error >= limit) {
            return;
        }
        attempt_ptr->nibbles[i] = (u8)(nibble & 15);
        attempt_ptr->older = attempt_ptr->newest;
        attempt_ptr->newest = value;
    }
}

/*
 * Compresses `block_count` blocks of samples into 16 bytes each, their flags 0. `restarts` holds `restart_count` block
 * numbers, ascending, that are compressed without a look back, so that a loop can jump to them.
 */
void ps_adpcm_encode(u8* out, const i16* samples, i32 block_count, const i32* restarts, i32 restart_count) {
    i32 newest = 0;
    i32 older = 0;
    i32 next_restart = 0;
    for (i32 block = 0; block < block_count; ++block) {
        u8 filter_count = FILTER_COUNT;
        if (next_restart < restart_count && restarts[next_restart] == block) {
            filter_count = 1;
            ++next_restart;
        }
        Attempt best = {.error = INT64_MAX};
        for (u8 filter = 0; filter < filter_count; ++filter) {
            for (u8 tried = 0; tried < SHIFT_COUNT; ++tried) {
                Attempt attempt = {
                    .newest = newest, .older = older, .filter = filter, .shift = (u8)(SHIFT_COUNT - 1 - tried)};
                try_block(&attempt, &samples[(i64)block * BLOCK_SAMPLES], best.error);
                if (attempt.error < best.error) {
                    best = attempt;
                }
            }
        }
        newest = best.newest;
        older = best.older;
        u8* bytes = &out[(i64)block * BLOCK_BYTES];
        bytes[0] = (u8)(best.filter << 4 | best.shift);
        bytes[1] = 0;
        for (u8 i = 0; i < BLOCK_SAMPLES / 2; ++i) {
            bytes[2 + i] = (u8)(best.nibbles[i * 2] | best.nibbles[i * 2 + 1] << 4);
        }
    }
}
