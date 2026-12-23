/* Complete a serialized US v14 beacon or probe response before publication.
 * Input is a CSR management template without radiotap, HT control or FCS. */
#include <errno.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

enum { FIXED_HEADER = 36, INTERWORKING = 107, EXT_CAPABILITIES = 127, VENDOR = 221 };
static const uint8_t apple_type[] = {0x00, 0xa0, 0x40, 0x00};
static const uint8_t vehicle_interworking[] = {INTERWORKING, 3, 0, 10, 1};
static const uint8_t new_ext_caps[] = {EXT_CAPABILITIES, 4, 0, 0, 0, 0x80};

int gr86_complete_projection_template(uint8_t *frame, size_t *length, size_t capacity,
                                      const uint8_t *apple_ie, size_t apple_size)
{
    if (!frame || !length || !apple_ie || *length < FIXED_HEADER || *length > capacity ||
        (frame[0] != 0x80 && frame[0] != 0x50) || (frame[1] & 0x80) ||
        apple_size < 6 || apple_size > 257 || apple_ie[0] != VENDOR ||
        apple_ie[1] != apple_size - 2 || memcmp(apple_ie + 2, apple_type, sizeof apple_type))
        return -EINVAL;

    size_t used = *length, first_vendor = used, ext = 0;
    int has_apple = 0, has_interworking = 0;
    for (size_t at = FIXED_HEADER; at < used;) {
        if (used - at < 2)
            return -EINVAL;
        size_t size = frame[at + 1];
        if (size > used - at - 2)
            return -EINVAL;
        const uint8_t *value = frame + at + 2;
        switch (frame[at]) {
        case EXT_CAPABILITIES:
            if (ext)
                return -EINVAL;
            ext = at;
            break;
        case INTERWORKING:
            /* Preserve an optional six-byte HESSID after the venue fields. */
            if (has_interworking || (size != 3 && size != 9) ||
                memcmp(value, vehicle_interworking + 2, 3))
                return -EEXIST;
            has_interworking = 1;
            break;
        case VENDOR:
            if (first_vendor == used)
                first_vendor = at;
            if (size >= sizeof apple_type && !memcmp(value, apple_type, sizeof apple_type)) {
                if (has_apple || size + 2 != apple_size || memcmp(frame + at, apple_ie, apple_size))
                    return -EEXIST;
                has_apple = 1;
            }
            break;
        }
        at += size + 2;
    }

    size_t extend = ext && frame[ext + 1] < 4 ? 4 - frame[ext + 1] : 0;
    size_t insert = (ext ? 0 : sizeof new_ext_caps) +
                    (has_interworking ? 0 : sizeof vehicle_interworking);
    size_t add = extend + insert + (has_apple ? 0 : apple_size);
    if (add > capacity - used)
        return -ENOSPC;

    /* Validate capacity and conflicts before changing any bytes. The caller
     * may have read the Apple IE from another region of the same allocation. */
    uint8_t saved_apple[257];
    if (!has_apple)
        memcpy(saved_apple, apple_ie, apple_size);
    if (ext) {
        size_t end = ext + 2 + frame[ext + 1];
        if (extend) {
            memmove(frame + end + extend, frame + end, used - end);
            memset(frame + end, 0, extend);
            frame[ext + 1] = 4;
            if (first_vendor >= end)
                first_vendor += extend;
            used += extend;
        }
        frame[ext + 2 + 3] |= 0x80; /* IEEE extended capability bit 31. */
    }
    if (insert) {
        memmove(frame + first_vendor + insert, frame + first_vendor, used - first_vendor);
        uint8_t *next = frame + first_vendor;
        if (!ext) {
            memcpy(next, new_ext_caps, sizeof new_ext_caps);
            next += sizeof new_ext_caps;
        }
        if (!has_interworking)
            memcpy(next, vehicle_interworking, sizeof vehicle_interworking);
        used += insert;
    }
    if (!has_apple) {
        memcpy(frame + used, saved_apple, apple_size);
        used += apple_size;
    }
    *length = used;
    return 0;
}
