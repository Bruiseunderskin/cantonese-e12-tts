/* Stage 3 mic capture: INMP441 I2S RX on CFG_MIC_WS/SCK/SD, 16 kHz 32-bit slot,
 * high 16 bits -> mono int16 PSRAM ring. Half-duplex is enforced by stt.c. */
#include "audio_in.h"
#include <string.h>
#include "config.h"
#include "driver/i2s_std.h"
#include "esp_heap_caps.h"
#include "freertos/FreeRTOS.h"
#include "freertos/idf_additions.h"
#include "freertos/task.h"
#include "log_ring.h"

static const char *TAG = "[STT]";
static const char *TAG_ERR = "[ERROR]";
static i2s_chan_handle_t s_rx;
static int16_t *s_ring;
static volatile uint32_t s_wr, s_rd, s_overruns, s_total;
static volatile bool s_running;
static TaskHandle_t s_task;
static bool s_inited;
static float s_hpf_x1, s_hpf_y1;
static const float MIC_HPF_R = 0.9764f; /* ~60 Hz one-pole high-pass at 16 kHz; removes INMP441 DC */

static void mic_task(void *arg) {
    (void)arg;
    int32_t raw[240];
    for (;;) {
        if (!__atomic_load_n(&s_running, __ATOMIC_ACQUIRE)) {
            vTaskDelay(pdMS_TO_TICKS(10));
            continue;
        }
        size_t got = 0;
        esp_err_t err = i2s_channel_read(s_rx, raw, sizeof(raw), &got, 100);
        if (err != ESP_OK) {
            if (err != ESP_ERR_TIMEOUT) log_emit(TAG_ERR, LOG_WARN, "mic read err=%s", esp_err_to_name(err));
            continue;
        }
        int n = (int)(got / sizeof(int32_t));
        uint32_t rd = __atomic_load_n(&s_rd, __ATOMIC_ACQUIRE);
        uint32_t wr = __atomic_load_n(&s_wr, __ATOMIC_RELAXED);
        for (int i = 0; i < n; i++) {
            if (wr - rd >= AUDIO_IN_RING_SAMPLES) {
                __atomic_add_fetch(&s_overruns, 1, __ATOMIC_RELAXED);
                break;
            }
            float x = (float)(raw[i] >> 16); /* INMP441 24-bit left-aligned in 32-bit slot */
            float y = x - s_hpf_x1 + MIC_HPF_R * s_hpf_y1;
            s_hpf_x1 = x;
            s_hpf_y1 = y;
            int32_t v = (int32_t)y;
            if (v > 32767) v = 32767; else if (v < -32768) v = -32768;
            s_ring[wr % AUDIO_IN_RING_SAMPLES] = (int16_t)v;
            wr++;
            __atomic_add_fetch(&s_total, 1, __ATOMIC_RELAXED);
        }
        __atomic_store_n(&s_wr, wr, __ATOMIC_RELEASE);
    }
}

static bool i2s_rx_setup(void) {
    i2s_chan_config_t cc = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_AUTO, I2S_ROLE_MASTER);
    cc.dma_desc_num = 4; cc.dma_frame_num = 240; cc.auto_clear = true;
    esp_err_t err = i2s_new_channel(&cc, NULL, &s_rx);
    if (err != ESP_OK) { log_emit(TAG_ERR, LOG_ERROR, "mic i2s_new_channel %s", esp_err_to_name(err)); return false; }
    i2s_std_clk_config_t clk = I2S_STD_CLK_DEFAULT_CONFIG(16000);
    i2s_std_slot_config_t slot = I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_32BIT, I2S_SLOT_MODE_MONO);
    i2s_std_gpio_config_t gpio = {
        .mclk = I2S_GPIO_UNUSED, .bclk = CFG_MIC_SCK, .ws = CFG_MIC_WS,
        .dout = I2S_GPIO_UNUSED, .din = CFG_MIC_SD,
    };
    i2s_std_config_t cfg = {.clk_cfg = clk, .slot_cfg = slot, .gpio_cfg = gpio};
    err = i2s_channel_init_std_mode(s_rx, &cfg);
    if (err != ESP_OK) { log_emit(TAG_ERR, LOG_ERROR, "mic i2s init %s", esp_err_to_name(err)); i2s_del_channel(s_rx); s_rx = NULL; return false; }
    return true;
}

bool audio_in_init(void) {
    if (s_inited) return true;
    s_ring = heap_caps_aligned_alloc(16, AUDIO_IN_RING_SAMPLES * sizeof(int16_t),
                                     MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!s_ring) { log_emit(TAG_ERR, LOG_ERROR, "mic ring alloc failed"); return false; }
    if (!i2s_rx_setup()) { heap_caps_free(s_ring); s_ring = NULL; return false; }
    if (xTaskCreatePinnedToCoreWithCaps(mic_task, "mic_in", 3072, NULL, 5, &s_task,
                                        CFG_CONTROL_CORE, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT) != pdPASS) {
        log_emit(TAG_ERR, LOG_ERROR, "mic task create failed");
        i2s_del_channel(s_rx); s_rx = NULL;
        heap_caps_free(s_ring); s_ring = NULL;
        return false;
    }
    s_inited = true;
    log_emit(TAG, LOG_INFO, "mic init ws=%d sck=%d sd=%d rate=16000 ring=%u bytes=%u (off until listen)",
             CFG_MIC_WS, CFG_MIC_SCK, CFG_MIC_SD, (unsigned)AUDIO_IN_RING_SAMPLES,
             (unsigned)(AUDIO_IN_RING_SAMPLES * sizeof(int16_t)));
    return true;
}

bool audio_in_start(void) {
    if (!s_inited || !s_rx) return false;
    if (s_running) return true;
    __atomic_store_n(&s_wr, 0, __ATOMIC_RELEASE);
    __atomic_store_n(&s_rd, 0, __ATOMIC_RELEASE);
    s_overruns = 0; s_total = 0;
    s_hpf_x1 = 0.0f; s_hpf_y1 = 0.0f;
    esp_err_t err = i2s_channel_enable(s_rx);
    if (err != ESP_OK) { log_emit(TAG_ERR, LOG_ERROR, "mic enable %s", esp_err_to_name(err)); return false; }
    __atomic_store_n(&s_running, true, __ATOMIC_RELEASE);
    log_emit(TAG, LOG_INFO, "mic on (explicit listen; raw audio stays on device)");
    return true;
}

void audio_in_stop(void) {
    if (!s_inited) return;
    if (!__atomic_load_n(&s_running, __ATOMIC_ACQUIRE)) return;
    __atomic_store_n(&s_running, false, __ATOMIC_RELEASE);
    vTaskDelay(pdMS_TO_TICKS(15));
    if (s_rx) i2s_channel_disable(s_rx);
    if (s_ring) memset(s_ring, 0, AUDIO_IN_RING_SAMPLES * sizeof(int16_t));
    __atomic_store_n(&s_wr, 0, __ATOMIC_RELEASE);
    __atomic_store_n(&s_rd, 0, __ATOMIC_RELEASE);
    log_emit(TAG, LOG_INFO, "mic off (ring cleared)");
}

bool audio_in_is_running(void) { return __atomic_load_n(&s_running, __ATOMIC_ACQUIRE); }
uint32_t audio_in_level(void) { return __atomic_load_n(&s_wr, __ATOMIC_ACQUIRE) - __atomic_load_n(&s_rd, __ATOMIC_ACQUIRE); }
uint32_t audio_in_overruns(void) { return s_overruns; }
size_t audio_in_bytes(void) { return (size_t)AUDIO_IN_RING_SAMPLES * sizeof(int16_t); }

int audio_in_read(int16_t *out, int max, int timeout_ms) {
    if (!s_ring || max <= 0) return 0;
    TickType_t start = xTaskGetTickCount();
    for (;;) {
        uint32_t wr = __atomic_load_n(&s_wr, __ATOMIC_ACQUIRE);
        uint32_t rd = __atomic_load_n(&s_rd, __ATOMIC_RELAXED);
        uint32_t avail = wr - rd;
        if (avail > 0) {
            int take = (int)avail; if (take > max) take = max;
            for (int i = 0; i < take; i++) out[i] = s_ring[(rd + (uint32_t)i) % AUDIO_IN_RING_SAMPLES];
            __atomic_store_n(&s_rd, rd + (uint32_t)take, __ATOMIC_RELEASE);
            return take;
        }
        if ((int)((xTaskGetTickCount() - start) * portTICK_PERIOD_MS) >= timeout_ms) return 0;
        vTaskDelay(pdMS_TO_TICKS(2));
    }
}
