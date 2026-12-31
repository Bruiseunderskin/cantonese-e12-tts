/* Stage 3 microphone input: INMP441 I2S RX (16 kHz mono), PSRAM ring buffer.
 * Privacy: capture is off unless audio_in_start() is called explicitly; no raw
 * audio is logged or persisted; stopping clears the ring. */
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define AUDIO_IN_RING_SAMPLES 131072u /* ~8.2 s @ 16 kHz, 256 KiB PSRAM; inference can lag speech */

bool audio_in_init(void);
bool audio_in_start(void);
void audio_in_stop(void);
bool audio_in_is_running(void);
int audio_in_read(int16_t *out, int max, int timeout_ms);
uint32_t audio_in_level(void);
uint32_t audio_in_overruns(void);
size_t audio_in_bytes(void);
