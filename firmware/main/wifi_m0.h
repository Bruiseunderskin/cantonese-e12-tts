/* M0 Wi-Fi STA bring-up and stop helpers (secrets never logged). */
#pragma once

#include <stdbool.h>
#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Start STA and wait for DHCP. Returns true only when associated with an IP.
 * Logs IP and power-save mode; never logs SSID or password. */
bool wifi_m0_start(const char *ssid, const char *password, char *ip_out, size_t ip_len,
                   int timeout_ms);

/* Stop the radio and deinit Wi-Fi. */
bool wifi_m0_stop(void);

#ifdef __cplusplus
}
#endif
