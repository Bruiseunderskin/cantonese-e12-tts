/* G2P dictionary data-partition loader (dict @0xC20000). */
#include "dict.h"
#include <string.h>
#include "esp_log.h"
#include "esp_partition.h"
#include "esp_timer.h"
#include "log_ring.h"
#include "mbedtls/sha256.h"

static dict_t s_dict;
static const char *TAG = "[MEM]";
static const char *TAG_ERR = "[ERROR]";
size_t dict_bytes(void) { return s_dict.hdr ? (size_t)s_dict.hdr->total_size : 0; }
const g2p_dict_header_t *dict_header(void) { return s_dict.hdr; }

esp_err_t dict_load(dict_t *d) {
    memset(d, 0, sizeof(*d)); memset(&s_dict, 0, sizeof(s_dict));
    int64_t t0 = esp_timer_get_time();
    const esp_partition_t *p = esp_partition_find_first(ESP_PARTITION_TYPE_DATA, G2P_DICT_SUBTYPE, G2P_DICT_LABEL);
    if (!p) { log_emit(TAG_ERR, LOG_ERROR, "dict partition not found"); return ESP_ERR_NOT_FOUND; }
    const void *mapped = NULL; esp_partition_mmap_handle_t h = 0;
    esp_err_t err = esp_partition_mmap(p, 0, p->size, ESP_PARTITION_MMAP_DATA, &mapped, &h);
    if (err != ESP_OK) { log_emit(TAG_ERR, LOG_ERROR, "dict mmap failed %s", esp_err_to_name(err)); return err; }
    const uint8_t *base = mapped;
    const g2p_dict_header_t *hdr = (const g2p_dict_header_t *)base;
    uint64_t ts = hdr->total_size;
    bool bounds_ok = ts >= G2P_DICT_HEADER_BYTES && ts <= p->size &&
        hdr->char_count > 0 && hdr->phrase_count > 0 && hdr->syllable_count > 0 &&
        hdr->max_phrase_chars >= 2 && hdr->max_phrase_chars <= 8 &&
        (uint64_t)hdr->syllables_off < ts && (uint64_t)hdr->syllable_offsets_off + (uint64_t)hdr->syllable_count * 2 <= ts &&
        (uint64_t)hdr->chars_off + (uint64_t)hdr->char_count * sizeof(g2p_char_entry_t) <= ts &&
        (uint64_t)hdr->phrases_off + (uint64_t)hdr->phrase_count * sizeof(g2p_phrase_entry_t) <= ts &&
        (uint64_t)hdr->phrase_keys_off < ts && (uint64_t)hdr->phrase_syls_off < ts;
    if (hdr->magic != G2P_DICT_MAGIC || hdr->format_version != G2P_DICT_FORMAT_VERSION ||
        hdr->token_version != G2P_DICT_TOKEN_VERSION || !bounds_ok) {
        log_emit(TAG_ERR, LOG_ERROR, "dict header invalid magic=0x%lx total=%lu", (unsigned long)hdr->magic,
                 (unsigned long)hdr->total_size);
        esp_partition_munmap(h);
        return ESP_ERR_INVALID_VERSION;
    }
    uint8_t digest[32];
    mbedtls_sha256_context sha;
    mbedtls_sha256_init(&sha);
    int sha_rc = mbedtls_sha256_starts(&sha, 0);
    if (sha_rc == 0) sha_rc = mbedtls_sha256_update(&sha, base + G2P_DICT_HEADER_BYTES,
                                                   hdr->total_size - G2P_DICT_HEADER_BYTES);
    if (sha_rc == 0) sha_rc = mbedtls_sha256_finish(&sha, digest);
    mbedtls_sha256_free(&sha);
    if (sha_rc != 0 || memcmp(digest, hdr->payload_sha256, 32) != 0) {
        log_emit(TAG_ERR, LOG_ERROR, "dict sha256 check failed");
        esp_partition_munmap(h);
        return ESP_ERR_INVALID_CRC;
    }
    d->base = base; d->mapped = p->size; d->handle = h; d->hdr = hdr;
    d->syllables = (const char *)(base + hdr->syllables_off);
    d->syl_offs = (const uint16_t *)(base + hdr->syllable_offsets_off);
    d->chars = (const g2p_char_entry_t *)(base + hdr->chars_off);
    d->phrases = (const g2p_phrase_entry_t *)(base + hdr->phrases_off);
    d->phrase_keys = (const char *)(base + hdr->phrase_keys_off);
    d->phrase_syls = (const uint16_t *)(base + hdr->phrase_syls_off);
    d->load_us = esp_timer_get_time() - t0; s_dict = *d;
    log_emit(TAG, LOG_INFO, "dict addr=0x%06lx mmap=%u chars=%lu phrases=%lu syls=%lu bytes=%lu tokens=%lu sha256_ok=1 load_us=%lld",
             (unsigned long)p->address, (unsigned)p->size, (unsigned long)hdr->char_count,
             (unsigned long)hdr->phrase_count, (unsigned long)hdr->syllable_count,
             (unsigned long)hdr->total_size, (unsigned long)hdr->token_version, (long long)d->load_us);
    return ESP_OK;
}

const char *dict_syllable(const dict_t *d, uint16_t id) {
    if (id >= d->hdr->syllable_count) return "";
    return d->syllables + d->syl_offs[id];
}

const g2p_char_entry_t *dict_find_char(const dict_t *d, uint32_t cp) {
    int lo = 0, hi = (int)d->hdr->char_count - 1;
    while (lo <= hi) {
        int mid = (lo + hi) >> 1;
        uint32_t v = d->chars[mid].codepoint;
        if (v == cp) return &d->chars[mid];
        if (v < cp) lo = mid + 1; else hi = mid - 1;
    }
    return NULL;
}

static int key_cmp(const char *a, int alen, const char *b, int blen) {
    int n = alen < blen ? alen : blen;
    int c = memcmp(a, b, (size_t)n);
    if (c != 0) return c;
    return alen - blen;
}

const g2p_phrase_entry_t *dict_find_phrase(const dict_t *d, const char *key, int key_len) {
    int lo = 0, hi = (int)d->hdr->phrase_count - 1;
    while (lo <= hi) {
        int mid = (lo + hi) >> 1;
        const g2p_phrase_entry_t *e = &d->phrases[mid];
        int c = key_cmp(key, key_len, d->phrase_keys + e->key_off, e->key_len);
        if (c == 0) return e;
        if (c > 0) lo = mid + 1; else hi = mid - 1;
    }
    return NULL;
}
