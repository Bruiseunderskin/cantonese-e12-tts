/* Minimal measurement-only HTTP GET /status server (speed benchmark workload).
 * It is NOT the Stage 2 M3 website; no text/say control, no secrets.
 */
#include "api_status.h"

#include <errno.h>
#include <stdio.h>
#include <string.h>

#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "lwip/sockets.h"

static const char *TAG = "[WEB]";
static volatile unsigned s_requests;

static void api_task(void *arg) {
    (void)arg;
    int listen_fd = socket(AF_INET, SOCK_STREAM, 0);
    if (listen_fd < 0) {
        ESP_LOGE(TAG, "socket failed errno=%d", errno);
        vTaskDelete(NULL);
        return;
    }
    int one = 1;
    setsockopt(listen_fd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));
    struct sockaddr_in addr;
    memset(&addr, 0, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(INADDR_ANY);
    addr.sin_port = htons(80);
    if (bind(listen_fd, (struct sockaddr *)&addr, sizeof(addr)) != 0) {
        ESP_LOGE(TAG, "bind :80 failed errno=%d", errno);
        close(listen_fd);
        vTaskDelete(NULL);
        return;
    }
    if (listen(listen_fd, 4) != 0) {
        ESP_LOGE(TAG, "listen failed errno=%d", errno);
        close(listen_fd);
        vTaskDelete(NULL);
        return;
    }
    ESP_LOGI(TAG, "api_status listening port=80 route=GET /status requests=0");
    char req[512];
    char resp[384];
    for (;;) {
        struct sockaddr_in client;
        socklen_t clen = sizeof(client);
        int fd = accept(listen_fd, (struct sockaddr *)&client, &clen);
        if (fd < 0) {
            vTaskDelay(pdMS_TO_TICKS(10));
            continue;
        }
        struct timeval tv = {.tv_sec = 0, .tv_usec = 200000};
        setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
        int n = recv(fd, req, sizeof(req) - 1, 0);
        if (n <= 0) {
            close(fd);
            continue;
        }
        req[n] = '\0';
        s_requests++;
        const int is_status = strstr(req, "GET /status ") != NULL && strstr(req, "\r\n\r\n") != NULL;
        const char *status = is_status ? "200 OK" : "404 Not Found";
        const char *ctype = "application/json";
        if (is_status) {
            const unsigned ms = (unsigned)(esp_timer_get_time() / 1000);
            snprintf(resp, sizeof(resp),
                     "{\"ok\":true,\"uptime_ms\":%u,\"requests\":%u,"
                     "\"heap_free\":%u,\"heap_largest\":%u,\"heap_min\":%u,"
                     "\"psram_free\":%u}",
                     ms, (unsigned)s_requests,
                     (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
                     (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
                     (unsigned)heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
                     (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
        } else {
            snprintf(resp, sizeof(resp), "{\"ok\":false,\"error\":\"not_found\"}");
        }
        int body_len = (int)strlen(resp);
        char header[160];
        int hlen = snprintf(header, sizeof(header),
                            "HTTP/1.1 %s\r\nContent-Type: %s\r\nContent-Length: %d\r\n"
                            "Connection: close\r\n\r\n",
                            status, ctype, body_len);
        send(fd, header, hlen, 0);
        send(fd, resp, body_len, 0);
        close(fd);
    }
}

void api_status_start(void) {
    xTaskCreatePinnedToCore(api_task, "api_status", 4096, NULL, 3, NULL, 0);
}
