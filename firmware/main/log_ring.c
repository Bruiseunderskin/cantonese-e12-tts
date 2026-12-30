/* Non-blocking structured log ring drained by Core 0. */
#include "log_ring.h"
#include <stdio.h>
#include <string.h>
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

typedef struct {
    uint32_t ms;
    uint8_t level;
    char tag[10];
    char msg[CFG_LOG_MSG];
} log_rec_t;

static log_rec_t s_ring[CFG_LOG_RING];
static volatile uint32_t s_head, s_tail;
static portMUX_TYPE s_lock = portMUX_INITIALIZER_UNLOCKED;
static volatile uint8_t s_level = LOG_INFO;
static TaskHandle_t s_drain;
static volatile uint32_t s_emitted, s_dropped;

static void drain_task(void *arg) {
    (void)arg;
    for (;;) {
        ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(100));
        for (;;) {
            log_rec_t rec;
            bool have = false;
            taskENTER_CRITICAL(&s_lock);
            if (s_tail != s_head) {
                rec = s_ring[s_tail % CFG_LOG_RING];
                s_tail++;
                have = true;
            }
            taskEXIT_CRITICAL(&s_lock);
            if (!have) break;
            printf("%8lu %s %s\n", (unsigned long)rec.ms, rec.tag, rec.msg);
            fflush(stdout);
            s_emitted++;
        }
    }
}

void log_init(void) {
    s_head = s_tail = 0;
    s_emitted = s_dropped = 0;
    if (s_drain == NULL) {
        xTaskCreatePinnedToCore(drain_task, "log_drain", CFG_LOG_STACK, NULL, CFG_LOG_PRIO,
                                &s_drain, CFG_CONTROL_CORE);
    }
}

void log_set_level(log_level_t level) { s_level = (uint8_t)level; }
log_level_t log_parse_level(const char *s) {
    if (!s) return LOG_INFO;
    if (!strcmp(s, "error")) return LOG_ERROR;
    if (!strcmp(s, "warn")) return LOG_WARN;
    if (!strcmp(s, "debug")) return LOG_DEBUG;
    if (!strcmp(s, "none")) return LOG_NONE;
    return LOG_INFO;
}
const char *log_level_name(log_level_t l) {
    switch (l) {
        case LOG_ERROR: return "error";
        case LOG_WARN: return "warn";
        case LOG_DEBUG: return "debug";
        case LOG_NONE: return "none";
        default: return "info";
    }
}

void log_emit_raw(const char *tag, log_level_t level, const char *msg) {
    if (level > (log_level_t)s_level || level == LOG_NONE) return;
    log_rec_t rec;
    rec.ms = (uint32_t)(esp_timer_get_time() / 1000);
    rec.level = (uint8_t)level;
    snprintf(rec.tag, sizeof(rec.tag), "%s", tag ? tag : "[LOG]");
    snprintf(rec.msg, sizeof(rec.msg), "%s", msg ? msg : "");
    bool ok = false;
    taskENTER_CRITICAL(&s_lock);
    if (s_head - s_tail < CFG_LOG_RING) {
        s_ring[s_head % CFG_LOG_RING] = rec;
        s_head++;
        ok = true;
    } else {
        s_dropped++;
    }
    taskEXIT_CRITICAL(&s_lock);
    if (ok && s_drain) xTaskNotifyGive(s_drain);
}

void log_emit(const char *tag, log_level_t level, const char *fmt, ...) {
    if (level > (log_level_t)s_level || level == LOG_NONE) return;
    char buf[CFG_LOG_MSG];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(buf, sizeof(buf), fmt, ap);
    va_end(ap);
    log_emit_raw(tag, level, buf);
}

void log_get_stats(uint32_t *emitted, uint32_t *dropped) {
    if (emitted) *emitted = s_emitted;
    if (dropped) *dropped = s_dropped;
}
void log_reset_stats(void) { s_emitted = s_dropped = 0; }
