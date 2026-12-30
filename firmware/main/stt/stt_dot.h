#pragma once
#include <stdint.h>
#ifdef ESP_PLATFORM
#include "sdkconfig.h"
#endif
#if defined(ESP_PLATFORM) && defined(CONFIG_IDF_TARGET_ESP32S3)
/* PIE SIMD int8 dot kernel in stt_dot_esp32s3.S; len must be a multiple of 16. */
int32_t stt_dot_s8(const int8_t *w, const int8_t *x, int n);
#else
static inline int32_t stt_dot_s8(const int8_t *w, const int8_t *x, int n) {
    int32_t a0 = 0, a1 = 0, a2 = 0, a3 = 0;
    int i = 0;
    for (; i + 3 < n; i += 4) {
        a0 += (int32_t)w[i] * (int32_t)x[i];
        a1 += (int32_t)w[i + 1] * (int32_t)x[i + 1];
        a2 += (int32_t)w[i + 2] * (int32_t)x[i + 2];
        a3 += (int32_t)w[i + 3] * (int32_t)x[i + 3];
    }
    int32_t acc = a0 + a1 + a2 + a3;
    for (; i < n; i++) acc += (int32_t)w[i] * (int32_t)x[i];
    return acc;
}
#endif
