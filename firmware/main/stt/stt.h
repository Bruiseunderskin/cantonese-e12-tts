/* Stage 3 STT service: explicit listen trigger, VAD endpointing, streaming
 * int8 model inference, lexicon decode, half-duplex integration with TTS.
 * Raw audio stays in PSRAM rings and is discarded at utterance end. */
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef enum {
    STT_STATE_IDLE = 0,
    STT_STATE_LISTENING,
    STT_STATE_STT,
    STT_STATE_ERROR,
} stt_state_t;

bool stt_init(void);
bool stt_available(void);
#define STT_TEST_MAX_SAMPLES 160000
int16_t *stt_test_begin(size_t n_samples);
bool stt_test_start(size_t n_samples);
bool stt_reload_model(void);
bool stt_start_listen(void);
void stt_stop_listen(void);
bool stt_is_listening(void);
bool stt_is_active(void);
stt_state_t stt_state(void);
const char *stt_state_name(void);
const char *stt_last_text(void);
const char *stt_last_partial(void);
float stt_last_confidence(void);
float stt_last_rtf(void);
void stt_status_json(char *buf, size_t n);
void stt_log_status(void);
