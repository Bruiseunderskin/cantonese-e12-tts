#pragma once
#include <stddef.h>
#include <stdint.h>
#include "esp_err.h"
#include "g2p_format.h"

typedef struct {
    const uint8_t *base;
    size_t mapped;
    uint32_t handle;
    const g2p_dict_header_t *hdr;
    const char *syllables;
    const uint16_t *syl_offs;
    const g2p_char_entry_t *chars;
    const g2p_phrase_entry_t *phrases;
    const char *phrase_keys;
    const uint16_t *phrase_syls;
    int64_t load_us;
} dict_t;

esp_err_t dict_load(dict_t *d);
size_t dict_bytes(void);
const g2p_dict_header_t *dict_header(void);
const char *dict_syllable(const dict_t *d, uint16_t id);
const g2p_char_entry_t *dict_find_char(const dict_t *d, uint32_t cp);
const g2p_phrase_entry_t *dict_find_phrase(const dict_t *d, const char *key, int key_len);
