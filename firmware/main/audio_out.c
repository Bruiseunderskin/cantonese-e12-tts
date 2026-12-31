/* Core 1 I2S playback task: drains PCM ring, applies volume/fade, logs underruns. */
#include "audio_out.h"
#include <string.h>
#include "config.h"
#include "driver/i2s_std.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "log_ring.h"
#include "pcm_ring.h"

static i2s_chan_handle_t s_tx;
static SemaphoreHandle_t s_mtx;
static volatile bool s_active, s_end, s_stop, s_begun, s_failed;
static volatile uint32_t s_req_id;
static volatile int64_t s_t_req, s_t_first_write;
static volatile uint32_t s_played, s_total, s_underruns;
static volatile int s_volume = CFG_VOLUME_DEFAULT;
static TaskHandle_t s_task;
static bool s_init;

static esp_err_t i2s_setup(void) {
    i2s_chan_config_t cc = {.id = I2S_NUM_AUTO, .role = I2S_ROLE_MASTER, .dma_desc_num = CFG_DMA_DESC,
        .dma_frame_num = CFG_DMA_FRAME, .auto_clear = true, .auto_clear_before_cb = false, .allow_pd = false, .intr_priority = 3};
    esp_err_t err = i2s_new_channel(&cc, &s_tx, NULL);
    if (err != ESP_OK) return err;
    i2s_std_clk_config_t clk = I2S_STD_CLK_DEFAULT_CONFIG(CFG_SAMPLE_RATE);
    i2s_std_slot_config_t slot = I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_MONO);
    i2s_std_gpio_config_t gpio = {.mclk = I2S_GPIO_UNUSED, .bclk = CFG_I2S_BCLK, .ws = CFG_I2S_LRC,
        .dout = CFG_I2S_DOUT, .din = I2S_GPIO_UNUSED};
    i2s_std_config_t cfg = {.clk_cfg = clk, .slot_cfg = slot, .gpio_cfg = gpio};
    err = i2s_channel_init_std_mode(s_tx, &cfg);
    if (err == ESP_OK) err = i2s_channel_enable(s_tx);
    return err;
}

static void audio_task(void *arg) {
    (void)arg;
    int16_t raw[CFG_DMA_FRAME], out[CFG_DMA_FRAME];
    uint32_t last_underrun_log = 0;
    for (;;) {
        if (!__atomic_load_n(&s_active, __ATOMIC_ACQUIRE)) { vTaskDelay(pdMS_TO_TICKS(5)); continue; }
        int n = pcm_ring_read(raw, CFG_DMA_FRAME, 10);
        if (__atomic_load_n(&s_stop, __ATOMIC_ACQUIRE)) {
            __atomic_store_n(&s_active, false, __ATOMIC_RELEASE);
            continue;
        }
        if (n == 0) {
            if (__atomic_load_n(&s_end, __ATOMIC_ACQUIRE) && pcm_ring_level() == 0) {
                vTaskDelay(pdMS_TO_TICKS(60)); /* DMA tail */
                uint32_t done = (uint32_t)(esp_timer_get_time() - s_t_req);
                uint32_t fu = s_t_first_write ? (uint32_t)(s_t_first_write - s_t_req) : 0;
                log_emit("[I2S]", LOG_INFO, "done id=%lu first_audio_us=%u playback_us=%u played=%lu underruns=%lu",
                         (unsigned long)s_req_id, (unsigned)fu, (unsigned)done, (unsigned long)s_played, (unsigned long)s_underruns);
                __atomic_store_n(&s_active, false, __ATOMIC_RELEASE);
                __atomic_store_n(&s_end, false, __ATOMIC_RELEASE);
                continue;
            }
            if (!__atomic_load_n(&s_end, __ATOMIC_ACQUIRE) && s_t_first_write != 0) {
                __atomic_add_fetch(&s_underruns, 1, __ATOMIC_RELAXED);
                uint32_t ms = (uint32_t)(esp_timer_get_time() / 1000);
                if (ms - last_underrun_log > 200) {
                    last_underrun_log = ms;
                    log_emit("[I2S]", LOG_WARN, "underrun total=%lu ring=%lu", (unsigned long)s_underruns, (unsigned long)pcm_ring_level());
                }
            }
            continue;
        }
        uint32_t total = __atomic_load_n(&s_total, __ATOMIC_ACQUIRE);
        bool end = __atomic_load_n(&s_end, __ATOMIC_ACQUIRE);
        int32_t vol = s_volume;
        for (int i = 0; i < n; i++) {
            int64_t idx = (int64_t)s_played + i;
            int64_t gain = (int64_t)vol * 32768 / 100;
            if (idx < CFG_FADE_SAMPLES) gain = gain * idx / CFG_FADE_SAMPLES;
            if (end && total > CFG_FADE_SAMPLES && idx >= (int64_t)total - CFG_FADE_SAMPLES) {
                int64_t rem = (int64_t)total - idx;
                if (rem < 0) rem = 0;
                gain = gain * rem / CFG_FADE_SAMPLES;
            }
            int32_t v = ((int32_t)raw[i] * gain) >> 15;
            if (v > 32767) v = 32767; else if (v < -32768) v = -32768;
            out[i] = (int16_t)v;
        }
        if (s_mtx) xSemaphoreTake(s_mtx, portMAX_DELAY);
        if (!__atomic_load_n(&s_stop, __ATOMIC_ACQUIRE) && s_tx) {
            if (s_t_first_write == 0) s_t_first_write = esp_timer_get_time();
            size_t written = 0;
            esp_err_t err = i2s_channel_write(s_tx, out, (size_t)n * sizeof(int16_t), &written, 100);
            if (err != ESP_OK || written != (size_t)n * 2) log_emit("[I2S]", LOG_ERROR, "write failed %s", esp_err_to_name(err));
        }
        if (s_mtx) xSemaphoreGive(s_mtx);
        s_played += (uint32_t)n;
    }
}

bool audio_out_init(void) {
    if (s_init) return true;
    if (!pcm_ring_init()) return false;
    s_mtx = xSemaphoreCreateMutex();
    esp_err_t err = i2s_setup();
    if (err != ESP_OK) { log_emit("[ERROR]", LOG_ERROR, "i2s init failed %s", esp_err_to_name(err)); return false; }
    s_init = true;
    log_emit("[I2S]", LOG_INFO, "init bclk=%d ws=%d dout=%d rate=%d bits=16 mono=1 dma=%dx%d volume=%d",
             CFG_I2S_BCLK, CFG_I2S_LRC, CFG_I2S_DOUT, CFG_SAMPLE_RATE, CFG_DMA_DESC, CFG_DMA_FRAME, s_volume);
    xTaskCreatePinnedToCore(audio_task, "i2s_out", CFG_I2S_STACK, NULL, CFG_I2S_PRIO, &s_task, CFG_TTS_CORE);
    return true;
}

void audio_out_set_volume(int pct) { if (pct < 0) pct = 0; if (pct > 100) pct = 100; s_volume = pct; }
int audio_out_get_volume(void) { return s_volume; }
void audio_out_begin(uint32_t req_id) {
    pcm_ring_clear();
    s_req_id = req_id; s_t_req = esp_timer_get_time(); s_t_first_write = 0;
    s_played = 0; s_total = 0; s_underruns = 0; s_stop = false; s_end = false; s_begun = true;
    __atomic_store_n(&s_failed, false, __ATOMIC_RELEASE);
    __atomic_store_n(&s_active, true, __ATOMIC_RELEASE);
}
void audio_out_end_stream(void) { __atomic_store_n(&s_end, true, __ATOMIC_RELEASE); }
void audio_out_note_pcm(uint32_t n) { __atomic_add_fetch(&s_total, n, __ATOMIC_RELAXED); }
void audio_out_fail(void) {
    __atomic_store_n(&s_stop, true, __ATOMIC_RELEASE);
    __atomic_store_n(&s_failed, true, __ATOMIC_RELEASE);
    __atomic_store_n(&s_active, false, __ATOMIC_RELEASE);
    __atomic_store_n(&s_end, false, __ATOMIC_RELEASE);
    pcm_ring_clear();
}
void audio_out_stop(void) {
    __atomic_store_n(&s_stop, true, __ATOMIC_RELEASE);
    pcm_ring_clear();
    if (s_mtx) xSemaphoreTake(s_mtx, portMAX_DELAY);
    if (s_tx) { i2s_channel_disable(s_tx); i2s_channel_enable(s_tx); }
    if (s_mtx) xSemaphoreGive(s_mtx);
    __atomic_store_n(&s_failed, false, __ATOMIC_RELEASE);
    __atomic_store_n(&s_active, false, __ATOMIC_RELEASE);
    __atomic_store_n(&s_end, false, __ATOMIC_RELEASE);
}
bool audio_out_is_idle(void) { return !__atomic_load_n(&s_active, __ATOMIC_ACQUIRE) && pcm_ring_level() == 0; }
bool audio_out_request_done(void) {
    return s_begun && !__atomic_load_n(&s_active, __ATOMIC_ACQUIRE) &&
           !__atomic_load_n(&s_failed, __ATOMIC_ACQUIRE);
}
bool audio_out_request_failed(void) { return __atomic_load_n(&s_failed, __ATOMIC_ACQUIRE); }
void audio_out_snapshot(uint32_t *played, uint32_t *underruns, uint32_t *first_us, uint32_t *done) {
    if (played) *played = s_played;
    if (underruns) *underruns = s_underruns;
    if (first_us) *first_us = s_t_first_write ? (uint32_t)(s_t_first_write - s_t_req) : 0;
    if (done) *done = s_t_req ? (uint32_t)(esp_timer_get_time() - s_t_req) : 0;
}
