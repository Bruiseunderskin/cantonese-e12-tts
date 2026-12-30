/* Stage 2 central configuration (all pins/limits/priorities in one place). */
#pragma once

#define CFG_I2S_BCLK 15
#define CFG_I2S_LRC 16
#define CFG_I2S_DOUT 7
/* Reserved future microphone pins (not initialized in Stage 2): */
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
#define CFG_LOG_STACK 2048
#define CFG_HTTP_STACK 5120
#define CFG_BENCH_STACK 8192
#define CFG_TTS_CORE 1
#define CFG_CONTROL_CORE 0
#define CFG_TTS_PRIO 6
#define CFG_I2S_PRIO 7
#define CFG_HTTP_PRIO 4
#define CFG_LOG_PRIO 3
#define CFG_BENCH_PRIO 4
