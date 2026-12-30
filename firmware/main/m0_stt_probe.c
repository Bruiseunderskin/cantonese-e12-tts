/* Stage 3 M0 kill test 3: dummy STT arena / weight allocation in the live TTS app.
 * Diagnostic only; buffers are freed before return and no audio is captured. */
#include "m0_stt_probe.h"
#include <stdint.h>
#include <stdio.h>
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

static void touch_pages(volatile uint8_t *p, size_t bytes) {
    for (size_t i = 0; i < bytes; i += 4096) p[i] = (uint8_t)(i >> 12);
}

static void report(const char *name, size_t bytes, void *ptr, int64_t t0) {
    printf("[STTPROBE] %s bytes=%u alloc=%s heap_free=%u heap_min=%u largest=%u psram_free=%u us=%lld\n",
           name, (unsigned)bytes, ptr ? "ok" : "fail",
           (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
           (unsigned)heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
           (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
           (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM),
           (long long)(esp_timer_get_time() - t0));
    fflush(stdout);
}

void m0_stt_probe_run(void) {
    int64_t t0 = esp_timer_get_time();
    printf("[STTPROBE] begin heap_free=%u heap_min=%u largest=%u psram_free=%u\n",
           (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
           (unsigned)heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
           (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
           (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
    fflush(stdout);

    /* Scenario A: 2,000,000 B projected int8 weights in PSRAM, plus 512 KB
     * scratch. This is an allocation test, not a claim that the model fits. */
    uint8_t *weights = heap_caps_aligned_alloc(16, 2000000, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    report("psram_weights_2M", 2000000, weights, t0);
    if (weights) touch_pages(weights, 2000000);
    uint8_t *scratch = heap_caps_aligned_alloc(16, 524288, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    report("psram_scratch_512K", 524288, scratch, t0);
    if (scratch) touch_pages(scratch, 524288);

    /* Scenario B: internal SRAM dummy arena. 64 KB is expected to fail on the
     * current firmware; 16 KB records the remaining margin. */
    uint8_t *sram64 = heap_caps_aligned_alloc(16, 65536, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    report("sram_arena_64K", 65536, sram64, t0);
    if (sram64) touch_pages(sram64, 65536);
    if (sram64) heap_caps_free(sram64);
    uint8_t *sram16 = heap_caps_aligned_alloc(16, 16384, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    report("sram_arena_16K", 16384, sram16, t0);
    if (sram16) touch_pages(sram16, 16384);

    if (sram16) heap_caps_free(sram16);
    if (scratch) heap_caps_free(scratch);
    if (weights) heap_caps_free(weights);
    report("after_free", 0, (void *)1, t0);
    vTaskDelay(pdMS_TO_TICKS(20));
    printf("[STTPROBE] done heap_free=%u heap_min=%u psram_free=%u\n",
           (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
           (unsigned)heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
           (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
    fflush(stdout);
}
