/* Stage 3 M6 dialogue: local STT text -> text-only cloud LLM -> on-device G2P/TTS.
 * Raw audio never leaves the device (ADR 0007). Offline local commands work
 * without network. State machine: idle/listening/stt/waiting_llm/speaking/error. */
#pragma once
#include <stdbool.h>
#include <stddef.h>

typedef enum {
    DLG_IDLE = 0,
    DLG_LISTENING,
    DLG_STT,
    DLG_WAITING_LLM,
    DLG_SPEAKING,
    DLG_ERROR,
} dialogue_state_t;

bool dialogue_init(void);
bool dialogue_llm_configured(void);
const char *dialogue_state_name(void);
dialogue_state_t dialogue_state(void);
void dialogue_on_listen_start(void);
void dialogue_on_stt_start(void);
void dialogue_on_listen_end(void);
/* Called by stt.c with the final recognised text (local only). */
void dialogue_on_transcript(const char *text, float confidence);
/* Text-only entry point for serial/web M6 testing (bypasses STT). */
bool dialogue_submit_text(const char *text);
void dialogue_handle_local_command(const char *cmd);
void dialogue_tick(void);
void dialogue_request_cancel(void);
void dialogue_status_json(char *buf, size_t n);
