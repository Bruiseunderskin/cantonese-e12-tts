/* Stage 1 friend-test speed follow-up firmware.
 *
 * Modes (compile-time SPEED_BENCH_MODE):
 *   1: null sink, WiFi+API status on, TTS task Core 1
 *   2: null sink, WiFi+API status on, TTS task Core 0
 *   3: null sink, WiFi/API off, TTS task Core 1
 *   4: I2S whole-utterance playback, WiFi+API status on, Core 1
 *   5: I2S clause streaming, WiFi+API status on, Core 1
 * M0_PROF=1 builds snt_nano.c with SNT_NANO_PROF=1; stage tables only.
 */
#include "speed_bench.h"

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

#include "bench_fixtures.h"
#include "snt_arch.h"
#include "snt_nano.h"
#include "snt_port.h"

#ifndef SPEED_BENCH_MODE
#define SPEED_BENCH_MODE 1
#endif

#if M0_BUILD_PROF
void snt_nano_prof_set(int on);
void snt_nano_prof_reset(void);
void snt_nano_prof_report(int frames, double audio_seconds);
#endif

#if SANOTTS_S3_SIMD
extern int64_t g_snt_macs_simd, g_snt_macs_scalar;
void snt_res_reset(void);
#endif

static const char *TAG_MEM = "[MEM]";
static const char *TAG_I2S = "[I2S]";
static const char *TAG_BENCH = "[BENCH]";
static const char *TAG_ERR = "[ERROR]";

#define SPEED_I2S_BCLK GPIO_NUM_15
#define SPEED_I2S_WS GPIO_NUM_16
#define SPEED_I2S_DOUT GPIO_NUM_7
#define SPEED_DMA_DESC 6
#define SPEED_DMA_FRAME 240
#define SPEED_DRAIN_MS 60 /* 6*240 samples / 24 kHz */
#define SPEED_VOLUME 0.30f
#define SPEED_RUNS 10
#define SPEED_SAMPLE_RATE 24000u
#define SPEED_HOP 256u
#define SPEED_NOISE_SEED 13151026165292221292ULL /* Stage 1 SANOTTS_R00_SEED */
#define SPEED_STREAM_RING_SAMPLES 6144u /* 256 ms @ 24 kHz, 12 KiB */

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
    int64_t to_synth_start_us;
    int64_t wall_us;
    int64_t internal_us;
    double compute_rtf;
    double playback_rtf;
    int64_t first_pcm_us;
    int64_t first_i2s_start_us;
    int64_t first_i2s_end_us;
    int64_t feed_finish_us;
    int64_t playback_finish_us;
    double rms;
    size_t arena_bytes;
    size_t arena_peak;
    int arena_internal;
    int64_t macs_simd;
    int64_t macs_scalar;
    int clauses;
    uint32_t underruns;
    int64_t synth_sum_us;
    heap_snap_t before;
    heap_snap_t at_peak;
    heap_snap_t after;
} speed_result_t;

typedef struct {
    i2s_chan_handle_t i2s;
    float volume;
    int64_t t_ids_ready;
    int64_t t_first_pcm;
    int64_t t_first_i2s_start;
    int64_t t_first_i2s_end;
    long count;
    double sq;
    bool i2s_error;
} speed_sink_t;

static void *s_arena;
static size_t s_arena_bytes;
static size_t s_arena_peak;
static i2s_chan_handle_t s_i2s_tx;

/* Clause streaming state */
static int16_t *s_stream_ring;
static volatile uint32_t s_ring_wr, s_ring_rd;
static volatile bool s_stream_active, s_stream_end, s_stream_cancel, s_play_done;
static volatile int64_t s_stream_t_first_pcm, s_stream_t_first_i2s_start, s_stream_t_first_i2s_end;
static volatile uint32_t s_stream_total_samples;
static volatile uint32_t s_stream_underruns;
static volatile int64_t s_stream_t_ids_ready;
static TaskHandle_t s_stream_player_task;
static TaskHandle_t s_bench_task;

static heap_snap_t read_heap(void) {
    heap_snap_t h;
    h.internal_free = heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    h.internal_largest = heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    h.internal_min_free = heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    h.psram_free = heap_caps_get_free_size(MALLOC_CAP_SPIRAM);
    h.psram_largest = heap_caps_get_largest_free_block(MALLOC_CAP_SPIRAM);
    return h;
}

bool speed_arena_alloc(size_t reserve) {
    if (s_arena != NULL) {
        return true;
    }
    heap_snap_t before = read_heap();
    if (before.internal_largest <= reserve) {
        ESP_LOGE(TAG_ERR, "arena refused: largest %u <= reserve %u",
                 (unsigned)before.internal_largest, (unsigned)reserve);
        return false;
    }
    s_arena_bytes = before.internal_largest - reserve + 16;
    s_arena = heap_caps_aligned_alloc(16, s_arena_bytes, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    if (s_arena == NULL) {
        ESP_LOGE(TAG_ERR, "arena pool alloc %u failed", (unsigned)s_arena_bytes);
        return false;
    }
    const int internal = snt_weights_resident(s_arena) ? 1 : 0;
    heap_snap_t after = read_heap();
    ESP_LOGI(TAG_MEM,
             "arena_pool alloc_bytes=%u internal=%d largest_before=%u free_before=%u "
             "free_after=%u largest_after=%u",
             (unsigned)s_arena_bytes, internal, (unsigned)before.internal_largest,
             (unsigned)before.internal_free, (unsigned)after.internal_free,
             (unsigned)after.internal_largest);
    if (!internal) {
        ESP_LOGE(TAG_ERR, "arena pool not in SIMD-readable internal SRAM");
        return false;
    }
    return true;
}

void speed_arena_info(size_t *bytes, size_t *peak) {
    if (bytes) *bytes = s_arena_bytes;
    if (peak) *peak = s_arena_peak;
}

static esp_err_t i2s_init(void) {
    if (s_i2s_tx != NULL) {
        return ESP_OK;
    }
    i2s_chan_handle_t tx = NULL;
    i2s_chan_config_t chan_cfg = {
        .id = I2S_NUM_AUTO,
        .role = I2S_ROLE_MASTER,
        .dma_desc_num = SPEED_DMA_DESC,
        .dma_frame_num = SPEED_DMA_FRAME,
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
    i2s_std_clk_config_t clk_cfg = I2S_STD_CLK_DEFAULT_CONFIG(SPEED_SAMPLE_RATE);
    i2s_std_slot_config_t slot_cfg =
        I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_MONO);
    i2s_std_gpio_config_t gpio_cfg = {
        .mclk = I2S_GPIO_UNUSED,
        .bclk = SPEED_I2S_BCLK,
        .ws = SPEED_I2S_WS,
        .dout = SPEED_I2S_DOUT,
        .din = I2S_GPIO_UNUSED,
    };
    i2s_std_config_t std_cfg = {.clk_cfg = clk_cfg, .slot_cfg = slot_cfg, .gpio_cfg = gpio_cfg};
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
    ESP_LOGI(TAG_I2S, "init bclk=%d ws=%d dout=%d rate=%d bits=16 mono=1 dma_desc=%d dma_frames=%d",
             (int)SPEED_I2S_BCLK, (int)SPEED_I2S_WS, (int)SPEED_I2S_DOUT, SPEED_SAMPLE_RATE,
             SPEED_DMA_DESC, SPEED_DMA_FRAME);
    return ESP_OK;
}

static int bench_pcm_cb(const float *pcm, int n, void *user) {
    speed_sink_t *s = (speed_sink_t *)user;
    if (n <= 0) {
        return 0;
    }
    const int64_t now = esp_timer_get_time();
    if (s->t_first_pcm == 0) {
        s->t_first_pcm = now;
    }
    s->count += n;
    for (int i = 0; i < n; i++) {
        const double v = pcm[i];
        s->sq += v * v;
    }
    if (s->i2s != NULL) {
        int16_t block[SPEED_HOP];
        int off = 0;
        while (off < n) {
            const int chunk = (n - off) < SPEED_HOP ? (n - off) : SPEED_HOP;
            for (int i = 0; i < chunk; i++) {
                float v = pcm[off + i] * s->volume;
                if (v > 1.0f) v = 1.0f;
                else if (v < -1.0f) v = -1.0f;
                block[i] = (int16_t)(v * 32767.0f);
            }
            if (s->t_first_i2s_start == 0) {
                s->t_first_i2s_start = esp_timer_get_time();
            }
            size_t written = 0;
            esp_err_t err = i2s_channel_write(s->i2s, block, (size_t)chunk * sizeof(int16_t), &written, 1000);
            if (s->t_first_i2s_end == 0) {
                s->t_first_i2s_end = esp_timer_get_time();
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

/* Run one entire fixture utterance with null sink or direct I2S. */
static bool run_whole(const model_blob_t *model, const speed_fixture_t *fx, bool use_i2s,
                      bool prof, speed_result_t *out) {
    memset(out, 0, sizeof(*out));
    out->tokens = fx->n_ids;
    const int64_t t_ids_ready = esp_timer_get_time();
    out->before = read_heap();
    out->arena_bytes = s_arena_bytes;
    out->arena_internal = snt_weights_resident(s_arena) ? 1 : 0;
    out->at_peak = out->before; /* persistent arena pool is already held */

    speed_sink_t sink;
    memset(&sink, 0, sizeof(sink));
    sink.i2s = use_i2s ? s_i2s_tx : NULL;
    sink.volume = SPEED_VOLUME;
    sink.t_ids_ready = t_ids_ready;
    if (use_i2s && sink.i2s == NULL) {
        ESP_LOGE(TAG_ERR, "i2s not initialized");
        return false;
    }

    snt_nano_config cfg;
    memset(&cfg, 0, sizeof(cfg));
    cfg.front_blob = model->front;
    cfg.dec_blob = model->dec;
    cfg.arena = s_arena;
    cfg.arena_size = s_arena_bytes;
    cfg.dur_override = NULL; /* learned duration student */
    cfg.noise_seed = SPEED_NOISE_SEED;
#if SANOTTS_S3_SIMD
    snt_res_reset();
#endif
#if M0_BUILD_PROF
    if (prof) {
        snt_nano_prof_reset();
        snt_nano_prof_set(1);
    }
#else
    (void)prof;
#endif
    snt_nano_stats st;
    memset(&st, 0, sizeof(st));
    const int64_t t_synth_start = esp_timer_get_time();
    const int rc = snt_nano_synthesize(&cfg, fx->ids, fx->n_ids, bench_pcm_cb, &sink, &st);
    const int64_t t_call_end = esp_timer_get_time();
#if M0_BUILD_PROF
    snt_nano_prof_set(0);
#endif
    if (use_i2s) {
        /* DMA tail: 6*240 samples = 60 ms. Wait so finish time is audible end. */
        vTaskDelay(pdMS_TO_TICKS(SPEED_DRAIN_MS));
    }
    const int64_t t_finish = esp_timer_get_time();

    out->rc = rc;
    out->frames = st.frames;
    out->samples = st.samples;
    out->internal_us = st.elapsed_us;
    out->wall_us = t_call_end - t_synth_start;
    out->to_synth_start_us = t_synth_start - t_ids_ready;
    out->arena_peak = st.arena_peak;
    if (st.arena_peak > s_arena_peak) s_arena_peak = st.arena_peak;
    out->audio_s = st.samples > 0 ? (double)st.samples / (double)SPEED_SAMPLE_RATE : 0.0;
    out->compute_rtf = out->audio_s > 0.0 ? ((double)out->wall_us / 1e6) / out->audio_s : 0.0;
    out->playback_rtf = out->compute_rtf;
    out->first_pcm_us = sink.t_first_pcm > 0 ? sink.t_first_pcm - t_ids_ready : -1;
    out->first_i2s_start_us = sink.t_first_i2s_start > 0 ? sink.t_first_i2s_start - t_ids_ready : -1;
    out->first_i2s_end_us = sink.t_first_i2s_end > 0 ? sink.t_first_i2s_end - t_ids_ready : -1;
    out->feed_finish_us = t_call_end - t_ids_ready;
    out->playback_finish_us = t_finish - t_ids_ready;
    out->rms = sink.count > 0 ? sqrt(sink.sq / (double)sink.count) : 0.0;
#if SANOTTS_S3_SIMD
    out->macs_simd = g_snt_macs_simd;
    out->macs_scalar = g_snt_macs_scalar;
#endif
    out->after = read_heap();
    return rc == 0;
}

static void log_whole(const char *mode_name, const char *wifi_state, const char *api_state,
                      int core, const speed_fixture_t *fx, const char *phase, int run, int prof,
                      const speed_result_t *r) {
    ESP_LOGI(TAG_BENCH,
             "speed mode=%s sentence=%s core=%d wifi=%s api=%s prof=%d phase=%s run=%d rc=%d "
             "tokens=%d frames=%d samples=%d audio_s=%.4f to_synth_us=%lld wall_us=%lld "
             "internal_us=%lld compute_rtf=%.4f first_pcm_us=%lld first_i2s_start_us=%lld "
             "first_i2s_end_us=%lld feed_us=%lld playback_finish_us=%lld playback_rtf=%.4f "
             "rms=%.4f arena_bytes=%u arena_peak=%u arena_internal=%d macs_simd=%lld "
             "macs_scalar=%lld",
             mode_name, fx->id, core, wifi_state, api_state, prof, phase, run, r->rc, r->tokens,
             r->frames, r->samples, r->audio_s, (long long)r->to_synth_start_us,
             (long long)r->wall_us, (long long)r->internal_us, r->compute_rtf,
             (long long)r->first_pcm_us, (long long)r->first_i2s_start_us,
             (long long)r->first_i2s_end_us, (long long)r->feed_finish_us,
             (long long)r->playback_finish_us, r->playback_rtf, r->rms,
             (unsigned)r->arena_bytes, (unsigned)r->arena_peak, r->arena_internal,
             (long long)r->macs_simd, (long long)r->macs_scalar);
    ESP_LOGI(TAG_MEM,
             "speed_heap mode=%s sentence=%s phase=%s run=%d before_free=%u before_largest=%u "
             "before_min=%u peak_free=%u peak_largest=%u after_free=%u after_largest=%u "
             "after_min=%u psram_before_free=%u psram_after_free=%u",
             mode_name, fx->id, phase, run, (unsigned)r->before.internal_free,
             (unsigned)r->before.internal_largest, (unsigned)r->before.internal_min_free,
             (unsigned)r->at_peak.internal_free, (unsigned)r->at_peak.internal_largest,
             (unsigned)r->after.internal_free, (unsigned)r->after.internal_largest,
             (unsigned)r->after.internal_min_free, (unsigned)r->before.psram_free,
             (unsigned)r->after.psram_free);
}

/* ---------------- clause streaming ---------------- */

static int stream_push(const float *pcm, int n, float volume) {
    int off = 0;
    while (off < n) {
        if (__atomic_load_n(&s_stream_cancel, __ATOMIC_ACQUIRE)) {
            return 1;
        }
        const uint32_t rd = __atomic_load_n(&s_ring_rd, __ATOMIC_ACQUIRE);
        const uint32_t wr = __atomic_load_n(&s_ring_wr, __ATOMIC_RELAXED);
        const uint32_t space = SPEED_STREAM_RING_SAMPLES - (wr - rd);
        if (space == 0) {
            vTaskDelay(pdMS_TO_TICKS(1));
            continue;
        }
        int take = n - off;
        if ((uint32_t)take > space) take = (int)space;
        for (int i = 0; i < take; i++) {
            float v = pcm[off + i] * volume;
            if (v > 1.0f) v = 1.0f;
            else if (v < -1.0f) v = -1.0f;
            s_stream_ring[(wr + (uint32_t)i) % SPEED_STREAM_RING_SAMPLES] = (int16_t)(v * 32767.0f);
        }
        __atomic_store_n(&s_ring_wr, wr + (uint32_t)take, __ATOMIC_RELEASE);
        if (s_stream_player_task != NULL) {
            xTaskNotifyGive(s_stream_player_task);
        }
        off += take;
    }
    return 0;
}

static int stream_pcm_cb(const float *pcm, int n, void *user) {
    (void)user;
    if (n <= 0) return 0;
    const int64_t now = esp_timer_get_time();
    if (__atomic_load_n(&s_stream_t_first_pcm, __ATOMIC_RELAXED) == 0) {
        __atomic_store_n(&s_stream_t_first_pcm, now, __ATOMIC_RELEASE);
    }
    __atomic_add_fetch(&s_stream_total_samples, (uint32_t)n, __ATOMIC_RELAXED);
    return stream_push(pcm, n, SPEED_VOLUME);
}

static void stream_player_task(void *arg) {
    (void)arg;
    int16_t block[512];
    for (;;) {
        ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(50));
        if (!__atomic_load_n(&s_stream_active, __ATOMIC_ACQUIRE)) {
            continue;
        }
        bool started = false;
        for (;;) {
            if (__atomic_load_n(&s_stream_cancel, __ATOMIC_ACQUIRE)) {
                break;
            }
            const uint32_t wr = __atomic_load_n(&s_ring_wr, __ATOMIC_ACQUIRE);
            const uint32_t rd = __atomic_load_n(&s_ring_rd, __ATOMIC_RELAXED);
            const uint32_t avail = wr - rd;
            if (avail == 0) {
                if (__atomic_load_n(&s_stream_end, __ATOMIC_ACQUIRE)) {
                    break;
                }
                if (!started) {
                    ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(500));
                    continue;
                }
                ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(10));
                const uint32_t wr2 = __atomic_load_n(&s_ring_wr, __ATOMIC_ACQUIRE);
                const uint32_t rd2 = __atomic_load_n(&s_ring_rd, __ATOMIC_RELAXED);
                if (wr2 == rd2 && !__atomic_load_n(&s_stream_end, __ATOMIC_ACQUIRE)) {
                    __atomic_add_fetch(&s_stream_underruns, 1, __ATOMIC_RELAXED);
                }
                continue;
            }
            int take = (int)avail;
            if (take > (int)(sizeof(block) / sizeof(block[0]))) {
                take = (int)(sizeof(block) / sizeof(block[0]));
            }
            for (int i = 0; i < take; i++) {
                block[i] = s_stream_ring[(rd + (uint32_t)i) % SPEED_STREAM_RING_SAMPLES];
            }
            __atomic_store_n(&s_ring_rd, rd + (uint32_t)take, __ATOMIC_RELEASE);
            if (__atomic_load_n(&s_stream_t_first_i2s_start, __ATOMIC_RELAXED) == 0) {
                __atomic_store_n(&s_stream_t_first_i2s_start, esp_timer_get_time(), __ATOMIC_RELEASE);
            }
            size_t written = 0;
            esp_err_t err =
                i2s_channel_write(s_i2s_tx, block, (size_t)take * sizeof(int16_t), &written, 500);
            if (__atomic_load_n(&s_stream_t_first_i2s_end, __ATOMIC_RELAXED) == 0) {
                __atomic_store_n(&s_stream_t_first_i2s_end, esp_timer_get_time(), __ATOMIC_RELEASE);
            }
            if (err != ESP_OK || written != (size_t)take * sizeof(int16_t)) {
                ESP_LOGE(TAG_ERR, "stream i2s write err=%s written=%u", esp_err_to_name(err),
                         (unsigned)written);
                __atomic_store_n(&s_stream_cancel, true, __ATOMIC_RELEASE);
                break;
            }
            started = true;
        }
        if (!__atomic_load_n(&s_stream_cancel, __ATOMIC_ACQUIRE)) {
            vTaskDelay(pdMS_TO_TICKS(SPEED_DRAIN_MS));
        }
        __atomic_store_n(&s_stream_active, false, __ATOMIC_RELEASE);
        __atomic_store_n(&s_play_done, true, __ATOMIC_RELEASE);
        if (s_bench_task != NULL) {
            xTaskNotifyGive(s_bench_task);
        }
    }
}

static bool run_stream(const model_blob_t *model, const speed_fixture_t *fx, speed_result_t *out) {
    memset(out, 0, sizeof(*out));
    out->clauses = fx->clause_count;
    out->before = read_heap();
    out->arena_bytes = s_arena_bytes;
    out->arena_internal = snt_weights_resident(s_arena) ? 1 : 0;
    out->at_peak = out->before;

    __atomic_store_n(&s_ring_wr, 0, __ATOMIC_RELAXED);
    __atomic_store_n(&s_ring_rd, 0, __ATOMIC_RELAXED);
    __atomic_store_n(&s_stream_t_first_pcm, 0, __ATOMIC_RELAXED);
    __atomic_store_n(&s_stream_t_first_i2s_start, 0, __ATOMIC_RELAXED);
    __atomic_store_n(&s_stream_t_first_i2s_end, 0, __ATOMIC_RELAXED);
    __atomic_store_n(&s_stream_total_samples, 0, __ATOMIC_RELAXED);
    __atomic_store_n(&s_stream_underruns, 0, __ATOMIC_RELAXED);
    __atomic_store_n(&s_stream_end, false, __ATOMIC_RELEASE);
    __atomic_store_n(&s_stream_cancel, false, __ATOMIC_RELEASE);
    __atomic_store_n(&s_play_done, false, __ATOMIC_RELEASE);
    const int64_t t_ids_ready = esp_timer_get_time();
    __atomic_store_n(&s_stream_t_ids_ready, t_ids_ready, __ATOMIC_RELEASE);
    ulTaskNotifyTake(pdTRUE, 0); /* flush any stale bench notification */
    __atomic_store_n(&s_stream_active, true, __ATOMIC_RELEASE);
    xTaskNotifyGive(s_stream_player_task);

    int rc = 0;
    int total_tokens = 0;
    int total_frames = 0;
    int64_t synth_sum = 0;
    int64_t first_synth_wall = 0;
    for (int c = 0; c < fx->clause_count; c++) {
        snt_nano_config cfg;
        memset(&cfg, 0, sizeof(cfg));
        cfg.front_blob = model->front;
        cfg.dec_blob = model->dec;
        cfg.arena = s_arena;
        cfg.arena_size = s_arena_bytes;
        cfg.dur_override = NULL;
        cfg.noise_seed = SPEED_NOISE_SEED;
#if SANOTTS_S3_SIMD
        snt_res_reset();
#endif
        snt_nano_stats st;
        memset(&st, 0, sizeof(st));
        const int64_t t0 = esp_timer_get_time();
        rc = snt_nano_synthesize(&cfg, fx->clause_ids[c], fx->clause_n[c], stream_pcm_cb, NULL, &st);
        const int64_t dt = esp_timer_get_time() - t0;
        if (first_synth_wall == 0) first_synth_wall = dt;
        synth_sum += dt;
        total_tokens += fx->clause_n[c];
        total_frames += st.frames;
        if (st.arena_peak > out->arena_peak) out->arena_peak = st.arena_peak;
        out->macs_simd += 0; /* runtime counters reset per clause; not used for stream mode */
        if (rc != 0) {
            __atomic_store_n(&s_stream_cancel, true, __ATOMIC_RELEASE);
            break;
        }
    }
    __atomic_store_n(&s_stream_end, true, __ATOMIC_RELEASE);
    xTaskNotifyGive(s_stream_player_task);
    ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(120000));
    if (!__atomic_load_n(&s_play_done, __ATOMIC_ACQUIRE)) {
        ESP_LOGE(TAG_ERR, "stream playback timeout");
        __atomic_store_n(&s_stream_cancel, true, __ATOMIC_RELEASE);
        rc = -1;
    }
    const int64_t t_done = esp_timer_get_time();
    if (out->arena_peak > s_arena_peak) s_arena_peak = out->arena_peak;

    out->rc = rc;
    out->tokens = total_tokens;
    out->frames = total_frames;
    out->samples = (int)__atomic_load_n(&s_stream_total_samples, __ATOMIC_ACQUIRE);
    out->audio_s = (double)out->samples / (double)SPEED_SAMPLE_RATE;
    out->to_synth_start_us = 0; /* clause calls start immediately after t_ids_ready */
    out->synth_sum_us = synth_sum;
    out->wall_us = synth_sum;
    out->first_pcm_us = (int64_t)__atomic_load_n(&s_stream_t_first_pcm, __ATOMIC_ACQUIRE) - t_ids_ready;
    out->first_i2s_start_us =
        (int64_t)__atomic_load_n(&s_stream_t_first_i2s_start, __ATOMIC_ACQUIRE) - t_ids_ready;
    out->first_i2s_end_us =
        (int64_t)__atomic_load_n(&s_stream_t_first_i2s_end, __ATOMIC_ACQUIRE) - t_ids_ready;
    out->playback_finish_us = t_done - t_ids_ready;
    out->feed_finish_us = out->playback_finish_us - (int64_t)SPEED_DRAIN_MS * 1000;
    out->underruns = __atomic_load_n(&s_stream_underruns, __ATOMIC_ACQUIRE);
    out->after = read_heap();
    return rc == 0;
}

static void log_stream(const char *mode_name, const char *wifi_state, const char *api_state,
                       int core, const speed_fixture_t *fx, const char *phase, int run,
                       const speed_result_t *r) {
    ESP_LOGI(TAG_BENCH,
             "speed mode=%s sentence=%s core=%d wifi=%s api=%s prof=0 phase=%s run=%d rc=%d "
             "tokens=%d frames=%d samples=%d audio_s=%.4f clauses=%d first_pcm_us=%lld "
             "first_i2s_start_us=%lld first_i2s_end_us=%lld feed_us=%lld playback_finish_us=%lld "
             "playback_rtf=%.4f synth_sum_us=%lld underruns=%u arena_bytes=%u arena_peak=%u "
             "arena_internal=%d",
             mode_name, fx->id, core, wifi_state, api_state, phase, run, r->rc, r->tokens,
             r->frames, r->samples, r->audio_s, r->clauses, (long long)r->first_pcm_us,
             (long long)r->first_i2s_start_us, (long long)r->first_i2s_end_us,
             (long long)r->feed_finish_us, (long long)r->playback_finish_us,
             r->audio_s > 0 ? ((double)r->playback_finish_us / 1e6) / r->audio_s : 0.0,
             (long long)r->synth_sum_us, (unsigned)r->underruns, (unsigned)r->arena_bytes,
             (unsigned)r->arena_peak, r->arena_internal);
    ESP_LOGI(TAG_MEM,
             "speed_heap mode=%s sentence=%s phase=%s run=%d before_free=%u before_largest=%u "
             "before_min=%u after_free=%u after_largest=%u after_min=%u psram_before_free=%u "
             "psram_after_free=%u",
             mode_name, fx->id, phase, run, (unsigned)r->before.internal_free,
             (unsigned)r->before.internal_largest, (unsigned)r->before.internal_min_free,
             (unsigned)r->after.internal_free, (unsigned)r->after.internal_largest,
             (unsigned)r->after.internal_min_free, (unsigned)r->before.psram_free,
             (unsigned)r->after.psram_free);
}

int speed_bench_run(const model_blob_t *model) {
    s_bench_task = xTaskGetCurrentTaskHandle();
    const int core = xTaskGetCoreID(NULL);
#if SPEED_BENCH_MODE == 3
    const bool wifi_on = false;
    const bool api_on = false;
#else
    const bool wifi_on = true;
    const bool api_on = true;
#endif
#if SPEED_BENCH_MODE == 4
    const char *mode_name = "i2s_whole";
#elif SPEED_BENCH_MODE == 5
    const char *mode_name = "i2s_clause";
#elif SPEED_BENCH_MODE == 2
    const char *mode_name = "null_core0";
#elif SPEED_BENCH_MODE == 3
    const char *mode_name = "null_wifi_off";
#else
    const char *mode_name = "null";
#endif
    const char *wifi_state = wifi_on ? "on" : "off";
    const char *api_state = api_on ? "on" : "off";
    const bool use_i2s = (SPEED_BENCH_MODE == 4 || SPEED_BENCH_MODE == 5);
    const bool use_stream = (SPEED_BENCH_MODE == 5);
    const int prof = M0_BUILD_PROF ? 1 : 0;

    ESP_LOGI(TAG_BENCH,
             "speed_suite mode=%s core=%d wifi=%s api=%s prof=%d runs=%d arena_bytes=%u "
             "drain_ms=%d stream_ring=%u volume_permille=%d",
             mode_name, core, wifi_state, api_state, prof, SPEED_RUNS, (unsigned)s_arena_bytes,
             SPEED_DRAIN_MS, use_stream ? SPEED_STREAM_RING_SAMPLES : 0u,
             (int)(SPEED_VOLUME * 1000));

    if (use_i2s) {
        if (i2s_init() != ESP_OK) {
            ESP_LOGE(TAG_ERR, "i2s init failed; abort");
            return 1;
        }
    }
    if (use_stream) {
        s_stream_ring = heap_caps_aligned_alloc(
            16, SPEED_STREAM_RING_SAMPLES * sizeof(int16_t), MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
        if (s_stream_ring == NULL) {
            ESP_LOGE(TAG_ERR, "stream ring alloc failed");
            return 1;
        }
        if (xTaskCreatePinnedToCore(stream_player_task, "i2s_stream", 4096, NULL, 7,
                                    &s_stream_player_task, 1) != pdPASS) {
            ESP_LOGE(TAG_ERR, "stream player task create failed");
            return 1;
        }
        ESP_LOGI(TAG_MEM, "stream_ring alloc_bytes=%u free_after=%u largest_after=%u",
                 (unsigned)(SPEED_STREAM_RING_SAMPLES * sizeof(int16_t)),
                 (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
                 (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT));
    }

    int failed = 0;
    for (int s = 0; s < SPEED_FIXTURE_COUNT && !failed; s++) {
        const speed_fixture_t *fx = &SPEED_FIXTURES[s];
        ESP_LOGI(TAG_BENCH,
                 "fixture sentence=%s text_bytes=%d tokens=%d clauses=%d text=\"%s\"",
                 fx->id, (int)strlen(fx->text), fx->n_ids, fx->clause_count, fx->text);
        for (int run = -1; run < SPEED_RUNS; run++) {
            const char *phase = run < 0 ? "warmup" : "measure";
            const int idx = run < 0 ? 0 : run;
            speed_result_t r;
            bool ok;
            if (use_stream) {
                ok = run_stream(model, fx, &r);
                log_stream(mode_name, wifi_state, api_state, core, fx, phase, idx, &r);
            } else {
                ok = run_whole(model, fx, use_i2s, prof != 0, &r);
                log_whole(mode_name, wifi_state, api_state, core, fx, phase, idx, prof, &r);
#if M0_BUILD_PROF
                if (prof && run >= 0) {
                    printf("[BENCH] prof_begin sentence=%s run=%d\n", fx->id, idx);
                    fflush(stdout);
                    snt_nano_prof_report(r.frames, r.audio_s);
                    fflush(stdout);
                    printf("[BENCH] prof_end sentence=%s run=%d\n", fx->id, idx);
                    fflush(stdout);
                }
#endif
            }
            if (!ok || (r.macs_scalar != 0 && !use_stream)) {
                ESP_LOGE(TAG_ERR,
                         "run failed/scalar fallback sentence=%s run=%d ok=%d macs_scalar=%lld "
                         "arena_bytes=%u arena_peak=%u",
                         fx->id, idx, ok ? 1 : 0, (long long)r.macs_scalar, (unsigned)r.arena_bytes,
                         (unsigned)r.arena_peak);
                failed = 1;
                break;
            }
            vTaskDelay(pdMS_TO_TICKS(10));
        }
    }
    ESP_LOGI(TAG_BENCH, "speed_suite_done mode=%s core=%d wifi=%s api=%s failed=%d",
             mode_name, core, wifi_state, api_state, failed);
    return failed;
}
