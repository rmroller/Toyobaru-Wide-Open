#ifndef GR86_WIFI_PHONE_H
#define GR86_WIFI_PHONE_H

#include <stdbool.h>
#include <stdint.h>

struct discovery_params;

/* TG1CMM160-980. Use the phone service's original Bluetooth initialization
 * parameters. Store the returned native handle in its usual device registry
 * before connecting. NULL from create means failure (see errno). The
 * service owner must serialize descriptor replacement and native teardown
 * with operations on these handles. */
void *gr86_create_wifi_phone_device(void *service, uint32_t device_id,
                                    const struct discovery_params *params);
int gr86_connect_wifi_phone(void *device, const struct discovery_params *params);

struct gr86_access_point {
    char ssid[33];
    char passphrase[64];
    unsigned channel;
};

/* Feed the pairing decision for this phone and the current AP snapshot.
 * NULL means the AP is unavailable. A request received after consent can
 * wait for readiness. Revocation drops the pending request and profile. */
int gr86_update_wifi_phone(void *device, bool consented, const struct gr86_access_point *active_ap);

/* After attempting stock connection registration (even if it failed), run
 * the owner's normal iAP2ServiceDisconnectDevice and quiesce event dispatch
 * before using this in place of iAP2ServiceDeInitDeviceStructure. A device
 * destroyed before its first registration needs no stock disconnect. */
void gr86_destroy_wifi_phone_device(void *device);

#endif
