#ifndef GR86_CSR_AP_CONFIG_H
#define GR86_CSR_AP_CONFIG_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "wifi_phone.h"

/* Format the v14 CSR SoftAP driver's AP_CFG input from the same profile
 * used for the phone reply. Return the byte count (excluding NUL) or a
 * negative errno. The output contains the WPA2 key and must be kept private. */
int gr86_format_csr_ap_config(const struct gr86_access_point *ap, bool short_preamble,
                             uint8_t max_clients, char *out, size_t capacity);

#endif
