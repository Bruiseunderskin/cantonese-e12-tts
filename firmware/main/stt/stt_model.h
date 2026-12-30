/* Stage 3 STT on-device model runtime (int8 per-output-channel weights,
 * float32 activations). Pure C; host parity target is scripts/stt_model.py.
 * SPDX-License-Identifier: MIT */
#pragma once
#include <stddef.h>
#include <stdint.h>
#include "stt_format.h"
#include "stt_vocab_v1.h"

typedef struct {
    float main[STT_MAIN_CLASSES];
    float onset[STT_ONSET_CLASSES];
    float final[STT_FINAL_CLASSES];
    float tone[STT_TONE_CLASSES];
} stt_logits_t;

typedef struct stt_model stt_model_t;

/* Validate the blob and bind weight/scale/LN pointers. Workspace (caches +
 * activations, see stt_model_workspace_bytes) is caller-allocated. */
stt_model_t *stt_model_create(void *workspace, size_t workspace_bytes);
void stt_model_destroy(stt_model_t *m); /* no-op for static storage; frees nothing */
size_t stt_model_workspace_bytes(void);
int stt_model_bind(stt_model_t *m, const void *blob, size_t len);
void stt_model_reset(stt_model_t *m);
/* Push one normalized log-mel frame (100 fps). Returns 1 and fills out when
 * an encoder frame (25 fps, i.e. every 4 mel frames) is produced, else 0. */
int stt_model_push_mel(stt_model_t *m, const float *mel, stt_logits_t *out);
int stt_model_flush(stt_model_t *m, stt_logits_t *out);
float stt_model_input_mean(const stt_model_t *m);
float stt_model_input_std(const stt_model_t *m);
