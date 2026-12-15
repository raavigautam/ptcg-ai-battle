/*
 * Seeded std::random_device for LOCAL EVALS ONLY (never submitted, never in agent/).
 *
 * The official libcg.so starts every battle with std::random_device (seed and
 * deviceRand = true, so shuffles and coin flips call it directly) and its Python API
 * takes no seed. libcg links libstdc++ dynamically, so this library, loaded with
 * RTLD_GLOBAL before libcg, replaces the one function every random_device draw goes
 * through: std::random_device::_M_getval().
 *
 * Draws are seeded only while the gate is open: tools/run_matches.py opens it around
 * battle_start / battle_select, so the game's randomness depends only on the seed and
 * the moves played. Draws outside the gate (an agent's own searches, AgentStart) get
 * real entropy and never shift the game's stream.
 *
 * Build: gcc -O2 -shared -fPIC -o data/local/rd_shim.so tools/engine_seed/rd_shim.c
 * (scripts/build_engine.sh does this on Linux when gcc is present).
 */
#include <stdint.h>
#include <sys/random.h>

static uint64_t state;
static int gate;
static uint64_t gated_draws, other_draws;

static uint64_t splitmix64(uint64_t *s) {
    uint64_t z = (*s += 0x9E3779B97F4A7C15ull);
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBull;
    return z ^ (z >> 31);
}

void cgseed_set(uint64_t seed) { state = seed; }
void cgseed_gate(int on) { gate = on; }
uint64_t cgseed_gated_draws(void) { return gated_draws; }
uint64_t cgseed_other_draws(void) { return other_draws; }

/* std::random_device::_M_getval() (libstdc++ ABI); `self` is unused. */
unsigned int _ZNSt13random_device9_M_getvalEv(void *self) {
    (void)self;
    if (gate) {
        gated_draws++;
        return (unsigned int)(splitmix64(&state) >> 32);
    }
    other_draws++;
    unsigned int r = 0;
    if (getrandom(&r, sizeof r, 0) != (long)sizeof r) {
        uint64_t t = (uint64_t)(uintptr_t)&r ^ other_draws;
        r = (unsigned int)(splitmix64(&t) >> 32);
    }
    return r;
}
