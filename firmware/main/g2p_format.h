/* G2P dictionary v1 format. SPDX-License-Identifier: MIT */
#pragma once
#include <stdint.h>
#define G2P_DICT_LABEL "dict"
#define G2P_DICT_SUBTYPE 0x40
#define G2P_DICT_MAGIC 0x31444743u
#define G2P_DICT_HEADER_BYTES 128u
#define G2P_DICT_FORMAT_VERSION 1u
#define G2P_DICT_TOKEN_VERSION 1u
#define G2P_DICT_CHAR_COUNT 8000u
#define G2P_DICT_PHRASE_COUNT 7000u
#define G2P_NO_SYLLABLE 0xFFFFu
typedef struct { uint32_t magic, format_version, token_version, char_count, phrase_count, syllable_count, max_phrase_chars;
  uint32_t syllables_off, syllable_offsets_off, chars_off, phrases_off, phrase_keys_off, phrase_syls_off, total_size;
  uint8_t payload_sha256[32]; uint8_t reserved[40]; } g2p_dict_header_t;
typedef struct { uint32_t codepoint; uint16_t syl[2]; } g2p_char_entry_t;
typedef struct { uint32_t key_off, syl_off; uint8_t key_len, syl_count, reserved[2]; } g2p_phrase_entry_t;
_Static_assert(sizeof(g2p_dict_header_t)==128,""); _Static_assert(sizeof(g2p_char_entry_t)==8,""); _Static_assert(sizeof(g2p_phrase_entry_t)==12,"");
