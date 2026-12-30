/* Pure-C dialogue parsing helpers (host-tested via scripts/dialogue_parse_selftest.c). */
#include "dialogue_parse.h"
#include <stdio.h>
#include <string.h>

size_t dlg_json_escape(char *dst, size_t cap, const char *src) {
    size_t o = 0;
    if (!cap) return 0;
    if (!src) src = "";
    for (const unsigned char *p = (const unsigned char *)src; *p; p++) {
        unsigned char c = *p;
        if (c == '"' || c == '\\') { if (o + 2 >= cap) break; dst[o++] = '\\'; dst[o++] = (char)c; }
        else if (c == '\n') { if (o + 2 >= cap) break; dst[o++] = '\\'; dst[o++] = 'n'; }
        else if (c == '\r') { if (o + 2 >= cap) break; dst[o++] = '\\'; dst[o++] = 'r'; }
        else if (c == '\t') { if (o + 2 >= cap) break; dst[o++] = '\\'; dst[o++] = 't'; }
        else if (c == '\b') { if (o + 2 >= cap) break; dst[o++] = '\\'; dst[o++] = 'b'; }
        else if (c == '\f') { if (o + 2 >= cap) break; dst[o++] = '\\'; dst[o++] = 'f'; }
        else if (c < 0x20) {
            int w = snprintf(dst + o, cap - o, "\\u%04x", c);
            if (w < 0 || o + (size_t)w >= cap) break;
            o += (size_t)w;
        } else { if (o + 1 >= cap) break; dst[o++] = (char)c; }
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

static int utf8_put(char *out, size_t cap, size_t *o, unsigned cp) {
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

int dlg_json_extract_string(const char *json, const char *key, char *out, size_t cap) {
    if (!json || !key || !out || cap == 0) return -1;
    char pat[64];
    if (snprintf(pat, sizeof(pat), "\"%s\"", key) >= (int)sizeof(pat)) return -1;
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
            if (!c) return -1;
            if (c == 'n') { if (o + 2 >= cap) return -1; out[o++] = '\n'; p++; }
            else if (c == 'r') { if (o + 2 >= cap) return -1; out[o++] = '\r'; p++; }
            else if (c == 't') { if (o + 2 >= cap) return -1; out[o++] = '\t'; p++; }
            else if (c == 'b') { if (o + 2 >= cap) return -1; out[o++] = '\b'; p++; }
            else if (c == 'f') { if (o + 2 >= cap) return -1; out[o++] = '\f'; p++; }
            else if (c == 'u') {
                if (strlen(p + 1) < 4) return -1;
                int cp = hex4(p + 1);
                if (cp < 0) return -1;
                p += 5;
                if (cp >= 0xD800 && cp <= 0xDBFF && p[0] == '\\' && p[1] == 'u') {
                    int lo = hex4(p + 2);
                    if (lo >= 0xDC00 && lo <= 0xDFFF) { cp = 0x10000 + ((cp - 0xD800) << 10) + (lo - 0xDC00); p += 6; }
                }
                if (utf8_put(out, cap, &o, (unsigned)cp) != 0) return -1;
            } else {
                if (o + 2 >= cap) return -1;
                out[o++] = c;
                p++;
            }
        } else {
            if (o + 1 >= cap) return -1;
            out[o++] = *p++;
        }
    }
    if (*p != '"') return -1;
    out[o] = 0;
    return (int)o;
}

int dlg_sse_line(const char *line, char *content, size_t cap, int *is_done) {
    if (is_done) *is_done = 0;
    if (!line) return 0;
    const char *p = line;
    while (*p == ' ' || *p == '\t') p++;
    if (strncmp(p, "data:", 5) != 0) return 0;
    p += 5;
    while (*p == ' ' || *p == '\t') p++;
    if (strncmp(p, "[DONE]", 6) == 0) {
        if (is_done) *is_done = 1;
        return 2;
    }
    if (*p != '{') return 0;
    int n = dlg_json_extract_string(p, "content", content, cap);
    return n > 0 ? 1 : 0;
}

static int emit_sentence(const char *buf, size_t start, size_t end, dlg_sentence_cb cb, void *user) {
    if (!cb) return 0;
    while (start < end && (buf[start] == ' ' || buf[start] == '\t' || buf[start] == '\r' || buf[start] == '\n')) start++;
    while (end > start && (buf[end - 1] == '\r')) end--;
    if (end <= start) return 0;
    char tmp[512];
    size_t n = end - start;
    if (n >= sizeof(tmp)) n = sizeof(tmp) - 1;
    memcpy(tmp, buf + start, n);
    tmp[n] = 0;
    cb(tmp, user);
    return 1;
}

int dlg_sentence_feed(char *buf, size_t *len, size_t cap, const char *delta,
                      dlg_sentence_cb cb, void *user) {
    if (!buf || !len || cap < 8 || !delta) return 0;
    int emitted = 0;
    while (*delta) {
        if (*len >= cap - 1) {
            emitted += emit_sentence(buf, 0, *len, cb, user);
            *len = 0;
            buf[0] = 0;
        }
        size_t room = cap - 1 - *len;
        size_t take = strlen(delta);
        if (take > room) take = room;
        memcpy(buf + *len, delta, take);
        *len += take;
        buf[*len] = 0;
        delta += take;
        size_t start = 0, i = 0;
        while (i < *len) {
            unsigned char c = (unsigned char)buf[i];
            size_t seq = 0;
            if (c == '!' || c == '?' || c == ';' || c == '\n' || c == '.') seq = 1;
            else if (c == 0xE3 && i + 2 < *len && (unsigned char)buf[i + 1] == 0x80 && (unsigned char)buf[i + 2] == 0x82) seq = 3; /* 。 */
            else if (c == 0xEF && i + 2 < *len && (unsigned char)buf[i + 1] == 0xBC &&
                     ((unsigned char)buf[i + 2] == 0x81 || (unsigned char)buf[i + 2] == 0x9F ||
                      (unsigned char)buf[i + 2] == 0x9B)) seq = 3; /* ！？； */
            if (seq) {
                emitted += emit_sentence(buf, start, i + seq, cb, user);
                start = i + seq;
                i = start;
            } else {
                i++;
            }
        }
        if (start > 0) {
            memmove(buf, buf + start, *len - start);
            *len -= start;
            buf[*len] = 0;
        }
    }
    return emitted;
}

int dlg_sentence_flush(char *buf, size_t *len, dlg_sentence_cb cb, void *user) {
    if (!buf || !len) return 0;
    int n = emit_sentence(buf, 0, *len, cb, user);
    *len = 0;
    buf[0] = 0;
    return n;
}
