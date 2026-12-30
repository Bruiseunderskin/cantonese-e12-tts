/* M0 Wi-Fi STA helper. */
#include "wifi_m0.h"

#include <stdio.h>
#include <string.h>

#include "esp_event.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"
#include "freertos/task.h"
#include "nvs_flash.h"

static const char *TAG = "[BOOT]";
static const char *TAG_ERR = "[ERROR]";

#define WIFI_CONNECTED_BIT BIT0
#define WIFI_FAILED_BIT BIT1

static EventGroupHandle_t s_events;
static bool s_started;
static int s_retries;
static char s_ip[32];

static void wifi_event_handler(void *arg, esp_event_base_t base, int32_t id, void *data) {
    (void)arg;
    (void)data;
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) {
        esp_wifi_connect();
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        const wifi_event_sta_disconnected_t *disc = (const wifi_event_sta_disconnected_t *)data;
        if (s_retries < 4) {
            s_retries++;
            ESP_LOGW(TAG, "wifi disconnected reason=%d retry=%d", disc ? disc->reason : -1, s_retries);
            esp_wifi_connect();
        } else {
            ESP_LOGE(TAG_ERR, "wifi disconnected reason=%d retries exhausted", disc ? disc->reason : -1);
            if (s_events) {
                xEventGroupSetBits(s_events, WIFI_FAILED_BIT);
            }
        }
    }
}

static void ip_event_handler(void *arg, esp_event_base_t base, int32_t id, void *data) {
    (void)arg;
    if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        const ip_event_got_ip_t *event = (const ip_event_got_ip_t *)data;
        snprintf(s_ip, sizeof(s_ip), IPSTR, IP2STR(&event->ip_info.ip));
        if (s_events) {
            xEventGroupSetBits(s_events, WIFI_CONNECTED_BIT);
        }
    }
}

bool wifi_m0_start(const char *ssid, const char *password, char *ip_out, size_t ip_len,
                   int timeout_ms) {
    if (s_started) {
        snprintf(ip_out, ip_len, "%s", s_ip);
        return true;
    }
    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        esp_err_t erase = nvs_flash_erase();
        if (erase != ESP_OK) {
            ESP_LOGE(TAG_ERR, "nvs erase failed: %s", esp_err_to_name(erase));
            return false;
        }
        err = nvs_flash_init();
    }
    if (err != ESP_OK) {
        ESP_LOGE(TAG_ERR, "nvs init failed: %s", esp_err_to_name(err));
        return false;
    }
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    esp_netif_t *sta_netif = esp_netif_create_default_wifi_sta();
    if (sta_netif == NULL) {
        ESP_LOGE(TAG_ERR, "wifi sta netif create failed");
        return false;
    }
    s_events = xEventGroupCreate();
    if (s_events == NULL) {
        ESP_LOGE(TAG_ERR, "wifi event group create failed");
        return false;
    }
    wifi_init_config_t init_cfg = WIFI_INIT_CONFIG_DEFAULT();
    err = esp_wifi_init(&init_cfg);
    if (err != ESP_OK) {
        ESP_LOGE(TAG_ERR, "wifi init failed: %s", esp_err_to_name(err));
        return false;
    }
    err = esp_wifi_set_storage(WIFI_STORAGE_RAM);
    if (err != ESP_OK) {
        ESP_LOGE(TAG_ERR, "wifi set_storage failed: %s", esp_err_to_name(err));
        return false;
    }
    esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, wifi_event_handler, NULL);
    esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, ip_event_handler, NULL);
    wifi_config_t wifi_cfg;
    memset(&wifi_cfg, 0, sizeof(wifi_cfg));
    snprintf((char *)wifi_cfg.sta.ssid, sizeof(wifi_cfg.sta.ssid), "%s", ssid);
    snprintf((char *)wifi_cfg.sta.password, sizeof(wifi_cfg.sta.password), "%s", password);
    wifi_cfg.sta.threshold.authmode = WIFI_AUTH_OPEN;
    err = esp_wifi_set_mode(WIFI_MODE_STA);
    if (err == ESP_OK) {
        err = esp_wifi_set_config(WIFI_IF_STA, &wifi_cfg);
    }
    if (err == ESP_OK) {
        /* Deterministic bench latency: no modem sleep. */
        err = esp_wifi_set_ps(WIFI_PS_NONE);
    }
    if (err == ESP_OK) {
        err = esp_wifi_start();
    }
    if (err != ESP_OK) {
        ESP_LOGE(TAG_ERR, "wifi start failed: %s", esp_err_to_name(err));
        return false;
    }
    s_started = true;
    s_retries = 0;
    s_ip[0] = '\0';

    EventBits_t bits = xEventGroupWaitBits(
        s_events, WIFI_CONNECTED_BIT | WIFI_FAILED_BIT, pdFALSE, pdFALSE, pdMS_TO_TICKS(timeout_ms));
    if ((bits & WIFI_CONNECTED_BIT) && !(bits & WIFI_FAILED_BIT)) {
        wifi_ps_type_t ps = WIFI_PS_NONE;
        esp_err_t ps_err = esp_wifi_get_ps(&ps);
        snprintf(ip_out, ip_len, "%s", s_ip);
        ESP_LOGI(TAG, "wifi state=on sta_associated=1 ip=%s ps_mode=%d ps_get_rc=%s",
                 s_ip, (int)ps, esp_err_to_name(ps_err));
        return true;
    }
    ESP_LOGE(TAG_ERR, "wifi sta connect failed timeout=%dms bits=0x%lx", timeout_ms,
             (unsigned long)bits);
    return false;
}

bool wifi_m0_stop(void) {
    if (!s_started) {
        return false;
    }
    wifi_ps_type_t ps = WIFI_PS_NONE;
    esp_wifi_get_ps(&ps);
    esp_err_t stop_err = esp_wifi_stop();
    esp_err_t deinit_err = esp_wifi_deinit();
    s_started = false;
    ESP_LOGI(TAG, "wifi state=off radio_stopped=1 ps_before=%d stop_rc=%s deinit_rc=%s", (int)ps,
             esp_err_to_name(stop_err), esp_err_to_name(deinit_err));
    return stop_err == ESP_OK;
}
