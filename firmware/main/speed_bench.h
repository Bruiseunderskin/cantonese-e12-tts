/* Speed follow-up benchmark (M0+): 4 sentences, 10 runs, stages, I2S, clause stream, core/WiFi/API A/B. */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "model_partition.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Allocate the persistent internal SRAM arena pool according to the M0 rule:
 * size = largest_free_internal_block - reserve + 16. Call after Wi-Fi connect
 * and before starting other tasks so the block is not fragmented. */
bool speed_arena_alloc(size_t reserve);
void speed_arena_info(size_t *bytes, size_t *peak);

/* Run the selected SPEED_BENCH_MODE suite on the calling task. */
int speed_bench_run(const model_blob_t *model);

#ifdef __cplusplus
}
#endif
