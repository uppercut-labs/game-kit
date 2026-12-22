/* A game's replay test using integer-math: a seeded replay must come out the same every run. */
#include <stdio.h>
#include "integer_math/integer_math.h"

typedef struct Sim {
    int32_t x;       /* Q16.16 */
    int32_t velocity; /* Q16.16 units per tick */
    xorshift32_state rng;
} Sim;

static void sim_tick(Sim* sim) {
    /* a small random push each tick, a little drag, then move */
    sim->velocity += q16_from_ratio(xorshift32_range_i32(&sim->rng, -3, 3), 16);
    sim->velocity = q16_mul(sim->velocity, q16_from_ratio(63, 64));
    sim->x = q16_clamp(sim->x + sim->velocity, q16_from_int(-100), q16_from_int(100));
}

static uint32_t run(uint32_t seed) {
    Sim sim;
    uint32_t hash = fnv1a32_begin();
    int i;
    sim.x = 0;
    sim.velocity = 0;
    sim.rng = xorshift32_seed(seed);
    for (i = 0; i < 600; i++) {
        sim_tick(&sim);
        hash = fnv1a32_i32(hash, sim.x);
    }
    return hash;
}

int main(void) {
    const uint32_t first = run(2026u);
    const uint32_t again = run(2026u);
    const uint32_t other = run(2027u);
    printf("replay hash %08x (again %08x, other seed %08x)\n", (unsigned)first, (unsigned)again, (unsigned)other);
    if (first != again) {
        fprintf(stderr, "the same seed gave two different replays\n");
        return 1;
    }
    if (first == other) {
        fprintf(stderr, "two seeds gave the same replay\n");
        return 1;
    }
    return 0;
}
