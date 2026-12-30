#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "esp_err.h"

typedef struct {
    int32_t ids[1024];
    int n_ids;
    char jyutping[2048];
    uint32_t unknown[16];
    int unknown_unique;
    int unknown_total;
    int input_codepoints;
    int syllables;
    int error; /* 0 ok, <0 error */
    char errmsg[48];
} g2p_result_t;

esp_err_t g2p_init(void);
g2p_result_t *g2p_result_alloc(void);
void g2p_result_free(g2p_result_t *r);
/* Returns 0 on success; fills result (unknown chars skipped, logged). */
int g2p_tokenize(const char *text, g2p_result_t *out);
int g2p_count_chars(const char *text);
