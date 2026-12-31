/* Stage 3 M6 dialogue: local STT text -> text-only cloud LLM -> on-device TTS.
 * Half-duplex; offline local commands (stop/volume/replay/status) work without
 * network. Streaming SSE responses are split into sentences and spoken one by
 * one through control_say_text (existing G2P/TTS). Raw audio never sent. */
#include "dialogue.h"
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "audio_out.h"
#include "config.h"
#include "control.h"
#include "esp_heap_caps.h"
#include "esp_http_client.h"
#include "esp_crt_bundle.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/idf_additions.h"
#include "freertos/task.h"
#include "dialogue_parse.h"
#include "log_ring.h"
#include "stt_decode.h"

#if __has_include("secrets_stt.h")
#include "secrets_stt.h"
#endif
#ifndef STT_LLM_URL
#define STT_LLM_URL ""
#endif
#ifndef STT_LLM_API_KEY
#define STT_LLM_API_KEY ""
#endif
#ifndef STT_LLM_MODEL
#define STT_LLM_MODEL "gpt-4o-mini"
#endif
#ifndef STT_LLM_SYSTEM
#define STT_LLM_SYSTEM "\xE4\xBD\xA0\xE4\xBF\x82\xE7\xB2\xB5\xE8\xAA\x9E\xE8\xAA\x9E\xE9\x9F\xB3\xE5\x8A\xA9\xE7\x90\x86"
#endif

static const char *TAG = "[DLG]";
static const char *TAG_ERR = "[ERROR]";

static volatile dialogue_state_t s_state = DLG_IDLE;
static char s_error[96];
static char s_pending[512];
static char *s_last_reply;
static volatile bool s_cancel, s_stream_done;
static volatile uint32_t s_gen;
static TaskHandle_t s_task;
static portMUX_TYPE s_mux = portMUX_INITIALIZER_UNLOCKED;
static char (*s_sent)[CFG_DLG_SENTENCE_MAX];
static int s_sent_head, s_sent_count;

bool dialogue_llm_configured(void) { return STT_LLM_URL[0] != 0; }
dialogue_state_t dialogue_state(void) { return (dialogue_state_t)__atomic_load_n(&s_state, __ATOMIC_ACQUIRE); }
const char *dialogue_state_name(void) {
    switch (dialogue_state()) {
        case DLG_LISTENING: return "listening";
        case DLG_STT: return "stt";
        case DLG_WAITING_LLM: return "waiting_llm";
        case DLG_SPEAKING: return "speaking";
        case DLG_ERROR: return "error";
        default: return "idle";
    }
}

static void set_state(dialogue_state_t st) { __atomic_store_n(&s_state, st, __ATOMIC_RELEASE); }

static void queue_clear(void) {
    portENTER_CRITICAL(&s_mux);
    s_sent_head = 0; s_sent_count = 0;
    portEXIT_CRITICAL(&s_mux);
}

static int queue_push(const char *sentence) {
    int ok = 0;
    portENTER_CRITICAL(&s_mux);
    if (s_sent_count < CFG_DLG_MAX_SENTENCES) {
        int idx = (s_sent_head + s_sent_count) % CFG_DLG_MAX_SENTENCES;
        snprintf(s_sent[idx], CFG_DLG_SENTENCE_MAX, "%s", sentence);
        s_sent_count++;
        ok = 1;
    }
    portEXIT_CRITICAL(&s_mux);
    return ok;
}

static int queue_pop(char *out, size_t cap) {
    int ok = 0;
    portENTER_CRITICAL(&s_mux);
    if (s_sent_count > 0) {
        snprintf(out, cap, "%s", s_sent[s_sent_head]);
        s_sent_head = (s_sent_head + 1) % CFG_DLG_MAX_SENTENCES;
        s_sent_count--;
        ok = 1;
    }
    portEXIT_CRITICAL(&s_mux);
    return ok;
}

static void queue_push_front(const char *sentence) {
    portENTER_CRITICAL(&s_mux);
    if (s_sent_count < CFG_DLG_MAX_SENTENCES) {
        s_sent_head = (s_sent_head + CFG_DLG_MAX_SENTENCES - 1) % CFG_DLG_MAX_SENTENCES;
        snprintf(s_sent[s_sent_head], CFG_DLG_SENTENCE_MAX, "%s", sentence);
        s_sent_count++;
    }
    portEXIT_CRITICAL(&s_mux);
}

static void append_last_reply(const char *delta) {
    portENTER_CRITICAL(&s_mux);
    size_t have = strlen(s_last_reply);
    size_t add = strlen(delta);
    if (have + add >= CFG_DLG_REPLY_MAX) add = CFG_DLG_REPLY_MAX - 1 - have;
    memcpy(s_last_reply + have, delta, add);
    s_last_reply[have + add] = 0;
    portEXIT_CRITICAL(&s_mux);
}

static char s_sent_buf[CFG_DLG_SENTENCE_MAX];
static size_t s_sent_len;

static void on_sentence(const char *sentence, void *user) {
    (void)user;
    queue_push(sentence);
}

static void dialogue_process_content(const char *delta, uint32_t gen) {
    if (!delta || !*delta || s_gen != gen) return;
    append_last_reply(delta);
    int emitted = dlg_sentence_feed(s_sent_buf, &s_sent_len, sizeof(s_sent_buf), delta, on_sentence, NULL);
    if (s_gen == gen && dialogue_state() == DLG_WAITING_LLM &&
        (emitted > 0 || s_sent_len > 0 || s_sent_count > 0)) set_state(DLG_SPEAKING);
}

static void dialogue_finish_stream(uint32_t gen) {
    if (s_gen == gen && s_sent_len > 0) dlg_sentence_flush(s_sent_buf, &s_sent_len, on_sentence, NULL);
    s_sent_len = 0;
    s_sent_buf[0] = 0;
    if (s_gen == gen) {
        s_stream_done = true;
        dialogue_state_t st = dialogue_state();
        if (st == DLG_WAITING_LLM || st == DLG_SPEAKING) set_state(DLG_SPEAKING);
    }
}

static void dialogue_task(void *arg) {
    (void)arg;
    char *body = heap_caps_malloc(4096, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    char *line = heap_caps_malloc(2048, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    char *rbuf = heap_caps_malloc(1024, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    char *body_resp = heap_caps_malloc(4096, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!body || !line || !rbuf || !body_resp) {
        log_emit(TAG_ERR, LOG_ERROR, "llm buffers alloc failed");
        vTaskDelete(NULL);
        return;
    }
    for (;;) {
        ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
        if (s_cancel || !dialogue_llm_configured()) continue;
        uint32_t gen = s_gen;
        char user[512];
        portENTER_CRITICAL(&s_mux);
        snprintf(user, sizeof(user), "%s", s_pending);
        portEXIT_CRITICAL(&s_mux);
        char esc_sys[512], esc_user[1024];
        dlg_json_escape(esc_sys, sizeof(esc_sys), STT_LLM_SYSTEM);
        dlg_json_escape(esc_user, sizeof(esc_user), user);
        int body_len = snprintf(body, 4096,
            "{\"model\":\"%s\",\"stream\":true,\"messages\":[{\"role\":\"system\",\"content\":\"%s\"},{\"role\":\"user\",\"content\":\"%s\"}]}",
            STT_LLM_MODEL, esc_sys, esc_user);
        if (body_len <= 0 || body_len >= 4096) {
            snprintf(s_error, sizeof(s_error), "body_too_large");
            set_state(DLG_ERROR); continue;
        }
        esp_http_client_config_t cfg;
        memset(&cfg, 0, sizeof(cfg));
        cfg.url = STT_LLM_URL;
        cfg.method = HTTP_METHOD_POST;
        cfg.timeout_ms = CFG_DLG_HTTP_TIMEOUT_MS;
        cfg.crt_bundle_attach = esp_crt_bundle_attach;
        esp_http_client_handle_t client = esp_http_client_init(&cfg);
        if (!client) { snprintf(s_error, sizeof(s_error), "http_init_failed"); set_state(DLG_ERROR); continue; }
        esp_http_client_set_header(client, "Content-Type", "application/json");
        if (STT_LLM_API_KEY[0]) {
            char auth[256];
            snprintf(auth, sizeof(auth), "Bearer %s", STT_LLM_API_KEY);
            esp_http_client_set_header(client, "Authorization", auth);
        }
        esp_http_client_set_header(client, "Accept", "text/event-stream");
        bool ok = false;
        int status = 0;
        esp_err_t err = esp_http_client_open(client, body_len);
        if (err == ESP_OK) {
            int wr = esp_http_client_write(client, body, body_len);
            if (wr == body_len) {
                esp_http_client_fetch_headers(client);
                status = esp_http_client_get_status_code(client);
                if (status == 200) ok = true;
            }
        }
        log_emit(TAG, LOG_INFO, "llm request gen=%lu status=%d ok=%d user_len=%u", (unsigned long)gen, status, ok ? 1 : 0, (unsigned)strlen(user));
        if (ok) {
            size_t line_len = 0, resp_len = 0;
            bool saw_sse = false, done = false, line_over = false;
            while (!done && !s_cancel && s_gen == gen) {
                int r = esp_http_client_read(client, rbuf, 1024);
                if (r <= 0) break;
                for (int i = 0; i < r; i++) {
                    char c = rbuf[i];
                    if (resp_len + 1 < 4096) body_resp[resp_len++] = c;
                    if (c == '\r') continue;
                    if (c != '\n') {
                        if (line_len + 1 < 2048) line[line_len++] = c;
                        else line_over = true;
                        continue;
                    }
                    line[line_len] = 0;
                    if (line_over) log_emit(TAG_ERR, LOG_WARN, "sse line >2047 bytes truncated; line ignored");
                    else {
                        const char *p = line;
                        while (*p == ' ' || *p == '\t') p++;
                        if (!strncmp(p, "data:", 5)) {
                            saw_sse = true;
                            int is_done = 0;
                            char delta[CFG_DLG_SENTENCE_MAX];
                            int pr = dlg_sse_line(p, delta, sizeof(delta), &is_done);
                            if (is_done || pr == 2) { done = true; break; }
                            if (pr == 1) dialogue_process_content(delta, gen);
                        }
                    }
                    line_len = 0;
                    line_over = false;
                }
            }
            if (!saw_sse && s_gen == gen && !s_cancel) {
                /* Non-streaming JSON fallback over the whole response body (multi-line safe). */
                body_resp[resp_len] = 0;
                char reply[CFG_DLG_REPLY_MAX];
                if (dlg_json_extract_string(body_resp, "content", reply, sizeof(reply)) > 0) {
                    dialogue_process_content(reply, gen);
                } else {
                    snprintf(s_error, sizeof(s_error), "empty_or_unparsed_reply");
                    log_emit(TAG_ERR, LOG_WARN, "non-stream reply lacked content (bytes=%u)", (unsigned)resp_len);
                    set_state(DLG_ERROR);
                }
            }
            if (s_gen == gen && !s_cancel && dialogue_state() != DLG_ERROR) dialogue_finish_stream(gen);
        } else {
            if (status != 0) snprintf(s_error, sizeof(s_error), "http_%d", status);
            else snprintf(s_error, sizeof(s_error), "network_error");
            if (s_gen == gen) {
                queue_clear();
                if (!control_is_busy() && audio_out_is_idle()) {
                    set_state(DLG_ERROR);
                } else {
                    control_stop();
                    set_state(DLG_ERROR);
                }
                log_emit(TAG_ERR, LOG_WARN, "llm failed: %s", s_error);
            }
        }
        esp_http_client_close(client);
        esp_http_client_cleanup(client);
    }
}

bool dialogue_init(void) {
    if (s_task) return true;
    if (!s_sent) s_sent = heap_caps_calloc(CFG_DLG_MAX_SENTENCES, CFG_DLG_SENTENCE_MAX, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!s_last_reply) s_last_reply = heap_caps_calloc(1, CFG_DLG_REPLY_MAX, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!s_sent || !s_last_reply) {
        log_emit(TAG_ERR, LOG_ERROR, "dialogue psram alloc failed");
        return false;
    }
    memset(s_last_reply, 0, CFG_DLG_REPLY_MAX);
    if (xTaskCreatePinnedToCoreWithCaps(dialogue_task, "dialogue", CFG_DLG_TASK_STACK, NULL, CFG_DLG_TASK_PRIO, &s_task,
                                        CFG_DLG_TASK_CORE, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT) != pdPASS) {
        log_emit(TAG_ERR, LOG_ERROR, "dialogue task create failed");
        return false;
    }
    log_emit(TAG, LOG_INFO, "dialogue init llm_configured=%d half_duplex=1 local_commands=stop|volume|replay|status",
             dialogue_llm_configured() ? 1 : 0);
    return true;
}

void dialogue_on_listen_start(void) {
    if (dialogue_state() == DLG_IDLE || dialogue_state() == DLG_ERROR) set_state(DLG_LISTENING);
}
void dialogue_on_stt_start(void) {
    if (dialogue_state() == DLG_LISTENING) set_state(DLG_STT);
}
void dialogue_on_listen_end(void) {
    if (dialogue_state() == DLG_LISTENING || dialogue_state() == DLG_STT) set_state(DLG_IDLE);
}

void dialogue_handle_local_command(const char *cmd) {
    if (!cmd || !*cmd) return;
    if (!strcmp(cmd, "stop")) {
        control_stop();
        set_state(DLG_IDLE);
        log_emit(TAG, LOG_INFO, "local command stop");
    } else if (!strcmp(cmd, "volume_up") || !strcmp(cmd, "volume_down")) {
        int v = control_get_volume();
        v += !strcmp(cmd, "volume_up") ? 10 : -10;
        if (v < 0) v = 0;
        if (v > 100) v = 100;
        control_set_volume(v);
        set_state(DLG_IDLE);
        log_emit(TAG, LOG_INFO, "local command %s volume=%d", cmd, v);
    } else if (!strcmp(cmd, "replay")) {
        char reply[CFG_DLG_REPLY_MAX];
        portENTER_CRITICAL(&s_mux);
        snprintf(reply, sizeof(reply), "%s", s_last_reply);
        portEXIT_CRITICAL(&s_mux);
        if (reply[0] && !control_is_busy() && audio_out_is_idle()) {
            uint32_t rid = 0; int cl = 0, tk = 0, uk = 0;
            if (control_say_text(reply, CTRL_SRC_DIALOGUE, &rid, &cl, &tk, &uk) == CTRL_OK) {
                s_stream_done = true;
                set_state(DLG_SPEAKING);
                log_emit(TAG, LOG_INFO, "local command replay id=%lu chars=%u", (unsigned long)rid, (unsigned)strlen(reply));
                return;
            }
        }
        set_state(DLG_IDLE);
        log_emit(TAG, LOG_INFO, "local command replay ignored (empty/busy)");
    } else if (!strcmp(cmd, "status")) {
        log_emit(TAG, LOG_INFO, "local command status state=%s configured=%d", dialogue_state_name(), dialogue_llm_configured() ? 1 : 0);
        set_state(DLG_IDLE);
    } else {
        set_state(DLG_IDLE);
    }
}

void dialogue_on_transcript(const char *text, float confidence) {
    (void)confidence;
    if (!text || !*text) { dialogue_on_listen_end(); return; }
    const char *cmd = stt_match_local_command(text);
    if (cmd) { dialogue_handle_local_command(cmd); return; }
    if (!dialogue_llm_configured()) {
        log_emit(TAG, LOG_INFO, "llm_not_configured text_len=%u (transcript kept local only)", (unsigned)strlen(text));
        set_state(DLG_IDLE);
        return;
    }
    s_gen++;
    s_cancel = false;
    s_stream_done = false;
    s_sent_len = 0; s_sent_buf[0] = 0;
    queue_clear();
    portENTER_CRITICAL(&s_mux);
    snprintf(s_pending, sizeof(s_pending), "%s", text);
    portEXIT_CRITICAL(&s_mux);
    s_error[0] = 0;
    set_state(DLG_WAITING_LLM);
    log_emit(TAG, LOG_INFO, "transcript queued for cloud LLM (text only) chars=%u", (unsigned)strlen(text));
    if (s_task) xTaskNotifyGive(s_task);
}

bool dialogue_submit_text(const char *text) {
    if (!text || !*text || strlen(text) > 500) return false;
    if (dialogue_state() == DLG_WAITING_LLM || dialogue_state() == DLG_SPEAKING || dialogue_state() == DLG_LISTENING || dialogue_state() == DLG_STT)
        return false;
    if (control_is_busy() || !audio_out_is_idle()) return false;
    dialogue_on_transcript(text, 1.0f);
    return dialogue_state() != DLG_IDLE;
}

void dialogue_tick(void) {
    dialogue_state_t st = dialogue_state();
    if (st != DLG_SPEAKING) return;
    if (s_sent_count > 0 && !control_is_busy() && audio_out_is_idle()) {
        char sent[CFG_DLG_SENTENCE_MAX];
        if (queue_pop(sent, sizeof(sent))) {
            uint32_t rid = 0; int cl = 0, tk = 0, uk = 0;
            ctrl_err_t e = control_say_text(sent, CTRL_SRC_DIALOGUE, &rid, &cl, &tk, &uk);
            if (e == CTRL_OK) {
                log_emit(TAG, LOG_INFO, "llm sentence -> tts id=%lu chars=%u clauses=%d tokens=%d",
                         (unsigned long)rid, (unsigned)strlen(sent), cl, tk);
            } else {
                queue_push_front(sent);
                if (e != CTRL_BUSY) log_emit(TAG_ERR, LOG_WARN, "llm sentence tts failed err=%d", (int)e);
            }
        }
    } else if (s_sent_count == 0 && s_stream_done && !control_is_busy() && audio_out_is_idle()) {
        s_stream_done = false;
        set_state(DLG_IDLE);
    }
}

void dialogue_request_cancel(void) {
    s_cancel = true;
    s_gen++;
    s_stream_done = false;
    queue_clear();
    dialogue_state_t st = dialogue_state();
    if (st == DLG_WAITING_LLM || st == DLG_SPEAKING || st == DLG_LISTENING || st == DLG_STT || st == DLG_ERROR) set_state(DLG_IDLE);
}

void dialogue_status_json(char *buf, size_t n) {
    char esc_err[192];
    dlg_json_escape(esc_err, sizeof(esc_err), s_error);
    size_t reply_len;
    portENTER_CRITICAL(&s_mux);
    reply_len = strlen(s_last_reply);
    portEXIT_CRITICAL(&s_mux);
    snprintf(buf, n,
        "{\"configured\":%s,\"state\":\"%s\",\"error\":\"%s\",\"sentence_queue\":%d,"
        "\"last_reply_len\":%u,\"model\":\"%s\"}",
        dialogue_llm_configured() ? "true" : "false", dialogue_state_name(), esc_err,
        s_sent_count, (unsigned)reply_len, STT_LLM_MODEL);
}
