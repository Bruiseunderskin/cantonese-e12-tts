/* Stage 3 STT streaming log-mel frontend (numpy parity: scripts/stt_features.py). */
#include "stt_features.h"
#include <math.h>
#include <string.h>

#define STT_PI 3.14159265358979323846

static void fft_radix2(float *re, float *im, const float *tw_cos, const float *tw_sin) {
    const int n = STT_FEAT_NFFT;
    for (int i = 1, j = 0; i < n; i++) {
        int bit = n >> 1;
        for (; j & bit; bit >>= 1) j ^= bit;
        j ^= bit;
        if (i < j) {
            float tr = re[i]; re[i] = re[j]; re[j] = tr;
            float ti = im[i]; im[i] = im[j]; im[j] = ti;
        }
    }
    for (int len = 2; len <= n; len <<= 1) {
        int half = len >> 1;
        int step = n / len;
        for (int i = 0; i < n; i += len) {
            for (int k = 0; k < half; k++) {
                float wr = tw_cos[k * step], wi = tw_sin[k * step];
                int a = i + k, b = a + half;
                float tr = wr * re[b] - wi * im[b];
                float ti = wr * im[b] + wi * re[b];
                re[b] = re[a] - tr; im[b] = im[a] - ti;
                re[a] += tr; im[a] += ti;
            }
        }
    }
}

void stt_features_init(stt_features_t *f, float mean, float std) {
    memset(f, 0, sizeof(*f));
    f->mean = mean;
    f->std = std == 0.0f ? 1.0f : std;
    for (int i = 0; i < STT_FEAT_WIN; i++) {
        f->window[i] = 0.5f - 0.5f * cosf((float)(2.0 * STT_PI * i / STT_FEAT_WIN));
    }
    for (int k = 0; k < STT_FEAT_NFFT / 2; k++) {
        double ang = -2.0 * STT_PI * k / STT_FEAT_NFFT;
        f->tw_cos[k] = (float)cos(ang);
        f->tw_sin[k] = (float)sin(ang);
    }
    /* Triangular mel filters: hz->mel 2595*log10(1+f/700), linear 80+2 points. */
    const int n_stft = STT_FEAT_NSTFT;
    const double mel_min = 2595.0 * log10(1.0 + 0.0 / 700.0);
    const double mel_max = 2595.0 * log10(1.0 + (STT_FEAT_SR / 2.0) / 700.0);
    int bins[STT_FEAT_MELS + 2];
    for (int i = 0; i < STT_FEAT_MELS + 2; i++) {
        double mel = mel_min + (mel_max - mel_min) * i / (STT_FEAT_MELS + 1);
        double hz = 700.0 * (pow(10.0, mel / 2595.0) - 1.0);
        int b = (int)floor((STT_FEAT_NFFT + 1) * hz / STT_FEAT_SR);
        if (b < 0) b = 0;
        if (b > n_stft) b = n_stft;
        bins[i] = b;
    }
    for (int m = 0; m < STT_FEAT_MELS; m++) {
        f->mel_l[m] = bins[m];
        f->mel_c[m] = bins[m + 1];
        f->mel_r[m] = bins[m + 2];
    }
}

void stt_features_reset(stt_features_t *f) { f->filled = 0; }

static void compute_frame(stt_features_t *f, float *out_mel) {
    for (int i = 0; i < STT_FEAT_NFFT; i++) {
        if (i < STT_FEAT_WIN) {
            f->re[i] = f->buf[i] * f->window[i];
            f->im[i] = 0.0f;
        } else {
            f->re[i] = 0.0f; f->im[i] = 0.0f;
        }
    }
    fft_radix2(f->re, f->im, f->tw_cos, f->tw_sin);
    for (int k = 0; k < STT_FEAT_NSTFT; k++) {
        f->power[k] = f->re[k] * f->re[k] + f->im[k] * f->im[k];
    }
    const float inv_std = 1.0f / f->std;
    for (int m = 0; m < STT_FEAT_MELS; m++) {
        int l = f->mel_l[m], c = f->mel_c[m], r = f->mel_r[m];
        float sum = 0.0f;
        for (int k = l; k < c && k < STT_FEAT_NSTFT; k++) {
            if (k >= 0 && c > l) sum += ((float)(k - l) / (float)(c - l)) * f->power[k];
        }
        for (int k = c; k < r && k < STT_FEAT_NSTFT; k++) {
            if (k >= 0 && r > c) sum += ((float)(r - k) / (float)(r - c)) * f->power[k];
        }
        float logv = logf(sum + 1e-6f);
        out_mel[m] = (logv - f->mean) * inv_std;
    }
}

int stt_features_push(stt_features_t *f, const float *samples, int n, float *out_frames, int max_frames) {
    int wr = 0, pos = 0;
    while (pos < n && wr < max_frames) {
        int space = STT_FEAT_WIN - f->filled;
        int take = n - pos;
        if (take > space) take = space;
        memcpy(f->buf + f->filled, samples + pos, (size_t)take * sizeof(float));
        f->filled += take;
        pos += take;
        if (f->filled == STT_FEAT_WIN) {
            compute_frame(f, out_frames + (size_t)wr * STT_FEAT_MELS);
            wr++;
            memmove(f->buf, f->buf + STT_FEAT_HOP, (STT_FEAT_WIN - STT_FEAT_HOP) * sizeof(float));
            f->filled = STT_FEAT_WIN - STT_FEAT_HOP;
        }
    }
    return wr;
}
