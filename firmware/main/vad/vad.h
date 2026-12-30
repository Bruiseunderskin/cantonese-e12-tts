/* Stage 3 VAD + endpointing (energy-based, pure C; host-testable).
 * Endpointing combines VAD, silence duration and a maximum utterance duration
 * (ADR 0004). Energy VAD is a deterministic baseline; ESP-SR VADNet can replace
 * it behind the same interface after an operator/licence audit. */
#pragma once
#include <stdbool.h>
#include <stdint.h>

#define VAD_FRAME_SAMPLES 320 /* 20 ms @ 16 kHz */

typedef struct {
    int sample_rate;
    int frame_ms;
    int silence_ms;
    int max_ms;
    float start_margin_db;
    float end_margin_db;
    float noise_db;
    int fill;
    int16_t frame[VAD_FRAME_SAMPLES];
    int speech;
    int onset_count;
    int silence_acc;
    int utterance_ms;
    int frames_since_end;
    uint32_t utterances;
    float last_db;
    float peak_db;
} vad_t;

typedef enum {
    VAD_EV_NONE = 0,
    VAD_EV_SPEECH_START = 1,
    VAD_EV_SPEECH = 2,
    VAD_EV_SPEECH_END = 3,
} vad_event_t;

void vad_init(vad_t *v, int sample_rate, int silence_ms, int max_ms);
void vad_reset(vad_t *v);
/* Push mono int16 samples; emits at most one event per 20 ms frame.
 * Returns VAD_EV_NONE/SPEECH_START/SPEECH/SPEECH_END. */
vad_event_t vad_push(vad_t *v, const int16_t *samples, int n, float *db_out);
bool vad_in_speech(const vad_t *v);
float vad_last_db(const vad_t *v);
