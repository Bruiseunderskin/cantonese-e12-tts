/* Stage 2 M0 bench: golden row 0, non-PROF absolute RTF + separate PROF build. */
#include "m0_bench.h"

#include <inttypes.h>
#include <math.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>

#include "driver/i2s_std.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "snt_arch.h"
#include "snt_nano.h"
#include "snt_port.h"
#include "sanotts_golden.h"
#include "wifi_m0.h"

#if SANOTTS_S3_SIMD
extern int64_t g_snt_macs_simd, g_snt_macs_scalar, g_snt_calls_simd, g_snt_calls_scalar;
void snt_res_reset(void);
#endif

#if M0_BUILD_PROF
void snt_nano_prof_set(int on);
void snt_nano_prof_reset(void);
void snt_nano_prof_report(int frames, double audio_seconds);
#endif

static const char *TAG_MEM = "[MEM]";
static const char *TAG_TTS = "[TTS]";
static const char *TAG_I2S = "[I2S]";
static const char *TAG_BENCH = "[BENCH]";
static const char *TAG_ERR = "[ERROR]";

#define M0_I2S_BCLK GPIO_NUM_15
#define M0_I2S_WS GPIO_NUM_16
#define M0_I2S_DOUT GPIO_NUM_7
#define M0_DMA_DESC_NUM 6
#define M0_DMA_FRAME_NUM 240
#define M0_ARENA_RESERVE 16000u
#define M0_VOLUME_PERMILLE 750 /* 0.75, same as Stage 1 */
#define M0_WARMUP_RUNS 1
#define M0_MEASURED_RUNS 5

typedef struct {
    size_t internal_free;
    size_t internal_largest;
    size_t internal_min_free;
    size_t psram_free;
    size_t psram_largest;
} heap_snap_t;

typedef struct {
    int rc;
    int tokens;
    int frames;
    int samples;
    double audio_s;
    int64_t wall_us;
    int64_t internal_us;
    double compute_rtf;
    size_t arena_bytes;
    size_t arena_peak;
    int arena_internal;
    int64_t macs_simd;
    int64_t macs_scalar;
    double corr;
    double rms_ratio;
    double rms;
    int64_t request_to_first_pcm_us;
    int64_t request_to_first_i2s_start_us;
    int64_t request_to_first_i2s_end_us;
    heap_snap_t before;
    heap_snap_t at_peak;
    heap_snap_t after;
} synth_result_t;

typedef struct {
    const float *ref;
    int ref_n;
    int ref_pos;
    double sa, sb, saa, sbb, sab;
    long count;
    i2s_chan_handle_t i2s;
    float volume;
    int64_t t_request_us;
    int64_t t_first_pcm_us;
    int64_t t_first_i2s_start_us;
    int64_t t_first_i2s_end_us;
    bool i2s_error;
} pcm_sink_t;

static i2s_chan_handle_t s_i2s_tx;
static void *s_arena;
static size_t s_arena_bytes;

static heap_snap_t read_heap(void) {
    heap_snap_t h;
    h.internal_free = heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    h.internal_largest = heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    h.internal_min_free = heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    h.psram_free = heap_caps_get_free_size(MALLOC_CAP_SPIRAM);
    h.psram_largest = heap_caps_get_largest_free_block(MALLOC_CAP_SPIRAM);
    return h;
}

esp_err_t m0_i2s_init(void) {
    if (s_i2s_tx != NULL) {
        return ESP_OK;
    }
    i2s_chan_handle_t tx = NULL;
    i2s_chan_config_t chan_cfg = {
        .id = I2S_NUM_AUTO,
        .role = I2S_ROLE_MASTER,
        .dma_desc_num = M0_DMA_DESC_NUM,
        .dma_frame_num = M0_DMA_FRAME_NUM,
        .auto_clear = true,
        .auto_clear_before_cb = false,
        .allow_pd = false,
        .intr_priority = 3,
    };
    esp_err_t err = i2s_new_channel(&chan_cfg, &tx, NULL);
    if (err != ESP_OK) {
        ESP_LOGE(TAG_ERR, "i2s_new_channel failed: %s", esp_err_to_name(err));
        return err;
    }
    i2s_std_clk_config_t clk_cfg = I2S_STD_CLK_DEFAULT_CONFIG(SANOTTS_SAMPLE_RATE);
    i2s_std_slot_config_t slot_cfg =
        I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_MONO);
    i2s_std_gpio_config_t gpio_cfg = {
        .mclk = I2S_GPIO_UNUSED,
        .bclk = M0_I2S_BCLK,
        .ws = M0_I2S_WS,
        .dout = M0_I2S_DOUT,
        .din = I2S_GPIO_UNUSED,
    };
    i2s_std_config_t std_cfg = {
        .clk_cfg = clk_cfg,
        .slot_cfg = slot_cfg,
        .gpio_cfg = gpio_cfg,
    };
    err = i2s_channel_init_std_mode(tx, &std_cfg);
    if (err != ESP_OK) {
        ESP_LOGE(TAG_ERR, "i2s init failed: %s", esp_err_to_name(err));
        i2s_del_channel(tx);
        return err;
    }
    err = i2s_channel_enable(tx);
    if (err != ESP_OK) {
        ESP_LOGE(TAG_ERR, "i2s enable failed: %s", esp_err_to_name(err));
        i2s_del_channel(tx);
        return err;
    }
    s_i2s_tx = tx;
    ESP_LOGI(TAG_I2S,
             "init bclk=%d ws=%d dout=%d rate=%d bits=16 mono=1 dma_desc=%d dma_frames=%d",
             (int)M0_I2S_BCLK, (int)M0_I2S_WS, (int)M0_I2S_DOUT, SANOTTS_SAMPLE_RATE,
             M0_DMA_DESC_NUM, M0_DMA_FRAME_NUM);
    return ESP_OK;
}

void m0_i2s_deinit(void) {
    if (s_i2s_tx == NULL) {
        return;
    }
    esp_err_t err = i2s_channel_disable(s_i2s_tx);
    if (err != ESP_OK) {
        ESP_LOGW(TAG_I2S, "disable failed: %s", esp_err_to_name(err));
    }
    i2s_del_channel(s_i2s_tx);
    s_i2s_tx = NULL;
}

static int pcm_callback(const float *pcm, int n, void *user) {
    pcm_sink_t *s = (pcm_sink_t *)user;
    if (n <= 0) {
        return 0;
    }
    const int64_t now = esp_timer_get_time();
    if (s->t_first_pcm_us == 0) {
        s->t_first_pcm_us = now;
    }
    s->count += n;
    if (s->ref != NULL) {
        for (int i = 0; i < n && s->ref_pos < s->ref_n; i++, s->ref_pos++) {
            const double a = pcm[i];
            const double b = s->ref[s->ref_pos];
            s->sa += a;
            s->sb += b;
            s->saa += a * a;
            s->sbb += b * b;
            s->sab += a * b;
        }
    } else {
        for (int i = 0; i < n; i++) {
            const double a = pcm[i];
            s->saa += a * a;
        }
    }
    if (s->i2s != NULL) {
        int16_t block[SANOTTS_HOP];
        int off = 0;
        while (off < n) {
            const int chunk = (n - off) < SANOTTS_HOP ? (n - off) : SANOTTS_HOP;
            for (int i = 0; i < chunk; i++) {
                float v = pcm[off + i] * s->volume;
                if (v > 1.0f) {
                    v = 1.0f;
                } else if (v < -1.0f) {
                    v = -1.0f;
                }
                block[i] = (int16_t)(v * 32767.0f);
            }
            if (s->t_first_i2s_start_us == 0) {
                s->t_first_i2s_start_us = esp_timer_get_time();
            }
            size_t written = 0;
            esp_err_t err = i2s_channel_write(s->i2s, block, (size_t)chunk * sizeof(int16_t),
                                              &written, 1000);
            if (s->t_first_i2s_end_us == 0) {
                s->t_first_i2s_end_us = esp_timer_get_time();
            }
            if (err != ESP_OK || written != (size_t)chunk * sizeof(int16_t)) {
                s->i2s_error = true;
                ESP_LOGE(TAG_ERR, "i2s write err=%s written=%u expected=%u", esp_err_to_name(err),
                         (unsigned)written, (unsigned)(chunk * sizeof(int16_t)));
                return 1;
            }
            off += chunk;
        }
    }
    return 0;
}

static void compute_corr(const pcm_sink_t *s, double *corr, double *rms_ratio, double *rms) {
    const double n = (double)s->ref_pos;
    if (n < 2.0) {
        *corr = NAN;
        *rms_ratio = NAN;
        *rms = NAN;
        return;
    }
    const double num = s->sab - s->sa * s->sb / n;
    const double da = s->saa - s->sa * s->sa / n;
    const double db = s->sbb - s->sb * s->sb / n;
    *corr = (da > 0.0 && db > 0.0) ? num / sqrt(da * db) : NAN;
    const double rms_a = sqrt(s->saa / n);
    const double rms_b = sqrt(s->sbb / n);
    *rms = rms_a;
    *rms_ratio = rms_b > 0.0 ? rms_a / rms_b : NAN;
}

static bool arena_pool_alloc(void) {
    if (s_arena != NULL) {
        return true;
    }
    heap_snap_t before = read_heap();
    if (before.internal_largest <= M0_ARENA_RESERVE) {
        ESP_LOGE(TAG_ERR, "arena refused: largest internal block %u <= reserve %u",
                 (unsigned)before.internal_largest, M0_ARENA_RESERVE);
        return false;
    }
    s_arena_bytes = before.internal_largest - M0_ARENA_RESERVE + 16;
    s_arena = heap_caps_aligned_alloc(16, s_arena_bytes, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    if (s_arena == NULL) {
        ESP_LOGE(TAG_ERR, "arena pool alloc %u failed", (unsigned)s_arena_bytes);
        return false;
    }
    const int resident = snt_weights_resident(s_arena) ? 1 : 0;
    heap_snap_t after = read_heap();
    ESP_LOGI(TAG_MEM,
             "arena_pool alloc_bytes=%u internal=%d largest_before=%u free_before=%u "
             "free_after=%u largest_after=%u",
             (unsigned)s_arena_bytes, resident, (unsigned)before.internal_largest,
             (unsigned)before.internal_free, (unsigned)after.internal_free,
             (unsigned)after.internal_largest);
    if (!resident) {
        ESP_LOGE(TAG_ERR, "arena pool is not SIMD-readable internal SRAM");
        return false;
    }
    return true;
}

static void arena_pool_free(void) {
    if (s_arena != NULL) {
        heap_caps_free(s_arena);
        s_arena = NULL;
        s_arena_bytes = 0;
    }
}

static bool synth_once(const model_blob_t *model, bool play_i2s, bool prof, synth_result_t *out) {
    memset(out, 0, sizeof(*out));
    out->tokens = SANOTTS_R00_TOKENS;
    const int64_t t_request = esp_timer_get_time();
    if (!arena_pool_alloc()) {
        out->rc = -100;
        return false;
    }
    out->before = read_heap();
    out->arena_bytes = s_arena_bytes;
    out->arena_internal = snt_weights_resident(s_arena) ? 1 : 0;
    out->at_peak = read_heap();
    if (!out->arena_internal) {
        ESP_LOGE(TAG_ERR, "arena is not SIMD-readable internal SRAM");
    }

    /* I2S DMA buffers are allocated after the arena pool is held. */
    if (play_i2s && s_i2s_tx == NULL) {
        esp_err_t i2s_err = m0_i2s_init();
        if (i2s_err != ESP_OK) {
            ESP_LOGE(TAG_ERR, "i2s init failed: %s", esp_err_to_name(i2s_err));
            out->rc = -102;
            return false;
        }
    }

    pcm_sink_t sink;
    memset(&sink, 0, sizeof(sink));
    sink.ref = SANOTTS_R00_AUDIO;
    sink.ref_n = SANOTTS_R00_SAMPLES;
    sink.volume = (float)M0_VOLUME_PERMILLE / 1000.0f;
    sink.t_request_us = t_request;
    sink.i2s = play_i2s ? s_i2s_tx : NULL;
    if (play_i2s && sink.i2s == NULL) {
        ESP_LOGE(TAG_ERR, "i2s handle not initialized");
        out->rc = -102;
        return false;
    }

    snt_nano_config cfg;
    memset(&cfg, 0, sizeof(cfg));
    cfg.front_blob = model->front;
    cfg.dec_blob = model->dec;
    cfg.arena = s_arena;
    cfg.arena_size = s_arena_bytes;
    cfg.dur_override = SANOTTS_R00_DURS;
    cfg.noise_seed = SANOTTS_R00_SEED;

#if SANOTTS_S3_SIMD
    snt_res_reset();
#endif
#if M0_BUILD_PROF
    snt_nano_prof_set(0);
    if (prof) {
        snt_nano_prof_reset();
        snt_nano_prof_set(1);
    }
#else
    (void)prof;
#endif

    snt_nano_stats st;
    memset(&st, 0, sizeof(st));
    const int64_t t_call = esp_timer_get_time();
    const int rc = snt_nano_synthesize(&cfg, SANOTTS_R00_IDS, SANOTTS_R00_TOKENS, pcm_callback,
                                       &sink, &st);
    const int64_t t_call_end = esp_timer_get_time();
#if M0_BUILD_PROF
    snt_nano_prof_set(0);
#endif

    out->rc = rc;
    out->frames = st.frames;
    out->samples = st.samples;
    out->internal_us = st.elapsed_us;
    out->wall_us = t_call_end - t_call;
    out->arena_peak = st.arena_peak;
#if SANOTTS_S3_SIMD
    out->macs_simd = g_snt_macs_simd;
    out->macs_scalar = g_snt_macs_scalar;
#endif
    out->audio_s = st.samples > 0 ? (double)st.samples / (double)SANOTTS_SAMPLE_RATE : 0.0;
    out->compute_rtf = (out->audio_s > 0.0) ? ((double)out->wall_us / 1e6) / out->audio_s : 0.0;
    compute_corr(&sink, &out->corr, &out->rms_ratio, &out->rms);
    out->request_to_first_pcm_us =
        sink.t_first_pcm_us > 0 ? sink.t_first_pcm_us - t_request : -1;
    out->request_to_first_i2s_start_us =
        sink.t_first_i2s_start_us > 0 ? sink.t_first_i2s_start_us - t_request : -1;
    out->request_to_first_i2s_end_us =
        sink.t_first_i2s_end_us > 0 ? sink.t_first_i2s_end_us - t_request : -1;

    out->after = read_heap();

#if M0_BUILD_PROF
    if (prof) {
        printf("[BENCH] prof_begin frames=%d audio_s=%.4f\n", st.frames, out->audio_s);
        fflush(stdout);
        snt_nano_prof_report(st.frames, out->audio_s);
        fflush(stdout);
        printf("[BENCH] prof_end\n");
        fflush(stdout);
    }
#endif
    return rc == 0;
}

static void log_result(const char *kind, const char *mode, const char *wifi_state,
                       const char *phase, int run, int prof, const synth_result_t *r) {
    ESP_LOGI(TAG_BENCH,
             "m0 kind=%s mode=%s wifi=%s phase=%s run=%d prof=%d rc=%d tokens=%d frames=%d "
             "samples=%d audio_s=%.4f wall_us=%lld internal_us=%lld compute_rtf=%.4f "
             "first_pcm_us=%lld first_i2s_start_us=%lld first_i2s_end_us=%lld "
             "corr=%.6f rms_ratio=%.6f arena_bytes=%u arena_peak=%u arena_internal=%d "
             "macs_simd=%lld macs_scalar=%lld",
             kind, mode, wifi_state, phase, run, prof, r->rc, r->tokens, r->frames, r->samples,
             r->audio_s, (long long)r->wall_us, (long long)r->internal_us, r->compute_rtf,
             (long long)r->request_to_first_pcm_us, (long long)r->request_to_first_i2s_start_us,
             (long long)r->request_to_first_i2s_end_us, r->corr, r->rms_ratio,
             (unsigned)r->arena_bytes, (unsigned)r->arena_peak, r->arena_internal,
             (long long)r->macs_simd, (long long)r->macs_scalar);
    ESP_LOGI(TAG_MEM,
             "m0 heap mode=%s wifi=%s phase=%s run=%d before_free=%u before_largest=%u "
             "before_min_free=%u peak_free=%u peak_largest=%u after_free=%u after_largest=%u "
             "after_min_free=%u psram_before_free=%u psram_after_free=%u",
             mode, wifi_state, phase, run, (unsigned)r->before.internal_free,
             (unsigned)r->before.internal_largest, (unsigned)r->before.internal_min_free,
             (unsigned)r->at_peak.internal_free, (unsigned)r->at_peak.internal_largest,
             (unsigned)r->after.internal_free, (unsigned)r->after.internal_largest,
             (unsigned)r->after.internal_min_free, (unsigned)r->before.psram_free,
             (unsigned)r->after.psram_free);
}

static bool gate_ok(const synth_result_t *r) {
    return r->rc == 0 && r->frames == SANOTTS_R00_FRAMES && r->samples == SANOTTS_R00_SAMPLES &&
           isfinite(r->corr) && isfinite(r->rms_ratio) && r->corr > 0.98 &&
           r->rms_ratio > 0.80 && r->rms_ratio < 1.25;
}

typedef struct {
    double median;
    double min;
    double max;
} stats_t;

static stats_t stats_from(const double *values, int n) {
    double sorted[M0_MEASURED_RUNS];
    for (int i = 0; i < n; i++) {
        sorted[i] = values[i];
    }
    for (int i = 1; i < n; i++) {
        double v = sorted[i];
        int j = i - 1;
        while (j >= 0 && sorted[j] > v) {
            sorted[j + 1] = sorted[j];
            j--;
        }
        sorted[j + 1] = v;
    }
    stats_t s;
    s.min = sorted[0];
    s.max = sorted[n - 1];
    s.median = (n % 2 == 1) ? sorted[n / 2] : 0.5 * (sorted[n / 2 - 1] + sorted[n / 2]);
    return s;
}

static bool run_warmup_and_measured(const model_blob_t *model, const char *wifi_state,
                                    int measured_runs, bool prof, synth_result_t *results) {
    synth_result_t warm;
    synth_once(model, false, false, &warm);
    log_result("bench", "null", wifi_state, "warmup", 0, 0, &warm);
    if (!gate_ok(&warm)) {
        ESP_LOGE(TAG_ERR, "warmup correctness failed");
        return false;
    }
    for (int i = 0; i < measured_runs; i++) {
        if (!synth_once(model, false, prof, &results[i])) {
            log_result("bench", "null", wifi_state, "measure", i, prof ? 1 : 0, &results[i]);
            return false;
        }
        log_result("bench", "null", wifi_state, "measure", i, prof ? 1 : 0, &results[i]);
        if (!gate_ok(&results[i])) {
            ESP_LOGE(TAG_ERR, "measured run %d correctness failed", i);
            return false;
        }
    }
    return true;
}

int m0_run_sequence(const model_blob_t *model, bool wifi_valid, int64_t profiled_build) {
    const int prof = profiled_build ? 1 : 0;
    ESP_LOGI(TAG_BENCH,
             "m0 config fixture=%s tokens=%d frames=%d samples=%d seed=%" PRIu64
             " arena_reserve=%u volume=%d core=%d prof_build=%d",
             SANOTTS_R00_ID, SANOTTS_R00_TOKENS, SANOTTS_R00_FRAMES, SANOTTS_R00_SAMPLES,
             (uint64_t)SANOTTS_R00_SEED, M0_ARENA_RESERVE, M0_VOLUME_PERMILLE,
             (int)xPortGetCoreID(), prof);

    synth_result_t gate;
    const bool gate_ran = synth_once(model, false, false, &gate);
    log_result("gate", "null", "on", "gate", 0, 0, &gate);
    const bool pass = gate_ran && gate_ok(&gate);
    ESP_LOGI(TAG_TTS, "gate fixture=%s samples_compared=%d corr=%.6f rms_ratio=%.6f ==> %s",
             SANOTTS_R00_ID, SANOTTS_R00_SAMPLES, gate.corr, gate.rms_ratio, pass ? "PASS" : "FAIL");
    if (!gate_ok(&gate) || gate.macs_scalar != 0 || gate.macs_simd <= 0) {
        ESP_LOGE(TAG_ERR,
                 "gate failed: corr=%.6f rms=%.6f macs_simd=%lld macs_scalar=%lld arena_internal=%d",
                 gate.corr, gate.rms_ratio, (long long)gate.macs_simd, (long long)gate.macs_scalar,
                 gate.arena_internal);
        return 1;
    }
    if (!pass) {
        return 1;
    }

    if (prof) {
        if (wifi_valid) {
            ESP_LOGI(TAG_BENCH, "prof build: stage shares only; absolute RTF comes from non-PROF build");
            synth_result_t results[M0_MEASURED_RUNS];
            memset(results, 0, sizeof(results));
            if (!run_warmup_and_measured(model, "on", 2, true, results)) {
                return 1;
            }
        }
        return 0;
    }

    if (!wifi_valid) {
        ESP_LOGE(TAG_ERR, "wifi-on invalid; refusing to produce M0 decision numbers");
        return 1;
    }

    synth_result_t on_results[M0_MEASURED_RUNS];
    memset(on_results, 0, sizeof(on_results));
    if (!run_warmup_and_measured(model, "on", M0_MEASURED_RUNS, false, on_results)) {
        return 1;
    }

    /* I2S runs: first-audio latency + audible check; never used for compute RTF. */
    for (int i = 0; i < 2; i++) {
        synth_result_t audio;
        if (!synth_once(model, true, false, &audio)) {
            log_result("audio", "i2s", "on", "audio", i, 0, &audio);
            return 1;
        }
        log_result("audio", "i2s", "on", "audio", i, 0, &audio);
        ESP_LOGI(TAG_I2S,
                 "audio run=%d first_pcm_us=%lld first_write_start_us=%lld first_write_end_us=%lld "
                 "write_rc=%d",
                 i, (long long)audio.request_to_first_pcm_us,
                 (long long)audio.request_to_first_i2s_start_us,
                 (long long)audio.request_to_first_i2s_end_us, audio.rc);
        if (!gate_ok(&audio)) {
            ESP_LOGE(TAG_ERR, "I2S audio run %d correctness failed", i);
            return 1;
        }
    }

    m0_i2s_deinit();
    wifi_m0_stop();
    vTaskDelay(pdMS_TO_TICKS(500));

    synth_result_t off_results[M0_MEASURED_RUNS];
    memset(off_results, 0, sizeof(off_results));
    if (!run_warmup_and_measured(model, "off", M0_MEASURED_RUNS, false, off_results)) {
        return 1;
    }

    double on_rtf[M0_MEASURED_RUNS], off_rtf[M0_MEASURED_RUNS];
    double on_wall[M0_MEASURED_RUNS], on_first[M0_MEASURED_RUNS];
    for (int i = 0; i < M0_MEASURED_RUNS; i++) {
        on_rtf[i] = on_results[i].compute_rtf;
        off_rtf[i] = off_results[i].compute_rtf;
        on_wall[i] = (double)on_results[i].wall_us;
        on_first[i] = (double)on_results[i].request_to_first_pcm_us;
    }
    stats_t s_on = stats_from(on_rtf, M0_MEASURED_RUNS);
    stats_t s_off = stats_from(off_rtf, M0_MEASURED_RUNS);
    stats_t s_wall = stats_from(on_wall, M0_MEASURED_RUNS);
    stats_t s_first = stats_from(on_first, M0_MEASURED_RUNS);
    const char *verdict = s_on.median < 0.8 ? "PASS" : (s_on.median <= 1.0 ? "BORDERLINE" : "KILL");
    ESP_LOGI(TAG_BENCH,
             "m0 summary wifi_on_median_rtf=%.4f min=%.4f max=%.4f wifi_off_median_rtf=%.4f "
             "min=%.4f max=%.4f on_wall_us_median=%.0f on_first_pcm_us_median=%.0f "
             "gate_corr=%.6f gate_rms_ratio=%.6f verdict=%s stack_high_water=%u",
             s_on.median, s_on.min, s_on.max, s_off.median, s_off.min, s_off.max, s_wall.median,
             s_first.median, gate.corr, gate.rms_ratio, verdict,
             (unsigned)uxTaskGetStackHighWaterMark(NULL));
    arena_pool_free();
    return 0;
}
