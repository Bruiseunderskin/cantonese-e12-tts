/* Central configuration (TTS Stage 2 + STT Stage 3 pins/limits/priorities). */
#pragma once

#define CFG_I2S_BCLK 15
#define CFG_I2S_LRC 16
#define CFG_I2S_DOUT 7
/* Stage 3 INMP441 microphone pins (I2S RX, explicit listen only): */
#define CFG_MIC_WS 4
#define CFG_MIC_SCK 5
#define CFG_MIC_SD 6

#define CFG_SAMPLE_RATE 24000
#define CFG_HOP 256
#define CFG_DMA_DESC 6
#define CFG_DMA_FRAME 240
#define CFG_ARENA_RESERVE 16000
#define CFG_ARENA_MAX_BYTES 88000
#define CFG_VOLUME_DEFAULT 30

#define CFG_MODEL_FORMAT 1
#define CFG_MODEL_VERSION 1
#define CFG_TOKEN_VERSION 1
#define CFG_DICT_FORMAT 1
#define CFG_WEB_PORT 80
#define CFG_MAX_INPUT_BYTES 512
#define CFG_MAX_CLAUSES 24
#define CFG_CLAUSE_MAX_IDS 176
#define CFG_MAX_PHRASE_CHARS 6
#define CFG_MAX_G2P_IDS 1024
#define CFG_PCM_RING_SAMPLES 10240 /* 427 ms internal SRAM */
#define CFG_FADE_SAMPLES 480
#define CFG_BENCH_RUNS 5
#define CFG_HTTP_BODY_MAX 512

#define CFG_LOG_RING 12
#define CFG_LOG_MSG 256

#define CFG_TTS_STACK 8192
#define CFG_I2S_STACK 3584
#define CFG_LOG_STACK 6144
#define CFG_HTTP_STACK 5120
#define CFG_BENCH_STACK 8192
#define CFG_TTS_CORE 1
#define CFG_CONTROL_CORE 0
#define CFG_TTS_PRIO 6
#define CFG_I2S_PRIO 7
#define CFG_HTTP_PRIO 4
#define CFG_LOG_PRIO 3
#define CFG_BENCH_PRIO 4

/* Stage 3 STT / dialogue */
#define CFG_STT_SAMPLE_RATE 16000
#define CFG_STT_CORE 1
#define CFG_STT_PRIO 5
#define CFG_STT_STACK 24576
#define CFG_STT_LISTEN_TIMEOUT_MS 12000
#define CFG_STT_WARMUP_MS 600
#define CFG_STT_SILENCE_MS 600
#define CFG_STT_MAX_MS 12000
#define CFG_STT_PREROLL_SAMPLES 3200 /* 200 ms internal/SRAM pre-roll handled in PSRAM */
#define CFG_DLG_TASK_STACK 6144
#define CFG_DLG_TASK_PRIO 4
#define CFG_DLG_TASK_CORE 0
#define CFG_DLG_HTTP_TIMEOUT_MS 12000
#define CFG_DLG_MAX_SENTENCES 12
#define CFG_DLG_SENTENCE_MAX 256
#define CFG_DLG_REPLY_MAX 1024
