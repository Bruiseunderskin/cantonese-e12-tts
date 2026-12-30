#pragma once
#include <stdbool.h>
#include <stddef.h>
bool wifi_ctrl_start(const char *ssid, const char *pass, const char *ap_ssid, const char *ap_pass, char *ip_out, size_t ip_len);
bool wifi_ctrl_stop(void);
const char *wifi_ctrl_ip(void);
const char *wifi_ctrl_mode(void);
