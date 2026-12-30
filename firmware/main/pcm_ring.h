#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>

bool pcm_ring_init(void);
void pcm_ring_clear(void);
uint32_t pcm_ring_level(void);
int pcm_ring_write(const int16_t *data, int n, volatile bool *cancel, int timeout_ms);
int pcm_ring_read(int16_t *out, int max, int timeout_ms);
