/* Stage 3 STT streaming audio frontend: 16 kHz mono -> 80-bin log-mel @ 10 ms.
 * Pure C (no IDF dependency) so the same code runs on ESP32-S3 and host parity tests.
 * SPDX-License-Identifier: MIT */
#pragma once
#include <stdint.h>

#define STT_FEAT_SR 16000
#define STT_FEAT_MELS 80
#define STT_FEAT_WIN 400
#define STT_FEAT_HOP 160
#define STT_FEAT_NFFT 512
#define STT_FEAT_NSTFT (STT_FEAT_NFFT / 2 + 1)

typedef struct {
    float mean, std;
    int filled;
    float buf[STT_FEAT_WIN];
    float window[STT_FEAT_WIN];
    float tw_cos[STT_FEAT_NFFT / 2];
    float tw_sin[STT_FEAT_NFFT / 2];
    float re[STT_FEAT_NFFT];
    float im[STT_FEAT_NFFT];
    float power[STT_FEAT_NSTFT];
    int mel_l[STT_FEAT_MELS], mel_c[STT_FEAT_MELS], mel_r[STT_FEAT_MELS];
} stt_features_t;

/* Initialize buffers/filter bank. mean/std are the model header's input stats. */
void stt_features_init(stt_features_t *f, float mean, float std);
void stt_features_reset(stt_features_t *f);
/* Push samples (float -1..1). Writes complete normalized 80-mel frames to out_frames.
 * Returns number of frames written (<= max_frames). Tail < win_len is discarded. */
int stt_features_push(stt_features_t *f, const float *samples, int n, float *out_frames, int max_frames);
