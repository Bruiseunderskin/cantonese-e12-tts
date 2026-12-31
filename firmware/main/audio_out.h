#pragma once
#include <stdbool.h>
#include <stdint.h>

bool audio_out_init(void);
void audio_out_set_volume(int pct);
int audio_out_get_volume(void);
void audio_out_begin(uint32_t req_id);
void audio_out_end_stream(void);
void audio_out_note_pcm(uint32_t n);
void audio_out_stop(void);
void audio_out_fail(void);
bool audio_out_is_idle(void);
bool audio_out_request_done(void);
bool audio_out_request_failed(void);
void audio_out_snapshot(uint32_t *played, uint32_t *underruns, uint32_t *first_us, uint32_t *done);
