#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "config.h"

typedef struct {
    char text[192];
    int bytes;
    int codepoints;
} norm_clause_t;

int norm_validate_utf8(const uint8_t *s, size_t len);
int norm_utf8_decode(const uint8_t *s, size_t len, uint32_t *cp);
int norm_split_clauses(const char *text, norm_clause_t *out, int max_clauses);
int norm_punct_token(uint32_t cp);
bool norm_is_ignored(uint32_t cp);
