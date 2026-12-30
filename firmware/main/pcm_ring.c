/* Single-producer/single-consumer internal SRAM PCM ring (int16 mono 24 kHz). */
#include "pcm_ring.h"
#include "esp_heap_caps.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "log_ring.h"

static int16_t *s_buf;
static uint32_t s_cap;
static volatile uint32_t s_wr, s_rd;

bool pcm_ring_init(void) {
    if (s_buf) return true;
    s_buf = heap_caps_aligned_alloc(16, CFG_PCM_RING_SAMPLES * sizeof(int16_t),
                                    MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    if (!s_buf) { log_emit("[ERROR]", LOG_ERROR, "pcm ring alloc failed"); return false; }
    s_cap = CFG_PCM_RING_SAMPLES; s_wr = s_rd = 0;
    log_emit("[MEM]", LOG_INFO, "pcm_ring bytes=%u free_internal=%u", (unsigned)(s_cap * 2),
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT));
    return true;
}
void pcm_ring_clear(void) { __atomic_store_n(&s_rd, __atomic_load_n(&s_wr, __ATOMIC_ACQUIRE), __ATOMIC_RELEASE); }
uint32_t pcm_ring_level(void) { return __atomic_load_n(&s_wr, __ATOMIC_ACQUIRE) - __atomic_load_n(&s_rd, __ATOMIC_RELAXED); }

int pcm_ring_write(const int16_t *data, int n, volatile bool *cancel, int timeout_ms) {
    int off = 0; TickType_t start = xTaskGetTickCount();
    while (off < n) {
        if (cancel && __atomic_load_n(cancel, __ATOMIC_ACQUIRE)) return -1;
        uint32_t rd = __atomic_load_n(&s_rd, __ATOMIC_ACQUIRE);
        uint32_t wr = __atomic_load_n(&s_wr, __ATOMIC_RELAXED);
        uint32_t space = s_cap - (wr - rd);
        if (space == 0) {
            if (timeout_ms >= 0 && (int)((xTaskGetTickCount() - start) * portTICK_PERIOD_MS) > timeout_ms) return 0;
            vTaskDelay(pdMS_TO_TICKS(1)); continue;
        }
        int take = n - off; if ((uint32_t)take > space) take = (int)space;
        for (int i = 0; i < take; i++) s_buf[(wr + (uint32_t)i) % s_cap] = data[off + i];
        __atomic_store_n(&s_wr, wr + (uint32_t)take, __ATOMIC_RELEASE);
        off += take;
    }
    return off;
}

int pcm_ring_read(int16_t *out, int max, int timeout_ms) {
    TickType_t start = xTaskGetTickCount();
    for (;;) {
        uint32_t wr = __atomic_load_n(&s_wr, __ATOMIC_ACQUIRE);
        uint32_t rd = __atomic_load_n(&s_rd, __ATOMIC_RELAXED);
        uint32_t avail = wr - rd;
        if (avail > 0) {
            int take = (int)avail; if (take > max) take = max;
            for (int i = 0; i < take; i++) out[i] = s_buf[(rd + (uint32_t)i) % s_cap];
            __atomic_store_n(&s_rd, rd + (uint32_t)take, __ATOMIC_RELEASE);
            return take;
        }
        if ((int)((xTaskGetTickCount() - start) * portTICK_PERIOD_MS) >= timeout_ms) return 0;
        vTaskDelay(pdMS_TO_TICKS(1));
    }
}
