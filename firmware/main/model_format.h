/* Stage 2 data-partition model format.
 *
 * The model lives in its own data partition (`model`, subtype 0x40) so that
 * OTA app updates never copy the 359 KB of weights. The header pins the
 * format, model, token-inventory and audio-contract versions; a mismatch is
 * a hard boot error (no silent fallback).
 *
 * SPDX-License-Identifier: MIT
 */
#pragma once

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define MODEL_PARTITION_LABEL "model"
#define MODEL_PARTITION_SUBTYPE 0x40

#define MODEL_FORMAT_VERSION 1
#define MODEL_MODEL_VERSION 1
#define MODEL_TOKEN_VERSION 1

#define MODEL_HEADER_MAGIC 0x31444F4Du /* "MOD1" little-endian */
#define MODEL_HEADER_BYTES 128u
#define MODEL_SAMPLE_RATE 24000u
#define MODEL_HOP 256u
#define MODEL_VOCAB 131u
#define MODEL_PARAMETERS 299472u

typedef struct {
    uint32_t magic;
    uint32_t format_version;
    uint32_t model_version;
    uint32_t token_version;
    uint32_t sample_rate;
    uint32_t hop;
    uint32_t vocab;
    uint32_t parameters;
    uint32_t front_offset;
    uint32_t front_size;
    uint32_t dec_offset;
    uint32_t dec_size;
    uint32_t header_bytes;
    uint8_t front_sha256[32];
    uint8_t dec_sha256[32];
    uint8_t reserved[12];
} model_header_t;

_Static_assert(sizeof(model_header_t) == MODEL_HEADER_BYTES,
               "model_header_t must match the generator layout");

#ifdef __cplusplus
}
#endif
