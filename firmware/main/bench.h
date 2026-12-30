#pragma once
#include <stdbool.h>
bool bench_start(void);
bool bench_is_running(void);
bool bench_has_result(void);
void bench_cancel(void);
void bench_reset_stats(void);
