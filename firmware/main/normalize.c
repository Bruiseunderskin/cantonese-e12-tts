/* Normalization layer: UTF-8 validation + bounded clause splitting (v1 raw text). */
#include "normalize.h"
#include <string.h>

int norm_utf8_decode(const uint8_t *s, size_t len, uint32_t *cp) {
    if (len == 0) return -1;
    uint8_t b0 = s[0];
    if (b0 < 0x80) { *cp = b0; return 1; }
    int n; uint32_t v;
    if ((b0 & 0xE0) == 0xC0) { n = 2; v = b0 & 0x1F; if (v < 2) return -1; }
    else if ((b0 & 0xF0) == 0xE0) { n = 3; v = b0 & 0x0F; }
    else if ((b0 & 0xF8) == 0xF0) { n = 4; v = b0 & 0x07; if (v > 4) return -1; }
    else return -1;
    if (len < (size_t)n) return -1;
    for (int i = 1; i < n; i++) {
        if ((s[i] & 0xC0) != 0x80) return -1;
        v = (v << 6) | (s[i] & 0x3F);
    }
    if ((n == 3 && v < 0x800) || (n == 4 && (v < 0x10000 || v > 0x10FFFF)) ||
        (v >= 0xD800 && v <= 0xDFFF)) return -1;
    *cp = v;
    return n;
}

int norm_validate_utf8(const uint8_t *s, size_t len) {
    size_t i = 0;
    while (i < len) {
        uint32_t cp;
        int n = norm_utf8_decode(s + i, len - i, &cp);
        if (n < 0) return -1;
        if (cp == 0) return -1;
        i += (size_t)n;
    }
    return 0;
}

int norm_punct_token(uint32_t cp) {
    switch (cp) {
        case ',': case 0xFF0C: case ':': case 0xFF1A: case 0x3001: return 5; /* comma */
        case '.': case 0x3002: return 6; /* period */
        case '?': case 0xFF1F: return 7;
        case '!': case 0xFF01: return 8;
        case ';': case 0xFF1B: return 9;
        default: return -1;
    }
}

bool norm_is_ignored(uint32_t cp) {
    switch (cp) {
        case ' ': case '\t': case '\r': case '\n': case '"': case '\'':
        case 0x201C: case 0x201D: case 0x2018: case 0x2019:
        case '(': case ')': case 0xFF08: case 0xFF09:
        case '[': case ']': case 0x3010: case 0x3011:
        case 0x300A: case 0x300B: case 0x300C: case 0x300D: case 0x300E: case 0x300F: case 0xFFFC: return true;
        default: return false;
    }
}

static bool is_clause_punct(uint32_t cp) {
    return norm_punct_token(cp) >= 0;
}

int norm_split_clauses(const char *text, norm_clause_t *out, int max_clauses) {
    size_t len = strlen(text);
    if (len == 0 || len > CFG_MAX_INPUT_BYTES) return -1;
    if (norm_validate_utf8((const uint8_t *)text, len) != 0) return -1;
    int n_out = 0;
    char cur[192];
    int cur_bytes = 0, cur_cps = 0;
    size_t i = 0;
    while (i < len) {
        uint32_t cp;
        int n = norm_utf8_decode((const uint8_t *)text + i, len - i, &cp);
        if (n < 0) return -1;
        bool punct = is_clause_punct(cp);
        bool ignored = norm_is_ignored(cp);
        if (!ignored) {
            if (cur_bytes + n >= (int)sizeof(cur) || cur_cps >= 40) {
                /* hard split for punctuation-free/oversized clause */
                if (cur_cps > 0) {
                    if (n_out >= max_clauses) return -1;
                    memcpy(out[n_out].text, cur, (size_t)cur_bytes);
                    out[n_out].text[cur_bytes] = 0;
                    out[n_out].bytes = cur_bytes;
                    out[n_out].codepoints = cur_cps;
                    n_out++;
                    cur_bytes = cur_cps = 0;
                }
            }
            memcpy(cur + cur_bytes, text + i, (size_t)n);
            cur_bytes += n;
            cur_cps++;
            if (punct) {
                if (n_out >= max_clauses) return -1;
                memcpy(out[n_out].text, cur, (size_t)cur_bytes);
                out[n_out].text[cur_bytes] = 0;
                out[n_out].bytes = cur_bytes;
                out[n_out].codepoints = cur_cps;
                n_out++;
                cur_bytes = cur_cps = 0;
            }
        }
        i += (size_t)n;
    }
    if (cur_bytes > 0) {
        if (n_out >= max_clauses) return -1;
        memcpy(out[n_out].text, cur, (size_t)cur_bytes);
        out[n_out].text[cur_bytes] = 0;
        out[n_out].bytes = cur_bytes;
        out[n_out].codepoints = cur_cps;
        n_out++;
    }
    return n_out;
}
