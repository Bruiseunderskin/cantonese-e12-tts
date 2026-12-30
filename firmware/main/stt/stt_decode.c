/* Stage 3 STT decode implementation (pure C, host parity target scripts/stt_decode.py). */
#include "stt_decode.h"
#include <math.h>
#include <stdio.h>
#include <string.h>

#define STT_LM_BEAM 8
#define STT_TONE_WEIGHT 0.25f

typedef struct {
    char text[STT_TEXT_MAX];
    float score;
    uint32_t last_cp;
    uint8_t used;
} beam_state_t;

size_t stt_decode_workspace_bytes(void) {
    size_t n = (size_t)(STT_MAX_SYLLABLES + 1) * STT_LM_BEAM * sizeof(beam_state_t);
    return (n + 15u) & ~(size_t)15u;
}

static int argmax(const float *v, int n) {
    int best = 0;
    float bv = v[0];
    for (int i = 1; i < n; i++) {
        if (v[i] > bv) { bv = v[i]; best = i; }
    }
    return best;
}

static void softmax_probs(const float *v, int n, float *out) {
    float mx = v[0];
    for (int i = 1; i < n; i++) if (v[i] > mx) mx = v[i];
    double sum = 0.0;
    for (int i = 0; i < n; i++) {
        float p = (float)exp((double)(v[i] - mx));
        out[i] = p;
        sum += p;
    }
    if (sum <= 0.0) { for (int i = 0; i < n; i++) out[i] = 0.0f; return; }
    for (int i = 0; i < n; i++) out[i] = (float)(out[i] / sum);
}

static float softmax_prob_at(int idx, const float *v, int n) {
    float mx = v[0];
    for (int i = 1; i < n; i++) if (v[i] > mx) mx = v[i];
    double sum = 0.0;
    for (int i = 0; i < n; i++) sum += exp((double)(v[i] - mx));
    if (sum <= 0.0) return 0.0f;
    return (float)(exp((double)(v[idx] - mx)) / sum);
}

void stt_ctc_reset(stt_ctc_state_t *st) {
    memset(st, 0, sizeof(*st));
    st->prev_main = -1;
    st->prev_tone = -1;
}

void stt_ctc_push_frame(stt_ctc_state_t *st, const stt_logits_t *lg) {
    float tprobs[STT_TONE_CLASSES];
    softmax_probs(lg->tone, STT_TONE_CLASSES, tprobs);
    int tid_ctc = argmax(lg->tone, STT_TONE_CLASSES);
    if (tid_ctc != 0 && tid_ctc != st->prev_tone && st->tone_n < STT_MAX_TOKENS) {
        st->tone_ids[st->tone_n] = (uint8_t)tid_ctc;
        for (int k = 0; k < (int)STT_TONE_CLASSES; k++) st->tone_probs[st->tone_n][k] = tprobs[k];
        st->tone_n++;
    }
    st->prev_tone = tid_ctc;
    int idx = argmax(lg->main, STT_MAIN_CLASSES);
    if (idx == 0 || idx == st->prev_main) {
        st->prev_main = idx;
        return;
    }
    st->prev_main = idx;
    if (st->n >= STT_MAX_TOKENS) {
        st->overflow = 1;
        return;
    }
    stt_token_t *t = &st->toks[st->n];
    memset(t, 0, sizeof(*t));
    float pm = softmax_prob_at(idx, lg->main, STT_MAIN_CLASSES);
    if (idx >= 1 && idx < (int)STT_MAIN_ENGLISH_OFFSET) {
        int base_i = idx - 1;
        if (base_i >= (int)STT_TONELESS_COUNT) return;
        const char *base = STT_TONELESS[base_i];
        int ti = argmax(lg->tone, STT_TONE_CLASSES);
        float pt;
        if (ti == 0) {
            /* Argmax is blank: choose best non-blank tone with half-weight confidence. */
            ti = 1;
            for (int k = 2; k < (int)STT_TONE_CLASSES; k++) if (lg->tone[k] > lg->tone[ti]) ti = k;
            pt = softmax_prob_at(ti, lg->tone, STT_TONE_CLASSES) * 0.5f;
        } else {
            pt = softmax_prob_at(ti, lg->tone, STT_TONE_CLASSES);
        }
        int oi = argmax(lg->onset, STT_ONSET_CLASSES);
        int fi = argmax(lg->final, STT_FINAL_CLASSES);
        const char *o_s = oi > 0 ? STT_ONSET[oi - 1] : "?";
        const char *f_s = fi > 0 ? STT_FINAL[fi - 1] : "?";
        char joined[24];
        joined[0] = 0;
        if (strlen(o_s) + strlen(f_s) + 1 < sizeof(joined)) { strcat(joined, o_s); strcat(joined, f_s); }
        int agree = (strcmp(joined, base) == 0) || (strcmp(o_s, "\xE2\x88\x85") == 0 && strcmp(f_s, base) == 0);
        if (strlen(base) + strlen(STT_TONE[ti - 1]) >= sizeof(t->value)) return;
        strcpy(t->value, base);
        strcat(t->value, STT_TONE[ti - 1]);
        t->type = STT_TOKEN_SYLLABLE;
        t->aux_agree = (uint8_t)agree;
        t->conf = pm;
        for (int k = 0; k < (int)STT_TONE_CLASSES; k++) t->tone_probs[k] = tprobs[k];
        st->conf_sum += pm * (0.75f + 0.25f * pt);
        st->conf_n++;
    } else {
        int ei = idx - (int)STT_MAIN_ENGLISH_OFFSET;
        if (ei < 0 || ei >= (int)STT_ENGLISH_COUNT) return;
        t->type = STT_TOKEN_ENGLISH;
        t->value[0] = STT_ENGLISH[ei][0];
        t->value[1] = 0;
        t->aux_agree = 1;
        t->conf = pm;
        st->conf_sum += pm;
        st->conf_n++;
    }
    st->n++;
}

void stt_ctc_finalize(stt_ctc_state_t *st) {
    int nsyl = 0;
    for (int i = 0; i < st->n; i++) if (st->toks[i].type == STT_TOKEN_SYLLABLE) nsyl++;
    if (nsyl <= 0 || st->tone_n != nsyl) return;
    int k = 0;
    for (int i = 0; i < st->n; i++) {
        if (st->toks[i].type != STT_TOKEN_SYLLABLE) continue;
        int tid = st->tone_ids[k];
        if (tid >= 1 && tid < (int)STT_TONE_CLASSES) {
            char base[8];
            size_t vl = strlen(st->toks[i].value);
            if (vl > 1) {
                size_t bl = vl - 1;
                if (bl >= sizeof(base)) bl = sizeof(base) - 1;
                memcpy(base, st->toks[i].value, bl); base[bl] = 0;
                snprintf(st->toks[i].value, sizeof(st->toks[i].value), "%s%s", base, STT_TONE[tid - 1]);
            }
            for (int c = 0; c < (int)STT_TONE_CLASSES; c++) st->toks[i].tone_probs[c] = st->tone_probs[k][c];
        }
        k++;
    }
}

static int in_range(uint32_t off, uint32_t bytes, size_t len) {
    return (uint64_t)off + bytes <= (uint64_t)len;
}

int stt_lm_bind(stt_lm_t *lm, const void *blob, size_t len) {
    if (!lm || !blob || len < STT_LM_HEADER_BYTES) return -1;
    memset(lm, 0, sizeof(*lm));
    const uint8_t *b = (const uint8_t *)blob;
    const stt_lm_header_t *h = (const stt_lm_header_t *)b;
    if (h->magic != STT_LM_MAGIC || h->format_version != 1) return -2;
    if (h->token_version != STT_TOKEN_VERSION) return -3;
    if (memcmp(h->vocab_sha256, STT_VOCAB_SHA256, 32) != 0) return -4;
    if (h->total_size != len || h->n_syllables == 0) return -5;
    uint32_t ns = h->n_syllables;
    if (!in_range(h->syll_blob_off, h->syll_blob_bytes, len)) return -6;
    if (!in_range(h->syll_offs_off, ns * 2u, len)) return -7;
    if (!in_range(h->chars_offs_off, (ns + 1u) * 4u, len)) return -8;
    if (!in_range(h->chars_off, h->n_chars * (uint32_t)sizeof(stt_lm_char_t), len)) return -9;
    if (!in_range(h->phrases_off, h->n_phrases * (uint32_t)sizeof(stt_lm_phrase_t), len)) return -10;
    if (!in_range(h->phrase_index_off, h->n_phrases * 4u, len)) return -11;
    if (!in_range(h->phrase_first_offs_off, (ns + 1u) * 4u, len)) return -12;
    if (!in_range(h->phrase_syls_off, h->total_syls_in_phrases * 2u, len)) return -13;
    if (!in_range(h->phrase_cps_off, h->total_chars_in_phrases * 4u, len)) return -14;
    if (!in_range(h->bigrams_off, h->n_bigrams * (uint32_t)sizeof(stt_lm_bigram_t), len)) return -15;
    lm->blob = b; lm->size = len; lm->h = h;
    lm->syll_blob = (const char *)(b + h->syll_blob_off);
    lm->syll_offs = (const uint16_t *)(b + h->syll_offs_off);
    lm->chars_offs = (const uint32_t *)(b + h->chars_offs_off);
    lm->chars = (const stt_lm_char_t *)(b + h->chars_off);
    lm->phrases = (const stt_lm_phrase_t *)(b + h->phrases_off);
    lm->phrase_index = (const uint32_t *)(b + h->phrase_index_off);
    lm->first_offs = (const uint32_t *)(b + h->phrase_first_offs_off);
    lm->phrase_syls = (const uint16_t *)(b + h->phrase_syls_off);
    lm->phrase_cps = (const uint32_t *)(b + h->phrase_cps_off);
    lm->bigrams = (const stt_lm_bigram_t *)(b + h->bigrams_off);
    return 0;
}

static int lm_find_syllable(const stt_lm_t *lm, const char *s) {
    int lo = 0, hi = (int)lm->h->n_syllables - 1;
    while (lo <= hi) {
        int mid = (lo + hi) >> 1;
        const char *t = lm->syll_blob + lm->syll_offs[mid];
        int c = strcmp(s, t);
        if (c == 0) return mid;
        if (c < 0) hi = mid - 1; else lo = mid + 1;
    }
    return -1;
}

static float lm_bigram(const stt_lm_t *lm, uint32_t a, uint32_t b) {
    int lo = 0, hi = (int)lm->h->n_bigrams - 1;
    while (lo <= hi) {
        int mid = (lo + hi) >> 1;
        const stt_lm_bigram_t *g = &lm->bigrams[mid];
        if (g->cp1 == a && g->cp2 == b) return g->score;
        if (g->cp1 < a || (g->cp1 == a && g->cp2 < b)) lo = mid + 1; else hi = mid - 1;
    }
    return 0.0f;
}

static int utf8_append(char *dst, size_t cap, uint32_t cp) {
    size_t len = strlen(dst);
    uint8_t tmp[4];
    int n;
    if (cp < 0x80) { tmp[0] = (uint8_t)cp; n = 1; }
    else if (cp < 0x800) { tmp[0] = (uint8_t)(0xC0 | (cp >> 6)); tmp[1] = (uint8_t)(0x80 | (cp & 0x3F)); n = 2; }
    else if (cp < 0x10000) {
        tmp[0] = (uint8_t)(0xE0 | (cp >> 12)); tmp[1] = (uint8_t)(0x80 | ((cp >> 6) & 0x3F));
        tmp[2] = (uint8_t)(0x80 | (cp & 0x3F)); n = 3;
    } else {
        tmp[0] = (uint8_t)(0xF0 | (cp >> 18)); tmp[1] = (uint8_t)(0x80 | ((cp >> 12) & 0x3F));
        tmp[2] = (uint8_t)(0x80 | ((cp >> 6) & 0x3F)); tmp[3] = (uint8_t)(0x80 | (cp & 0x3F)); n = 4;
    }
    if (len + (size_t)n >= cap) return -1;
    memcpy(dst + len, tmp, (size_t)n);
    dst[len + (size_t)n] = 0;
    return 0;
}

static int text_append(char *dst, size_t cap, const char *src) {
    size_t l1 = strlen(dst), l2 = strlen(src);
    if (l1 + l2 >= cap) return -1;
    memcpy(dst + l1, src, l2 + 1);
    return 0;
}

static void beam_insert(beam_state_t *layer, const char *text, float score, uint32_t last_cp) {
    int unused = -1, worst = 0;
    for (int i = 0; i < STT_LM_BEAM; i++) {
        if (layer[i].used && strcmp(layer[i].text, text) == 0) {
            if (score > layer[i].score) { layer[i].score = score; layer[i].last_cp = last_cp; }
            return;
        }
        if (!layer[i].used && unused < 0) unused = i;
    }
    if (unused < 0) {
        for (int i = 1; i < STT_LM_BEAM; i++) {
            if (layer[i].used && layer[i].score < layer[worst].score) worst = i;
        }
        if (score <= layer[worst].score) return;
        unused = worst;
    }
    memset(&layer[unused], 0, sizeof(layer[unused]));
    strncpy(layer[unused].text, text, STT_TEXT_MAX - 1);
    layer[unused].text[STT_TEXT_MAX - 1] = 0;
    layer[unused].score = score;
    layer[unused].last_cp = last_cp;
    layer[unused].used = 1;
}

static int token_soft(const stt_token_t *t) {
    float sum = 0.0f;
    for (int i = 1; i < (int)STT_TONE_CLASSES; i++) sum += t->tone_probs[i];
    return sum > 1e-6f;
}

static void token_base(const stt_token_t *t, char *out, size_t cap) {
    size_t n = strlen(t->value);
    if (n > 1 && t->value[n - 1] >= '1' && t->value[n - 1] <= '6') n--;
    if (n >= cap) n = cap - 1;
    memcpy(out, t->value, n);
    out[n] = 0;
}

static int token_candidates(const stt_token_t *t, const stt_lm_t *lm,
                            int *sids, float *ws, int maxc) {
    int n = 0;
    if (maxc < 1) return 0;
    if (!token_soft(t)) {
        int sid = lm_find_syllable(lm, t->value);
        if (sid >= 0) { sids[0] = sid; ws[0] = 0.0f; n = 1; }
        return n;
    }
    char base[8];
    token_base(t, base, sizeof(base));
    for (int ti = 1; ti < (int)STT_TONE_CLASSES && n < maxc; ti++) {
        if (t->tone_probs[ti] <= 1e-6f) continue;
        char syl[12];
        int w = snprintf(syl, sizeof(syl), "%s%s", base, STT_TONE[ti - 1]);
        if (w <= 0 || w >= (int)sizeof(syl)) continue;
        int sid = lm_find_syllable(lm, syl);
        if (sid < 0) continue;
        sids[n] = sid;
        ws[n] = STT_TONE_WEIGHT * logf(t->tone_probs[ti]);
        n++;
    }
    return n;
}

static int decode_syllable_run(const stt_lm_t *lm, const stt_token_t *toks, int n,
                               void *workspace, char *out_text, size_t out_cap,
                               char unknown[][8], int *unknown_count, float *coverage, float *score) {
    beam_state_t *layers = (beam_state_t *)workspace;
    int nsyl = n > STT_MAX_SYLLABLES ? STT_MAX_SYLLABLES : n;
    memset(layers, 0, stt_decode_workspace_bytes());
    layers[0].used = 1; /* layer 0, state 0: empty text, score 0 */
    int known = 0;
    for (int i = 0; i < nsyl; i++) {
        int s[6]; float w[6];
        if (token_candidates(&toks[i], lm, s, w, 6) > 0) known++;
    }
    *coverage = nsyl ? (float)known / (float)nsyl : 1.0f;
    for (int pos = 0; pos < nsyl; pos++) {
        beam_state_t *cur = &layers[(size_t)pos * STT_LM_BEAM];
        int cs[6]; float cw[6];
        int nc = token_candidates(&toks[pos], lm, cs, cw, 6);
        for (int si = 0; si < STT_LM_BEAM; si++) {
            if (!cur[si].used) continue;
            if (nc <= 0) {
                char tmp[STT_TEXT_MAX];
                strncpy(tmp, cur[si].text, sizeof(tmp) - 1); tmp[sizeof(tmp) - 1] = 0;
                if (text_append(tmp, sizeof(tmp), "<") == 0 && text_append(tmp, sizeof(tmp), toks[pos].value) == 0 &&
                    text_append(tmp, sizeof(tmp), ">") == 0) {
                    beam_insert(&layers[(size_t)(pos + 1) * STT_LM_BEAM], tmp, cur[si].score - 3.0f, 0);
                }
                continue;
            }
            for (int ci = 0; ci < nc; ci++) {
                int sid = cs[ci]; float lw = cw[ci];
                for (uint32_t c = lm->chars_offs[sid]; c < lm->chars_offs[sid + 1]; c++) {
                    const stt_lm_char_t *ch = &lm->chars[c];
                    char tmp[STT_TEXT_MAX];
                    strncpy(tmp, cur[si].text, sizeof(tmp) - 1); tmp[sizeof(tmp) - 1] = 0;
                    if (utf8_append(tmp, sizeof(tmp), ch->cp) != 0) continue;
                    float add = ch->score + lw + (cur[si].last_cp ? lm_bigram(lm, cur[si].last_cp, ch->cp) : 0.0f);
                    beam_insert(&layers[(size_t)(pos + 1) * STT_LM_BEAM], tmp, cur[si].score + add, ch->cp);
                }
                for (uint32_t k = lm->first_offs[sid]; k < lm->first_offs[sid + 1]; k++) {
                    const stt_lm_phrase_t *ph = &lm->phrases[lm->phrase_index[k]];
                    int ns = ph->n_syl;
                    if (ns < 2 || pos + ns > nsyl) continue;
                    int match = 1;
                    float wsum = lw;
                    for (int z = 1; z < ns; z++) {
                        int fs[6]; float fw[6];
                        int fn = token_candidates(&toks[pos + z], lm, fs, fw, 6);
                        int found = 0; float bestw = -1e30f;
                        for (int fi = 0; fi < fn; fi++) {
                            if (fs[fi] == (int)lm->phrase_syls[ph->syl_off + z] && fw[fi] > bestw) {
                                bestw = fw[fi]; found = 1;
                            }
                        }
                        if (!found) { match = 0; break; }
                        wsum += bestw;
                    }
                    if (!match) continue;
                    char tmp[STT_TEXT_MAX];
                    strncpy(tmp, cur[si].text, sizeof(tmp) - 1); tmp[sizeof(tmp) - 1] = 0;
                    float extra = wsum + (cur[si].last_cp ? lm_bigram(lm, cur[si].last_cp, lm->phrase_cps[ph->cp_off]) : 0.0f);
                    uint32_t prev_cp = 0;
                    int ok = 1;
                    for (int z = 0; z < ph->n_chars; z++) {
                        uint32_t cp = lm->phrase_cps[ph->cp_off + z];
                        if (prev_cp) extra += lm_bigram(lm, prev_cp, cp) * 0.5f;
                        prev_cp = cp;
                        if (utf8_append(tmp, sizeof(tmp), cp) != 0) { ok = 0; break; }
                    }
                    if (!ok) continue;
                    beam_insert(&layers[(size_t)(pos + ns) * STT_LM_BEAM], tmp, cur[si].score + ph->score + extra, prev_cp);
                }
            }
        }
    }
    beam_state_t *last = &layers[(size_t)nsyl * STT_LM_BEAM];
    int best = -1;
    for (int i = 0; i < STT_LM_BEAM; i++) {
        if (last[i].used && (best < 0 || last[i].score > last[best].score)) best = i;
    }
    if (best < 0) {
        *score = -99.0f;
        if (out_cap) out_text[0] = 0;
        return -1;
    }
    if (text_append(out_text, out_cap, last[best].text) != 0) return -2;
    *score = last[best].score;
    if (unknown_count) {
        for (int i = 0; i < nsyl; i++) {
            int s[6]; float w[6];
            if (token_candidates(&toks[i], lm, s, w, 6) > 0) continue;
            if (*unknown_count < 8) {
                strncpy(unknown[*unknown_count], toks[i].value, 7);
                unknown[*unknown_count][7] = 0;
            }
            (*unknown_count)++;
        }
    }
    return 0;
}

int stt_decode_tokens(const stt_lm_t *lm, const stt_token_t *toks, int ntok,
                      void *workspace, stt_decode_result_t *out) {
    memset(out, 0, sizeof(*out));
    out->n_tokens = ntok;
    out->lexical_coverage = 1.0f;
    if (!lm || !toks || ntok <= 0 || !workspace) { out->confidence = 0.0f; return 0; }
    float conf_sum = 0.0f;
    int conf_n = 0;
    float cov_weighted = 0.0f;
    int cov_total = 0;
    int known_total = 0, syl_total = 0;
    char eng_word[32]; int eng_len = 0;
    int i = 0;
    while (i < ntok) {
        if (toks[i].type == STT_TOKEN_SYLLABLE) {
            int j = i;
            while (j < ntok && toks[j].type == STT_TOKEN_SYLLABLE) j++;
            int n = j - i;
            float cov = 1.0f, sc = 0.0f;
            int rem = n > STT_MAX_SYLLABLES ? n - STT_MAX_SYLLABLES : 0; /* overflow tokens dropped */
            (void)rem;
            decode_syllable_run(lm, toks + i, n, workspace, out->text, sizeof(out->text),
                                out->unknown, &out->unknown_count, &cov, &sc);
            out->score += sc;
            cov_weighted += cov * (float)n;
            cov_total += n;
            syl_total += n;
            known_total += (int)(cov * (float)n + 0.5f);
            for (int k = i; k < j; k++) { conf_sum += toks[k].conf; conf_n++; }
            i = j;
        } else {
            eng_len = 0;
            while (i < ntok && toks[i].type == STT_TOKEN_ENGLISH) {
                char ch = toks[i].value[0];
                if ((ch >= 'a' && ch <= 'z') || (ch >= '0' && ch <= '9') || ch == '\'' || ch == '-') {
                    if (eng_len + 1 < (int)sizeof(eng_word)) eng_word[eng_len++] = ch;
                }
                conf_sum += toks[i].conf; conf_n++;
                i++;
            }
            eng_word[eng_len] = 0;
            if (eng_len > 0) {
                text_append(out->text, sizeof(out->text), eng_word);
                if (out->english[0]) text_append(out->english, sizeof(out->english), " ");
                text_append(out->english, sizeof(out->english), eng_word);
            }
        }
    }
    out->n_syllables = syl_total;
    out->lexical_coverage = cov_total ? cov_weighted / (float)cov_total : 1.0f;
    (void)known_total;
    float mean_conf = conf_n ? conf_sum / (float)conf_n : 0.0f;
    out->confidence = mean_conf * (0.5f + 0.5f * out->lexical_coverage);
    return 0;
}

static int str_contains_lower(const char *hay, const char *needle) {
    return strstr(hay, needle) != NULL;
}

const char *stt_match_local_command(const char *text) {
    if (!text || !*text) return NULL;
    char low[STT_TEXT_MAX];
    size_t n = strlen(text);
    if (n >= sizeof(low)) n = sizeof(low) - 1;
    for (size_t i = 0; i < n; i++) {
        char c = text[i];
        low[i] = (c >= 'A' && c <= 'Z') ? (char)(c - 'A' + 'a') : c;
    }
    low[n] = 0;
    if (str_contains_lower(low, "\xE5\x81\x9C") /* 停 */ || str_contains_lower(low, "stop") ||
        str_contains_lower(low, "\xE5\x81\x9C\xE6\xAD\xA2\xE6\x92\xAD\xE6\x94\xBE") /* 停止播放 */) return "stop";
    if (str_contains_lower(low, "\xE5\xA4\xA7\xE8\x81\xB2") /* 大聲 */ ||
        str_contains_lower(low, "volumeup") || str_contains_lower(low, "volup") ||
        str_contains_lower(low, "\xE9\x9F\xB3\xE9\x87\x8F\xE5\x8A\xA0")) return "volume_up";
    if (str_contains_lower(low, "\xE7\xB4\xB0\xE8\x81\xB2") /* 細聲 */ ||
        str_contains_lower(low, "volumedown") || str_contains_lower(low, "voldown") ||
        str_contains_lower(low, "\xE9\x9F\xB3\xE9\x87\x8F\xE6\xB8\x9B")) return "volume_down";
    if (str_contains_lower(low, "\xE5\x86\x8D\xE8\xAC\x9B") /* 再講 */ ||
        str_contains_lower(low, "\xE9\x87\x8D\xE6\x92\xAD") /* 重播 */ ||
        str_contains_lower(low, "\xE8\xAC\x9B\xE5\xA4\x9A\xE6\xAC\xA1") /* 講多次 */ ||
        str_contains_lower(low, "repeat") || str_contains_lower(low, "replay")) return "replay";
    if (str_contains_lower(low, "status") || str_contains_lower(low, "\xE7\x8B\x80\xE6\x85\x8B") /* 狀態 */) return "status";
    return NULL;
}
