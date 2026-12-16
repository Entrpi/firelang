#include <stdint.h>
#include "grid.h"
Sweep fire_vec, fire_sca;
/* Stands in for Fire's scheduler entry, only to capture the sweeps the program passes it. */
void fire_distances(const uint32_t *d, uint64_t c, uint64_t s, uint64_t o,
                    Sweep scalar, Sweep vector, const char *shader, const char *name) {
    (void)d; (void)c; (void)s; (void)o; (void)shader; (void)name;
    fire_sca = scalar; fire_vec = vector;
}
