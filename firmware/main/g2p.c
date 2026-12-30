/* On-device Cantonese v1 G2P: dict lookup (sorted binary search/longest phrase) -> token IDs. */
#include "g2p.h"
#include <stdio.h>
#include <string.h>
#include "dict.h"
#include "esp_heap_caps.h"
#include "g2p_inventory_v1.h"
#include "log_ring.h"
#include "normalize.h"

static dict_t s_dict;

static const char *TAG = "[G2P]";

esp_err_t g2p_init(void) { return dict_load(&s_dict); }

g2p_result_t *g2p_result_alloc(void) {
    g2p_result_t *r = heap_caps_calloc(1, sizeof(*r), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!r) r = heap_caps_calloc(1, sizeof(*r), MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    return r;
}
void g2p_result_free(g2p_result_t *r) { if (r) heap_caps_free(r); }

static uint8_t find_token(const g2p_token_map_t *map, int n, const char *s, int len) {
    for (int i = 0; i < n; i++) {
        if ((int)strlen(map[i].text) == len && !strncmp(map[i].text, s, (size_t)len)) return map[i].id;
    }
    return 0xFF;
}

static bool syllable_tokens(const char *syl, uint8_t *onset, uint8_t *fin, uint8_t *tone) {
    int n = (int)strlen(syl);
    if (n < 2) return false;
    char t = syl[n - 1];
    if (t < '1' || t > '6') return false;
    char base[16]; int bl = n - 1;
    if (bl >= (int)sizeof(base)) return false;
    memcpy(base, syl, (size_t)bl);
    base[bl] = 0;
    *tone = (uint8_t)(84 + (t - '1'));
    if ((bl == 1 && base[0] == 'm') || (bl == 2 && !strcmp(base, "ng"))) {
        *onset = 10; /* ∅ */
        *fin = find_token(G2P_FINALS, G2P_FINAL_COUNT, base, bl);
        return *fin != 0xFF;
    }
    for (int i = 0; i < G2P_ONSET_COUNT; i++) {
        int ol = (int)strlen(G2P_ONSETS[i].text);
        if (ol == 1 && G2P_ONSETS[i].text[0] == 0xE2) continue; /* skip ∅ multi-byte */
        if (ol < bl && !strncmp(base, G2P_ONSETS[i].text, (size_t)ol)) {
            char fb[16]; int fl = bl - ol; memcpy(fb, base + ol, (size_t)fl); fb[fl] = 0;
            uint8_t f = find_token(G2P_FINALS, G2P_FINAL_COUNT, fb, fl);
            if (f != 0xFF) { *onset = G2P_ONSETS[i].id; *fin = f; return true; }
        }
    }
    uint8_t f = find_token(G2P_FINALS, G2P_FINAL_COUNT, base, bl);
    if (f != 0xFF) { *onset = 10; *fin = f; return true; }
    return false;
}

static int emit_syllable(g2p_result_t *r, const char *syl) {
    uint8_t o, f, t;
    if (!syllable_tokens(syl, &o, &f, &t) || r->n_ids + 4 > 1024) {
        r->error = -3; snprintf(r->errmsg, sizeof(r->errmsg), "token limit/invalid syllable"); return -1;
    }
    r->ids[r->n_ids++] = o; r->ids[r->n_ids++] = f; r->ids[r->n_ids++] = t; r->ids[r->n_ids++] = G2P_TOKEN_SYLLABLE;
    r->syllables++;
    size_t cur = strlen(r->jyutping);
    if (cur + strlen(syl) + 2 < sizeof(r->jyutping)) {
        if (cur) r->jyutping[cur++] = ' ';
        strcpy(r->jyutping + cur, syl);
    }
    return 0;
}

static void add_unknown(g2p_result_t *r, uint32_t cp) {
    r->unknown_total++;
    for (int i = 0; i < r->unknown_unique; i++) if (r->unknown[i] == cp) return;
    if (r->unknown_unique < 16) r->unknown[r->unknown_unique++] = cp;
}

int g2p_count_chars(const char *text) {
    int n = 0; size_t len = strlen(text), i = 0;
    while (i < len) { uint32_t cp; int k = norm_utf8_decode((const uint8_t *)text + i, len - i, &cp); if (k < 0) break; i += (size_t)k; n++; }
    return n;
}

int g2p_tokenize(const char *text, g2p_result_t *out) {
    memset(out, 0, sizeof(*out));
    size_t len = strlen(text);
    if (len == 0 || len > CFG_MAX_INPUT_BYTES || norm_validate_utf8((const uint8_t *)text, len) != 0) {
        out->error = -1; snprintf(out->errmsg, sizeof(out->errmsg), "invalid UTF-8 or length"); return -1;
    }
    /* Keep 4 KiB of decode scratch off small task stacks (HTTP/TTS callers). */
    uint32_t *cps = heap_caps_malloc((CFG_MAX_INPUT_BYTES + 1) * sizeof(uint32_t), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    int32_t *offs = heap_caps_malloc((CFG_MAX_INPUT_BYTES + 1) * sizeof(int32_t), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!cps || !offs) {
        if (cps) heap_caps_free(cps);
        if (offs) heap_caps_free(offs);
        out->error = -4; snprintf(out->errmsg, sizeof(out->errmsg), "scratch oom"); return -1;
    }
    int n = 0; size_t pos = 0; int ret = -1;
    while (pos < len) {
        uint32_t cp; int k = norm_utf8_decode((const uint8_t *)text + pos, len - pos, &cp);
        if (k < 0) { out->error = -1; snprintf(out->errmsg, sizeof(out->errmsg), "invalid UTF-8"); goto done; }
        offs[n] = (int32_t)pos; cps[n++] = cp; pos += (size_t)k;
    }
    offs[n] = (int32_t)len;
    out->input_codepoints = n;
    out->ids[out->n_ids++] = G2P_TOKEN_BOS;
    int i = 0;
    while (i < n) {
        uint32_t cp = cps[i];
        if (norm_is_ignored(cp)) { i++; continue; }
        int pt = norm_punct_token(cp);
        if (pt >= 0) {
            if (out->n_ids + 2 > 1024) { out->error = -3; snprintf(out->errmsg, sizeof(out->errmsg), "token limit"); goto done; }
            out->ids[out->n_ids++] = pt; i++; continue;
        }
        bool matched = false;
        int maxl = n - i; if (maxl > CFG_MAX_PHRASE_CHARS) maxl = CFG_MAX_PHRASE_CHARS;
        for (int l = maxl; l >= 2; l--) {
            int blen = offs[i + l] - offs[i];
            const g2p_phrase_entry_t *pe = dict_find_phrase(&s_dict, text + offs[i], blen);
            if (pe) {
                if (out->n_ids + pe->syl_count * 4 + 2 > 1024) { out->error = -3; snprintf(out->errmsg, sizeof(out->errmsg), "token limit"); goto done; }
                const uint16_t *ids = s_dict.phrase_syls + pe->syl_off;
                for (int k = 0; k < pe->syl_count; k++) {
                    if (emit_syllable(out, dict_syllable(&s_dict, ids[k])) != 0) goto done;
                }
                i += l; matched = true; break;
            }
        }
        if (matched) continue;
        const g2p_char_entry_t *ce = dict_find_char(&s_dict, cp);
        if (ce) {
            if (emit_syllable(out, dict_syllable(&s_dict, ce->syl[0])) != 0) goto done;
            if (ce->syl[1] != G2P_NO_SYLLABLE) {
                if (emit_syllable(out, dict_syllable(&s_dict, ce->syl[1])) != 0) goto done;
            }
        } else {
            add_unknown(out, cp);
            log_emit(TAG, LOG_WARN, "unknown codepoint U+%04lX skipped", (unsigned long)cp);
        }
        i++;
    }
    if (out->n_ids + 1 > 1024) { out->error = -3; snprintf(out->errmsg, sizeof(out->errmsg), "token limit"); goto done; }
    out->ids[out->n_ids++] = G2P_TOKEN_EOS;
    out->error = 0; ret = 0;
done:
    heap_caps_free(cps); heap_caps_free(offs);
    return ret;
}
