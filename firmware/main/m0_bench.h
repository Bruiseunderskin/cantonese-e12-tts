/* M0 pure-compute RTF bench and I2S first-audio run. */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "esp_err.h"
#include "model_partition.h"

#ifdef __cplusplus
extern "C" {
#endif

esp_err_t m0_i2s_init(void);
void m0_i2s_deinit(void);

/* Run the complete M0 sequence on the calling task (Core 1):
 * gate -> WiFi-on warmup + 5 runs -> I2S runs -> WiFi stop -> WiFi-off warmup + 5 runs.
 * Returns the process exit status (0 on completed sequence, even if gate fails). */
int m0_run_sequence(const model_blob_t *model, bool wifi_valid, int64_t profiled_build);

#ifdef __cplusplus
}
#endif
