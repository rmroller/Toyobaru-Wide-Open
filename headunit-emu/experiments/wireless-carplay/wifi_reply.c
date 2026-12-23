/* US TG1CMM160-980 x86-64. The caller owns the live iAP2 session, the
 * active AP profile and the pairing consent decision. */
#include <errno.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include "iap2_client.h"

struct wifi_parameters {
    const uint8_t *channel;
    uint16_t channel_count;
    const char *const *passphrase;
    uint16_t passphrase_count;
    const uint32_t *security_type;
    uint16_t security_type_count;
    const char *const *ssid;
    uint16_t ssid_count;
};

_Static_assert(sizeof(struct wifi_parameters) == 64, "unexpected iAP2 parameter size");
_Static_assert(offsetof(struct wifi_parameters, passphrase) == 16 &&
               offsetof(struct wifi_parameters, security_type) == 32 &&
               offsetof(struct wifi_parameters, ssid) == 48, "unexpected iAP2 parameter layout");

extern int iAP2AccessoryWiFiConfigurationInformation(void *device, const struct wifi_parameters *parameters);

typedef int (*submit_reply)(void *context, const struct wifi_parameters *parameters);

int gr86_validate_wifi_profile(const char *ssid, const char *passphrase, unsigned channel)
{
    if (!ssid || !passphrase || channel < 1 || channel > 11)
        return -EINVAL;

    size_t ssid_length = strnlen(ssid, 33);
    size_t passphrase_length = strnlen(passphrase, 64);
    if (!ssid_length || ssid_length > 32 || passphrase_length < 8 || passphrase_length > 63)
        return -EINVAL;
    for (size_t i = 0; i < passphrase_length; ++i) {
        unsigned char ch = (unsigned char)passphrase[i];
        if (ch < 32 || ch > 126)
            return -EINVAL;
    }
    return 0;
}

static int with_wifi_parameters(void *context, const char *ssid, const char *passphrase,
                                unsigned channel, submit_reply submit)
{
    if (!context || gr86_validate_wifi_profile(ssid, passphrase, channel))
        return -EINVAL;
    const uint8_t radio_channel = (uint8_t)channel;
    const uint32_t wpa2_personal = 2; /* Reported by the stock test library for the WPA2-PSK profile. */
    const struct wifi_parameters parameters = {
        .channel = &radio_channel, .channel_count = 1,
        .passphrase = &passphrase, .passphrase_count = 1,
        .security_type = &wpa2_personal, .security_type_count = 1,
        .ssid = &ssid, .ssid_count = 1
    };
    return submit(context, &parameters);
}

int gr86_send_wifi_reply(void *device, const char *ssid, const char *passphrase, unsigned channel)
{
    return with_wifi_parameters(device, ssid, passphrase, channel,
                                iAP2AccessoryWiFiConfigurationInformation);
}

#ifdef GR86_BENCH
/* Exercise the same parameter construction against the firmware's actual
 * serializer in QEMU, without creating a phone session. */
extern int iAP2CalcLengthiAP2AccessoryWiFiConfigurationInformationParameter(
    const struct wifi_parameters *, uint16_t *);
extern int iAP2FillMsgBufiAP2AccessoryWiFiConfigurationInformationParameter(
    uint8_t *, const struct wifi_parameters *, uint16_t *);

struct capture {
    uint8_t *data;
    size_t capacity;
};

static int encode_parameters(void *context, const struct wifi_parameters *parameters)
{
    struct capture *capture = context;
    uint16_t needed = 0, written = 0;
    int result = iAP2CalcLengthiAP2AccessoryWiFiConfigurationInformationParameter(parameters, &needed);
    if (result != 0)
        return result;
    if (needed > capture->capacity)
        return -ENOSPC;

    result = iAP2FillMsgBufiAP2AccessoryWiFiConfigurationInformationParameter(
        capture->data, parameters, &written);
    if (result != 0)
        return result;
    return written == needed ? (int)written : -EIO;
}

int gr86_bench_encode(const char *ssid, const char *passphrase, unsigned channel,
                      uint8_t *data, size_t capacity)
{
    if (!data)
        return -EINVAL;
    struct capture capture = {data, capacity};
    return with_wifi_parameters(&capture, ssid, passphrase, channel, encode_parameters);
}
#endif
