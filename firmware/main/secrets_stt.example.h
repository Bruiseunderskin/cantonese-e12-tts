/* Example only: copy to secrets_stt.h (gitignored) and fill from your provider.
 * Raw audio is never sent; only recognised UTF-8 text is posted to this endpoint.
 * Leave STT_LLM_URL empty to keep the cloud LLM disabled (offline commands still work). */
#pragma once
#define STT_LLM_URL "" /* e.g. "https://api.openai.com/v1/chat/completions" */
#define STT_LLM_API_KEY ""
#define STT_LLM_MODEL "gpt-4o-mini"
#define STT_LLM_SYSTEM "你係香港粵語語音助理。請用精簡廣東話回答，唔好輸出拼音。"
