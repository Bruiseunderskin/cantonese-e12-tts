#pragma once
#include <stdarg.h>
#include <stdint.h>
#include "config.h"

typedef enum { LOG_NONE = 0, LOG_ERROR, LOG_WARN, LOG_INFO, LOG_DEBUG } log_level_t;

void log_init(void);
void log_set_level(log_level_t level);
log_level_t log_parse_level(const char *s);
const char *log_level_name(log_level_t level);
void log_emit_raw(const char *tag, log_level_t level, const char *msg);
void log_emit(const char *tag, log_level_t level, const char *fmt, ...) __attribute__((format(printf, 3, 4)));
void log_get_stats(uint32_t *emitted, uint32_t *dropped);
void log_reset_stats(void);
