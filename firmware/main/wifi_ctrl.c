/* WiFi STA with password-protected AP fallback. Never logs credentials. */
#include "wifi_ctrl.h"
#include <stdio.h>
#include <string.h>
#include "esp_event.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"
#include "freertos/task.h"
#include "log_ring.h"
#include "nvs_flash.h"

static const char *TAG = "[BOOT]";
static const char *TAG_ERR = "[ERROR]";
#define STA_OK BIT0
#define STA_FAIL BIT1
static EventGroupHandle_t s_ev;
static volatile bool s_started;
static int s_retries;
static char s_ip[32] = "0.0.0.0";
static char s_mode[8] = "off";

const char *wifi_ctrl_ip(void) { return s_ip; }
const char *wifi_ctrl_mode(void) { return s_mode; }

static void wifi_ev(void *arg, esp_event_base_t base, int32_t id, void *data) {
    (void)arg;
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) esp_wifi_connect();
    else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        const wifi_event_sta_disconnected_t *d = data;
        if (s_retries < 3) { s_retries++; log_emit(TAG, LOG_WARN, "wifi disconnect reason=%d retry=%d", d ? d->reason : -1, s_retries); esp_wifi_connect(); }
        else if (s_ev) xEventGroupSetBits(s_ev, STA_FAIL);
    }
}
static void ip_ev(void *arg, esp_event_base_t base, int32_t id, void *data) {
    (void)arg;
    if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        const ip_event_got_ip_t *e = data;
        snprintf(s_ip, sizeof(s_ip), IPSTR, IP2STR(&e->ip_info.ip));
        if (s_ev) xEventGroupSetBits(s_ev, STA_OK);
    }
}

bool wifi_ctrl_start(const char *ssid, const char *pass, const char *ap_ssid, const char *ap_pass, char *ip_out, size_t ip_len) {
    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) { nvs_flash_erase(); err = nvs_flash_init(); }
    if (err != ESP_OK) { log_emit(TAG_ERR, LOG_ERROR, "nvs init failed %s", esp_err_to_name(err)); return false; }
    ESP_ERROR_CHECK(esp_netif_init()); ESP_ERROR_CHECK(esp_event_loop_create_default());
    if (!esp_netif_create_default_wifi_sta()) { log_emit(TAG_ERR, LOG_ERROR, "netif create failed"); return false; }
    s_ev = xEventGroupCreate();
    wifi_init_config_t ic = WIFI_INIT_CONFIG_DEFAULT();
    if (esp_wifi_init(&ic) != ESP_OK) { log_emit(TAG_ERR, LOG_ERROR, "wifi init failed"); return false; }
    esp_wifi_set_storage(WIFI_STORAGE_RAM);
    esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, wifi_ev, NULL);
    esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, ip_ev, NULL);
    wifi_config_t wc; memset(&wc, 0, sizeof(wc));
    snprintf((char *)wc.sta.ssid, sizeof(wc.sta.ssid), "%s", ssid);
    snprintf((char *)wc.sta.password, sizeof(wc.sta.password), "%s", pass);
    wc.sta.threshold.authmode = WIFI_AUTH_OPEN;
    esp_wifi_set_mode(WIFI_MODE_STA); esp_wifi_set_config(WIFI_IF_STA, &wc);
    esp_wifi_set_ps(WIFI_PS_NONE); esp_wifi_start(); s_started = true; s_retries = 0; strcpy(s_mode, "sta");
    EventBits_t bits = xEventGroupWaitBits(s_ev, STA_OK | STA_FAIL, pdFALSE, pdFALSE, pdMS_TO_TICKS(15000));
    if ((bits & STA_OK) && !(bits & STA_FAIL)) {
        wifi_ps_type_t ps = WIFI_PS_NONE; esp_wifi_get_ps(&ps);
        snprintf(ip_out, ip_len, "%s", s_ip);
        log_emit(TAG, LOG_INFO, "wifi state=on mode=sta ip=%s power_save=%d", s_ip, (int)ps);
        return true;
    }
    log_emit(TAG, LOG_WARN, "wifi sta unavailable; starting fallback AP");
    if (strlen(ap_pass) < 8) { log_emit(TAG_ERR, LOG_ERROR, "AP password too short"); return false; }
    esp_wifi_stop();
    /* AP fallback needs its own netif + DHCP server or clients associate but
     * never get 192.168.4.x (page unreachable). */
    if (!esp_netif_create_default_wifi_ap()) {
        log_emit(TAG_ERR, LOG_ERROR, "AP netif create failed");
        return false;
    }
    wifi_config_t ac; memset(&ac, 0, sizeof(ac));
    snprintf((char *)ac.ap.ssid, sizeof(ac.ap.ssid), "%s", ap_ssid);
    ac.ap.ssid_len = (uint8_t)strlen(ap_ssid);
    snprintf((char *)ac.ap.password, sizeof(ac.ap.password), "%s", ap_pass);
    ac.ap.authmode = WIFI_AUTH_WPA2_PSK; ac.ap.max_connection = 4;
    if (esp_wifi_set_mode(WIFI_MODE_AP) != ESP_OK || esp_wifi_set_config(WIFI_IF_AP, &ac) != ESP_OK || esp_wifi_start() != ESP_OK) {
        log_emit(TAG_ERR, LOG_ERROR, "AP start failed"); return false;
    }
    snprintf(s_ip, sizeof(s_ip), "192.168.4.1"); strcpy(s_mode, "ap");
    snprintf(ip_out, ip_len, "%s", s_ip);
    log_emit(TAG, LOG_INFO, "wifi state=on mode=ap ip=%s ap_password_set=1", s_ip);
    return true;
}
bool wifi_ctrl_stop(void) {
    if (!s_started) return false;
    esp_wifi_stop(); esp_wifi_deinit(); s_started = false; strcpy(s_mode, "off");
    log_emit(TAG, LOG_INFO, "wifi state=off radio_stopped=1"); return true;
}
