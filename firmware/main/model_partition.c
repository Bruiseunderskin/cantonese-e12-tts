/* Stage 2 M0 model data-partition loader. */
#include "model_partition.h"

#include <string.h>

#include "esp_log.h"
#include "esp_timer.h"
#include "model_format.h"
#include "psa/crypto.h"

static const char *TAG = "[MEM]";
static const char *TAG_ERR = "[ERROR]";
static const void *s_front, *s_dec;
const void *model_front_blob(void) { return s_front; }
const void *model_dec_blob(void) { return s_dec; }

static esp_err_t hash_sha256(const uint8_t *data, size_t len, uint8_t out[32]) {
    size_t hash_len = 0;
    psa_status_t status = psa_hash_compute(PSA_ALG_SHA_256, data, len, out, 32, &hash_len);
    if (status != PSA_SUCCESS || hash_len != 32) {
        ESP_LOGE(TAG_ERR, "model sha256 failed status=%d", (int)status);
        return ESP_FAIL;
    }
    return ESP_OK;
}

esp_err_t model_partition_load(model_blob_t *out) {
    memset(out, 0, sizeof(*out));
    const int64_t t0 = esp_timer_get_time();
    const esp_partition_t *part = esp_partition_find_first(
        ESP_PARTITION_TYPE_DATA, MODEL_PARTITION_SUBTYPE, MODEL_PARTITION_LABEL);
    if (part == NULL) {
        ESP_LOGE(TAG_ERR, "model partition '%s' not found", MODEL_PARTITION_LABEL);
        return ESP_ERR_NOT_FOUND;
    }
    if (part->size < MODEL_HEADER_BYTES) {
        ESP_LOGE(TAG_ERR, "model partition too small: %u", (unsigned)part->size);
        return ESP_ERR_INVALID_SIZE;
    }
    const void *mapped = NULL;
    esp_partition_mmap_handle_t handle = 0;
    esp_err_t err = esp_partition_mmap(part, 0, part->size, ESP_PARTITION_MMAP_DATA, &mapped, &handle);
    if (err != ESP_OK) {
        ESP_LOGE(TAG_ERR, "model partition mmap failed: %s", esp_err_to_name(err));
        return err;
    }
    const uint8_t *base = (const uint8_t *)mapped;
    model_header_t hdr;
    memcpy(&hdr, base, sizeof(hdr));
    if (hdr.magic != MODEL_HEADER_MAGIC) {
        ESP_LOGE(TAG_ERR, "model header bad magic 0x%08lx", (unsigned long)hdr.magic);
        esp_partition_munmap(handle);
        return ESP_ERR_INVALID_CRC;
    }
    if (hdr.format_version != MODEL_FORMAT_VERSION || hdr.token_version != MODEL_TOKEN_VERSION ||
        hdr.model_version != MODEL_MODEL_VERSION) {
        ESP_LOGE(TAG_ERR,
                 "model version mismatch format=%lu(model %u) model=%lu(model %u) tokens=%lu(model %u)",
                 (unsigned long)hdr.format_version, MODEL_FORMAT_VERSION,
                 (unsigned long)hdr.model_version, MODEL_MODEL_VERSION,
                 (unsigned long)hdr.token_version, MODEL_TOKEN_VERSION);
        esp_partition_munmap(handle);
        return ESP_ERR_INVALID_VERSION;
    }
    if (hdr.sample_rate != MODEL_SAMPLE_RATE || hdr.hop != MODEL_HOP ||
        hdr.vocab != MODEL_VOCAB || hdr.parameters != MODEL_PARAMETERS ||
        hdr.header_bytes != MODEL_HEADER_BYTES) {
        ESP_LOGE(TAG_ERR, "model contract mismatch sr=%lu hop=%lu vocab=%lu params=%lu header=%lu",
                 (unsigned long)hdr.sample_rate, (unsigned long)hdr.hop,
                 (unsigned long)hdr.vocab, (unsigned long)hdr.parameters,
                 (unsigned long)hdr.header_bytes);
        esp_partition_munmap(handle);
        return ESP_ERR_INVALID_ARG;
    }
    if ((hdr.front_offset & 15u) != 0 || (hdr.dec_offset & 15u) != 0 ||
        hdr.front_offset < hdr.header_bytes || hdr.dec_offset < hdr.front_offset + hdr.front_size ||
        (size_t)hdr.dec_offset + hdr.dec_size > part->size) {
        ESP_LOGE(TAG_ERR, "model layout invalid front=%lu@%lu dec=%lu@%lu part=%u",
                 (unsigned long)hdr.front_size, (unsigned long)hdr.front_offset,
                 (unsigned long)hdr.dec_size, (unsigned long)hdr.dec_offset,
                 (unsigned)part->size);
        esp_partition_munmap(handle);
        return ESP_ERR_INVALID_SIZE;
    }

    uint8_t front_hash[32], dec_hash[32];
    if (psa_crypto_init() != PSA_SUCCESS ||
        hash_sha256(base + hdr.front_offset, hdr.front_size, front_hash) != ESP_OK ||
        hash_sha256(base + hdr.dec_offset, hdr.dec_size, dec_hash) != ESP_OK) {
        esp_partition_munmap(handle);
        return ESP_FAIL;
    }
    const int front_ok = memcmp(front_hash, hdr.front_sha256, 32) == 0;
    const int dec_ok = memcmp(dec_hash, hdr.dec_sha256, 32) == 0;
    out->hash_ok = front_ok && dec_ok;
    if (!out->hash_ok) {
        ESP_LOGE(TAG_ERR, "model hash mismatch front_ok=%d dec_ok=%d", front_ok, dec_ok);
        esp_partition_munmap(handle);
        return ESP_ERR_INVALID_CRC;
    }

    out->base = base;
    out->mapped_size = part->size;
    out->handle = handle;
    out->front = base + hdr.front_offset;
    s_front = out->front; s_dec = base + hdr.dec_offset;
    out->front_size = hdr.front_size;
    out->dec = base + hdr.dec_offset;
    s_dec = out->dec;
    out->dec_size = hdr.dec_size;
    out->format_version = hdr.format_version;
    out->model_version = hdr.model_version;
    out->token_version = hdr.token_version;
    out->sample_rate = hdr.sample_rate;
    out->hop = hdr.hop;
    out->vocab = hdr.vocab;
    out->parameters = hdr.parameters;
    out->load_us = esp_timer_get_time() - t0;
    ESP_LOGI(TAG,
             "model partition=%s addr=0x%06lx mmap=%u front=%u dec=%u format=%lu model=%lu tokens=%lu "
             "sr=%lu hop=%lu vocab=%lu params=%lu sha256_ok=%d load_us=%lld",
             part->label, (unsigned long)part->address, (unsigned)part->size,
             (unsigned)out->front_size, (unsigned)out->dec_size,
             (unsigned long)out->format_version, (unsigned long)out->model_version,
             (unsigned long)out->token_version, (unsigned long)out->sample_rate,
             (unsigned long)out->hop, (unsigned long)out->vocab,
             (unsigned long)out->parameters, out->hash_ok, (long long)out->load_us);
    return ESP_OK;
}

void model_partition_unload(model_blob_t *model) {
    if (model != NULL && model->handle != 0) {
        esp_partition_munmap(model->handle);
        memset(model, 0, sizeof(*model));
    }
}
