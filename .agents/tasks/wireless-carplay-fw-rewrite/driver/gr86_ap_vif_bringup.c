/* gr86_ap_vif_bringup — boot-time AP-type VIF bring-up client for the GR86 head unit.
 *
 * Opens /dev/unifi0 (reachable by a second client once Patch C flips unifi_open's
 * exclusivity je at .text 0x28bdf) and writes the three documented RouterCtrl messages
 * from investigate-vif-disassociate/report.md Q4/Q6-C, in order, so a dedicated AP-mode
 * packet-scheduler VIF comes up on tag 1 / vifIndex 2 without ever creating a station VIF
 * that would later need a firmware-refused transition:
 *   1. InterfaceAddReq(tag=1, mac)      msgType 0x1c, 18 bytes
 *   2. VifAddReq(tag=1, vifIndex=2)     msgType 0x1e, 14 bytes
 *   3. ModeSetReq(tag=1, mode=3/AP, mac) msgType 0x13, 23 bytes
 *
 * RouterCtrl wire header (all LE): [u16 prim=0x401][u16 senderId=0][u16 queue=0][u16 msgType].
 * Dispatch ignores senderId/queue (report Q6-C). File-open/write style follows mibtool.c.
 */
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define ROUTER_PRIM 0x0401
#define MSG_INTERFACE_ADD 0x001c
#define MSG_VIF_ADD 0x001e
#define MSG_MODE_SET 0x0013

#define IF_TAG 1
#define VIF_INDEX 2
#define MODE_AP 3

/* Locally-administered MAC for the AP VIF (02: => bit 1 of first octet set). */
static const uint8_t AP_MAC[6] = {0x02, 0x11, 0x22, 0x33, 0x44, 0x55};

static const char *unifi_dev(void) {
    const char *env = getenv("UNIFI_DEV");
    return env ? env : "/dev/unifi0";
}

static uint8_t *put16(uint8_t *p, uint16_t v) {
    *p++ = v & 0xff;
    *p++ = v >> 8;
    return p;
}

static uint8_t *put_header(uint8_t *p, uint16_t msg_type) {
    p = put16(p, ROUTER_PRIM);
    p = put16(p, 0);  /* senderId */
    p = put16(p, 0);  /* queue */
    return put16(p, msg_type);
}

static int write_msg(int fd, const uint8_t *msg, size_t len, const char *name) {
    ssize_t n = write(fd, msg, len);
    if (n != (ssize_t)len) {
        fprintf(stderr, "%s: short write (%zd of %zu)\n", name, n, len);
        return -1;
    }
    printf("%s: wrote %zu bytes\n", name, len);
    return 0;
}

int main(void) {
    const char *dev = unifi_dev();
    int fd = open(dev, O_RDWR);
    if (fd < 0) {
        perror(dev);
        return 1;
    }

    uint8_t interface_add[18];
    uint8_t *p = put_header(interface_add, MSG_INTERFACE_ADD);
    p = put16(p, IF_TAG);
    p = put16(p, 0);  /* pad */
    memcpy(p, AP_MAC, 6);

    uint8_t vif_add[14];
    p = put_header(vif_add, MSG_VIF_ADD);
    p = put16(p, IF_TAG);
    p = put16(p, 0);  /* pad */
    put16(p, VIF_INDEX);

    uint8_t mode_set[23];
    p = put_header(mode_set, MSG_MODE_SET);
    p = put16(p, IF_TAG);
    p = put16(p, 0);  /* pad */
    *p++ = MODE_AP;
    memcpy(p, AP_MAC, 6);
    p += 6;
    *p++ = 0;
    *p++ = 0;
    put16(p, 0);

    int rc = write_msg(fd, interface_add, sizeof interface_add, "InterfaceAddReq")
          || write_msg(fd, vif_add, sizeof vif_add, "VifAddReq")
          || write_msg(fd, mode_set, sizeof mode_set, "ModeSetReq");

    close(fd);
    return rc ? 1 : 0;
}
