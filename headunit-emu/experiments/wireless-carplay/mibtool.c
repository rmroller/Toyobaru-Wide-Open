/* mibtool — generic MIB GET/SET client for the production unifi_sdio driver on the
 * GR86 head unit, via the unrestricted ioctls on /dev/unifi0 found in
 * .agents/tasks/firmware-ap-enable/report.md Q2:
 *   UNIFI_GET_MIB = 0xc0087503, UNIFI_SET_MIB = 0x40087504 (no PSID allowlist,
 *   no validate_mibs gate).
 *
 * GET  in : u32 reqLen @+0, u32 maxOut @+4, varbinds @+8  ([u16 psid][u16 0]…)
 * GET  out: u32 resultLen @+0, varbinds @+4              ([u16 psid][u16 len][val]…)
 * SET  in : u32 len @+0, u32 unused @+4, varbinds @+8    ([u16 psid][u16 len][val]…)
 *
 * Usage:
 *   mibtool get <psid-hex> [psid-hex ...]
 *   mibtool set <psid-hex> <hex-bytes>
 * Example: mibtool get 8042 804f 8050 8021 8023
 *          mibtool set 8042 <hex value built from the read-back>
 */
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

#define UNIFI_GET_MIB 0xc0087503UL
#define UNIFI_SET_MIB 0x40087504UL
#define BUFSZ 8192

static const char *unifi_dev(void) {
    const char *env = getenv("UNIFI_DEV");
    return env ? env : "/dev/unifi0";
}

static void put16(uint8_t *p, uint16_t v) { p[0] = v & 0xff; p[1] = v >> 8; }
static uint16_t get16(const uint8_t *p) { return (uint16_t)(p[0] | (p[1] << 8)); }
static void put32(uint8_t *p, uint32_t v) { p[0]=v&0xff; p[1]=(v>>8)&0xff; p[2]=(v>>16)&0xff; p[3]=v>>24; }
static uint32_t get32(const uint8_t *p) { return (uint32_t)(p[0] | (p[1]<<8) | ((uint32_t)p[2]<<16) | ((uint32_t)p[3]<<24)); }

static int hexval(const char *s, uint8_t *out, size_t cap) {
    size_t n = strlen(s);
    if (n % 2 || n / 2 > cap) return -1;
    for (size_t i = 0; i < n / 2; i++) {
        unsigned b;
        if (sscanf(s + 2 * i, "%2x", &b) != 1) return -1;
        out[i] = (uint8_t)b;
    }
    return (int)(n / 2);
}

static void dump_varbinds(const uint8_t *p, uint32_t len) {
    uint32_t off = 0;
    while (off + 4 <= len) {
        uint16_t psid = get16(p + off);
        uint16_t vlen = get16(p + off + 2);
        printf("  psid 0x%04x len %u:", psid, vlen);
        if (off + 4 + vlen > len) { printf(" [TRUNCATED]\n"); return; }
        for (uint16_t i = 0; i < vlen; i++) printf(" %02x", p[off + 4 + i]);
        printf("\n");
        off += 4 + vlen;
    }
    if (off != len) printf("  [%u trailing bytes]\n", len - off);
}

int main(int argc, char **argv) {
    if (argc < 3) {
        fprintf(stderr, "usage: mibtool get <psid-hex>... | set <psid-hex> <hex-bytes>\n");
        return 2;
    }
    static uint8_t buf[BUFSZ];
    memset(buf, 0, sizeof buf);
    const char *dev = unifi_dev();
    int fd = open(dev, O_RDWR);
    if (fd < 0) { perror(dev); return 1; }

    if (!strcmp(argv[1], "get")) {
        uint32_t off = 8;
        for (int i = 2; i < argc; i++) {
            unsigned psid;
            if (sscanf(argv[i], "%x", &psid) != 1 || psid > 0xffff) {
                fprintf(stderr, "bad psid '%s'\n", argv[i]);
                return 2;
            }
            put16(buf + off, (uint16_t)psid);
            put16(buf + off + 2, 0);
            off += 4;
        }
        put32(buf + 0, off - 8);
        put32(buf + 4, BUFSZ - 4);
        if (ioctl(fd, UNIFI_GET_MIB, buf) < 0) { perror("ioctl GET_MIB"); return 1; }
        uint32_t resultLen = get32(buf + 0);
        printf("GET ok: resultLen=%u\n", resultLen);
        if (resultLen > BUFSZ - 4) { printf("resultLen exceeds buffer\n"); return 1; }
        dump_varbinds(buf + 4, resultLen);
        printf("raw:");
        for (uint32_t i = 0; i < resultLen && i < 256; i++) printf(" %02x", buf[4 + i]);
        printf("\n");
        return 0;
    }

    if (!strcmp(argv[1], "set") && argc == 4) {
        unsigned psid;
        if (sscanf(argv[2], "%x", &psid) != 1 || psid > 0xffff) {
            fprintf(stderr, "bad psid '%s'\n", argv[2]);
            return 2;
        }
        uint8_t val[512];
        int vlen = hexval(argv[3], val, sizeof val);
        if (vlen < 0) { fprintf(stderr, "bad hex value\n"); return 2; }
        put16(buf + 8, (uint16_t)psid);
        put16(buf + 10, (uint16_t)vlen);
        memcpy(buf + 12, val, (size_t)vlen);
        put32(buf + 0, 4 + (uint32_t)vlen);
        put32(buf + 4, 0);
        if (ioctl(fd, UNIFI_SET_MIB, buf) < 0) { perror("ioctl SET_MIB"); return 1; }
        uint32_t resultLen = get32(buf + 0);
        printf("SET ok: resultLen=%u\n", resultLen);
        if (resultLen && resultLen <= BUFSZ - 4)
            dump_varbinds(buf + 4, resultLen);
        return 0;
    }

    fprintf(stderr, "usage: mibtool get <psid-hex>... | set <psid-hex> <hex-bytes>\n");
    return 2;
}
