/* ESP32-hosted mobile website + JSON API (M3). Raw UTF-8 text only; no browser tokenisation. */
#include "web.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include "control.h"
#include "dialogue.h"
#include "esp_heap_caps.h"
#include "esp_http_server.h"
#include "log_ring.h"
#include "normalize.h"
#include "stt.h"
#include "web_assets.h"
#include "config.h"

static const char *TAG = "[WEB]";
static const char *TAG_ERR = "[ERROR]";
static httpd_handle_t s_srv;

static esp_err_t send_json(httpd_req_t *r, const char *status, const char *body) {
    httpd_resp_set_status(r, status);
    httpd_resp_set_type(r, "application/json; charset=utf-8");
    httpd_resp_set_hdr(r, "Cache-Control", "no-store");
    httpd_resp_set_hdr(r, "X-Content-Type-Options", "nosniff");
    return httpd_resp_send(r, body, HTTPD_RESP_USE_STRLEN);
}
static bool origin_ok(httpd_req_t *r) {
    char origin[96], host[96]; size_t ol = sizeof(origin), hl = sizeof(host);
    if (httpd_req_get_hdr_value_str(r, "Origin", origin, ol) != ESP_OK) return true;
    if (httpd_req_get_hdr_value_str(r, "Host", host, hl) != ESP_OK) return false;
    const char *p = origin;
    if (strncmp(p, "http://", 7) != 0) return false;
    p += 7;
    /* Exact same-host match (Host may include :port); rejects cross-site/null Origin. */
    return strcasecmp(p, host) == 0;
}
static int read_body(httpd_req_t *r, char *buf, size_t max) {
    if (r->content_len == 0 || r->content_len > max) return -1;
    size_t got = 0;
    while (got < r->content_len) {
        int n = httpd_req_recv(r, buf + got, r->content_len - got);
        if (n <= 0) return -1;
        got += (size_t)n;
    }
    buf[got] = 0;
    return (int)got;
}

static esp_err_t root_get(httpd_req_t *r) {
    httpd_resp_set_type(r, "text/html; charset=utf-8");
    httpd_resp_set_hdr(r, "Cache-Control", "no-store");
    httpd_resp_set_hdr(r, "X-Content-Type-Options", "nosniff");
    return httpd_resp_send(r, WEB_HTML, HTTPD_RESP_USE_STRLEN);
}
static esp_err_t status_get(httpd_req_t *r) {
    char *buf = heap_caps_malloc(1536, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!buf) return send_json(r, "500 Internal Server Error", "{\"ok\":false,\"error\":\"oom\"}");
    control_status_json(buf, 1536);
    esp_err_t e = send_json(r, "200 OK", buf);
    heap_caps_free(buf); return e;
}
static esp_err_t say_post(httpd_req_t *r) {
    if (!origin_ok(r)) return send_json(r, "403 Forbidden", "{\"ok\":false,\"error\":\"origin\"}");
    char body[CFG_HTTP_BODY_MAX + 1];
    int n = read_body(r, body, CFG_HTTP_BODY_MAX);
    if (n <= 0 || norm_validate_utf8((const uint8_t *)body, (size_t)n) != 0)
        return send_json(r, "400 Bad Request", "{\"ok\":false,\"error\":\"invalid_or_oversized_utf8\"}");
    uint32_t rid = 0; int clauses = 0, tokens = 0, unknown = 0;
    ctrl_err_t e = control_say_text(body, CTRL_SRC_WEB, &rid, &clauses, &tokens, &unknown);
    if (e == CTRL_BUSY) return send_json(r, "409 Conflict", "{\"ok\":false,\"error\":\"busy\"}");
    if (e != CTRL_OK) return send_json(r, "400 Bad Request", "{\"ok\":false,\"error\":\"invalid_text\"}");
    char out[192];
    snprintf(out, sizeof(out), "{\"ok\":true,\"request_id\":%lu,\"clauses\":%d,\"tokens\":%d,\"unknown\":%d}",
             (unsigned long)rid, clauses, tokens, unknown);
    return send_json(r, "200 OK", out);
}
static esp_err_t g2p_post(httpd_req_t *r) {
    if (!origin_ok(r)) return send_json(r, "403 Forbidden", "{\"ok\":false,\"error\":\"origin\"}");
    char body[CFG_HTTP_BODY_MAX + 1];
    int n = read_body(r, body, CFG_HTTP_BODY_MAX);
    if (n <= 0 || norm_validate_utf8((const uint8_t *)body, (size_t)n) != 0)
        return send_json(r, "400 Bad Request", "{\"ok\":false,\"error\":\"invalid_or_oversized_utf8\"}");
    g2p_result_t *res = NULL;
    int rc = control_g2p_preview(body, &res);
    if (rc != 0 || !res) { if (res) g2p_result_free(res); return send_json(r, "400 Bad Request", "{\"ok\":false,\"error\":\"g2p_failed\"}"); }
    char *out = heap_caps_malloc(8192, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!out) { g2p_result_free(res); return send_json(r, "500 Internal Server Error", "{\"ok\":false,\"error\":\"oom\"}"); }
    int p = snprintf(out, 8192, "{\"ok\":true,\"chars\":%d,\"tokens\":%d,\"jyutping\":\"%s\",\"ids\":[", res->input_codepoints, res->n_ids, res->jyutping);
    for (int i = 0; i < res->n_ids && p < 7900; i++) p += snprintf(out + p, (size_t)(8192 - p), "%s%ld", i ? "," : "", (long)res->ids[i]);
    p += snprintf(out + p, (size_t)(8192 - p), "],\"unknown\":[");
    for (int i = 0; i < res->unknown_unique && p < 8100; i++) p += snprintf(out + p, (size_t)(8192 - p), "%s\"U+%04lX\"", i ? "," : "", (unsigned long)res->unknown[i]);
    snprintf(out + p, (size_t)(8192 - p), "]}");
    esp_err_t e = send_json(r, "200 OK", out);
    heap_caps_free(out); g2p_result_free(res); return e;
}
static esp_err_t bench_post(httpd_req_t *r) {
    if (!origin_ok(r)) return send_json(r, "403 Forbidden", "{\"ok\":false,\"error\":\"origin\"}");
    if (!control_bench_start()) return send_json(r, "409 Conflict", "{\"ok\":false,\"error\":\"busy\"}");
    return send_json(r, "200 OK", "{\"ok\":true,\"started\":true}");
}
static esp_err_t stop_post(httpd_req_t *r) {
    if (!origin_ok(r)) return send_json(r, "403 Forbidden", "{\"ok\":false,\"error\":\"origin\"}");
    control_stop();
    return send_json(r, "200 OK", "{\"ok\":true,\"stopped\":true}");
}
static esp_err_t stt_get(httpd_req_t *r) {
    char *st = heap_caps_malloc(1280, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    char *dl = heap_caps_malloc(512, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    char *out = heap_caps_malloc(2048, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!st || !dl || !out) {
        if (st) heap_caps_free(st);
        if (dl) heap_caps_free(dl);
        if (out) heap_caps_free(out);
        return send_json(r, "500 Internal Server Error", "{\"ok\":false,\"error\":\"oom\"}");
    }
    stt_status_json(st, 1280);
    dialogue_status_json(dl, 512);
    snprintf(out, 2048, "{\"ok\":true,\"stt\":%s,\"dialogue\":%s}", st, dl);
    esp_err_t e = send_json(r, "200 OK", out);
    heap_caps_free(st); heap_caps_free(dl); heap_caps_free(out);
    return e;
}
static esp_err_t listen_post(httpd_req_t *r) {
    if (!origin_ok(r)) return send_json(r, "403 Forbidden", "{\"ok\":false,\"error\":\"origin\"}");
    if (!stt_available()) return send_json(r, "503 Service Unavailable", "{\"ok\":false,\"error\":\"stt_unavailable\"}");
    if (!stt_start_listen()) return send_json(r, "409 Conflict", "{\"ok\":false,\"error\":\"busy\"}");
    return send_json(r, "200 OK", "{\"ok\":true,\"state\":\"listening\"}");
}
static esp_err_t stt_pcm_post(httpd_req_t *r) {
    if (!origin_ok(r)) return send_json(r, "403 Forbidden", "{\"ok\":false,\"error\":\"origin\"}");
    if (!stt_available()) return send_json(r, "503 Service Unavailable", "{\"ok\":false,\"error\":\"stt_unavailable\"}");
    size_t len = r->content_len;
    if (len == 0 || (len & 1) || len / 2 > STT_TEST_MAX_SAMPLES)
        return send_json(r, "400 Bad Request", "{\"ok\":false,\"error\":\"pcm_size_or_align\"}");
    size_t n_samples = len / 2;
    int16_t *dst = stt_test_begin(n_samples);
    if (!dst) return send_json(r, "409 Conflict", "{\"ok\":false,\"error\":\"busy_or_oom\"}");
    uint8_t tmp[512];
    size_t off = 0;
    while (off < len) {
        size_t want = len - off; if (want > sizeof(tmp)) want = sizeof(tmp);
        int n = httpd_req_recv(r, (char *)tmp, want);
        if (n <= 0) return send_json(r, "400 Bad Request", "{\"ok\":false,\"error\":\"recv_short\"}");
        memcpy((uint8_t *)dst + off, tmp, (size_t)n);
        off += (size_t)n;
    }
    if (!stt_test_start(n_samples))
        return send_json(r, "409 Conflict", "{\"ok\":false,\"error\":\"test_start\"}");
    char out[96];
    snprintf(out, sizeof(out), "{\"ok\":true,\"samples\":%u,\"dur_ms\":%.0f}",
             (unsigned)n_samples, (float)n_samples * 1000.0f / 16000.0f);
    return send_json(r, "200 OK", out);
}
static esp_err_t stt_reload_post(httpd_req_t *r) {
    if (!origin_ok(r)) return send_json(r, "403 Forbidden", "{\"ok\":false,\"error\":\"origin\"}");
    if (!stt_available()) return send_json(r, "503 Service Unavailable", "{\"ok\":false,\"error\":\"stt_unavailable\"}");
    if (!stt_reload_model()) return send_json(r, "409 Conflict", "{\"ok\":false,\"error\":\"busy_or_invalid_model\"}");
    return send_json(r, "200 OK", "{\"ok\":true,\"reloaded\":true}");
}
static esp_err_t dialogue_post(httpd_req_t *r) {
    if (!origin_ok(r)) return send_json(r, "403 Forbidden", "{\"ok\":false,\"error\":\"origin\"}");
    if (!dialogue_llm_configured())
        return send_json(r, "503 Service Unavailable", "{\"ok\":false,\"error\":\"llm_not_configured\"}");
    char body[CFG_HTTP_BODY_MAX + 1];
    int n = read_body(r, body, CFG_HTTP_BODY_MAX);
    if (n <= 0 || norm_validate_utf8((const uint8_t *)body, (size_t)n) != 0)
        return send_json(r, "400 Bad Request", "{\"ok\":false,\"error\":\"invalid_or_oversized_utf8\"}");
    if (!dialogue_submit_text(body))
        return send_json(r, "409 Conflict", "{\"ok\":false,\"error\":\"busy\"}");
    return send_json(r, "200 OK", "{\"ok\":true,\"state\":\"waiting_llm\",\"note\":\"text only; audio stays on device\"}");
}
static esp_err_t volume_post(httpd_req_t *r) {
    if (!origin_ok(r)) return send_json(r, "403 Forbidden", "{\"ok\":false,\"error\":\"origin\"}");
    char body[65]; int n = read_body(r, body, 64);
    if (n <= 0) return send_json(r, "400 Bad Request", "{\"ok\":false,\"error\":\"empty\"}");
    char *p = strstr(body, "volume");
    if (p) { p = strchr(p, ':'); if (!p) return send_json(r, "400 Bad Request", "{\"ok\":false,\"error\":\"format\"}"); p++; }
    else p = body;
    while (*p == ' ' || *p == '"') p++;
    int v = atoi(p);
    if (v < 0 || v > 100) return send_json(r, "400 Bad Request", "{\"ok\":false,\"error\":\"range\"}");
    control_set_volume(v);
    char out[64]; snprintf(out, sizeof(out), "{\"ok\":true,\"volume\":%d}", v);
    return send_json(r, "200 OK", out);
}
bool web_start(void) {
    httpd_config_t cfg = HTTPD_DEFAULT_CONFIG();
    cfg.server_port = CFG_WEB_PORT; cfg.stack_size = CFG_HTTP_STACK; cfg.task_priority = CFG_HTTP_PRIO;
    cfg.core_id = CFG_CONTROL_CORE; cfg.max_uri_handlers = 16; cfg.lru_purge_enable = true;
    if (httpd_start(&s_srv, &cfg) != ESP_OK) { log_emit(TAG_ERR, LOG_ERROR, "httpd_start failed"); return false; }
    httpd_uri_t uris[] = {
        {.uri = "/", .method = HTTP_GET, .handler = root_get},
        {.uri = "/api/status", .method = HTTP_GET, .handler = status_get},
        {.uri = "/api/say", .method = HTTP_POST, .handler = say_post},
        {.uri = "/api/g2p", .method = HTTP_POST, .handler = g2p_post},
        {.uri = "/api/bench", .method = HTTP_POST, .handler = bench_post},
        {.uri = "/api/stop", .method = HTTP_POST, .handler = stop_post},
        {.uri = "/api/volume", .method = HTTP_POST, .handler = volume_post},
        {.uri = "/api/stt", .method = HTTP_GET, .handler = stt_get},
        {.uri = "/api/listen", .method = HTTP_POST, .handler = listen_post},
        {.uri = "/api/stt/reload", .method = HTTP_POST, .handler = stt_reload_post},
        {.uri = "/api/stt/pcm", .method = HTTP_POST, .handler = stt_pcm_post},
        {.uri = "/api/dialogue", .method = HTTP_POST, .handler = dialogue_post},
    };
    for (size_t i = 0; i < sizeof(uris) / sizeof(uris[0]); i++) httpd_register_uri_handler(s_srv, &uris[i]);
    log_emit(TAG, LOG_INFO, "http server started port=%d routes=12", CFG_WEB_PORT);
    return true;
}
