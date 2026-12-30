/* Model data-partition loader and version/hash validator. */
#pragma once

#include <stddef.h>
#include <stdint.h>
#include "esp_err.h"
#include "esp_partition.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    const uint8_t *base;
    size_t mapped_size;
    esp_partition_mmap_handle_t handle;
    const uint8_t *front;
    size_t front_size;
    const uint8_t *dec;
    size_t dec_size;
    uint32_t format_version;
    uint32_t model_version;
    uint32_t token_version;
    uint32_t sample_rate;
    uint32_t hop;
    uint32_t vocab;
    uint32_t parameters;
    int hash_ok;
    int64_t load_us;
} model_blob_t;

esp_err_t model_partition_load(model_blob_t *out);
const void *model_front_blob(void);
const void *model_dec_blob(void);
void model_partition_unload(model_blob_t *model);

#ifdef __cplusplus
}
#endif
