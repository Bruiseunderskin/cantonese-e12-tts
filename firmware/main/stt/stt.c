/* Stage 3 STT service implementation (Core1 task, PSRAM state, flash-mapped model). */
#include "stt.h"
#include <inttypes.h>
#include <math.h>
#include <stdio.h>
#include <string.h>

#include "audio_in.h"
#include "audio_out.h"
#include "config.h"
#include "control.h"
#include "dialogue.h"
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/idf_additions.h"
#include "freertos/task.h"
#include "log_ring.h"
#include "stt_decode.h"
#include "stt_features.h"
#include "stt_format.h"
#include "stt_model.h"
#include "stt_partition.h"
#include "vad.h"

static const char *TAG = "[STT]";
static const char *TAG_ERR = "[ERROR]";

static bool s_available;
static stt_mapped_t s_model_map, s_lm_map;
static stt_model_t *s_model;
static void *s_model_blob;
static size_t s_model_blob_cap;
static stt_lm_t s_lm;
static void *s_model_ws, *s_decode_ws;
static stt_features_t *s_feat;
static int16_t *s_preroll;
static stt_ctc_state_t *s_ctc;
static vad_t s_vad;
static TaskHandle_t s_task;
static volatile stt_state_t s_state = STT_STATE_IDLE;
static volatile bool s_cancel;
static bool s_inited;

static char s_text[STT_TEXT_MAX];
static char s_partial[STT_TEXT_MAX];
static char s_command[24];
static char s_error[64];
static float s_conf, s_frame_conf, s_coverage, s_duration_ms, s_rtf;
static int s_tokens, s_unknown;
static bool s_overflow;
static uint32_t s_compute_us, s_samples_fed, s_utterances, s_enc_frames;
static int32_t s_first_partial_ms = -1, s_final_ms = -1, s_total_ms = -1;
static int16_t *s_test_pcm;
static size_t s_test_samples;
static volatile bool s_test_pending;
static int s_last_partial_tokens;
static int s_preroll_len;
static int64_t s_speech_start_us, s_speech_end_us, s_first_partial_us;
static int64_t s_last_partial_decode_us;
static uint32_t s_vad_db_x10;

static void json_escape(char *dst, size_t cap, const char *src) {
    size_t o = 0;
    if (!cap) return;
    for (const unsigned char *p = (const unsigned char *)src; p && *p && o + 8 < cap; p++) {
        unsigned char c = *p;
        if (c == '"' || c == '\\') { dst[o++] = '\\'; dst[o++] = (char)c; }
        else if (c == '\n') { dst[o++] = '\\'; dst[o++] = 'n'; }
        else if (c == '\r') { dst[o++] = '\\'; dst[o++] = 'r'; }
        else if (c < 0x20) { o += (size_t)snprintf(dst + o, cap - o, "\\u%04x", c); }
        else dst[o++] = (char)c;
    }
    dst[o] = 0;
}

bool stt_available(void) { return s_available; }
stt_state_t stt_state(void) { return __atomic_load_n(&s_state, __ATOMIC_ACQUIRE); }
bool stt_is_listening(void) { return stt_state() == STT_STATE_LISTENING || stt_state() == STT_STATE_STT; }
bool stt_is_active(void) { return stt_state() != STT_STATE_IDLE && stt_state() != STT_STATE_ERROR; }
const char *stt_last_text(void) { return s_text; }
const char *stt_last_partial(void) { return s_partial; }
float stt_last_confidence(void) { return s_conf; }
float stt_last_rtf(void) { return s_rtf; }
const char *stt_state_name(void) {
    switch (stt_state()) {
        case STT_STATE_LISTENING: return "listening";
        case STT_STATE_STT: return "stt";
        case STT_STATE_ERROR: return "error";
        default: return "idle";
    }
}

static void reset_engine(void) {
    stt_features_reset(s_feat);
    stt_model_reset(s_model);
    stt_ctc_reset(s_ctc);
    s_text[0] = 0; s_partial[0] = 0; s_command[0] = 0;
    s_conf = s_frame_conf = s_coverage = s_rtf = s_duration_ms = 0.0f;
    s_tokens = s_unknown = 0; s_overflow = false;
    s_compute_us = s_samples_fed = s_enc_frames = 0;
    s_first_partial_ms = -1; s_final_ms = -1; s_total_ms = -1;
    s_last_partial_tokens = 0;
    s_first_partial_us = 0;
    s_last_partial_decode_us = 0;
}

static void update_partial(void) {
    stt_ctc_finalize(s_ctc);
    stt_decode_result_t res;
    if (stt_decode_tokens(&s_lm, s_ctc->toks, s_ctc->n, s_decode_ws, &res) != 0) return;
    snprintf(s_partial, sizeof(s_partial), "%s", res.text);
    if (s_first_partial_us == 0 && s_partial[0] && s_speech_start_us) {
        s_first_partial_us = esp_timer_get_time();
        s_first_partial_ms = (int32_t)((s_first_partial_us - s_speech_start_us) / 1000);
        log_emit(TAG, LOG_INFO, "first_partial_ms=%ld tokens=%d", (long)s_first_partial_ms, s_ctc->n);
    }
}

static void feed_float(const float *f, int n) {
    int pos = 0;
    while (pos < n) {
        int take = n - pos;
        if (take > 480) take = 480;
        float mels[4 * STT_FEAT_MELS];
        int64_t t0 = esp_timer_get_time();
        int got = stt_features_push(s_feat, f + pos, take, mels, 4);
        for (int g = 0; g < got; g++) {
            stt_logits_t lg;
            if (stt_model_push_mel(s_model, mels + (size_t)g * STT_FEAT_MELS, &lg)) {
                stt_ctc_push_frame(s_ctc, &lg);
                s_enc_frames++;
            }
        }
        s_compute_us += (uint32_t)(esp_timer_get_time() - t0);
        s_samples_fed += (uint32_t)take;
        pos += take;
    }
    if (s_ctc->n > s_last_partial_tokens) {
        int64_t now = esp_timer_get_time();
        /* A full soft-tone beam decode on every new token starves the mic ring;
         * refresh partials at most ~3x/s while streaming. */
        if (s_last_partial_decode_us == 0 || now - s_last_partial_decode_us >= 320000) {
            s_last_partial_tokens = s_ctc->n;
            s_last_partial_decode_us = now;
            update_partial();
        }
    }
}

static void feed_samples(const int16_t *samples, int n) {
    float f[480];
    int pos = 0;
    while (pos < n) {
        int take = n - pos; if (take > 480) take = 480;
        for (int i = 0; i < take; i++) f[i] = (float)samples[pos + i] / 32768.0f;
        feed_float(f, take);
        pos += take;
    }
}

static void preroll_add(const int16_t *samples, int n) {
    if (n >= CFG_STT_PREROLL_SAMPLES) {
        memcpy(s_preroll, samples + (n - CFG_STT_PREROLL_SAMPLES), CFG_STT_PREROLL_SAMPLES * sizeof(int16_t));
        s_preroll_len = CFG_STT_PREROLL_SAMPLES;
        return;
    }
    int keep = CFG_STT_PREROLL_SAMPLES - n;
    if (s_preroll_len > keep) {
        memmove(s_preroll, s_preroll + (s_preroll_len - keep), (size_t)keep * sizeof(int16_t));
        s_preroll_len = keep;
    }
    memcpy(s_preroll + s_preroll_len, samples, (size_t)n * sizeof(int16_t));
    s_preroll_len += n;
}

static void finalize_result(void) {
    int64_t t0 = esp_timer_get_time();
    stt_decode_result_t res;
    memset(&res, 0, sizeof(res));
    if (s_model) {
        stt_logits_t lg;
        while (stt_model_flush(s_model, &lg)) {
            stt_ctc_push_frame(s_ctc, &lg);
            s_enc_frames++;
        }
    }
    stt_ctc_finalize(s_ctc);
    int rc = stt_decode_tokens(&s_lm, s_ctc->toks, s_ctc->n, s_decode_ws, &res);
    uint32_t dec_us = (uint32_t)(esp_timer_get_time() - t0);
    if (rc == 0) {
        snprintf(s_text, sizeof(s_text), "%s", res.text);
        s_conf = res.confidence; s_coverage = res.lexical_coverage;
        s_unknown = res.unknown_count;
    } else {
        s_text[0] = 0; s_conf = 0.0f; s_coverage = 0.0f;
    }
    s_tokens = s_ctc->n; s_overflow = s_ctc->overflow != 0;
    s_frame_conf = s_ctc->conf_n ? s_ctc->conf_sum / (float)s_ctc->conf_n : 0.0f;
    s_duration_ms = (float)s_samples_fed * 1000.0f / (float)CFG_STT_SAMPLE_RATE;
    s_rtf = s_duration_ms > 0.0f ? ((float)s_compute_us / 1000.0f) / s_duration_ms : 0.0f;
    s_final_ms = s_speech_end_us ? (int32_t)((esp_timer_get_time() - s_speech_end_us) / 1000) : -1;
    s_total_ms = s_speech_start_us ? (int32_t)((esp_timer_get_time() - s_speech_start_us) / 1000) : -1;
    s_utterances++;
    const char *cmd = stt_match_local_command(s_text);
    snprintf(s_command, sizeof(s_command), "%s", cmd ? cmd : "");
    log_emit(TAG, LOG_INFO, "result dur_ms=%.0f encode_ms=%.1f rtf=%.3f decode_us=%lu tokens=%d conf=%.4f cov=%.4f unknown=%d overflow=%d first_partial_ms=%ld final_ms=%ld command=%s text=\"%s\"",
             s_duration_ms, (float)s_compute_us / 1000.0f, s_rtf, (unsigned long)dec_us, s_tokens,
             s_conf, s_coverage, s_unknown, s_overflow ? 1 : 0, (long)s_first_partial_ms,
             (long)s_final_ms, s_command[0] ? s_command : "-", s_text);
}

static void stt_task(void *arg) {
    (void)arg;
    for (;;) {
        ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
        if (!s_available) { __atomic_store_n(&s_state, STT_STATE_IDLE, __ATOMIC_RELEASE); continue; }
        if (__atomic_exchange_n(&s_test_pending, false, __ATOMIC_ACQ_REL)) {
            reset_engine();
            vad_reset(&s_vad);
            s_vad.noise_db = -45.0f;
            s_preroll_len = 0;
            s_speech_start_us = esp_timer_get_time();
            size_t n = s_test_samples > STT_TEST_MAX_SAMPLES ? STT_TEST_MAX_SAMPLES : s_test_samples;
            log_emit(TAG, LOG_INFO, "pcm test start samples=%u dur_ms=%.0f vad_path=1", (unsigned)n,
                     (float)n * 1000.0f / (float)CFG_STT_SAMPLE_RATE);
            bool had_speech = false, finished = false;
            size_t pos = 0;
            while (pos + VAD_FRAME_SAMPLES <= n && !finished) {
                float db = 0.0f;
                vad_event_t ev = vad_push(&s_vad, s_test_pcm + pos, VAD_FRAME_SAMPLES, &db);
                if (ev == VAD_EV_SPEECH_START) {
                    had_speech = true;
                    s_speech_start_us = esp_timer_get_time();
                    __atomic_store_n(&s_state, STT_STATE_STT, __ATOMIC_RELEASE);
                    log_emit(TAG, LOG_INFO, "pcm test speech_start db=%.1f", db);
                    feed_samples(s_test_pcm + pos, VAD_FRAME_SAMPLES);
                } else if (ev == VAD_EV_SPEECH) {
                    feed_samples(s_test_pcm + pos, VAD_FRAME_SAMPLES);
                } else if (ev == VAD_EV_SPEECH_END) {
                    feed_samples(s_test_pcm + pos, VAD_FRAME_SAMPLES);
                    s_speech_end_us = esp_timer_get_time();
                    finalize_result();
                    finished = true;
                }
                pos += VAD_FRAME_SAMPLES;
            }
            if (had_speech && !finished) {
                s_speech_end_us = esp_timer_get_time();
                finalize_result();
            }
            __atomic_store_n(&s_state, STT_STATE_IDLE, __ATOMIC_RELEASE);
            log_emit(TAG, LOG_INFO, "pcm test done had_speech=%d tokens=%d text=\"%s\"",
                     had_speech ? 1 : 0, s_tokens, s_text);
            continue;
        }
        s_cancel = false;
        reset_engine();
        vad_reset(&s_vad);
        s_preroll_len = 0;
        s_speech_start_us = 0; s_speech_end_us = 0;
        /* I2S enable produces a full-scale startup transient (observed db=-11.8
         * on COM6). Discard warm-up frames and calibrate the VAD noise floor
         * from the steady half so a click does not immediately end Listen. */
        int16_t warm[VAD_FRAME_SAMPLES];
        int frame_ms = VAD_FRAME_SAMPLES * 1000 / CFG_STT_SAMPLE_RATE;
        int warm_frames = (CFG_STT_WARMUP_MS + frame_ms - 1) / frame_ms;
        if (warm_frames < 1) warm_frames = 1;
        float warm_db[32];
        int warm_db_n = 0;
        for (int wi = 0; wi < warm_frames && !s_cancel;) {
            int wn = audio_in_read(warm, VAD_FRAME_SAMPLES, 50);
            if (wn <= 0) continue;
            wi++;
            if (wi > warm_frames / 2 && warm_db_n < (int)(sizeof(warm_db) / sizeof(warm_db[0]))) {
                double acc = 0.0;
                for (int j = 0; j < wn; j++) {
                    double x = (double)warm[j] / 32768.0;
                    acc += x * x;
                }
                warm_db[warm_db_n++] = 20.0f * log10f((float)sqrt(acc / (double)wn) + 1e-6f);
            }
        }
        if (warm_db_n > 0) {
            for (int i = 1; i < warm_db_n; i++) {
                float key = warm_db[i];
                int j = i - 1;
                while (j >= 0 && warm_db[j] > key) { warm_db[j + 1] = warm_db[j]; j--; }
                warm_db[j + 1] = key;
            }
            float ndb = warm_db[warm_db_n / 2];
            if (ndb < -70.0f) ndb = -70.0f;
            if (ndb > -30.0f) ndb = -30.0f;
            s_vad.noise_db = ndb;
            log_emit(TAG, LOG_INFO, "mic warmup_ms=%d noise_db=%.1f frames=%d min=%.1f max=%.1f", CFG_STT_WARMUP_MS, ndb, warm_db_n, warm_db[0], warm_db[warm_db_n - 1]);
        }
        int64_t listen_t0 = esp_timer_get_time();
        bool had_speech = false, finished = false, timed_out = false;
        while (!s_cancel && !finished) {
            int16_t chunk[VAD_FRAME_SAMPLES];
            int n = audio_in_read(chunk, VAD_FRAME_SAMPLES, 50);
            if (!had_speech && (esp_timer_get_time() - listen_t0) / 1000 > CFG_STT_LISTEN_TIMEOUT_MS) {
                timed_out = true;
                break;
            }
            if (n <= 0) continue;
            float db = 0.0f;
            vad_event_t ev = vad_push(&s_vad, chunk, n, &db);
            s_vad_db_x10 = (uint32_t)((db + 100.0f) * 10.0f);
            if (ev == VAD_EV_SPEECH_START) {
                had_speech = true;
                __atomic_store_n(&s_state, STT_STATE_STT, __ATOMIC_RELEASE);
                dialogue_on_stt_start();
                reset_engine();
                s_speech_start_us = esp_timer_get_time();
                log_emit(TAG, LOG_INFO, "speech_start db=%.1f preroll=%d", db, s_preroll_len);
                if (s_preroll_len > 0) feed_samples(s_preroll, s_preroll_len);
                feed_samples(chunk, n);
            } else if (ev == VAD_EV_SPEECH) {
                feed_samples(chunk, n);
            } else if (ev == VAD_EV_SPEECH_END) {
                feed_samples(chunk, n);
                s_speech_end_us = esp_timer_get_time();
                finalize_result();
                finished = true;
            } else if (!had_speech) {
                preroll_add(chunk, n);
            }
        }
        audio_in_stop();
        __atomic_store_n(&s_state, STT_STATE_IDLE, __ATOMIC_RELEASE);
        if (s_cancel) {
            log_emit(TAG, LOG_INFO, "listen canceled");
            dialogue_on_listen_end();
            continue;
        }
        if (timed_out || !had_speech) {
            log_emit(TAG, LOG_INFO, "no_speech timeout=%d", timed_out ? 1 : 0);
            dialogue_on_listen_end();
            continue;
        }
        if (s_command[0]) {
            log_emit(TAG, LOG_INFO, "local_command=%s", s_command);
            dialogue_handle_local_command(s_command);
            dialogue_on_listen_end();
        } else {
            dialogue_on_transcript(s_text, s_conf);
        }
    }
}

bool stt_init(void) {
    if (s_inited) return s_available;
    s_inited = true;
    memset(s_text, 0, sizeof(s_text)); memset(s_partial, 0, sizeof(s_partial));
    s_model_ws = heap_caps_aligned_alloc(16, stt_model_workspace_bytes(), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    s_decode_ws = heap_caps_aligned_alloc(16, stt_decode_workspace_bytes(), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    s_feat = heap_caps_aligned_alloc(16, sizeof(stt_features_t), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    s_preroll = heap_caps_aligned_alloc(16, CFG_STT_PREROLL_SAMPLES * sizeof(int16_t), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    s_ctc = heap_caps_calloc(1, sizeof(*s_ctc), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!s_model_ws || !s_decode_ws || !s_feat || !s_preroll || !s_ctc) {
        log_emit(TAG_ERR, LOG_ERROR, "stt psram alloc failed (model_ws=%u decode_ws=%u feat=%u preroll=%u)",
                 (unsigned)stt_model_workspace_bytes(), (unsigned)stt_decode_workspace_bytes(),
                 (unsigned)sizeof(stt_features_t), (unsigned)(CFG_STT_PREROLL_SAMPLES * 2));
        return false;
    }
    if (stt_partition_load_model(&s_model_map) != ESP_OK) { log_emit(TAG_ERR, LOG_WARN, "stt unavailable: model partition"); return false; }
    if (stt_partition_load_lm(&s_lm_map) != ESP_OK) { log_emit(TAG_ERR, LOG_WARN, "stt unavailable: lm partition"); stt_partition_unmap(&s_model_map); return false; }
    /* Flash-mapped mmap weights are cache-cold: each 25fps frame streams the
     * full 1.77MB weight blob, dominating encode time. Copy once to PSRAM. */
    s_model_blob = heap_caps_aligned_alloc(16, s_model_map.size, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    s_model_blob_cap = s_model_blob ? s_model_map.size : 0;
    if (!s_model_blob) {
        log_emit(TAG_ERR, LOG_ERROR, "stt model psram copy alloc failed bytes=%u", (unsigned)s_model_map.size);
        stt_partition_unmap(&s_model_map); stt_partition_unmap(&s_lm_map);
        return false;
    }
    memcpy(s_model_blob, s_model_map.base, s_model_map.size);
    s_model = stt_model_create(s_model_ws, stt_model_workspace_bytes());
    int mrc = s_model ? stt_model_bind(s_model, s_model_blob, s_model_map.size) : -99;
    int lrc = mrc == 0 ? stt_lm_bind(&s_lm, s_lm_map.base, s_lm_map.size) : -98;
    if (mrc != 0 || lrc != 0) {
        snprintf(s_error, sizeof(s_error), "model_bind=%d lm_bind=%d", mrc, lrc);
        log_emit(TAG_ERR, LOG_WARN, "stt unavailable: %s", s_error);
        stt_partition_unmap(&s_model_map); stt_partition_unmap(&s_lm_map);
        return false;
    }
    float mean = stt_model_input_mean(s_model), std = stt_model_input_std(s_model);
    stt_features_init(s_feat, mean, std);
    vad_init(&s_vad, CFG_STT_SAMPLE_RATE, CFG_STT_SILENCE_MS, CFG_STT_MAX_MS);
    if (xTaskCreatePinnedToCoreWithCaps(stt_task, "stt", CFG_STT_STACK, NULL, CFG_STT_PRIO, &s_task,
                                        CFG_STT_CORE, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT) != pdPASS) {
        log_emit(TAG_ERR, LOG_ERROR, "stt task create failed");
        stt_partition_unmap(&s_model_map); stt_partition_unmap(&s_lm_map);
        return false;
    }
    s_available = true;
    const stt_model_header_t *mh = (const stt_model_header_t *)s_model_blob;
    log_emit(TAG, LOG_INFO, "stt init ok model_blob=%u model_src=psram params=%lu vocab_v=%u input_mean=%.3f std=%.3f psram_ws=%u+%u task_core=%d stack=%d vad=energy silence_ms=%d max_ms=%d",
             (unsigned)mh->total_size, (unsigned long)mh->total_params,
             (unsigned)STT_VOCAB_VERSION, mean, std, (unsigned)stt_model_workspace_bytes(),
             (unsigned)stt_decode_workspace_bytes(), CFG_STT_CORE, CFG_STT_STACK, CFG_STT_SILENCE_MS, CFG_STT_MAX_MS);
    return true;
}

int16_t *stt_test_begin(size_t n_samples) {
    if (!s_inited || !s_available || stt_is_active() || s_test_pending) return NULL;
    if (n_samples == 0 || n_samples > STT_TEST_MAX_SAMPLES) return NULL;
    if (!s_test_pcm) {
        s_test_pcm = heap_caps_aligned_alloc(16, STT_TEST_MAX_SAMPLES * sizeof(int16_t),
                                             MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
        if (!s_test_pcm) return NULL;
    }
    s_test_samples = n_samples;
    return s_test_pcm;
}

bool stt_test_start(size_t n_samples) {
    if (!s_inited || !s_available || stt_is_active() || !s_test_pcm) return false;
    if (n_samples == 0 || n_samples > STT_TEST_MAX_SAMPLES || n_samples != s_test_samples) return false;
    __atomic_store_n(&s_test_pending, true, __ATOMIC_RELEASE);
    if (s_task) xTaskNotifyGive(s_task);
    return true;
}

bool stt_reload_model(void) {
    if (!s_inited || !s_available || !s_model || !s_model_blob) return false;
    if (stt_is_active()) { log_emit(TAG, LOG_WARN, "model reload rejected: active state=%s", stt_state_name()); return false; }
    stt_mapped_t nm, nl;
    /* Unmap old mappings before remapping the same partitions; keeping both
     * mappings alive can alias the flash-mmap region. If the new blob is
     * invalid the service is marked unavailable until reboot. */
    stt_partition_unmap(&s_model_map);
    stt_partition_unmap(&s_lm_map);
    if (stt_partition_load_model(&nm) != ESP_OK) {
        s_available = false;
        snprintf(s_error, sizeof(s_error), "reload: model partition invalid");
        log_emit(TAG_ERR, LOG_WARN, "model reload: model partition invalid");
        return false;
    }
    if (stt_partition_load_lm(&nl) != ESP_OK) {
        stt_partition_unmap(&nm);
        s_available = false;
        snprintf(s_error, sizeof(s_error), "reload: lm partition invalid");
        log_emit(TAG_ERR, LOG_WARN, "model reload: lm partition invalid");
        return false;
    }
    if (nm.size > s_model_blob_cap) {
        log_emit(TAG_ERR, LOG_ERROR, "model reload too large bytes=%u cap=%u", (unsigned)nm.size, (unsigned)s_model_blob_cap);
        stt_partition_unmap(&nm); stt_partition_unmap(&nl);
        s_available = false;
        return false;
    }
    memcpy(s_model_blob, nm.base, nm.size);
    int mrc = stt_model_bind(s_model, s_model_blob, nm.size);
    int lrc = mrc == 0 ? stt_lm_bind(&s_lm, nl.base, nl.size) : -98;
    if (mrc != 0 || lrc != 0) {
        log_emit(TAG_ERR, LOG_ERROR, "model reload bind failed model=%d lm=%d", mrc, lrc);
        stt_partition_unmap(&nm); stt_partition_unmap(&nl);
        s_available = false;
        snprintf(s_error, sizeof(s_error), "reload bind failed model=%d lm=%d", mrc, lrc);
        return false;
    }
    s_model_map = nm;
    s_lm_map = nl;
    stt_features_init(s_feat, stt_model_input_mean(s_model), stt_model_input_std(s_model));
    reset_engine();
    const stt_model_header_t *mh = (const stt_model_header_t *)s_model_blob;
    log_emit(TAG, LOG_INFO, "model reload ok bytes=%u params=%lu model_version=%lu",
             (unsigned)mh->total_size, (unsigned long)mh->total_params, (unsigned long)mh->model_version);
    return true;
}

bool stt_start_listen(void) {
    if (!s_available) { log_emit(TAG, LOG_WARN, "listen rejected: stt unavailable"); return false; }
    if (stt_is_active()) { log_emit(TAG, LOG_WARN, "listen rejected: already active state=%s", stt_state_name()); return false; }
    if (dialogue_state() != DLG_IDLE && dialogue_state() != DLG_ERROR) {
        log_emit(TAG, LOG_WARN, "listen rejected: dialogue %s", dialogue_state_name());
        return false;
    }
    if (control_is_busy() || !audio_out_is_idle()) { log_emit(TAG, LOG_WARN, "listen rejected: half-duplex busy"); return false; }
    if (!audio_in_init()) { log_emit(TAG_ERR, LOG_ERROR, "listen rejected: mic init failed"); return false; }
    if (!audio_in_start()) { log_emit(TAG_ERR, LOG_ERROR, "listen rejected: mic start failed"); return false; }
    s_text[0] = 0; s_partial[0] = 0; s_command[0] = 0; s_conf = 0.0f;
    __atomic_store_n(&s_state, STT_STATE_LISTENING, __ATOMIC_RELEASE);
    dialogue_on_listen_start();
    log_emit(TAG, LOG_INFO, "listen start (explicit trigger, raw audio stays on device)");
    if (s_task) xTaskNotifyGive(s_task);
    return true;
}

void stt_stop_listen(void) {
    if (!stt_is_active()) return;
    s_cancel = true;
    if (audio_in_is_running()) audio_in_stop();
    __atomic_store_n(&s_state, STT_STATE_IDLE, __ATOMIC_RELEASE);
    log_emit(TAG, LOG_INFO, "stop requested");
}

void stt_status_json(char *buf, size_t n) {
    char esc_text[STT_TEXT_MAX * 2], esc_partial[STT_TEXT_MAX * 2], esc_err[160];
    json_escape(esc_text, sizeof(esc_text), s_text);
    json_escape(esc_partial, sizeof(esc_partial), s_partial);
    json_escape(esc_err, sizeof(esc_err), s_error);
    snprintf(buf, n,
        "{\"ok\":true,\"available\":%s,\"state\":\"%s\",\"mic\":%s,\"listening\":%s,"
        "\"model_version\":%u,\"token_version\":%u,\"vocab_v\":%u,"
        "\"partial\":\"%s\",\"text\":\"%s\",\"confidence\":%.4f,\"frame_confidence\":%.4f,"
        "\"lexical_coverage\":%.4f,\"tokens\":%d,\"unknown\":%d,\"overflow\":%s,"
        "\"duration_ms\":%.1f,\"compute_us\":%lu,\"rtf\":%.4f,"
        "\"first_partial_ms\":%ld,\"final_ms\":%ld,\"total_ms\":%ld,"
        "\"utterances\":%lu,\"enc_frames\":%lu,\"mic_overruns\":%lu,"
        "\"command\":\"%s\",\"error\":\"%s\",\"dialogue\":\"%s\"}",
        s_available ? "true" : "false", stt_state_name(),
        audio_in_is_running() ? "true" : "false", stt_is_listening() ? "true" : "false",
        (unsigned)STT_MODEL_VERSION, (unsigned)STT_TOKEN_VERSION, (unsigned)STT_VOCAB_VERSION,
        esc_partial, esc_text, s_conf, s_frame_conf, s_coverage, s_tokens, s_unknown,
        s_overflow ? "true" : "false", s_duration_ms, (unsigned long)s_compute_us, s_rtf,
        (long)s_first_partial_ms, (long)s_final_ms, (long)s_total_ms,
        (unsigned long)s_utterances, (unsigned long)s_enc_frames, (unsigned long)audio_in_overruns(),
        s_command, esc_err, dialogue_state_name());
}

void stt_log_status(void) {
    log_emit(TAG, LOG_INFO, "status available=%d state=%s mic=%d partial_len=%u text_len=%u conf=%.4f rtf=%.4f utterances=%lu psram=%u",
             s_available ? 1 : 0, stt_state_name(), audio_in_is_running() ? 1 : 0,
             (unsigned)strlen(s_partial), (unsigned)strlen(s_text), s_conf, s_rtf,
             (unsigned long)s_utterances,
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
}
