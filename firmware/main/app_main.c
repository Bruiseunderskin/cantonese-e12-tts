/* Stage 2 M0 firmware: official ESP-IDF v6.1, golden ids path only. */
#include <stdio.h>
#include <string.h>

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
#include "m0_bench.h"
#include "model_partition.h"
#include "secrets_wifi.h"
#include "wifi_m0.h"

static const char *TAG_BOOT = "[BOOT]";
static const char *TAG_MEM = "[MEM]";
static const char *TAG_ERR = "[ERROR]";

static model_blob_t s_model;
static bool s_wifi_valid;

static void log_hardware(void) {
    esp_chip_info_t chip;
    esp_chip_info(&chip);
    uint32_t flash_size = 0;
    esp_err_t flash_err = esp_flash_get_size(NULL, &flash_size);
    const size_t psram_size = esp_psram_is_initialized() ? esp_psram_get_size() : 0;
    const int cpu_mhz = esp_clk_cpu_freq() / 1000000;
    const int xtal_mhz = esp_clk_xtal_freq() / 1000000;
    ESP_LOGI(TAG_BOOT,
             "idf=%s project=cantonese-e12-s3-m0 target=%s prof_build=%d gcc=%d.%d.%d "
             "reset_reason=%d",
             esp_get_idf_version(), CONFIG_IDF_TARGET, M0_BUILD_PROF, __GNUC__, __GNUC_MINOR__,
             __GNUC_PATCHLEVEL__, (int)esp_reset_reason());
    ESP_LOGI(TAG_BOOT,
             "chip=ESP32-S3 cores=%d revision=%d.%d features=0x%lx cpu_mhz=%d xtal_mhz=%d",
             chip.cores, chip.revision / 100, chip.revision % 100, (unsigned long)chip.features,
             cpu_mhz, xtal_mhz);
    ESP_LOGI(TAG_BOOT,
             "flash_bytes=%lu (%luMB) flash_get_rc=%s psram_init=%d psram_bytes=%u (%uMB) "
             "psram_mode_oct_config=%d psram_speed_80m_config=%d",
             (unsigned long)flash_size, (unsigned long)(flash_size >> 20),
             esp_err_to_name(flash_err), esp_psram_is_initialized() ? 1 : 0,
             (unsigned)psram_size, (unsigned)(psram_size >> 20),
             CONFIG_SPIRAM_MODE_OCT, CONFIG_SPIRAM_SPEED_80M);
    ESP_LOGI(TAG_MEM,
             "boot internal_free=%u internal_largest=%u internal_min_free=%u psram_free=%u "
             "psram_largest=%u",
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
             (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
             (unsigned)heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM),
             (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_SPIRAM));
}

static void m0_task(void *arg) {
    (void)arg;
    const int rc = m0_run_sequence(&s_model, s_wifi_valid, M0_BUILD_PROF);
    ESP_LOGI(TAG_BOOT, "m0_sequence_done rc=%d", rc);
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
    printf("\n[BOOT] cantonese-e12-s3-m0 boot\n");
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

    char ip[32] = {0};
    s_wifi_valid = wifi_m0_start(BENCH_WIFI_SSID, BENCH_WIFI_PASSWORD, ip, sizeof(ip), 20000);
    ESP_LOGI(TAG_BOOT, "wifi_valid=%d ip=%s", s_wifi_valid ? 1 : 0, s_wifi_valid ? ip : "none");

    ESP_LOGI(TAG_BOOT, "creating m0 task core=1 stack=12288 priority=5");
    BaseType_t created = xTaskCreatePinnedToCore(m0_task, "m0_bench", 12288, NULL, 5, NULL, 1);
    if (created != pdPASS) {
        ESP_LOGE(TAG_ERR, "failed to create m0 task");
    }
}
