/* Synchronous discovery registration on TG1CMM160-980. All other factory
 * profile fields remain borrowed from the caller until registration returns. */
#include <errno.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include "iap2_client.h"

struct message_list {
    const uint16_t *codes;
    uint16_t bytes;
};

struct component_list {
    const void *items;
    uint16_t count;
};

struct wireless_component {
    struct component_list identifier;
    struct component_list name;
    struct component_list flag2;
    struct component_list flag4;
};

struct accessory_info {
    unsigned char identity[0x30];
    struct message_list sent;
    struct message_list received;
    unsigned char other_fields[0xb8];
    struct component_list bluetooth;
    struct component_list wireless;
    unsigned char tail[0x18];
};

_Static_assert(sizeof(struct wireless_component) == 0x40 &&
               offsetof(struct accessory_info, bluetooth) == 0x108 &&
               offsetof(struct accessory_info, wireless) == 0x118 &&
               sizeof(struct accessory_info) == 0x140 &&
               offsetof(struct discovery_params, accessory) == 0x118 &&
               sizeof(struct discovery_params) == 0x148, "unexpected v14 discovery ABI");

extern int iAP2ServiceDeviceDiscovered(void *service, const struct discovery_params *params);
extern int iAP2ServiceInitDeviceConnection(void *service, void *device, const struct discovery_params *params);

static int append_missing(struct message_list *list, const uint16_t *needed,
                          size_t needed_count, uint16_t **storage)
{
    /* The stock receive-list publisher sign-extends the 16-bit byte length. */
    if ((list->bytes & 1) || (list->bytes && !list->codes))
        return -EINVAL;
    if (list->bytes > INT16_MAX)
        return -EOVERFLOW;
    const size_t count = list->bytes / sizeof(uint16_t);
    size_t added = 0;
    for (size_t i = 0; i < needed_count; ++i) {
        size_t j = 0;
        while (j < count && list->codes[j] != needed[i])
            ++j;
        if (j < count)
            continue;
        if (list->bytes + (added + 1) * sizeof(uint16_t) > INT16_MAX)
            return -EOVERFLOW;
        if (!*storage) {
            *storage = malloc((count + needed_count) * sizeof(uint16_t));
            if (!*storage)
                return -ENOMEM;
            if (count)
                memcpy(*storage, list->codes, list->bytes);
        }
        (*storage)[count + added++] = needed[i];
    }
    if (added) {
        list->codes = *storage;
        list->bytes += added * sizeof(uint16_t);
    }
    return 0;
}

static int publish_or_connect(void *service, void *device, const struct discovery_params *params,
                              struct accessory_info *info)
{
    const uint16_t sent[] = { 0x5703 }, received[] = { 0x5702, 0x4e0d };
    uint16_t *sent_storage = NULL, *received_storage = NULL;
    int result = append_missing(&info->sent, sent, 1, &sent_storage);
    if (!result)
        result = append_missing(&info->received, received, 2, &received_storage);
    if (!result) {
        struct discovery_params registration = *params;
        registration.accessory = info;
        result = device ? iAP2ServiceInitDeviceConnection(service, device, &registration)
                        : iAP2ServiceDeviceDiscovered(service, &registration);
    }
    free(received_storage);
    free(sent_storage);
    return result;
}

/* Supply a valid factory Bluetooth discovery profile and an available
 * transport component identifier. A configured wireless component keeps its ID.
 * Call this from the profile owner when it is ready to offer wireless service. */
int gr86_publish_wireless_identification(void *service, const struct discovery_params *params,
                                         uint16_t component_id)
{
    if (!service || !params || !params->transport_config || !params->accessory)
        return -EINVAL;
    uint32_t transport;
    memcpy(&transport, (const unsigned char *)params->transport_config + 8, sizeof(transport));
    if (transport != 4)
        return -EINVAL;
    struct accessory_info info = *params->accessory;
    if (!info.bluetooth.count || !info.bluetooth.items || (info.wireless.count && !info.wireless.items))
        return -EINVAL;

    const char *name = "Wireless CarPlay Transport";
    const struct wireless_component component = {
        .identifier = { &component_id, 1 }, .name = { &name, 1 },
        .flag2 = { NULL, 1 }, .flag4 = { NULL, 1 }
    };
    if (!info.wireless.count)
        info.wireless = (struct component_list){ &component, 1 };

    return publish_or_connect(service, NULL, params, &info);
}

int gr86_register_wifi_messages(void *service, void *device, const struct discovery_params *params)
{
    if (!service || !device || !params || !params->accessory)
        return -EINVAL;
    struct accessory_info info = *params->accessory;
    return publish_or_connect(service, device, params, &info);
}
