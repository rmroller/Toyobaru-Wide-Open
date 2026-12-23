#ifndef GR86_IAP2_CLIENT_H
#define GR86_IAP2_CLIENT_H

#include "wifi_phone.h"
#include <stddef.h>

typedef int (*wifi_request_callback)(void *device, const void *request, void *context);

struct session_callbacks {
    unsigned char before_wifi_request[0x158];
    wifi_request_callback wifi_request;
    unsigned char remaining[8];
};

struct accessory_info;
struct discovery_params {
    unsigned char prefix[0x110];
    const void *transport_config;
    const struct accessory_info *accessory;
    const struct session_callbacks *callbacks;
    unsigned char remaining[0x20];
};

_Static_assert(offsetof(struct discovery_params, callbacks) == 0x120 &&
               sizeof(struct discovery_params) == 0x148 &&
               sizeof(struct session_callbacks) == 0x168, "unexpected v14 client ABI");

__attribute__((visibility("hidden")))
int gr86_validate_wifi_profile(const char *ssid, const char *passphrase, unsigned channel);
__attribute__((visibility("hidden")))
int gr86_register_wifi_messages(void *service, void *device, const struct discovery_params *params);
int gr86_send_wifi_reply(void *device, const char *ssid, const char *passphrase, unsigned channel);

#endif
