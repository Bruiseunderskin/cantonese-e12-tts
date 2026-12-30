#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "config.h"

typedef struct {
    int32_t ids[CFG_CLAUSE_MAX_IDS];
    uint16_t n_ids;
    uint16_t tokens;
    uint8_t clause_idx;
    uint8_t clause_count;
    uint8_t is_last;
    uint8_t pad[3];
    uint32_t req_id;
} tts_job_t;

bool tts_arena_alloc(void);
bool tts_init(void);
bool tts_submit(const tts_job_t *job);
int tts_queue_len(void);
bool tts_is_processing(void);
void tts_stop_current(void);
void tts_get_arena(size_t *bytes, size_t *peak);
const void *tts_arena_ptr(void);
size_t tts_arena_size(void);
void tts_get_last(uint32_t *synth_us, uint32_t *audio_samples, int32_t *tokens);
