/* Deployable 0x5703 answerer (FEAT-004), colocated with iap2_service on the
 * GR86 head unit (credential-handoff.md). Native build: the stock guest
 * python lacks json/hashlib, so the profile parse and daemon are C.
 *
 * Registers a client device with the stock iap2_service (client interface
 * ABI reversed from libiapad's iAP2ServiceInitialize call site: 5 service
 * notification callbacks + {u32 id, char name[0x40]} client info, SOCK_SEQPACKET
 * to /tmp/iAP2_Server, 0x81 hello, 60x1s connect retry), then lets the adapter
 * (gr86_create/connect_wifi_phone: 0x5703 sent / 0x5702+0x4e0d received,
 * wifi_request session callback) answer 0x5702 through the stock dispatch +
 * serializer with the AP profile held by gr86_update_wifi_phone.
 *
 * The profile is sourced from a file path (the steps 1-7 ap-profile.json,
 * digest-pinned): it is loaded at startup and re-read on each G86W update
 * frame received on the 127.0.0.1:7083 rendezvous, so a regenerated profile
 * invalidates stale answers (monotonic generation guard, 68RG guarded-broker
 * pattern reference). Update frame (16 bytes, little-endian):
 *   "G86W" ver=1 type=2 rsvd(2) generation(u64)
 * Ack frame (16 bytes):
 *   "G86W" ver=1 type=3 status(u8) rsvd(1) generation(u64)
 *   status: 0 applied, 1 stale (generation not newer), 2 invalid profile,
 *   3 adapter/service error.
 * The passphrase is never logged; buffers carrying it are scrubbed after use.
 *
 * Usage: gr86_ap_answerer [-p profile.json] [-i device-id] [-P port] [-n name]
 */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <poll.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <unistd.h>

#include "iap2_client.h"

extern void *iAP2ServiceInitialize(void *callbacks, void *client_info);
extern int iAP2ServiceHandleEvents(void *service);

#define DEFAULT_PROFILE "/dev/shm/gr86-install/ap-profile.json"
#define DEFAULT_DEVICE_ID 101
#define DEFAULT_PORT 7083
#define DEFAULT_NAME "gr86-ap-answerer"
#define UPDATE_FRAME_LEN 16

static void note(const char *fmt, ...) {
    va_list args;
    va_start(args, fmt);
    char line[256];
    vsnprintf(line, sizeof line, fmt, args);
    va_end(args);
    fprintf(stderr, "%s\n", line);
    FILE *log = fopen("/dev/shm/gr86_ap_answerer.log", "a");
    if (log) {
        fprintf(log, "%s\n", line);
        fclose(log);
    }
}

static void clear_bytes(void *ptr, size_t n) {
    volatile uint8_t *bytes = ptr;
    while (n--)
        *bytes++ = 0;
}

static uint64_t fnv1a64(const uint8_t *bytes, size_t n) {
    uint64_t hash = 1469598103934665603ULL;
    while (n--)
        hash = (hash ^ *bytes++) * 1099511628211ULL;
    return hash;
}

/* Liveness token for the cp-ident shim's fail-closed readiness probe: the
 * fnv64 field is FNV-1a-64 over the exact profile bytes this process loaded,
 * so a profile staged without a successful arm never matches. Best-effort:
 * a write failure is logged and never fatal to answering. */
static void publish_marker(const char *profile_path, uint64_t generation) {
    char text[512];
    ssize_t length = -1;
    int fd = open(profile_path, O_RDONLY);
    if (fd >= 0) {
        length = read(fd, text, sizeof text - 1);
        close(fd);
    }
    char marker[96];
    int size = -1;
    if (length > 0)
        size = snprintf(marker, sizeof marker, "1 %d %llu %llu\n", getpid(),
                        (unsigned long long)generation,
                        (unsigned long long)fnv1a64((const uint8_t *)text, (size_t)length));
    if (size > 0)
        mkdir("/dev/shm", 0755);  /* minimal init=/bin/sh boots lack it */
    fd = size > 0 ? open("/dev/shm/gr86-ap-answerer.ready",
                         O_WRONLY | O_CREAT | O_TRUNC, 0600) : -1;
    if (fd >= 0) {
        if (write(fd, marker, (size_t)size) != size)
            size = -1;
        else
            fsync(fd);
        close(fd);
    } else {
        size = -1;
    }
    if (size < 0)
        note("GR86_AP_ANSWERER_MARKER_FAILED");
}

/* Minimal extractor for the generate_ap_profile.py JSON shape: string values
 * for "ssid"/"passphrase", integer for "channel". Escapes are rejected (the
 * generator's alphabet never produces them). */
static int json_string(const char *text, const char *key, char *out, size_t capacity) {
    char pattern[40];
    snprintf(pattern, sizeof pattern, "\"%s\"", key);
    const char *at = strstr(text, pattern);
    if (!at || !(at = strchr(at + strlen(pattern), ':')) || !(at = strchr(at, '"')))
        return -1;
    const char *end = strchr(++at, '"');
    if (!end || (size_t)(end - at) >= capacity || memchr(at, '\\', end - at))
        return -1;
    memcpy(out, at, end - at);
    out[end - at] = 0;
    return 0;
}

static int load_profile(const char *path, struct gr86_access_point *ap) {
    char text[512];
    int fd = open(path, O_RDONLY);
    if (fd < 0)
        return -1;
    ssize_t length = read(fd, text, sizeof text - 1);
    close(fd);
    if (length <= 0)
        return -1;
    text[length] = 0;
    if (json_string(text, "ssid", ap->ssid, sizeof ap->ssid) ||
        json_string(text, "passphrase", ap->passphrase, sizeof ap->passphrase))
        return -1;
    const char *at = strstr(text, "\"channel\"");
    if (!at || !(at = strchr(at, ':')))
        return -1;
    ++at;
    while (*at == ' ' || *at == '\t')
        ++at;
    char *end;
    ap->channel = (unsigned)strtoul(at, &end, 10);
    if (end == at)
        return -1;
    return 0;
}

/* Service notification callbacks (the five libiapad registers): informational
 * for the answerer; the session callback table was installed at device init. */
static int service_notify(void) {
    return 0;
}

static int transfer(int fd, uint8_t *bytes, size_t length, bool sending) {
    size_t done = 0;
    while (done < length) {
        ssize_t count = sending ? send(fd, bytes + done, length - done, MSG_NOSIGNAL)
                                : recv(fd, bytes + done, length - done, 0);
        if (count <= 0)
            return -1;
        done += (size_t)count;
    }
    return 0;
}

int main(int argc, char **argv) {
    const char *profile_path = DEFAULT_PROFILE;
    const char *client_name = DEFAULT_NAME;
    uint32_t device_id = DEFAULT_DEVICE_ID;
    uint16_t port = DEFAULT_PORT;
    int opt;
    while ((opt = getopt(argc, argv, "p:i:P:n:")) != -1) {
        switch (opt) {
        case 'p': profile_path = optarg; break;
        case 'i': device_id = (uint32_t)strtoul(optarg, NULL, 0); break;
        case 'P': port = (uint16_t)strtoul(optarg, NULL, 0); break;
        case 'n': client_name = optarg; break;
        default:
            fprintf(stderr, "usage: %s [-p profile.json] [-i device-id] [-P port] [-n name]\n", argv[0]);
            return 2;
        }
    }

    struct gr86_access_point ap;
    memset(&ap, 0, sizeof ap);
    if (load_profile(profile_path, &ap) ||
        gr86_validate_wifi_profile(ap.ssid, ap.passphrase, ap.channel)) {
        note("GR86_AP_ANSWERER_EXIT invalid profile file %s", profile_path);
        return 2;
    }
    note("GR86_AP_ANSWERER_PROFILE loaded ssid_len=%zu channel=%u",
         strlen(ap.ssid), ap.channel);

    /* Client registration with the stock iap2_service (libiapad call pattern:
     * retry for a minute while the service is not up). */
    static int (*callbacks[5])(void);
    for (size_t i = 0; i < 5; ++i)
        callbacks[i] = service_notify;
    struct {
        uint32_t id;
        char name[0x40];
    } client_info;
    memset(&client_info, 0, sizeof client_info);
    snprintf(client_info.name, sizeof client_info.name, "%s", client_name);
    void *service = NULL;
    for (int attempt = 0; attempt < 60; ++attempt) {
        service = iAP2ServiceInitialize(callbacks, &client_info);
        if (service && *(int *)service != -1)
            break;
        sleep(1);
    }
    if (!service || *(int *)service == -1) {
        note("GR86_AP_ANSWERER_EXIT iap2_service unreachable on /tmp/iAP2_Server");
        return 1;
    }
    int service_fd = *(int *)service;
    note("GR86_AP_ANSWERER_SERVICE connected fd=%d", service_fd);

    /* Discovery registration buffers, layout per verify_wifi_phone.py /
     * projection_identification.c (v14 client ABI). Empty message lists: the
     * adapter appends 0x5703 sent and 0x5702+0x4e0d received. */
    static uint32_t token;
    token = device_id;
    static unsigned char params[0x148], info[0x140], session_callbacks[0x168], stack[0x30];
    memset(params, 0, sizeof params);
    memset(info, 0, sizeof info);
    memset(session_callbacks, 0, sizeof session_callbacks);
    memset(stack, 0, sizeof stack);
    void *token_ptr = &token, *info_ptr = info, *callbacks_ptr = session_callbacks, *stack_ptr = stack;
    memcpy(params + 0x108, &token_ptr, 8);
    memcpy(params + 0x118, &info_ptr, 8);
    memcpy(params + 0x120, &callbacks_ptr, 8);
    memcpy(params + 0x128, &stack_ptr, 8);

    void *device = gr86_create_wifi_phone_device(service, device_id, (void *)params);
    if (!device) {
        note("GR86_AP_ANSWERER_EXIT device registration failed errno=%d", errno);
        return 1;
    }
    int result = gr86_connect_wifi_phone(device, (void *)params);
    if (result) {
        note("GR86_AP_ANSWERER_EXIT message registration failed result=%d", result);
        return 1;
    }
    if (gr86_update_wifi_phone(device, true, &ap)) {
        note("GR86_AP_ANSWERER_EXIT adapter rejected the profile");
        return 1;
    }
    clear_bytes(&ap, sizeof ap);
    /* The startup arm's generation is the profile mtime, the same generation
     * semantics gr86_ap_profile_push offers. */
    struct stat profile_info;
    uint64_t generation = stat(profile_path, &profile_info) == 0
        ? (uint64_t)profile_info.st_mtime : 1;
    publish_marker(profile_path, generation);
    note("GR86_AP_ANSWERER_READY device=%u 0x5703 armed", device_id);

    int listener = socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC, 0);
    if (listener < 0)
        return 1;
    int one = 1;
    setsockopt(listener, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
    struct sockaddr_in address = {.sin_family = AF_INET, .sin_port = htons(port)};
    address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (bind(listener, (struct sockaddr *)&address, sizeof address) || listen(listener, 1)) {
        note("GR86_AP_ANSWERER_EXIT rendezvous bind failed port=%u", port);
        return 1;
    }

    for (;;) {
        struct pollfd fds[2] = {{service_fd, POLLIN, 0}, {listener, POLLIN, 0}};
        if (poll(fds, 2, -1) < 0) {
            if (errno == EINTR)
                continue;
            break;
        }
        if (fds[0].revents & (POLLERR | POLLHUP)) {
            note("GR86_AP_ANSWERER_EXIT iap2_service connection dropped");
            return 1;
        }
        if (fds[0].revents & POLLIN)
            iAP2ServiceHandleEvents(service);
        if (fds[1].revents & POLLIN) {
            int client = accept(listener, NULL, NULL);
            if (client < 0)
                continue;
            struct timeval timeout = {5, 0};
            setsockopt(client, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof timeout);
            uint8_t frame[UPDATE_FRAME_LEN] = {0}, ack[UPDATE_FRAME_LEN] = {0};
            uint8_t status = 2;
            uint64_t offered = 0;
            if (transfer(client, frame, sizeof frame, false) == 0 &&
                !memcmp(frame, "G86W", 4) && frame[4] == 1 && frame[5] == 2 &&
                !frame[6] && !frame[7]) {
                memcpy(&offered, frame + 8, 8);
                if (offered <= generation) {
                    status = 1;
                } else {
                    memset(&ap, 0, sizeof ap);
                    if (load_profile(profile_path, &ap) ||
                        gr86_validate_wifi_profile(ap.ssid, ap.passphrase, ap.channel)) {
                        status = 2;
                    } else if (gr86_update_wifi_phone(device, true, &ap)) {
                        status = 3;
                    } else {
                        generation = offered;
                        status = 0;
                        note("GR86_AP_ANSWERER_UPDATE generation=%llu applied ssid_len=%zu channel=%u",
                             (unsigned long long)generation, strlen(ap.ssid), ap.channel);
                        publish_marker(profile_path, generation);
                    }
                    clear_bytes(&ap, sizeof ap);
                }
            }
            memcpy(ack, "G86W", 4);
            ack[4] = 1;
            ack[5] = 3;
            ack[6] = status;
            memcpy(ack + 8, &offered, 8);
            transfer(client, ack, sizeof ack, true);
            close(client);
        }
    }
    return 0;
}
