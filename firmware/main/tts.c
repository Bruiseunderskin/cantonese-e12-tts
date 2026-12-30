/* Core 1 TTS synthesis task: clause jobs -> snt_nano -> PCM ring. */
#include "tts.h"
#include <math.h>
#include <string.h>
#include "audio_out.h"
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/idf_additions.h"
#include "freertos/task.h"
#include "log_ring.h"
#include "model_partition.h"
#include "pcm_ring.h"
#include "snt_arch.h"
#include "snt_nano.h"
#include "snt_port.h"

#if SANOTTS_S3_SIMD
extern int64_t g_snt_macs_simd, g_snt_macs_scalar;
void snt_res_reset(void);
#endif

static const char *TAG = "[TTS]";
static const char *TAG_MEM = "[MEM]";
static const char *TAG_ERR = "[ERROR]";
#define SEED 13151026165292221292ULL

static QueueHandle_t s_q;
static void *s_arena;
static size_t s_arena_bytes, s_arena_peak;
static volatile bool s_cancel;
static volatile bool s_processing;
static volatile uint32_t s_last_synth_us, s_last_samples;
static volatile int32_t s_last_tokens;
static TaskHandle_t s_task;

typedef struct { volatile bool *cancel; int first_pcm_seen; int64_t t_first_pcm; uint32_t samples; } sink_t;

static int pcm_cb(const float *pcm, int n, void *user) {
    sink_t *s = user;
    if (n <= 0) return 0;
    if (s->cancel && __atomic_load_n(s->cancel, __ATOMIC_ACQUIRE)) return 1;
    if (!s->first_pcm_seen) { s->first_pcm_seen = 1; s->t_first_pcm = esp_timer_get_time(); }
    int16_t block[CFG_HOP];
    int off = 0;
    while (off < n) {
        int chunk = n - off; if (chunk > CFG_HOP) chunk = CFG_HOP;
        for (int i = 0; i < chunk; i++) {
            float v = pcm[off + i]; if (v > 1.0f) v = 1.0f; else if (v < -1.0f) v = -1.0f;
            block[i] = (int16_t)(v * 32767.0f);
        }
        if (pcm_ring_write(block, chunk, s->cancel, 30000) < 0) return 1;
        audio_out_note_pcm((uint32_t)chunk);
        off += chunk;
    }
    s->samples += (uint32_t)n;
    return 0;
}

bool tts_arena_alloc(void) {
    if (s_arena) return true;
    size_t largest = heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    if (largest <= CFG_ARENA_RESERVE + 84224) {
        log_emit(TAG_ERR, LOG_ERROR, "arena too small largest=%u", (unsigned)largest); return false;
    }
    s_arena_bytes = largest - CFG_ARENA_RESERVE + 16;
    if (s_arena_bytes > CFG_ARENA_MAX_BYTES) s_arena_bytes = CFG_ARENA_MAX_BYTES;
    if (s_arena_bytes < 84224) { log_emit(TAG_ERR, LOG_ERROR, "arena capped too small=%u", (unsigned)s_arena_bytes); return false; }
    s_arena = heap_caps_aligned_alloc(16, s_arena_bytes, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    if (!s_arena) { log_emit(TAG_ERR, LOG_ERROR, "arena alloc %u failed", (unsigned)s_arena_bytes); return false; }
    int internal = snt_weights_resident(s_arena) ? 1 : 0;
    log_emit(TAG_MEM, LOG_INFO, "arena_pool bytes=%u internal=%d free_after=%u largest_after=%u",
             (unsigned)s_arena_bytes, internal,
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
             (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT));
    return internal != 0;
}

static void tts_task(void *arg) {
    (void)arg;
    tts_job_t job;
    for (;;) {
        if (xQueueReceive(s_q, &job, pdMS_TO_TICKS(20)) != pdTRUE) continue;
        s_processing = true;
        if (s_cancel) { s_processing = false; continue; }
        if (job.clause_idx == 0 && job.req_id) audio_out_begin(job.req_id);
        sink_t sink = {.cancel = &s_cancel};
        int64_t t0 = esp_timer_get_time();
        snt_nano_config cfg; memset(&cfg, 0, sizeof(cfg));
        cfg.front_blob = model_front_blob(); cfg.dec_blob = model_dec_blob();
        cfg.arena = s_arena; cfg.arena_size = s_arena_bytes; cfg.dur_override = NULL; cfg.noise_seed = SEED;
#if SANOTTS_S3_SIMD
        snt_res_reset();
#endif
        snt_nano_stats st; memset(&st, 0, sizeof(st));
        int rc = snt_nano_synthesize(&cfg, job.ids, job.n_ids, pcm_cb, &sink, &st);
        uint32_t synth_us = (uint32_t)(esp_timer_get_time() - t0);
        if (st.arena_peak > s_arena_peak) s_arena_peak = st.arena_peak;
        if (s_cancel) {
            log_emit(TAG, LOG_WARN, "canceled id=%lu clause=%u/%u", (unsigned long)job.req_id, job.clause_idx + 1, job.clause_count);
            s_cancel = false; s_processing = false; continue;
        }
        if (rc != 0) {
            log_emit(TAG_ERR, LOG_ERROR, "synth failed id=%lu rc=%d", (unsigned long)job.req_id, rc);
            audio_out_fail(); xQueueReset(s_q);
            s_processing = false; continue;
        }
        s_last_synth_us = synth_us; s_last_samples = (uint32_t)st.samples; s_last_tokens = job.tokens;
        log_emit(TAG, LOG_INFO, "clause id=%lu %u/%u tokens=%u frames=%d samples=%d synth_us=%u first_pcm_ms=%.1f simd=%lld scalar=%lld",
                 (unsigned long)job.req_id, job.clause_idx + 1, job.clause_count, job.tokens, st.frames, st.samples,
                 (unsigned)synth_us, sink.t_first_pcm ? (double)(sink.t_first_pcm - t0) / 1000.0 : -1.0,
                 (long long)g_snt_macs_simd, (long long)g_snt_macs_scalar);
        if (job.is_last) audio_out_end_stream();
        s_processing = false;
    }
}

bool tts_init(void) {
    if (s_q) return true;
    s_q = xQueueCreateWithCaps(CFG_MAX_CLAUSES, sizeof(tts_job_t), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!s_q) { log_emit(TAG_ERR, LOG_ERROR, "clause queue alloc failed"); return false; }
    if (xTaskCreatePinnedToCore(tts_task, "tts", CFG_TTS_STACK, NULL, CFG_TTS_PRIO, &s_task, CFG_TTS_CORE) != pdPASS) return false;
    log_emit("[BOOT]", LOG_INFO, "tts task core=%d prio=%d stack=%d queue=%d", CFG_TTS_CORE, CFG_TTS_PRIO, CFG_TTS_STACK, CFG_MAX_CLAUSES);
    return true;
}
bool tts_submit(const tts_job_t *job) { return s_q && xQueueSend(s_q, job, 0) == pdTRUE; }
int tts_queue_len(void) { return s_q ? (int)uxQueueMessagesWaiting(s_q) : 0; }
bool tts_is_processing(void) { return s_processing || tts_queue_len() > 0; }
void tts_stop_current(void) { s_cancel = true; if (s_q) xQueueReset(s_q); }
void tts_get_arena(size_t *bytes, size_t *peak) { if (bytes) *bytes = s_arena_bytes; if (peak) *peak = s_arena_peak; }
const void *tts_arena_ptr(void) { return s_arena; }
size_t tts_arena_size(void) { return s_arena_bytes; }
void tts_get_last(uint32_t *synth_us, uint32_t *samples, int32_t *tokens) {
    if (synth_us) *synth_us = s_last_synth_us;
    if (samples) *samples = s_last_samples;
    if (tokens) *tokens = s_last_tokens;
}
