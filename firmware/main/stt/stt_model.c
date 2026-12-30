/* Stage 3 STT on-device inference: int8 per-output-channel weights x fp32
 * activations, causal streaming (one encoder frame per 4 mel frames). */
#include "stt_model.h"
#include "stt_features.h"
#include "stt_dot.h"
#include <math.h>
#include <string.h>

#define D_MODEL 256u
#define N_BLOCKS 5u
#define N_TONELESS 644u
#define N_ENGLISH 38u
#define KERNEL 5u
#define EXPANSION 2u
#define BATCH 4

struct stt_model {
    const stt_model_header_t *hdr;
    const int8_t *weights;
    const float *scales;
    const float *ln;
    const int8_t *w_conv1, *w_conv2;
    const float *sc_conv1, *sc_conv2;
    const int8_t *w_dw[N_BLOCKS], *w_pw1[N_BLOCKS], *w_pw2[N_BLOCKS];
    const float *sc_dw[N_BLOCKS], *sc_pw1[N_BLOCKS], *sc_pw2[N_BLOCKS];
    const int8_t *w_main, *w_onset, *w_final, *w_tone;
    const float *sc_main, *sc_onset, *sc_final, *sc_tone;
    const float *ln_stem, *ln_down, *ln_block[N_BLOCKS], *ln_final;
    /* streaming state */
    int mel_index;
    int conv1_count;
    float conv1_hist[2][80];
    float conv2_hist[2][D_MODEL];
    float dw_hist[N_BLOCKS][4][D_MODEL];
    float v[D_MODEL];
    float y[D_MODEL];
    float x[D_MODEL];
    float h[D_MODEL];
    float p1b[BATCH][D_MODEL * EXPANSION];
    int8_t qyb[BATCH][D_MODEL + 16];
    int8_t qpb[BATCH][D_MODEL * EXPANSION + 16];
    float syb[BATCH], spb[BATCH];
    float xq[BATCH][D_MODEL];
    int xq_n, xq_flushed;
    stt_logits_t outq[BATCH];
    int outq_r, outq_n;
    float mel[80];
};

size_t stt_model_workspace_bytes(void) {
    size_t n = sizeof(struct stt_model);
    return (n + 15u) & ~(size_t)15u;
}

stt_model_t *stt_model_create(void *workspace, size_t workspace_bytes) {
    if (!workspace || workspace_bytes < stt_model_workspace_bytes()) return NULL;
    memset(workspace, 0, sizeof(struct stt_model));
    return (stt_model_t *)workspace;
}

void stt_model_destroy(stt_model_t *m) { (void)m; }

static int validate_header(const stt_model_header_t *h, size_t len) {
    if (h->magic != STT_MODEL_MAGIC || h->format_version != STT_FORMAT_VERSION) return -1;
    if (h->model_version != STT_MODEL_VERSION || h->token_version != STT_TOKEN_VERSION) return -2;
    if (h->sample_rate != STT_FEAT_SR || h->n_mels != STT_FEAT_MELS || h->win_len != STT_FEAT_WIN ||
        h->hop_len != STT_FEAT_HOP || h->n_fft != STT_FEAT_NFFT) return -3;
    if (h->d_model != D_MODEL || h->n_blocks != N_BLOCKS || h->kernel != KERNEL || h->expansion != EXPANSION) return -4;
    if (h->main_classes != STT_MAIN_CLASSES || h->onset_classes != STT_ONSET_CLASSES ||
        h->final_classes != STT_FINAL_CLASSES || h->tone_classes != STT_TONE_CLASSES) return -5;
    if (h->toneless_count != STT_TONELESS_COUNT || h->english_count != STT_ENGLISH_COUNT ||
        h->english_offset != STT_MAIN_ENGLISH_OFFSET || h->toneless_offset != 1) return -6;
    if (memcmp(h->vocab_sha256, STT_VOCAB_SHA256, 32) != 0) return -7;
    if (h->total_size != len || h->weights_offset != STT_MODEL_HEADER_BYTES) return -8;
    if (h->total_params != 1775360u) return -9;
    uint64_t expect_w = (uint64_t)D_MODEL * STT_FEAT_MELS * 3
                      + (uint64_t)D_MODEL * D_MODEL * 3
                      + (uint64_t)N_BLOCKS * (D_MODEL * KERNEL + 2ull * D_MODEL * D_MODEL * EXPANSION)
                      + (uint64_t)(STT_MAIN_CLASSES + STT_ONSET_CLASSES + STT_FINAL_CLASSES + STT_TONE_CLASSES) * D_MODEL;
    uint64_t expect_s = D_MODEL * 2 + (uint64_t)N_BLOCKS * (D_MODEL + D_MODEL * EXPANSION + D_MODEL)
                      + STT_MAIN_CLASSES + STT_ONSET_CLASSES + STT_FINAL_CLASSES + STT_TONE_CLASSES;
    uint64_t expect_ln = (uint64_t)(N_BLOCKS + 3) * 2 * D_MODEL;
    if (h->weights_bytes != expect_w) return -10;
    if (h->scales_bytes != expect_s * 4) return -11;
    if (h->ln_bytes != expect_ln * 4) return -12;
    if (h->scales_offset != h->weights_offset + h->weights_bytes) return -13;
    if (h->ln_offset != h->scales_offset + h->scales_bytes) return -14;
    if (h->ln_offset + h->ln_bytes != h->total_size) return -15;
    return 0;
}

int stt_model_bind(stt_model_t *m, const void *blob, size_t len) {
    if (!m || !blob || len < STT_MODEL_HEADER_BYTES) return -1;
    const uint8_t *base = (const uint8_t *)blob;
    const stt_model_header_t *h = (const stt_model_header_t *)base;
    int v = validate_header(h, len);
    if (v != 0) return v;
    m->hdr = h;
    m->weights = (const int8_t *)(base + h->weights_offset);
    m->scales = (const float *)(base + h->scales_offset);
    m->ln = (const float *)(base + h->ln_offset);
    const int8_t *w = m->weights;
    const float *s = m->scales;
    m->w_conv1 = w; w += D_MODEL * STT_FEAT_MELS * 3; m->sc_conv1 = s; s += D_MODEL;
    m->w_conv2 = w; w += D_MODEL * D_MODEL * 3; m->sc_conv2 = s; s += D_MODEL;
    for (int b = 0; b < (int)N_BLOCKS; b++) {
        m->w_dw[b] = w; w += D_MODEL * KERNEL;
        m->w_pw1[b] = w; w += (D_MODEL * EXPANSION) * D_MODEL;
        m->w_pw2[b] = w; w += D_MODEL * (D_MODEL * EXPANSION);
        m->sc_dw[b] = s; s += D_MODEL;
        m->sc_pw1[b] = s; s += D_MODEL * EXPANSION;
        m->sc_pw2[b] = s; s += D_MODEL;
    }
    m->w_main = w; w += STT_MAIN_CLASSES * D_MODEL; m->sc_main = s; s += STT_MAIN_CLASSES;
    m->w_onset = w; w += STT_ONSET_CLASSES * D_MODEL; m->sc_onset = s; s += STT_ONSET_CLASSES;
    m->w_final = w; w += STT_FINAL_CLASSES * D_MODEL; m->sc_final = s; s += STT_FINAL_CLASSES;
    m->w_tone = w; w += STT_TONE_CLASSES * D_MODEL; m->sc_tone = s; s += STT_TONE_CLASSES;
    if (w != m->weights + h->weights_bytes) return -16;
    const float *ln = m->ln;
    m->ln_stem = ln; ln += 2 * D_MODEL;
    m->ln_down = ln; ln += 2 * D_MODEL;
    for (int b = 0; b < (int)N_BLOCKS; b++) {
        m->ln_block[b] = ln; ln += 2 * D_MODEL;
    }
    m->ln_final = ln;
    if (ln + 2 * D_MODEL != m->ln + h->ln_bytes / 4) return -17;
    /* Input stats stored as IEEE-754 bits after the hashes. */
    (void)m->hdr;
    stt_model_reset(m);
    return 0;
}

float stt_model_input_mean(const stt_model_t *m) {
    float v = 0.0f;
    if (m && m->hdr) memcpy(&v, &m->hdr->input_mean_bits, sizeof(v));
    return v;
}

float stt_model_input_std(const stt_model_t *m) {
    float v = 1.0f;
    if (m && m->hdr) memcpy(&v, &m->hdr->input_std_bits, sizeof(v));
    return v;
}

void stt_model_reset(stt_model_t *m) {
    if (!m) return;
    m->mel_index = 0;
    m->conv1_count = 0;
    m->xq_n = 0; m->xq_flushed = 0;
    m->outq_r = 0; m->outq_n = 0;
    memset(m->conv1_hist, 0, sizeof(m->conv1_hist));
    memset(m->conv2_hist, 0, sizeof(m->conv2_hist));
    memset(m->dw_hist, 0, sizeof(m->dw_hist));
}

static void ln_vec(const float *src, float *dst, const float *gamma, const float *beta, int d) {
    float mean = 0.0f;
    for (int i = 0; i < d; i++) mean += src[i];
    mean /= (float)d;
    float var = 0.0f;
    for (int i = 0; i < d; i++) {
        float dlt = src[i] - mean;
        var += dlt * dlt;
    }
    var /= (float)d;
    float inv = 1.0f / sqrtf(var + 1e-5f);
    for (int i = 0; i < d; i++) dst[i] = (src[i] - mean) * inv * gamma[i] + beta[i];
}

static inline float gelu_one(float x) {
    return 0.5f * x * (1.0f + tanhf(0.7978845608028654f * (x + 0.044715f * x * x * x)));
}

static void gelu_vec(float *v, int n) {
    for (int i = 0; i < n; i++) v[i] = gelu_one(v[i]);
}

static inline float dot_i8(const int8_t *w, const float *x, int n) {
    float acc = 0.0f;
    for (int i = 0; i < n; i++) acc += (float)w[i] * x[i];
    return acc;
}

/* Per-vector int8 activation quantization. On ESP32-S3 stt_dot_s8 is the
 * PIE SIMD kernel (16 int8 MACs per instruction); host fallback is scalar.
 * int32 accumulation is overflow-safe: 512 * 127 * 127 = 8.2M < 2^31. */
static float quantize_vec(const float *x, int8_t *q, int n) {
    float m = 0.0f;
    for (int i = 0; i < n; i++) {
        float a = fabsf(x[i]);
        if (a > m) m = a;
    }
    if (m < 1e-8f) m = 1e-8f;
    float scale = m / 127.0f;
    float inv = 1.0f / scale;
    for (int i = 0; i < n; i++) {
        float v = x[i] * inv;
        int qv = (int)(v >= 0.0f ? v + 0.5f : v - 0.5f);
        if (qv > 127) qv = 127;
        if (qv < -127) qv = -127;
        q[i] = (int8_t)qv;
    }
    for (int i = 0; i < 16; i++) q[n + i] = 0; /* SIMD tail read guard */
    return scale;
}

static inline int32_t dot_q8(const int8_t *w, const int8_t *x, int n) {
    return stt_dot_s8(w, x, n);
}

/* Causal Conv1d k=3, stride=1, weights [out][in][3], window [3][in]. */
static void conv1d_k3(const int8_t *w, const float *sc, const float *f0, const float *f1,
                      const float *f2, float *out, int cout, int cin) {
    for (int o = 0; o < cout; o++) {
        const int8_t *wo = w + (size_t)o * cin * 3;
        float acc = 0.0f;
        for (int i = 0; i < cin; i++) {
            const int8_t *wi = wo + (size_t)i * 3;
            acc += (float)wi[0] * f0[i] + (float)wi[1] * f1[i] + (float)wi[2] * f2[i];
        }
        out[o] = acc * sc[o];
    }
}

/* Run the pointwise blocks + heads on B queued encoder frames. Weights rows
 * are loaded once per output row and reused across B frames (L1-cached), which
 * cuts the 1.77MB/frame PSRAM weight stream by B on this memory-bound model. */
static void run_batch(stt_model_t *m, int B) {
    for (int b = 0; b < (int)N_BLOCKS; b++) {
        for (int j = 0; j < B; j++) {
            ln_vec(m->xq[j], m->h, m->ln_block[b], m->ln_block[b] + D_MODEL, D_MODEL);
            for (int c = 0; c < (int)D_MODEL; c++) {
                const int8_t *wc = m->w_dw[b] + c * KERNEL;
                float acc = (float)wc[0] * m->dw_hist[b][0][c]
                          + (float)wc[1] * m->dw_hist[b][1][c]
                          + (float)wc[2] * m->dw_hist[b][2][c]
                          + (float)wc[3] * m->dw_hist[b][3][c]
                          + (float)wc[4] * m->h[c];
                m->y[c] = acc * m->sc_dw[b][c];
            }
            memcpy(m->dw_hist[b][0], m->dw_hist[b][1], sizeof(m->dw_hist[b][0]));
            memcpy(m->dw_hist[b][1], m->dw_hist[b][2], sizeof(m->dw_hist[b][0]));
            memcpy(m->dw_hist[b][2], m->dw_hist[b][3], sizeof(m->dw_hist[b][0]));
            memcpy(m->dw_hist[b][3], m->h, sizeof(m->h));
            m->syb[j] = quantize_vec(m->y, m->qyb[j], D_MODEL);
        }
        for (int o = 0; o < (int)(D_MODEL * EXPANSION); o++) {
            const int8_t *row = m->w_pw1[b] + (size_t)o * D_MODEL;
            float sw = m->sc_pw1[b][o];
            for (int j = 0; j < B; j++) {
                m->p1b[j][o] = (float)stt_dot_s8(row, m->qyb[j], D_MODEL) * (sw * m->syb[j]);
            }
        }
        for (int j = 0; j < B; j++) {
            gelu_vec(m->p1b[j], D_MODEL * EXPANSION);
            m->spb[j] = quantize_vec(m->p1b[j], m->qpb[j], D_MODEL * EXPANSION);
        }
        for (int o = 0; o < (int)D_MODEL; o++) {
            const int8_t *row = m->w_pw2[b] + (size_t)o * (D_MODEL * EXPANSION);
            float sw = m->sc_pw2[b][o];
            for (int j = 0; j < B; j++) {
                m->xq[j][o] += (float)stt_dot_s8(row, m->qpb[j], D_MODEL * EXPANSION)
                             * (sw * m->spb[j]);
            }
        }
    }
    for (int j = 0; j < B; j++) {
        ln_vec(m->xq[j], m->y, m->ln_final, m->ln_final + D_MODEL, D_MODEL);
        m->syb[j] = quantize_vec(m->y, m->qyb[j], D_MODEL);
    }
    for (int o = 0; o < (int)STT_MAIN_CLASSES; o++) {
        const int8_t *row = m->w_main + (size_t)o * D_MODEL;
        float sw = m->sc_main[o];
        for (int j = 0; j < B; j++)
            m->outq[j].main[o] = (float)stt_dot_s8(row, m->qyb[j], D_MODEL) * (sw * m->syb[j]);
    }
    for (int o = 0; o < (int)STT_ONSET_CLASSES; o++) {
        const int8_t *row = m->w_onset + (size_t)o * D_MODEL;
        float sw = m->sc_onset[o];
        for (int j = 0; j < B; j++)
            m->outq[j].onset[o] = (float)stt_dot_s8(row, m->qyb[j], D_MODEL) * (sw * m->syb[j]);
    }
    for (int o = 0; o < (int)STT_FINAL_CLASSES; o++) {
        const int8_t *row = m->w_final + (size_t)o * D_MODEL;
        float sw = m->sc_final[o];
        for (int j = 0; j < B; j++)
            m->outq[j].final[o] = (float)stt_dot_s8(row, m->qyb[j], D_MODEL) * (sw * m->syb[j]);
    }
    for (int o = 0; o < (int)STT_TONE_CLASSES; o++) {
        const int8_t *row = m->w_tone + (size_t)o * D_MODEL;
        float sw = m->sc_tone[o];
        for (int j = 0; j < B; j++)
            m->outq[j].tone[o] = (float)stt_dot_s8(row, m->qyb[j], D_MODEL) * (sw * m->syb[j]);
    }
    m->outq_r = 0;
    m->outq_n = B;
}

int stt_model_push_mel(stt_model_t *m, const float *mel, stt_logits_t *out) {
    memcpy(m->mel, mel, sizeof(m->mel));
    int produced = 0;
    if ((m->mel_index & 1) == 0) {
        conv1d_k3(m->w_conv1, m->sc_conv1, m->conv1_hist[0], m->conv1_hist[1], m->mel,
                  m->y, D_MODEL, STT_FEAT_MELS);
        ln_vec(m->y, m->v, m->ln_stem, m->ln_stem + D_MODEL, D_MODEL);
        gelu_vec(m->v, D_MODEL);
        int j = m->conv1_count;
        if ((j & 1) == 0) {
            conv1d_k3(m->w_conv2, m->sc_conv2, m->conv2_hist[0], m->conv2_hist[1], m->v,
                      m->y, D_MODEL, D_MODEL);
            ln_vec(m->y, m->x, m->ln_down, m->ln_down + D_MODEL, D_MODEL);
            gelu_vec(m->x, D_MODEL);
            memcpy(m->xq[m->xq_n], m->x, sizeof(m->x));
            m->xq_n++;
            if (m->xq_n == BATCH) {
                run_batch(m, BATCH);
                m->xq_n = 0;
            }
        }
        memcpy(m->conv2_hist[0], m->conv2_hist[1], sizeof(m->conv2_hist[0]));
        memcpy(m->conv2_hist[1], m->v, sizeof(m->conv2_hist[0]));
        m->conv1_count++;
        /* Only an output-frame push consumes one queued logit. */
        if (m->outq_r < m->outq_n) {
            *out = m->outq[m->outq_r++];
            produced = 1;
        }
    }
    memcpy(m->conv1_hist[0], m->conv1_hist[1], sizeof(m->conv1_hist[0]));
    memcpy(m->conv1_hist[1], m->mel, sizeof(m->conv1_hist[0]));
    m->mel_index++;
    return produced;
}

int stt_model_flush(stt_model_t *m, stt_logits_t *out) {
    if (m->outq_r >= m->outq_n) {
        if (!m->xq_flushed && m->xq_n > 0) {
            int B = m->xq_n;
            run_batch(m, B);
            m->xq_n = 0;
            m->xq_flushed = 1;
        } else {
            return 0;
        }
    }
    if (m->outq_r < m->outq_n) {
        *out = m->outq[m->outq_r++];
        return 1;
    }
    return 0;
}
