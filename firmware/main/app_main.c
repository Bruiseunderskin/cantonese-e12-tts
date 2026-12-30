/* Stage 1 speed follow-up firmware: pure response-speed measurement only. */
#include <stdio.h>
#include <string.h>

#include "api_status.h"
#include "esp_chip_info.h"
#include "esp_flash.h"
#include "esp_heap_caps.h"
#include "esp_idf_version.h"
#include "esp_log.h"
#include "esp_psram.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "sdkconfig.h"

#include "esp_private/esp_clk.h"
#include "model_partition.h"
#include "secrets_wifi.h"
#include "speed_bench.h"
#include "wifi_m0.h"

static const char *TAG_BOOT = "[BOOT]";
static const char *TAG_MEM = "[MEM]";
static const char *TAG_ERR = "[ERROR]";

static model_blob_t s_model;

static void log_hardware(void) {
    esp_chip_info_t chip;
    esp_chip_info(&chip);
    uint32_t flash_size = 0;
    esp_err_t flash_err = esp_flash_get_size(NULL, &flash_size);
    const size_t psram_size = esp_psram_is_initialized() ? esp_psram_get_size() : 0;
    ESP_LOGI(TAG_BOOT,
             "idf=%s project=cantonese-e12-s3-m0 target=%s prof_build=%d speed_mode=%d "
             "gcc=%d.%d.%d reset_reason=%d",
             esp_get_idf_version(), CONFIG_IDF_TARGET, M0_BUILD_PROF, SPEED_BENCH_MODE,
             __GNUC__, __GNUC_MINOR__, __GNUC_PATCHLEVEL__, (int)esp_reset_reason());
    ESP_LOGI(TAG_BOOT,
             "chip=ESP32-S3 cores=%d revision=%d.%d features=0x%lx cpu_mhz=%d xtal_mhz=%d",
             chip.cores, chip.revision / 100, chip.revision % 100, (unsigned long)chip.features,
             esp_clk_cpu_freq() / 1000000, esp_clk_xtal_freq() / 1000000);
    ESP_LOGI(TAG_BOOT,
             "flash_bytes=%lu (%luMB) flash_get_rc=%s psram_init=%d psram_bytes=%u (%uMB) "
             "psram_mode_oct_config=%d psram_speed_80m_config=%d",
             (unsigned long)flash_size, (unsigned long)(flash_size >> 20),
             esp_err_to_name(flash_err), esp_psram_is_initialized() ? 1 : 0,
             (unsigned)psram_size, (unsigned)(psram_size >> 20), CONFIG_SPIRAM_MODE_OCT,
             CONFIG_SPIRAM_SPEED_80M);
    ESP_LOGI(TAG_MEM,
             "boot internal_free=%u internal_largest=%u internal_min_free=%u psram_free=%u "
             "psram_largest=%u",
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
             (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
             (unsigned)heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM),
             (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_SPIRAM));
}

static void speed_task(void *arg) {
    (void)arg;
    const int rc = speed_bench_run(&s_model);
    ESP_LOGI(TAG_BOOT, "speed_task_done rc=%d", rc);
    vTaskDelete(NULL);
}

void app_main(void) {
    esp_log_level_set("*", ESP_LOG_INFO);
    /* Suppress Wi-Fi driver INFO logs: they contain SSID/BSSID. */
    esp_log_level_set("wifi", ESP_LOG_WARN);
    esp_log_level_set("wifi_init", ESP_LOG_WARN);
    esp_log_level_set("net80211", ESP_LOG_WARN);
    esp_log_level_set("pp", ESP_LOG_WARN);
    esp_log_level_set("esp_netif_handlers", ESP_LOG_WARN);
    printf("\n[BOOT] cantonese-e12-s3 speed follow-up boot\n");
    fflush(stdout);
    log_hardware();

    esp_err_t err = model_partition_load(&s_model);
    if (err != ESP_OK) {
        ESP_LOGE(TAG_ERR, "model partition load failed: %s", esp_err_to_name(err));
        return;
    }
    ESP_LOGI(TAG_MEM, "model_ready front=%u dec=%u hash_ok=%d load_us=%lld",
             (unsigned)s_model.front_size, (unsigned)s_model.dec_size, s_model.hash_ok,
             (long long)s_model.load_us);

#if SPEED_BENCH_MODE == 3
    const bool api_on = false;
    /* Keep Wi-Fi/API code and static RAM linked so this condition differs from
     * mode 1 at runtime only; the volatile-zero guard is never taken. */
    static volatile int s_wifi_api_link_guard = 0;
    if (s_wifi_api_link_guard) {
        char dummy_ip[4];
        (void)wifi_m0_start(BENCH_WIFI_SSID, BENCH_WIFI_PASSWORD, dummy_ip, sizeof(dummy_ip), 0);
        api_status_start();
    }
    ESP_LOGI(TAG_BOOT, "wifi state=off radio_off=1 api=off");
#else
    const bool api_on = true;
    char ip[32] = {0};
    if (!wifi_m0_start(BENCH_WIFI_SSID, BENCH_WIFI_PASSWORD, ip, sizeof(ip), 20000)) {
        ESP_LOGE(TAG_ERR, "wifi connect failed; speed run invalid");
        return;
    }
    ESP_LOGI(TAG_BOOT, "wifi_valid=1 ip=%s", ip);
#endif

    if (!speed_arena_alloc(16000)) {
        ESP_LOGE(TAG_ERR, "arena pool allocation failed");
        return;
    }
    if (api_on) {
        api_status_start();
        ESP_LOGI(TAG_BOOT, "api_status=on");
    }
    const BaseType_t core = (SPEED_BENCH_MODE == 2) ? 0 : 1;
    ESP_LOGI(TAG_BOOT, "creating speed task core=%d stack=16384 priority=5", (int)core);
    if (xTaskCreatePinnedToCore(speed_task, "speed_bench", 16384, NULL, 5, NULL, core) != pdPASS) {
        ESP_LOGE(TAG_ERR, "failed to create speed task");
    }
}
