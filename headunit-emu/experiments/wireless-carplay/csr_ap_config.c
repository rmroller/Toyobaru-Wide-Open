#include "csr_ap_config.h"
#include "iap2_client.h"
#include <errno.h>
#include <stdio.h>
#include <string.h>

/* Functions exported by the firmware's OpenSSL libcrypto.so.1.0.2. */
extern int PKCS5_PBKDF2_HMAC_SHA1(const char *password, int password_size,
                                  const unsigned char *salt, int salt_size,
                                  int iterations, int key_size, unsigned char *key);
extern void OPENSSL_cleanse(void *ptr, size_t size);

int gr86_format_csr_ap_config(const struct gr86_access_point *ap, bool short_preamble,
                             uint8_t max_clients, char *out, size_t capacity)
{
    if (!out || !capacity)
        return -EINVAL;
    out[0] = '\0';
    if (!ap || !max_clients || gr86_validate_wifi_profile(ap->ssid, ap->passphrase, ap->channel))
        return -EINVAL;
    /* CSR strsep treats both bytes as separators and has no escape syntax. */
    if (strpbrk(ap->ssid, ",="))
        return -EINVAL;

    unsigned char key[32];
    const int wpa2_iterations = 4096;
    if (PKCS5_PBKDF2_HMAC_SHA1(ap->passphrase, (int)strlen(ap->passphrase),
                               (const unsigned char *)ap->ssid, (int)strlen(ap->ssid),
                               wpa2_iterations, sizeof(key), key) != 1) {
        OPENSSL_cleanse(key, sizeof(key));
        return -EIO;
    }
    static const char digits[] = "0123456789abcdef";
    char hex[2 * sizeof(key) + 1];
    for (size_t i = 0; i < sizeof(key); ++i) {
        hex[2*i] = digits[key[i] >> 4];
        hex[2*i + 1] = digits[key[i] & 15];
    }
    hex[sizeof(hex) - 1] = '\0';
    OPENSSL_cleanse(key, sizeof(key));
    int written = snprintf(out, capacity,
                           "ASCII_CMD=AP_CFG,SSID=%s,SEC=wpa2-psk,KEY=%s,"
                           "CHANNEL=%u,PREAMBLE=%u,MAX_SCB=%u,END",
                           ap->ssid, hex, ap->channel, (unsigned)short_preamble, (unsigned)max_clients);
    OPENSSL_cleanse(hex, sizeof(hex));
    if (written < 0 || (size_t)written >= capacity) {
        OPENSSL_cleanse(out, capacity);
        return written < 0 ? -EIO : -ENOSPC;
    }
    return written;
}
