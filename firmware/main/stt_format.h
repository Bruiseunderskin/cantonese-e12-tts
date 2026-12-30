/* Stage 3 STT model + reverse-lexicon/LM binary formats. SPDX-License-Identifier: MIT */
#pragma once
#include <stdint.h>

#define STT_PARTITION_LABEL "stt"
#define STT_LM_PARTITION_LABEL "stt_lm"
#define STT_PARTITION_SUBTYPE 0x40u

#define STT_MODEL_MAGIC 0x31545453u /* "STT1" little-endian */
#define STT_LM_MAGIC 0x314D4C53u    /* "SLM1" little-endian */
#define STT_FORMAT_VERSION 1u
#define STT_MODEL_VERSION 1u
#define STT_TOKEN_VERSION 1u

#define STT_MODEL_HEADER_BYTES 256u
#define STT_LM_HEADER_BYTES 256u
#define STT_HEADER_ALIGN 16u

/* Fixed tensor order in the int8 weights section (no bias tensors):
 *   1. conv1            [d_model][80][3]
 *   2. conv2            [d_model][d_model][3]
 *   3. for each block:  dw [d_model][1][5], pw1 [expansion*d][d][1], pw2 [d][expansion*d][1]
 *   4. head_main [main_classes][d], head_onset [onset_classes][d],
 *      head_final [final_classes][d], head_tone [tone_classes][d]
 * Each quantized tensor has one float32 scale per output channel in the scales section
 * (same order). Float32 LayerNorm tensors (weight, bias) follow in the LN section:
 *   ln_stem, ln_down, block[0].ln1 .. block[n-1].ln1, ln_final.
 */
typedef struct {
    uint32_t magic;
    uint32_t format_version;
    uint32_t model_version;
    uint32_t token_version;
    uint32_t sample_rate;
    uint32_t n_mels;
    uint32_t win_len;
    uint32_t hop_len;
    uint32_t n_fft;
    uint32_t d_model;
    uint32_t n_blocks;
    uint32_t kernel;
    uint32_t expansion;
    uint32_t main_classes;
    uint32_t onset_classes;
    uint32_t final_classes;
    uint32_t tone_classes;
    uint32_t toneless_offset;
    uint32_t english_offset;
    uint32_t toneless_count;
    uint32_t english_count;
    uint32_t total_params;
    uint32_t weights_offset;
    uint32_t weights_bytes;
    uint32_t scales_offset;
    uint32_t scales_bytes;
    uint32_t ln_offset;
    uint32_t ln_bytes;
    uint32_t vocab_offset;
    uint32_t vocab_bytes;
    uint32_t total_size;
    uint32_t input_mean_bits; /* IEEE-754 float bits */
    uint32_t input_std_bits;
    uint8_t vocab_sha256[32];
    uint8_t weights_sha256[32]; /* sha256 of bytes [header .. total_size) */
    uint8_t reserved[60];
} stt_model_header_t;

_Static_assert(sizeof(stt_model_header_t) == STT_MODEL_HEADER_BYTES, "stt_model_header_t size");

/* Reverse lexicon + character bigram LM.
 * Sections (offsets relative to blob start):
 *   syll_blob : NUL-terminated full Jyutping syllable table (n_syllables entries)
 *   syll_offs : uint16_t[n_syllables] offsets into syll_blob
 *   chars     : stt_lm_char_t[] grouped by syllable id; chars_offs[0..n_syllables]
 *               gives [start,end) candidate ranges into chars (sorted best first)
 *   phrases   : stt_lm_phrase_t[] sorted by reading key (see phrase_syls/phrase_cps)
 *   phrase_index: uint32_t[] sorted by first syllable id; range per first syllable
 *               via phrase_first_offs[n_syllables+1]
 *   phrase_syls: uint16_t[] syllable ids for all phrase readings (concatenated)
 *   phrase_cps : uint32_t[] Unicode code points for all phrase strings (concatenated)
 *   bigrams   : stt_lm_bigram_t[] sorted by (cp1, cp2)
 */
#define STT_LM_MAX_PHRASE_SYL 6u
#define STT_LM_MAX_WORD_CHARS 16u

typedef struct {
    uint32_t cp;
    float score; /* log-prob-like score, higher is better */
    uint16_t pad[2];
} stt_lm_char_t; /* 12 bytes */

typedef struct {
    uint32_t cp_off;     /* offset into phrase_cps */
    uint32_t syl_off;    /* offset into phrase_syls */
    float score;         /* phrase score */
    uint8_t n_chars;     /* 2..STT_LM_MAX_WORD_CHARS */
    uint8_t n_syl;       /* n_chars..STT_LM_MAX_PHRASE_SYL */
    uint16_t first_syl;  /* phrase_syls[syl_off] */
    uint16_t pad[2];
} stt_lm_phrase_t; /* 20 bytes */

typedef struct {
    uint32_t cp1;
    uint32_t cp2;
    float score;
} stt_lm_bigram_t; /* 12 bytes */

typedef struct {
    uint32_t magic;
    uint32_t format_version;
    uint32_t token_version;
    uint32_t n_syllables;
    uint32_t n_chars;
    uint32_t n_phrases;
    uint32_t n_bigrams;
    uint32_t total_chars_in_phrases;
    uint32_t total_syls_in_phrases;
    uint32_t syll_blob_off;
    uint32_t syll_blob_bytes;
    uint32_t syll_offs_off;
    uint32_t chars_off;
    uint32_t chars_offs_off;
    uint32_t phrases_off;
    uint32_t phrase_index_off;
    uint32_t phrase_first_offs_off;
    uint32_t phrase_syls_off;
    uint32_t phrase_cps_off;
    uint32_t bigrams_off;
    uint32_t total_size;
    uint8_t vocab_sha256[32];
    uint8_t payload_sha256[32];
    uint8_t reserved[108];
} stt_lm_header_t;

_Static_assert(sizeof(stt_model_header_t) == 256, "stt model header size");
_Static_assert(sizeof(stt_lm_header_t) == 256, "stt lm header size");
_Static_assert(sizeof(stt_lm_char_t) == 12, "stt_lm_char_t size");
_Static_assert(sizeof(stt_lm_phrase_t) == 20, "stt_lm_phrase_t size");
_Static_assert(sizeof(stt_lm_bigram_t) == 12, "stt_lm_bigram_t size");
