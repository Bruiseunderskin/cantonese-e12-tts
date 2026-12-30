/* Native ESP-IDF port for the pinned sanoTTS runtime (M0).
 * No ESPHome dependency: serial snt_par_run, esp_timer timebase, scratch bank 0.
 * SPDX-License-Identifier: MIT
 */
#include "snt_port.h"

#include "esp_timer.h"

void snt_par_run(snt_par_fn f, int n, void *ctx) {
    /* Serial for M0/M1: upstream measured the second core marginally slower
     * for this workload; Core 1 still hosts the synthesis task itself. */
    f(0, n, ctx);
}

int64_t snt_now_us(void) { return (int64_t)esp_timer_get_time(); }

int snt_scratch_id(void) { return 0; }
