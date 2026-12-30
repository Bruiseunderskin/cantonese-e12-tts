/* Pure-C dialogue parsing helpers (JSON escape/extract, SSE data lines,
 * sentence splitting). No IDF dependency so they can be host-tested.
 * SPDX-License-Identifier: MIT */
#pragma once
#include <stddef.h>

typedef void (*dlg_sentence_cb)(const char *sentence, void *user);

/* Escape src as a JSON string body (no surrounding quotes). Returns length. */
size_t dlg_json_escape(char *dst, size_t cap, const char *src);

/* Extract the decoded UTF-8 string value for "key" from JSON text.
 * Handles \" \\ \/ \b \f \n \r \t \uXXXX and surrogate pairs.
 * Returns decoded byte length, or -1 when missing/invalid. */
int dlg_json_extract_string(const char *json, const char *key, char *out, size_t cap);

/* Parse one SSE line. Returns: 2 = [DONE], 1 = content extracted into content,
 * 0 = ignore (non-data / no content), -1 = malformed data line. */
int dlg_sse_line(const char *line, char *content, size_t cap, int *is_done);

/* Append a streamed delta and emit complete sentences via cb.
 * Splits on ASCII ! ? ; . \n and UTF-8 。！？；. If buf would overflow without
 * punctuation, the current buffer is flushed as one sentence (never dropped).
 * Returns number of sentences emitted. */
int dlg_sentence_feed(char *buf, size_t *len, size_t cap, const char *delta,
                      dlg_sentence_cb cb, void *user);
/* Flush any trailing non-whitespace fragment. Returns 1 if emitted else 0. */
int dlg_sentence_flush(char *buf, size_t *len, dlg_sentence_cb cb, void *user);
