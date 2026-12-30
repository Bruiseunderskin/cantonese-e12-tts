/* Stage 3 STT data partitions: `stt` (int8 model) + `stt_lm` (reverse lexicon/LM). */
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "esp_err.h"
#include "esp_partition.h"

typedef struct {
    const uint8_t *base;
    size_t size;
    esp_partition_mmap_handle_t handle;
    int hash_ok;
    int64_t load_us;
} stt_mapped_t;

esp_err_t stt_partition_load_model(stt_mapped_t *out);
esp_err_t stt_partition_load_lm(stt_mapped_t *out);
void stt_partition_unmap(stt_mapped_t *m);
