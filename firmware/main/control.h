#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "g2p.h"

typedef enum { CTRL_OK = 0, CTRL_BUSY, CTRL_INVALID, CTRL_TOO_LONG, CTRL_NO_G2P, CTRL_IO } ctrl_err_t;
#define CTRL_SRC_SERIAL 0
#define CTRL_SRC_WEB 1
#define CTRL_SRC_DIALOGUE 2

ctrl_err_t control_say_text(const char *text, int source, uint32_t *req_id, int *clauses, int *tokens, int *unknown);
ctrl_err_t control_say_ids(const char *ids_str, uint32_t *req_id, int *tokens);
int control_g2p_preview(const char *text, g2p_result_t **out);
void control_stop(void);
void control_tick(void);
void control_set_volume(int pct);
int control_get_volume(void);
bool control_bench_start(void);
void control_reset_stats(void);
void control_status_json(char *buf, size_t n);
void control_log_status(void);
void control_log_mem(void);
bool control_is_busy(void);
uint32_t control_queue_len(void);
