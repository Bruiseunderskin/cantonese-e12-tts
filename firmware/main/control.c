/* Core 0 control layer: request queueing, G2P (M2), busy/backpressure, stats. */
#include "control.h"
#include <inttypes.h>
#include <stdio.h>
#include <string.h>
#include "audio_out.h"
#include "bench.h"
#include "config.h"
#include "dialogue.h"
#include "dict.h"
#include "esp_heap_caps.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "log_ring.h"
#include "model_partition.h"
#include "normalize.h"
#include "pcm_ring.h"
#include "stt.h"
#include "tts.h"
#include "wifi_ctrl.h"

static const char *TAG = "[TTS]";
static const char *TAG_G = "[G2P]";
static uint32_t s_next_id = 1, s_active_id;
static uint32_t s_requests, s_completed, s_canceled, s_errors, s_unknown_total;
static uint32_t s_last_tokens, s_last_clauses, s_last_first_audio_ms, s_last_playback_ms, s_last_g2p_us;
static double s_last_audio_s, s_last_rtf;
static uint32_t s_ticks;

bool control_is_busy(void) { return s_active_id != 0 || tts_is_processing() || !audio_out_is_idle() || bench_is_running() || stt_is_active(); }
uint32_t control_queue_len(void) { return (uint32_t)tts_queue_len(); }

static ctrl_err_t enqueue_jobs(tts_job_t *jobs, int clauses, uint32_t req_id, int tokens, int unknown, int64_t g2p_us) {
    s_active_id = req_id; s_requests++;
    for (int i = 0; i < clauses; i++) {
        if (!tts_submit(&jobs[i])) {
            tts_stop_current(); audio_out_stop(); s_active_id = 0; s_errors++;
            return CTRL_BUSY;
        }
    }
    s_last_tokens = (uint32_t)tokens; s_last_clauses = (uint32_t)clauses; s_unknown_total += (uint32_t)unknown;
    s_last_g2p_us = (uint32_t)g2p_us;
    log_emit(TAG, LOG_INFO, "enqueue id=%lu clauses=%d tokens=%d unknown=%d g2p_us=%lld", (unsigned long)req_id,
             clauses, tokens, unknown, (long long)g2p_us);
    return CTRL_OK;
}

ctrl_err_t control_say_text(const char *text, int source, uint32_t *req_id, int *clauses, int *tokens, int *unknown) {
    if (!text || !*text) return CTRL_INVALID;
    if (control_is_busy()) return CTRL_BUSY;
    norm_clause_t *cs = heap_caps_calloc(CFG_MAX_CLAUSES, sizeof(*cs), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    tts_job_t *jobs = heap_caps_calloc(CFG_MAX_CLAUSES, sizeof(*jobs), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!cs || !jobs) { if (cs) heap_caps_free(cs); if (jobs) heap_caps_free(jobs); return CTRL_IO; }
    int nc = norm_split_clauses(text, cs, CFG_MAX_CLAUSES);
    if (nc <= 0) { heap_caps_free(cs); heap_caps_free(jobs); return CTRL_INVALID; }
    int total_tok = 0, total_unk = 0; int64_t g2p_sum = 0; ctrl_err_t err = CTRL_OK;
    uint32_t rid = s_next_id++;
    for (int i = 0; i < nc; i++) {
        g2p_result_t *r = g2p_result_alloc();
        if (!r) { err = CTRL_IO; break; }
        int64_t t0 = esp_timer_get_time();
        int rc = g2p_tokenize(cs[i].text, r);
        g2p_sum += esp_timer_get_time() - t0;
        if (rc != 0) { log_emit(TAG_G, LOG_WARN, "clause %d tokenize error: %s", i, r->errmsg); g2p_result_free(r); err = CTRL_INVALID; break; }
        if (r->n_ids > CFG_CLAUSE_MAX_IDS) { g2p_result_free(r); err = CTRL_TOO_LONG; break; }
        tts_job_t *j = &jobs[i];
        memset(j, 0, sizeof(*j));
        memcpy(j->ids, r->ids, (size_t)r->n_ids * sizeof(int32_t));
        j->n_ids = (uint16_t)r->n_ids; j->tokens = (uint16_t)r->n_ids; j->clause_idx = (uint8_t)i;
        j->clause_count = (uint8_t)nc; j->is_last = (i == nc - 1) ? 1 : 0; j->req_id = rid;
        total_tok += r->n_ids; total_unk += r->unknown_total;
        log_emit(TAG_G, LOG_INFO, "clause=%d chars=%d tokens=%d unknown=%d jyutping=%s", i, r->input_codepoints, r->n_ids, r->unknown_total, r->jyutping);
        g2p_result_free(r);
    }
    if (err == CTRL_OK) {
        if (source == CTRL_SRC_SERIAL) log_emit(TAG, LOG_INFO, "input source=serial text=\"%s\"", text);
        else log_emit(TAG, LOG_INFO, "input source=web bytes=%u", (unsigned)strlen(text));
        err = enqueue_jobs(jobs, nc, rid, total_tok, total_unk, g2p_sum);
        if (err == CTRL_OK) { *req_id = rid; *clauses = nc; *tokens = total_tok; *unknown = total_unk; }
    }
    heap_caps_free(cs); heap_caps_free(jobs);
    if (err != CTRL_OK) { if (err != CTRL_BUSY) s_errors++; }
    return err;
}

ctrl_err_t control_say_ids(const char *ids_str, uint32_t *req_id, int *tokens) {
    if (!ids_str || !*ids_str) return CTRL_INVALID;
    if (control_is_busy()) return CTRL_BUSY;
    tts_job_t *j = heap_caps_calloc(1, sizeof(*j), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!j) return CTRL_IO;
    const char *p = ids_str; if (!strncmp(p, "ids:", 4)) p += 4; else if (!strncmp(p, "ids ", 4)) p += 4;
    int n = 0;
    while (*p && n < CFG_CLAUSE_MAX_IDS) {
        while (*p == ',' || *p == ' ') p++;
        if (!*p) break;
        char *end = NULL; long v = strtol(p, &end, 10);
        if (end == p || v < 0 || v > 130) { heap_caps_free(j); return CTRL_INVALID; }
        j->ids[n++] = (int32_t)v; p = end;
    }
    if (n == 0) { heap_caps_free(j); return CTRL_INVALID; }
    uint32_t rid = s_next_id++;
    j->n_ids = (uint16_t)n; j->tokens = (uint16_t)n; j->clause_idx = 0; j->clause_count = 1; j->is_last = 1; j->req_id = rid;
    ctrl_err_t err = enqueue_jobs(j, 1, rid, n, 0, 0);
    heap_caps_free(j);
    if (err == CTRL_OK) { *req_id = rid; *tokens = n; log_emit(TAG, LOG_INFO, "input source=serial ids n=%d", n); }
    return err;
}

int control_g2p_preview(const char *text, g2p_result_t **out) {
    if (!text || !*text) return -1;
    g2p_result_t *r = g2p_result_alloc();
    if (!r) return -2;
    *out = r;
    return g2p_tokenize(text, r);
}

void control_stop(void) {
    bool was = s_active_id != 0 || tts_is_processing() || !audio_out_is_idle();
    tts_stop_current();
    bench_cancel();
    audio_out_stop();
    stt_stop_listen();
    dialogue_request_cancel();
    s_active_id = 0;
    if (was) s_canceled++;
    log_emit(TAG, LOG_INFO, "stop active=%d", was ? 1 : 0);
}

void control_tick(void) {
    if (++s_ticks % 5 == 0 && s_active_id && !tts_is_processing()) {
        if (audio_out_request_failed()) {
            log_emit(TAG, LOG_ERROR, "failed id=%lu synth error", (unsigned long)s_active_id);
            s_active_id = 0; s_errors++;
        } else if (audio_out_request_done()) {
            uint32_t played = 0, under = 0, first = 0, done = 0;
            audio_out_snapshot(&played, &under, &first, &done);
            s_last_first_audio_ms = first / 1000; s_last_playback_ms = done / 1000;
            s_last_audio_s = (double)played / (double)CFG_SAMPLE_RATE;
            s_last_rtf = played ? ((double)done / 1e6) / s_last_audio_s : 0.0;
            log_emit(TAG, LOG_INFO, "done id=%lu audio_s=%.4f playback_ms=%u first_audio_ms=%u playback_rtf=%.4f underruns=%lu",
                     (unsigned long)s_active_id, s_last_audio_s, (unsigned)s_last_playback_ms,
                     (unsigned)s_last_first_audio_ms, s_last_rtf, (unsigned long)under);
            s_active_id = 0; s_completed++;
        } else if (audio_out_is_idle()) {
            /* Synthesis aborted before playback began; clear the request instead of sticking busy. */
            log_emit(TAG, LOG_ERROR, "failed id=%lu no audio", (unsigned long)s_active_id);
            s_active_id = 0; s_errors++;
        }
    }
}

void control_set_volume(int pct) { audio_out_set_volume(pct); log_emit("[I2S]", LOG_INFO, "volume=%d", audio_out_get_volume()); }
int control_get_volume(void) { return audio_out_get_volume(); }
bool control_bench_start(void) {
    if (control_is_busy()) return false;
    return bench_start();
}
void control_reset_stats(void) {
    s_requests = s_completed = s_canceled = s_errors = s_unknown_total = 0;
    s_last_tokens = s_last_clauses = s_last_first_audio_ms = s_last_playback_ms = s_last_g2p_us = 0;
    s_last_audio_s = s_last_rtf = 0; log_reset_stats(); bench_reset_stats();
    log_emit("[BOOT]", LOG_INFO, "stats reset");
}

void control_status_json(char *buf, size_t n) {
    uint32_t played = 0, under = 0, first = 0, done = 0;
    audio_out_snapshot(&played, &under, &first, &done);
    const char *dip = wifi_ctrl_ip(); const char *dmode = wifi_ctrl_mode();
    snprintf(buf, n,
        "{\"ok\":true,\"state\":\"%s\",\"busy\":%s,\"active_req\":%lu,\"queue\":%d,\"ring\":%lu,\"volume\":%d,"
        "\"model_version\":%d,\"token_version\":%d,\"dict_format\":%d,\"dict_bytes\":%lu,"
        "\"heap_free\":%u,\"heap_min\":%u,\"psram_free\":%u,"
        "\"wifi_mode\":\"%s\",\"wifi_ip\":\"%s\","
        "\"requests\":%lu,\"completed\":%lu,\"canceled\":%lu,\"errors\":%lu,\"unknown_total\":%lu,"
        "\"last_tokens\":%lu,\"last_clauses\":%lu,\"last_audio_s\":%.4f,\"last_rtf\":%.4f,"
        "\"last_first_audio_ms\":%lu,\"last_playback_ms\":%lu,\"last_g2p_us\":%lu,\"underruns\":%lu,"
        "\"bench_running\":%s,\"bench_done\":%s,"
        "\"stt_state\":\"%s\",\"stt_available\":%s,\"dialogue_state\":\"%s\",\"llm_configured\":%s}",
        bench_is_running() ? "bench" : (!audio_out_is_idle() ? "play" : (s_active_id ? "synth" : "idle")),
        control_is_busy() ? "true" : "false", (unsigned long)s_active_id, tts_queue_len(),
        (unsigned long)pcm_ring_level(), audio_out_get_volume(), CFG_MODEL_VERSION, CFG_TOKEN_VERSION,
        CFG_DICT_FORMAT, (unsigned long)dict_bytes(),
        (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
        (unsigned)heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
        (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM),
        dmode ? dmode : "off", dip ? dip : "0.0.0.0",
        (unsigned long)s_requests, (unsigned long)s_completed, (unsigned long)s_canceled, (unsigned long)s_errors,
        (unsigned long)s_unknown_total, (unsigned long)s_last_tokens, (unsigned long)s_last_clauses,
        s_last_audio_s, s_last_rtf, (unsigned long)s_last_first_audio_ms, (unsigned long)s_last_playback_ms,
        (unsigned long)s_last_g2p_us, (unsigned long)under, bench_is_running() ? "true" : "false",
        bench_has_result() ? "true" : "false",
        stt_state_name(), stt_available() ? "true" : "false",
        dialogue_state_name(), dialogue_llm_configured() ? "true" : "false");
}

void control_log_status(void) {
    uint32_t under = 0, played = 0, first = 0, done = 0; audio_out_snapshot(&played, &under, &first, &done);
    log_emit("[BOOT]", LOG_INFO, "status state=%s active=%lu queue=%d ring=%lu vol=%d wifi=%s ip=%s heap_free=%u heap_min=%u psram_free=%u req=%lu done=%lu cancel=%lu underruns=%lu last_rtf=%.4f first_audio_ms=%lu",
             s_active_id ? "busy" : "idle", (unsigned long)s_active_id, tts_queue_len(),
             (unsigned long)pcm_ring_level(), audio_out_get_volume(), wifi_ctrl_mode(), wifi_ctrl_ip(),
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
             (unsigned)heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM), (unsigned long)s_requests,
             (unsigned long)s_completed, (unsigned long)s_canceled, (unsigned long)under, s_last_rtf,
             (unsigned long)s_last_first_audio_ms);
}
void control_log_mem(void) {
    size_t ab = 0, ap = 0; tts_get_arena(&ab, &ap);
    log_emit("[MEM]", LOG_INFO, "heap_free=%u heap_min=%u heap_largest=%u psram_free=%u psram_largest=%u arena_bytes=%u arena_peak=%u stack_main=%u",
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
             (unsigned)heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
             (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM),
             (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_SPIRAM),
             (unsigned)ab, (unsigned)ap, (unsigned)uxTaskGetStackHighWaterMark(NULL));
}
