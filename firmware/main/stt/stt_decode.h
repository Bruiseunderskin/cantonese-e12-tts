/* Stage 3 STT decode: streaming CTC greedy (factorized heads) + reverse
 * lexicon beam with bigram rescoring. Pure C; parity target scripts/stt_decode.py.
 * SPDX-License-Identifier: MIT */
#pragma once
#include <stddef.h>
#include <stdint.h>
#include "stt_format.h"
#include "stt_model.h"

#define STT_MAX_TOKENS 96
#define STT_MAX_SYLLABLES STT_MAX_TOKENS
#define STT_TEXT_MAX 256

typedef enum { STT_TOKEN_SYLLABLE = 0, STT_TOKEN_ENGLISH = 1 } stt_token_type_t;

typedef struct {
    uint8_t type;
    uint8_t aux_agree;
    char value[8]; /* full Jyutping syllable, or one lowercase English char */
    float conf;
    float tone_probs[STT_TONE_CLASSES]; /* soft tone distribution (class 0 = blank) */
} stt_token_t;

typedef struct {
    stt_token_t toks[STT_MAX_TOKENS];
    int n;
    int prev_main;
    int prev_tone;
    int overflow;
    float conf_sum;
    int conf_n;
    int tone_n;
    uint8_t tone_ids[STT_MAX_TOKENS];
    float tone_probs[STT_MAX_TOKENS][STT_TONE_CLASSES];
} stt_ctc_state_t;

typedef struct {
    const uint8_t *blob;
    size_t size;
    const stt_lm_header_t *h;
    const char *syll_blob;
    const uint16_t *syll_offs;
    const uint32_t *chars_offs;
    const stt_lm_char_t *chars;
    const stt_lm_phrase_t *phrases;
    const uint32_t *phrase_index;
    const uint32_t *first_offs;
    const uint16_t *phrase_syls;
    const uint32_t *phrase_cps;
    const stt_lm_bigram_t *bigrams;
} stt_lm_t;

typedef struct {
    char text[STT_TEXT_MAX];
    char english[STT_TEXT_MAX];
    int n_tokens;
    int n_syllables;
    int unknown_count;
    char unknown[8][8];
    float lexical_coverage;
    float confidence; /* mean token confidence * (0.5 + 0.5*coverage) */
    float score;
} stt_decode_result_t;

/* Validate and bind the LM blob (payload hash checked by the partition loader). */
int stt_lm_bind(stt_lm_t *lm, const void *blob, size_t len);
size_t stt_decode_workspace_bytes(void);

void stt_ctc_reset(stt_ctc_state_t *st);
/* Process one encoder frame (25 fps) of head logits; emits/extends greedy tokens. */
void stt_ctc_push_frame(stt_ctc_state_t *st, const stt_logits_t *logits);
/* Pair separately collapsed tone-CTC stream with syllable tokens (tone head v4). */
void stt_ctc_finalize(stt_ctc_state_t *st);

/* Decode accumulated tokens into UTF-8 text (lexicon + bigram beam). */
int stt_decode_tokens(const stt_lm_t *lm, const stt_token_t *toks, int ntok,
                      void *workspace, stt_decode_result_t *out);

/* Offline local command mapping for dialogue (ADR 0004). */
const char *stt_match_local_command(const char *text);
