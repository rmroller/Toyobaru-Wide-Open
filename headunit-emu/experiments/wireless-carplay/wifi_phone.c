/* The factory callback context belongs to the phone process and is shared
 * by every session callback. Keep AP state keyed by the native device. */
#include "iap2_client.h"
#include <errno.h>
#include <pthread.h>
#include <stdlib.h>
#include <string.h>

extern void *iAP2ServiceInitDeviceStructure(void *service, uint32_t id,
                                            const struct discovery_params *params);
extern void iAP2ServiceDeInitDeviceStructure(void *service, void *device);

struct phone {
    void *service;
    void *device;
    uint32_t id;
    pthread_mutex_t lock;
    bool connected;
    bool consented;
    bool pending;
    struct gr86_access_point ap;
    struct phone *next;
};

static pthread_rwlock_t registry = PTHREAD_RWLOCK_INITIALIZER;
static struct phone *phones;

/* The read lock pins the device during a synchronous stock send.
 * Each phone serializes its requests, AP changes and consent revocation. */
static struct phone *lock_phone(void *device)
{
    pthread_rwlock_rdlock(&registry);
    for (struct phone *phone = phones; phone; phone = phone->next) {
        if (phone->device == device) {
            pthread_mutex_lock(&phone->lock);
            return phone;
        }
    }
    pthread_rwlock_unlock(&registry);
    return NULL;
}

static void unlock_phone(struct phone *phone)
{
    pthread_mutex_unlock(&phone->lock);
    pthread_rwlock_unlock(&registry);
}

/* On v14 the service sender returns zero for an inactive descriptor, the
 * same result as a successful registration or reply at the client API. */
static bool service_available(const struct phone *phone)
{
    int fd;
    memcpy(&fd, phone->service, sizeof(fd));
    return fd >= 0;
}

static int answer_pending(struct phone *phone)
{
    if (!phone->pending || !phone->ap.channel)
        return 0;
    if (!service_available(phone))
        return -ENOTCONN;
    int result = gr86_send_wifi_reply(phone->device, phone->ap.ssid,
                                      phone->ap.passphrase, phone->ap.channel);
    if (!result)
        phone->pending = false;
    return result;
}

static int wifi_request(void *device, const void *request, void *context)
{
    /* 0x5702 has no parameters. Other callbacks still receive context. */
    (void)request;
    (void)context;
    struct phone *phone = lock_phone(device);
    if (!phone)
        return -ENODEV;
    phone->pending = phone->connected && phone->consented;
    int result = answer_pending(phone);
    unlock_phone(phone);
    return result;
}

void *gr86_create_wifi_phone_device(void *service, uint32_t id, const struct discovery_params *params)
{
    if (!service || !params || !params->accessory || !params->callbacks) {
        errno = EINVAL;
        return NULL;
    }
    struct phone *phone = calloc(1, sizeof(*phone));
    if (!phone)
        return NULL;
    int error = pthread_mutex_init(&phone->lock, NULL);
    if (error) {
        free(phone);
        errno = error;
        return NULL;
    }
    struct session_callbacks callbacks = *params->callbacks;
    callbacks.wifi_request = wifi_request;
    struct discovery_params local = *params;
    local.callbacks = &callbacks;
    pthread_rwlock_wrlock(&registry);
    for (struct phone *existing = phones; existing; existing = existing->next) {
        /* The stock client registry keys events by device ID in the process. */
        if (existing->id == id) {
            error = EALREADY;
            break;
        }
    }
    if (!error) {
        phone->device = iAP2ServiceInitDeviceStructure(service, id, &local);
        if (!phone->device)
            error = EIO;
    }
    if (!error) {
        phone->service = service;
        phone->id = id;
        phone->next = phones;
        phones = phone;
    }
    void *device = phone->device;
    pthread_rwlock_unlock(&registry);
    if (error) {
        pthread_mutex_destroy(&phone->lock);
        free(phone);
        errno = error;
    }
    return device;
}

int gr86_connect_wifi_phone(void *device, const struct discovery_params *params)
{
    struct phone *phone = lock_phone(device);
    if (!phone)
        return -ENODEV;
    int result = 0;
    if (!service_available(phone)) {
        result = -ENOTCONN;
    } else if (!phone->connected) {
        result = gr86_register_wifi_messages(phone->service, device, params);
        phone->connected = result == 0;
    }
    unlock_phone(phone);
    return result;
}

int gr86_update_wifi_phone(void *device, bool consented, const struct gr86_access_point *active_ap)
{
    struct phone *phone = lock_phone(device);
    if (!phone)
        return -ENODEV;
    memset(&phone->ap, 0, sizeof(phone->ap));
    phone->consented = consented;
    int result = 0;
    if (!consented) {
        phone->pending = false;
    } else if (active_ap) {
        result = gr86_validate_wifi_profile(active_ap->ssid, active_ap->passphrase, active_ap->channel);
        if (!result) {
            phone->ap = *active_ap;
            result = answer_pending(phone);
        }
    }
    unlock_phone(phone);
    return result;
}

void gr86_destroy_wifi_phone_device(void *device)
{
    pthread_rwlock_wrlock(&registry);
    struct phone **slot = &phones;
    while (*slot && (*slot)->device != device)
        slot = &(*slot)->next;
    struct phone *phone = *slot;
    if (phone) {
        *slot = phone->next;
        iAP2ServiceDeInitDeviceStructure(phone->service, device);
        pthread_mutex_destroy(&phone->lock);
        memset(&phone->ap, 0, sizeof(phone->ap));
        free(phone);
    }
    pthread_rwlock_unlock(&registry);
}
