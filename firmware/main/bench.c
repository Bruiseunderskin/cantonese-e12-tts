/* M5 on-device benchmark: 5 fixed sentences x 5 runs, null PCM sink, on-device G2P. */
#include "bench.h"
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "config.h"
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "g2p.h"
#include "log_ring.h"
#include "model_partition.h"
#include "snt_arch.h"
#include "snt_nano.h"
#include "snt_port.h"
#include "tts.h"

#if SANOTTS_S3_SIMD
extern int64_t g_snt_macs_simd, g_snt_macs_scalar;
void snt_res_reset(void);
#endif
static const char *TAG = "[BENCH]";
static const char *TAG_ERR = "[ERROR]";
#define SEED 13151026165292221292ULL
static const char *SENTENCES[5] = {
    "你好",
    "今日天氣好好，我哋去飲茶。",
    "港交所想學人哋倫交所。",
    "我而家測試緊 ESP32-S3 上面嘅廣東話語音合成速度。",
    "今日係十二月三十號，我想試下喺呢部機上面跑廣東話語音合成，睇下速度夠唔夠快，可唔可以順暢咁講完一段長啲嘅說話，等我知道實際表現同埋仲有咩地方要改善，然後再決定下一步應該點樣做會好啲。",
};
static volatile bool s_running, s_has_result, s_cancel;
static TaskHandle_t s_task;

typedef struct { volatile bool *cancel; int seen; int64_t t_first; long count; double sq; } sink_t;
static int null_cb(const float *pcm, int n, void *user) {
    sink_t *s = user;
    if (n <= 0) return 0;
    if (s->cancel && __atomic_load_n(s->cancel, __ATOMIC_ACQUIRE)) return 1;
    if (!s->seen) { s->seen = 1; s->t_first = esp_timer_get_time(); }
    s->count += n;
    for (int i = 0; i < n; i++) s->sq += (double)pcm[i] * pcm[i];
    return 0;
}
static int cmp_double(const void *a, const void *b) { double x = *(const double *)a, y = *(const double *)b; return x < y ? -1 : (x > y ? 1 : 0); }
static double median(double *v, int n) { qsort(v, (size_t)n, sizeof(double), cmp_double); return v[n / 2]; }

static void bench_task(void *arg) {
    (void)arg;
    s_running = true; s_has_result = false; s_cancel = false;
    log_emit(TAG, LOG_INFO, "start sentences=5 runs=%d wifi_api_on=1", CFG_BENCH_RUNS);
    for (int si = 0; si < 5 && !s_cancel; si++) {
        const char *text = SENTENCES[si];
        double g2p_us[CFG_BENCH_RUNS], synth_us[CFG_BENCH_RUNS], rtfv[CFG_BENCH_RUNS], first_us[CFG_BENCH_RUNS], audio_s[CFG_BENCH_RUNS];
        int ok = 0, tokens = 0, unknown = 0; uint32_t max_peak = 0;
        for (int run = 0; run < CFG_BENCH_RUNS && !s_cancel; run++) {
            g2p_result_t *r = g2p_result_alloc();
            if (!r) { log_emit(TAG_ERR, LOG_ERROR, "bench g2p alloc failed"); break; }
            int64_t tg = esp_timer_get_time();
            int gerr = g2p_tokenize(text, r);
            int64_t g_us = esp_timer_get_time() - tg;
            if (gerr != 0) { log_emit(TAG_ERR, LOG_ERROR, "bench g2p failed: %s", r->errmsg); g2p_result_free(r); break; }
            tokens = r->n_ids; unknown = r->unknown_total;
            snt_nano_config cfg; memset(&cfg, 0, sizeof(cfg));
            cfg.front_blob = model_front_blob(); cfg.dec_blob = model_dec_blob();
            cfg.arena = (void *)tts_arena_ptr(); cfg.arena_size = tts_arena_size();
            cfg.dur_override = NULL; cfg.noise_seed = SEED;
#if SANOTTS_S3_SIMD
            snt_res_reset();
#endif
            sink_t sink = {.cancel = &s_cancel};
            snt_nano_stats st; memset(&st, 0, sizeof(st));
            int64_t t0 = esp_timer_get_time();
            int rc = snt_nano_synthesize(&cfg, r->ids, r->n_ids, null_cb, &sink, &st);
            int64_t wall = esp_timer_get_time() - t0;
            int n_ids = r->n_ids; int unk = r->unknown_total;
            g2p_result_free(r);
            if (rc != 0) { log_emit(TAG_ERR, LOG_ERROR, "bench synth failed rc=%d", rc); break; }
            if (st.arena_peak > max_peak) max_peak = st.arena_peak;
            double as = (double)st.samples / (double)CFG_SAMPLE_RATE;
            double rtf = as > 0 ? ((double)wall / 1e6) / as : 0.0;
            double fp = sink.t_first ? (double)(sink.t_first - t0) / 1000.0 : -1.0;
            g2p_us[ok] = (double)g_us; synth_us[ok] = (double)wall; rtfv[ok] = rtf; first_us[ok] = fp; audio_s[ok] = as; ok++;
            log_emit(TAG, LOG_INFO, "run s=%d r=%d tokens=%d unknown=%d g2p_us=%lld synth_us=%lld audio_s=%.4f rtf=%.4f first_ms=%.1f simd=%lld scalar=%lld",
                     si + 1, run, n_ids, unk, (long long)g_us, (long long)wall, as, rtf, fp,
                     (long long)g_snt_macs_simd, (long long)g_snt_macs_scalar);
            vTaskDelay(pdMS_TO_TICKS(5));
        }
        if (ok > 0) {
            double rtf_med = median(rtfv, ok), synth_med = median(synth_us, ok), g2p_med = median(g2p_us, ok), first_med = median(first_us, ok), audio_med = median(audio_s, ok);
            // recompute min/max after median sort
            double rmin = rtfv[0], rmax = rtfv[ok - 1];
            log_emit(TAG, LOG_INFO, "summary s=%d n=%d tokens=%d unknown=%d audio_s_med=%.4f g2p_us_med=%.0f synth_us_med=%.0f rtf_med=%.4f rtf_min=%.4f rtf_max=%.4f first_ms_med=%.1f",
                     si + 1, ok, tokens, unknown, audio_med, g2p_med, synth_med, rtf_med, rmin, rmax, first_med);
            log_emit(TAG, LOG_INFO, "mem s=%d heap_free=%u heap_min=%u psram_free=%u arena_peak=%u",
                     si + 1, (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
                     (unsigned)heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
                     (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM), (unsigned)max_peak);
        }
    }
    s_running = false; s_has_result = !s_cancel;
    log_emit(TAG, LOG_INFO, "done canceled=%d", s_cancel ? 1 : 0);
    s_task = NULL;
    vTaskDelete(NULL);
}
bool bench_start(void) {
    if (s_running) return false;
    s_cancel = false;
    BaseType_t ok = xTaskCreatePinnedToCore(bench_task, "bench", CFG_BENCH_STACK, NULL, CFG_BENCH_PRIO, &s_task, CFG_TTS_CORE);
    if (ok != pdPASS) log_emit(TAG_ERR, LOG_ERROR, "task create failed stack=%d heap_free=%u heap_largest=%u", CFG_BENCH_STACK,
                               (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
                               (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT));
    return ok == pdPASS;
}
bool bench_is_running(void) { return s_running; }
bool bench_has_result(void) { return s_has_result; }
void bench_cancel(void) { if (s_running) s_cancel = true; }
void bench_reset_stats(void) { s_has_result = false; }
