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
static char s_last_reply[CFG_DLG_REPLY_MAX];
static volatile bool s_cancel, s_stream_done;
static volatile uint32_t s_gen;
static TaskHandle_t s_task;
static portMUX_TYPE s_mux = portMUX_INITIALIZER_UNLOCKED;
static char s_sent[CFG_DLG_MAX_SENTENCES][CFG_DLG_SENTENCE_MAX];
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

static size_t json_escape_into(char *dst, size_t cap, const char *src) {
    size_t o = 0;
    if (!cap) return 0;
    for (const unsigned char *p = (const unsigned char *)src; p && *p; p++) {
        unsigned char c = *p;
        if (c == '"' || c == '\\') { if (o + 2 >= cap) break; dst[o++] = '\\'; dst[o++] = (char)c; }
        else if (c == '\n') { if (o + 2 >= cap) break; dst[o++] = '\\'; dst[o++] = 'n'; }
        else if (c == '\r') { if (o + 2 >= cap) break; dst[o++] = '\\'; dst[o++] = 'r'; }
        else if (c == '\t') { if (o + 2 >= cap) break; dst[o++] = '\\'; dst[o++] = 't'; }
        else if (c < 0x20) { int w = snprintf(dst + o, cap - o, "\\u%04x", c); if (w < 0 || o + (size_t)w >= cap) break; o += (size_t)w; }
        else { if (o + 1 >= cap) break; dst[o++] = (char)c; }
    }
    dst[o] = 0;
    return o;
}

static int hex4(const char *p) {
    int v = 0;
    for (int i = 0; i < 4; i++) {
        char c = p[i];
        int d;
        if (c >= '0' && c <= '9') d = c - '0';
        else if (c >= 'a' && c <= 'f') d = c - 'a' + 10;
        else if (c >= 'A' && c <= 'F') d = c - 'A' + 10;
        else return -1;
        v = (v << 4) | d;
    }
    return v;
}

static int utf8_put(char *out, size_t cap, size_t *o, uint32_t cp) {
    if (*o + 5 >= cap) return -1;
    if (cp < 0x80) out[(*o)++] = (char)cp;
    else if (cp < 0x800) { out[(*o)++] = (char)(0xC0 | (cp >> 6)); out[(*o)++] = (char)(0x80 | (cp & 0x3F)); }
    else if (cp < 0x10000) {
        out[(*o)++] = (char)(0xE0 | (cp >> 12)); out[(*o)++] = (char)(0x80 | ((cp >> 6) & 0x3F));
        out[(*o)++] = (char)(0x80 | (cp & 0x3F));
    } else {
        out[(*o)++] = (char)(0xF0 | (cp >> 18)); out[(*o)++] = (char)(0x80 | ((cp >> 12) & 0x3F));
        out[(*o)++] = (char)(0x80 | ((cp >> 6) & 0x3F)); out[(*o)++] = (char)(0x80 | (cp & 0x3F));
    }
    return 0;
}

/* Extract a JSON string value for a given key (last/first occurrence). */
static int json_extract_string(const char *json, const char *key, char *out, size_t cap) {
    char pat[48];
    snprintf(pat, sizeof(pat), "\"%s\"", key);
    const char *p = strstr(json, pat);
    if (!p) return -1;
    p += strlen(pat);
    while (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n') p++;
    if (*p != ':') return -1;
    p++;
    while (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n') p++;
    if (*p != '"') return -1;
    p++;
    size_t o = 0;
    while (*p && *p != '"') {
        if (*p == '\\') {
            p++;
            char c = *p;
            if (!c) break;
            if (c == 'n') { if (o + 2 >= cap) break; out[o++] = '\n'; p++; }
            else if (c == 'r') { if (o + 2 >= cap) break; out[o++] = '\r'; p++; }
            else if (c == 't') { if (o + 2 >= cap) break; out[o++] = '\t'; p++; }
            else if (c == 'u') {
                if (strlen(p + 1) < 4) break;
                int cp = hex4(p + 1);
                if (cp < 0) { p++; continue; }
                p += 5;
                if (cp >= 0xD800 && cp <= 0xDBFF && p[0] == '\\' && p[1] == 'u') {
                    int lo = hex4(p + 2);
                    if (lo >= 0xDC00 && lo <= 0xDFFF) { cp = 0x10000 + ((cp - 0xD800) << 10) + (lo - 0xDC00); p += 6; }
                }
                if (utf8_put(out, cap, &o, (uint32_t)cp) != 0) break;
            } else { if (o + 2 >= cap) break; out[o++] = c; p++; }
        } else {
            if (o + 1 >= cap) break;
            out[o++] = *p++;
        }
    }
    out[o] = 0;
    return (int)o;
}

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
        strncpy(s_sent[idx], sentence, CFG_DLG_SENTENCE_MAX - 1);
        s_sent[idx][CFG_DLG_SENTENCE_MAX - 1] = 0;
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
        strncpy(out, s_sent[s_sent_head], cap - 1);
        out[cap - 1] = 0;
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
        strncpy(s_sent[s_sent_head], sentence, CFG_DLG_SENTENCE_MAX - 1);
        s_sent[s_sent_head][CFG_DLG_SENTENCE_MAX - 1] = 0;
        s_sent_count++;
    }
    portEXIT_CRITICAL(&s_mux);
}

static void append_last_reply(const char *delta) {
    portENTER_CRITICAL(&s_mux);
    size_t have = strlen(s_last_reply);
    size_t add = strlen(delta);
    if (have + add >= sizeof(s_last_reply)) add = sizeof(s_last_reply) - 1 - have;
    memcpy(s_last_reply + have, delta, add);
    s_last_reply[have + add] = 0;
    portEXIT_CRITICAL(&s_mux);
}

static char s_sent_buf[CFG_DLG_SENTENCE_MAX];
static size_t s_sent_len;

static void stream_sentence(char *buf, size_t *len, int flush) {
    /* Split on 。！？；!?;.\n (UTF-8 '。' = E3 80 82, '！' = EF BC 81, '？' = EF BC 9F, '；' = EF BC 9B) */
    size_t start = 0;
    for (size_t i = 0; i < *len; i++) {
        unsigned char c = (unsigned char)buf[i];
        int brk = (c == '!' || c == '?' || c == ';' || c == '\n' || c == '.');
        if (c == 0xE3 && i + 2 < *len && (unsigned char)buf[i + 1] == 0x80 && (unsigned char)buf[i + 2] == 0x82) { i += 2; brk = 1; }
        else if (c == 0xEF && i + 2 < *len && (unsigned char)buf[i + 1] == 0xBC &&
                 ((unsigned char)buf[i + 2] == 0x81 || (unsigned char)buf[i + 2] == 0x9F || (unsigned char)buf[i + 2] == 0x9B)) { i += 2; brk = 1; }
        if (brk) {
            size_t end = i + 1;
            size_t n = end - start;
            while (n > 0 && (buf[start] == ' ' || buf[start] == '\t')) { start++; n--; }
            if (n > 0) {
                char tmp[CFG_DLG_SENTENCE_MAX];
                size_t tn = n < sizeof(tmp) - 1 ? n : sizeof(tmp) - 1;
                memcpy(tmp, buf + start, tn); tmp[tn] = 0;
                queue_push(tmp);
            }
            start = end;
        }
    }
    if (flush) {
        size_t n = *len - start;
        while (n > 0 && (buf[start] == ' ' || buf[start] == '\t' || buf[start] == '\r' || buf[start] == '\n')) { start++; n--; }
        if (n > 0) {
            char tmp[CFG_DLG_SENTENCE_MAX];
            size_t tn = n < sizeof(tmp) - 1 ? n : sizeof(tmp) - 1;
            memcpy(tmp, buf + start, tn); tmp[tn] = 0;
            queue_push(tmp);
        }
        *len = 0;
        return;
    }
    if (start > 0) {
        memmove(buf, buf + start, *len - start);
        *len -= start;
    }
}

static void dialogue_process_content(const char *delta, uint32_t gen) {
    if (!delta || !*delta || s_gen != gen) return;
    append_last_reply(delta);
    if (s_sent_len == 0) s_sent_buf[0] = 0;
    size_t add = strlen(delta);
    if (s_sent_len + add >= sizeof(s_sent_buf) - 1) stream_sentence(s_sent_buf, &s_sent_len, 1);
    size_t room = sizeof(s_sent_buf) - 1 - s_sent_len;
    if (add > room) add = room;
    memcpy(s_sent_buf + s_sent_len, delta, add);
    s_sent_len += add;
    s_sent_buf[s_sent_len] = 0;
    stream_sentence(s_sent_buf, &s_sent_len, 0);
    if (s_gen == gen && dialogue_state() == DLG_WAITING_LLM && (s_sent_len > 0 || s_sent_count > 0)) set_state(DLG_SPEAKING);
}

static void dialogue_finish_stream(uint32_t gen) {
    if (s_gen == gen && s_sent_len > 0 && s_sent_buf[0]) {
        char tmp[CFG_DLG_SENTENCE_MAX];
        size_t n = s_sent_len < sizeof(tmp) - 1 ? s_sent_len : sizeof(tmp) - 1;
        while (n > 0 && (s_sent_buf[0] == ' ' || s_sent_buf[0] == '\t' || s_sent_buf[0] == '\r' || s_sent_buf[0] == '\n')) {
            memmove(s_sent_buf, s_sent_buf + 1, s_sent_len - 1); s_sent_len--; n--;
        }
        if (n > 0) { memcpy(tmp, s_sent_buf, n); tmp[n] = 0; queue_push(tmp); }
    }
    s_sent_len = 0; s_sent_buf[0] = 0;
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
    if (!body || !line || !rbuf) {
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
        strncpy(user, s_pending, sizeof(user) - 1); user[sizeof(user) - 1] = 0;
        portEXIT_CRITICAL(&s_mux);
        char esc_sys[512], esc_user[1024];
        json_escape_into(esc_sys, sizeof(esc_sys), STT_LLM_SYSTEM);
        json_escape_into(esc_user, sizeof(esc_user), user);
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
            size_t line_len = 0;
            bool saw_sse = false, done = false;
            while (!done && !s_cancel && s_gen == gen) {
                int r = esp_http_client_read(client, rbuf, 1024);
                if (r <= 0) break;
                for (int i = 0; i < r && !done; i++) {
                    char c = rbuf[i];
                    if (c == '\r') continue;
                    if (c != '\n') {
                        if (line_len + 1 < 2048) line[line_len++] = c;
                        continue;
                    }
                    line[line_len] = 0; line_len = 0;
                    const char *p = line;
                    while (*p == ' ' || *p == '\t') p++;
                    if (!strncmp(p, "data:", 5)) {
                        saw_sse = true;
                        p += 5; while (*p == ' ') p++;
                        if (!strcmp(p, "[DONE]")) { done = true; break; }
                        char delta[CFG_DLG_SENTENCE_MAX];
                        if (json_extract_string(p, "content", delta, sizeof(delta)) > 0) dialogue_process_content(delta, gen);
                    }
                }
            }
            if (!saw_sse && s_gen == gen && !s_cancel) {
                /* Non-streaming JSON fallback: extract message content from line buffer. */
                line[line_len] = 0;
                char reply[CFG_DLG_REPLY_MAX];
                if (json_extract_string(line, "content", reply, sizeof(reply)) > 0) {
                    dialogue_process_content(reply, gen);
                }
            }
            if (s_gen == gen && !s_cancel) dialogue_finish_stream(gen);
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
    memset(s_last_reply, 0, sizeof(s_last_reply));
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
        strncpy(reply, s_last_reply, sizeof(reply) - 1); reply[sizeof(reply) - 1] = 0;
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
    strncpy(s_pending, text, sizeof(s_pending) - 1); s_pending[sizeof(s_pending) - 1] = 0;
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
    json_escape_into(esc_err, sizeof(esc_err), s_error);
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
