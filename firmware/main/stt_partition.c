/* Stage 3 STT partition mmap + integrity validation. */
#include "stt_partition.h"
#include <string.h>
#include "esp_timer.h"
#include "log_ring.h"
#include "mbedtls/sha256.h"
#include "stt_format.h"

static const char *TAG = "[STT]";
static const char *TAG_ERR = "[ERROR]";

static esp_err_t sha256(const uint8_t *data, size_t len, uint8_t out[32]) {
    mbedtls_sha256_context sha;
    mbedtls_sha256_init(&sha);
    int rc = mbedtls_sha256_starts(&sha, 0);
    if (rc == 0) rc = mbedtls_sha256_update(&sha, data, len);
    if (rc == 0) rc = mbedtls_sha256_finish(&sha, out);
    mbedtls_sha256_free(&sha);
    return rc == 0 ? ESP_OK : ESP_FAIL;
}

esp_err_t stt_partition_load_model(stt_mapped_t *out) {
    memset(out, 0, sizeof(*out));
    int64_t t0 = esp_timer_get_time();
    const esp_partition_t *p = esp_partition_find_first(ESP_PARTITION_TYPE_DATA, STT_PARTITION_SUBTYPE, STT_PARTITION_LABEL);
    if (!p) { log_emit(TAG_ERR, LOG_ERROR, "stt partition '%s' missing", STT_PARTITION_LABEL); return ESP_ERR_NOT_FOUND; }
    if (p->size < STT_MODEL_HEADER_BYTES) return ESP_ERR_INVALID_SIZE;
    const void *mapped = NULL; esp_partition_mmap_handle_t h = 0;
    esp_err_t err = esp_partition_mmap(p, 0, p->size, ESP_PARTITION_MMAP_DATA, &mapped, &h);
    if (err != ESP_OK) { log_emit(TAG_ERR, LOG_ERROR, "stt mmap failed %s", esp_err_to_name(err)); return err; }
    const uint8_t *base = (const uint8_t *)mapped;
    const stt_model_header_t *hdr = (const stt_model_header_t *)base;
    if (hdr->magic != STT_MODEL_MAGIC || hdr->format_version != STT_FORMAT_VERSION ||
        hdr->model_version != STT_MODEL_VERSION || hdr->token_version != STT_TOKEN_VERSION ||
        hdr->total_size > p->size || hdr->total_size < STT_MODEL_HEADER_BYTES ||
        hdr->weights_offset != STT_MODEL_HEADER_BYTES ||
        hdr->ln_offset + hdr->ln_bytes != hdr->total_size) {
        log_emit(TAG_ERR, LOG_ERROR, "stt model header invalid magic=0x%lx total=%lu part=%u",
                 (unsigned long)hdr->magic, (unsigned long)hdr->total_size, (unsigned)p->size);
        esp_partition_munmap(h);
        return ESP_ERR_INVALID_VERSION;
    }
    uint8_t digest[32];
    size_t payload_bytes = (size_t)(hdr->ln_offset + hdr->ln_bytes - hdr->weights_offset);
    if (sha256(base + hdr->weights_offset, payload_bytes, digest) != ESP_OK ||
        memcmp(digest, hdr->weights_sha256, 32) != 0) {
        log_emit(TAG_ERR, LOG_ERROR, "stt model sha256 mismatch");
        esp_partition_munmap(h);
        return ESP_ERR_INVALID_CRC;
    }
    out->base = base; out->size = hdr->total_size; out->handle = h; out->hash_ok = 1;
    out->load_us = esp_timer_get_time() - t0;
    log_emit(TAG, LOG_INFO, "model partition=%s addr=0x%06lx part=%u bytes=%lu params=%lu format=%lu model=%lu tokens=%lu sha256_ok=1 load_us=%lld",
             p->label, (unsigned long)p->address, (unsigned)p->size, (unsigned long)hdr->total_size,
             (unsigned long)hdr->total_params, (unsigned long)hdr->format_version,
             (unsigned long)hdr->model_version, (unsigned long)hdr->token_version, (long long)out->load_us);
    return ESP_OK;
}

esp_err_t stt_partition_load_lm(stt_mapped_t *out) {
    memset(out, 0, sizeof(*out));
    int64_t t0 = esp_timer_get_time();
    const esp_partition_t *p = esp_partition_find_first(ESP_PARTITION_TYPE_DATA, STT_PARTITION_SUBTYPE, STT_LM_PARTITION_LABEL);
    if (!p) { log_emit(TAG_ERR, LOG_ERROR, "stt_lm partition '%s' missing", STT_LM_PARTITION_LABEL); return ESP_ERR_NOT_FOUND; }
    if (p->size < STT_LM_HEADER_BYTES) return ESP_ERR_INVALID_SIZE;
    const void *mapped = NULL; esp_partition_mmap_handle_t h = 0;
    esp_err_t err = esp_partition_mmap(p, 0, p->size, ESP_PARTITION_MMAP_DATA, &mapped, &h);
    if (err != ESP_OK) { log_emit(TAG_ERR, LOG_ERROR, "stt_lm mmap failed %s", esp_err_to_name(err)); return err; }
    const uint8_t *base = (const uint8_t *)mapped;
    const stt_lm_header_t *hdr = (const stt_lm_header_t *)base;
    if (hdr->magic != STT_LM_MAGIC || hdr->format_version != 1 || hdr->token_version != STT_TOKEN_VERSION ||
        hdr->total_size > p->size || hdr->total_size < STT_LM_HEADER_BYTES) {
        log_emit(TAG_ERR, LOG_ERROR, "stt_lm header invalid magic=0x%lx total=%lu part=%u",
                 (unsigned long)hdr->magic, (unsigned long)hdr->total_size, (unsigned)p->size);
        esp_partition_munmap(h);
        return ESP_ERR_INVALID_VERSION;
    }
    uint8_t digest[32];
    if (sha256(base + STT_LM_HEADER_BYTES, hdr->total_size - STT_LM_HEADER_BYTES, digest) != ESP_OK ||
        memcmp(digest, hdr->payload_sha256, 32) != 0) {
        log_emit(TAG_ERR, LOG_ERROR, "stt_lm sha256 mismatch");
        esp_partition_munmap(h);
        return ESP_ERR_INVALID_CRC;
    }
    out->base = base; out->size = hdr->total_size; out->handle = h; out->hash_ok = 1;
    out->load_us = esp_timer_get_time() - t0;
    log_emit(TAG, LOG_INFO, "lm partition=%s bytes=%lu syllables=%lu chars=%lu phrases=%lu bigrams=%lu sha256_ok=1 load_us=%lld",
             p->label, (unsigned long)hdr->total_size, (unsigned long)hdr->n_syllables,
             (unsigned long)hdr->n_chars, (unsigned long)hdr->n_phrases, (unsigned long)hdr->n_bigrams,
             (long long)out->load_us);
    return ESP_OK;
}

void stt_partition_unmap(stt_mapped_t *m) {
    if (m && m->handle) {
        esp_partition_munmap(m->handle);
        memset(m, 0, sizeof(*m));
    }
}
