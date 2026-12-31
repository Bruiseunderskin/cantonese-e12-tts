/* Stage 3 M0 kill test 3: dummy STT arena / weight allocation in the live TTS app.
 * Diagnostic only; buffers are freed before return and no audio is captured. */
#include "m0_stt_probe.h"
#include <stdint.h>
#include <stdio.h>
#include "config.h"
#include "driver/i2s_std.h"
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "snt_port.h"

extern int64_t g_snt_macs_simd;
extern int64_t g_snt_macs_scalar;

void m0_mic_probe_run(void) {
    i2s_chan_handle_t rx = NULL;
    i2s_chan_config_t cc = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_AUTO, I2S_ROLE_MASTER);
    cc.dma_desc_num = 2; cc.dma_frame_num = 120; cc.auto_clear = true;
    esp_err_t err = i2s_new_channel(&cc, NULL, &rx);
    if (err != ESP_OK) {
        printf("[MICPROBE] i2s_new_channel failed: %s\n", esp_err_to_name(err));
        fflush(stdout); return;
    }
    i2s_std_clk_config_t clk = I2S_STD_CLK_DEFAULT_CONFIG(16000);
    i2s_std_slot_config_t slot = I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_32BIT, I2S_SLOT_MODE_STEREO);
    i2s_std_gpio_config_t gpio = {
        .mclk = I2S_GPIO_UNUSED, .bclk = CFG_MIC_SCK, .ws = CFG_MIC_WS,
        .dout = I2S_GPIO_UNUSED, .din = CFG_MIC_SD,
    };
    i2s_std_config_t cfg = {.clk_cfg = clk, .slot_cfg = slot, .gpio_cfg = gpio};
    err = i2s_channel_init_std_mode(rx, &cfg);
    if (err == ESP_OK) err = i2s_channel_enable(rx);
    if (err != ESP_OK) {
        printf("[MICPROBE] init failed: %s (ws=%d sck=%d sd=%d)\n", esp_err_to_name(err),
               CFG_MIC_WS, CFG_MIC_SCK, CFG_MIC_SD);
        fflush(stdout); i2s_del_channel(rx); return;
    }
    int32_t buf[512];
    int64_t sum[2] = {0, 0}, sum_sq[2] = {0, 0};
    int32_t peak[2] = {0, 0}; uint32_t n[2] = {0, 0}; int read_fail = 0;
    for (int k = 0; k < 80; k++) {
        size_t got = 0;
        err = i2s_channel_read(rx, buf, sizeof(buf), &got, 100);
        if (err != ESP_OK) { read_fail++; continue; }
        int count = (int)(got / sizeof(int32_t));
        for (int i = 0; i + 1 < count; i += 2) {
            for (int ch = 0; ch < 2; ch++) {
                int32_t v = buf[i + ch] >> 16; /* INMP441 24-bit in 32-bit slot; use high 16 bits */
                int32_t av = v < 0 ? -v : v;
                if (av > peak[ch]) peak[ch] = av;
                sum[ch] += v;
                sum_sq[ch] += (int64_t)v * v;
                n[ch]++;
            }
        }
    }
    int64_t mean[2], rms[2];
    for (int ch = 0; ch < 2; ch++) {
        mean[ch] = n[ch] ? sum[ch] / (int64_t)n[ch] : 0;
        rms[ch] = n[ch] ? (int64_t)__builtin_sqrt((double)sum_sq[ch] / (double)n[ch]) : 0;
    }
    printf("[MICPROBE] ws=%d sck=%d sd=%d rate=16000 bits=32 stereo=1 L: samples=%lu mean=%lld rms=%lld peak=%ld R: samples=%lu mean=%lld rms=%lld peak=%ld read_fail=%d\n",
           CFG_MIC_WS, CFG_MIC_SCK, CFG_MIC_SD,
           (unsigned long)n[0], (long long)mean[0], (long long)rms[0], (long)peak[0],
           (unsigned long)n[1], (long long)mean[1], (long long)rms[1], (long)peak[1], read_fail);
    fflush(stdout);
    i2s_channel_disable(rx);
    i2s_del_channel(rx);
}

static void touch_pages(volatile uint8_t *p, size_t bytes) {
    for (size_t i = 0; i < bytes; i += 4096) p[i] = (uint8_t)(i >> 12);
}

static void kernel_proxy(const char *label, int32_t *out, int8_t *act, int8_t *w,
                         int rows, int len) {
    int64_t simd0 = g_snt_macs_simd, scalar0 = g_snt_macs_scalar;
    const int warm = 8;
    for (int i = 0; i < warm; i++) snt_matvec_s8(act, w, out, rows, len);
    int64_t t0 = esp_timer_get_time();
    int iters = 2000;
    for (int i = 0; i < iters; i++) {
        snt_matvec_s8(act, w, out, rows, len);
        act[(i + 1) & (len - 1)] ^= (int8_t)(i & 7);
    }
    int64_t dt = esp_timer_get_time() - t0;
    if (dt < 20000) {
        iters = (int)(200000LL * iters / (dt > 0 ? dt : 1));
        if (iters < 2000) iters = 2000;
        if (iters > 200000) iters = 200000;
        t0 = esp_timer_get_time();
        for (int i = 0; i < iters; i++) {
            snt_matvec_s8(act, w, out, rows, len);
            act[(i + 1) & (len - 1)] ^= (int8_t)(i & 7);
        }
        dt = esp_timer_get_time() - t0;
    }
    int64_t macs = (int64_t)rows * len * (iters + warm);
    printf("[STTPROBE] kernel path=%s rows=%d len=%d iters=%d us=%lld macs=%lld macs_s=%lld simd_delta=%lld scalar_delta=%lld\n",
           label, rows, len, iters, (long long)dt, (long long)macs,
           (long long)(dt > 0 ? macs * 1000000LL / dt : 0),
           (long long)(g_snt_macs_simd - simd0), (long long)(g_snt_macs_scalar - scalar0));
    fflush(stdout);
}

static void kernel_bench(void) {
    const int rows = 32, len = 256;
    int8_t *act = heap_caps_aligned_alloc(16, (size_t)len, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    int32_t *out = heap_caps_aligned_alloc(16, (size_t)rows * sizeof(int32_t), MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    int8_t *w_sram = heap_caps_aligned_alloc(16, (size_t)rows * len + 16, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    int8_t *w_psram = heap_caps_aligned_alloc(16, (size_t)rows * len + 16, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (act) for (int i = 0; i < len; i++) act[i] = (int8_t)((i % 7) - 3);
    if (out) for (int i = 0; i < rows; i++) out[i] = 0;
    if (w_sram) for (int i = 0; i < rows * len; i++) w_sram[i] = (int8_t)((i % 5) - 2);
    if (w_psram) for (int i = 0; i < rows * len; i++) w_psram[i] = (int8_t)((i % 5) - 2);
    if (act && out && w_sram) kernel_proxy("sram_pie", out, act, w_sram, rows, len);
    else printf("[STTPROBE] kernel path=sram_pie alloc=fail\n");
    if (act && out && w_psram) kernel_proxy("psram_scalar", out, act, w_psram, rows, len);
    else printf("[STTPROBE] kernel path=psram_scalar alloc=fail\n");
    if (w_psram) heap_caps_free(w_psram);
    if (w_sram) heap_caps_free(w_sram);
    if (out) heap_caps_free(out);
    if (act) heap_caps_free(act);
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
    kernel_bench();
    printf("[STTPROBE] done heap_free=%u heap_min=%u psram_free=%u\n",
           (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
           (unsigned)heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
           (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
    fflush(stdout);
}
