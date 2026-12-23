/* Host-side protocol tests. Only the public card API is used. */
#include "card.h"

#include <assert.h>
#include <string.h>

#define WRITE (1u << 31)
#define RAW (1u << 27)
#define BLOCK (1u << 27)
#define INC (1u << 26)
#define FN1 (1u << 28)
#define ADDR(a) ((uint32_t)(a) << 9)
#define ERRORS 0xcb00u
#define CMD 0x1000u
#define TRN 0x2000u
#define RANGE 0x0100u
#define BAD_FN 0x0200u
#define ERROR 0x0800u

static uint32_t response(LabSdio *s, uint8_t cmd, uint32_t arg)
{
    uint8_t data[6] = { 0xaa, 0, 0, 0, 0, 0xbb };
    assert(lab_sdio_command(s, cmd, arg, data + 1, 4) == 4);
    assert(data[0] == 0xaa && data[5] == 0xbb);
    return ((uint32_t)data[1] << 24) | ((uint32_t)data[2] << 16) |
           ((uint32_t)data[3] << 8) | data[4];
}

static void silent(LabSdio *s, uint8_t cmd, uint32_t arg)
{
    uint8_t data[4] = { 1, 2, 3, 4 };
    assert(lab_sdio_command(s, cmd, arg, data, sizeof(data)) == 0);
    assert(memcmp(data, "\1\2\3\4", 4) == 0);
}

static uint8_t cia(LabSdio *s, uint32_t addr)
{
    uint32_t status = response(s, 52, ADDR(addr));
    assert((status & ERRORS) == 0);
    return (uint8_t)status;
}

static uint32_t pointer(LabSdio *s, uint32_t base)
{
    uint32_t p = 0;
    for (unsigned i = 0; i < 3; ++i) {
        p |= (uint32_t)cia(s, base + 9 + i) << (8 * i);
    }
    return p;
}

static void enumerate(LabSdio *s)
{
    silent(s, 0, 0);
    silent(s, 8, 0x1aa); /* no memory interface */
    assert(response(s, 5, 0) == 0x10ff8000u);
    /* Host requests a supported voltage and offers 1.8 V signaling. */
    assert(response(s, 5, 0x01300000u) == 0x90ff8000u);
    assert(response(s, 3, 0) == 0x10000);
    silent(s, 7, 2u << 16);
    silent(s, 52, 0);
    assert(response(s, 7, 1u << 16) == 0x700);
}

static void setup(LabSdio *s)
{
    lab_sdio_reset(s);
    enumerate(s);
    assert(response(s, 52, WRITE | RAW | ADDR(2) | 0xff) == (CMD | 2));
    assert(cia(s, 3) == 2);
}

static void test_boot(void)
{
    LabSdio s;
    uint8_t short_reply[3] = { 1, 2, 3 };
    lab_sdio_reset(&s);
    assert(!lab_sdio_read_ready(&s) && !lab_sdio_write_ready(&s));
    silent(&s, 3, 0);
    silent(&s, 53, 1);
    assert(response(&s, 5, 0x80) == 0x10ff8000u);
    silent(&s, 5, 0x300000); /* incompatible voltage requires power reset */
    lab_sdio_reset(&s);
    assert(lab_sdio_command(&s, 5, 0x300000, short_reply, 3) == 0);
    assert(memcmp(short_reply, "\1\2\3", 3) == 0);
    assert(lab_sdio_command(&s, 5, 0x300000, NULL, 4) == 0);
    silent(&s, 3, 0);
    /* Linux sdio_reset() before probing. */
    assert(response(&s, 52, ADDR(6)) == 0);
    assert(response(&s, 52, WRITE | ADDR(6) | 8) == 8);
    enumerate(&s);
    assert(cia(&s, 0) == 0x32 && cia(&s, 1) == 2);
    assert(cia(&s, 2) == 0 && cia(&s, 3) == 0 && cia(&s, 8) == 3);
    assert(cia(&s, 0x100) == 0 && cia(&s, 0x101) == 0);
    assert(cia(&s, 0x110) == 0 && cia(&s, 0x111) == 0);
    assert(response(&s, 52, WRITE | 0x55) == (CMD | 0x55)); /* no RAW, echo */
    assert(response(&s, 52, WRITE | RAW | 0x55) == (CMD | 0x32));
    assert(response(&s, 52, FN1) == (CMD | ERROR));
    assert(response(&s, 53, FN1 | 1) == (CMD | ERROR));
    assert(response(&s, 52, 2u << 28) == (CMD | BAD_FN));
    assert(response(&s, 53, (7u << 28) | 1) == (CMD | BAD_FN));
    assert(response(&s, 52, WRITE | RAW | ADDR(4) | 0xff) == (CMD | 3));
    assert(cia(&s, 5) == 0);
    assert(response(&s, 52, WRITE | RAW | ADDR(7) | 0x82) == (CMD | 0x82));
    silent(&s, 7, 0);
    silent(&s, 52, 0);
    assert(response(&s, 7, 1u << 16) == 0x700);
    assert(cia(&s, 7) == 0x82);
}

static void test_cis(void)
{
    LabSdio s;
    uint8_t buf[64];
    lab_sdio_reset(&s);
    enumerate(&s);
    for (unsigned fn = 0; fn < 2; ++fn) {
        uint32_t p = pointer(&s, fn * 256u);
        assert(p >= 0x1000 && p < 0x18000);
        assert(response(&s, 53, INC | ADDR(p) | 64) == TRN);
        assert(lab_sdio_read(&s, buf, sizeof(buf)) == sizeof(buf));
        for (unsigned i = 0; i < sizeof(buf); ++i) {
            assert(cia(&s, p + i) == buf[i]);
        }
        unsigned pos = 0;
        if (!fn) {
            assert(memcmp(buf, "\x20\x04\0\0\0\0", 6) == 0);
            pos += 6;
        }
        assert(memcmp(buf + pos, "\x21\x02\x0c\x00\x22", 5) == 0);
        assert(buf[pos + 5] == (fn ? 42 : 4));
        const uint8_t *ext = &buf[pos + 6];
        assert(ext[0] == fn);
        if (fn) {
            assert(ext[12] == 0 && ext[13] == 2);
            assert(ext[28] == 10 && ext[29] == 0);
            assert(memcmp(ext + 42, "\x91\x02\0\0\xff", 5) == 0);
        } else {
            assert(ext[1] == 0 && ext[2] == 2 && ext[3] == 0x32 && ext[4] == 0xff);
        }
    }
}

static void test_bytes(void)
{
    LabSdio s;
    uint8_t data[512], out[514];
    setup(&s);
    for (unsigned i = 0; i < sizeof(data); ++i) {
        data[i] = (uint8_t)(i * 37u + 19u);
    }
    /* Byte count zero is 512. Exercise the last address without wrapping. */
    uint32_t range = FN1 | INC | ADDR(4096 - 512);
    assert(response(&s, 53, WRITE | range) == TRN);
    assert(lab_sdio_write_ready(&s) && !lab_sdio_read_ready(&s));
    assert(lab_sdio_write(&s, NULL, 2) == 0 && lab_sdio_write(&s, data, 0) == 0);
    assert(lab_sdio_read(&s, out, 1) == 0);
    assert(lab_sdio_write(&s, data, 7) == 7);
    assert((response(&s, 53, 1) & ERROR) != 0); /* cannot clobber a pending write */
    assert(response(&s, 52, ADDR(3)) == (TRN | 2));
    assert(lab_sdio_write(&s, data + 7, SIZE_MAX) == 505);
    assert(!lab_sdio_write_ready(&s) && !lab_sdio_write(&s, data, 1));
    assert(response(&s, 53, range) == TRN);
    assert(!lab_sdio_write(&s, data, 1) && !lab_sdio_read(&s, NULL, 1));
    memset(out, 0xaa, sizeof(out));
    assert(lab_sdio_read(&s, out + 1, 239) == 239 && lab_sdio_read_ready(&s));
    assert(lab_sdio_read(&s, out + 240, SIZE_MAX) == 273 && !lab_sdio_read_ready(&s));
    assert(out[0] == 0xaa && out[513] == 0xaa && memcmp(data, out + 1, 512) == 0);
    assert(response(&s, 52, FN1 | ADDR(4096)) == (CMD | RANGE));
    assert(response(&s, 52, ADDR(0x18000)) == (CMD | RANGE));
    assert(response(&s, 53, WRITE | FN1 | INC | ADDR(4095) | 2) == (CMD | RANGE));
    assert(response(&s, 53, INC | ADDR(0x17fff) | 2) == (CMD | RANGE));
    assert(!lab_sdio_read_ready(&s) && !lab_sdio_write_ready(&s));
    /* Fixed addressing repeatedly visits the same byte. */
    assert(response(&s, 53, WRITE | FN1 | ADDR(4095) | 3) == TRN);
    assert(lab_sdio_write(&s, data, 3) == 3);
    assert(response(&s, 53, FN1 | ADDR(4095) | 3) == TRN);
    assert(lab_sdio_read(&s, out, 3) == 3);
    assert(out[0] == data[2] && out[1] == data[2] && out[2] == data[2]);
}

static void test_blocks(void)
{
    LabSdio s;
    uint8_t in[514], out[514];
    setup(&s);
    uint32_t arg = FN1 | BLOCK | INC | 2;
    assert(response(&s, 53, arg) == (CMD | RANGE)); /* unprogrammed */
    assert(response(&s, 52, WRITE | ADDR(0x111) | 3) == (CMD | 3));
    assert(response(&s, 53, arg) == (CMD | RANGE)); /* larger than advertised */
    assert(response(&s, 53, WRITE | INC | ADDR(0x110) | 2) == TRN);
    assert(lab_sdio_write(&s, "\1\1", 2) == 2); /* 257-byte blocks */
    assert(response(&s, 53, BLOCK | FN1) == (CMD | RANGE)); /* unbounded */
    assert(response(&s, 53, BLOCK | FN1 | INC | 511) == (CMD | RANGE));
    memset(in, 0xa5, sizeof(in));
    in[257] = 0x33;
    assert(response(&s, 53, WRITE | arg) == TRN);
    assert(lab_sdio_write(&s, in, 256) == 256);
    assert(lab_sdio_write(&s, in + 256, 258) == 258);
    assert(response(&s, 53, arg) == TRN);
    assert(lab_sdio_read(&s, out, sizeof(out)) == sizeof(out));
    assert(memcmp(in, out, sizeof(in)) == 0);
    assert(response(&s, 52, WRITE | ADDR(0x10) | 16) == (CMD | 16));
    assert(response(&s, 53, WRITE | BLOCK | ADDR(0x110) | 1) == (CMD | ERROR));
    assert(response(&s, 53, WRITE | INC | ADDR(5) | 2) == (CMD | ERROR));
    assert(response(&s, 53, BLOCK | INC | ADDR(0x1000) | 2) == TRN);
    assert(lab_sdio_read(&s, out, sizeof(out)) == 32 && out[0] == 0x20);
    /* Highest legal finite block count in fixed-address mode. */
    assert(response(&s, 52, WRITE | ADDR(0x110)) == CMD);
    assert(response(&s, 52, WRITE | ADDR(0x111) | 2) == (CMD | 2));
    assert(response(&s, 53, BLOCK | FN1 | 511) == TRN);
    for (unsigned i = 0; i < 511; ++i) {
        assert(lab_sdio_read(&s, out, 512) == 512);
    }
    assert(!lab_sdio_read_ready(&s));
}

static void test_abort_and_reset(void)
{
    LabSdio s;
    setup(&s);
    assert(response(&s, 52, WRITE | RAW | FN1 | 0x56) == (CMD | 0x56));
    silent(&s, 0, 0);
    assert(response(&s, 52, FN1) == (CMD | 0x56));
    assert(response(&s, 53, WRITE | FN1 | INC | 4) == TRN);
    assert(lab_sdio_write(&s, "\x99", 1) == 1);
    assert(response(&s, 52, WRITE | ADDR(6) | 2) == (TRN | 2));
    assert(lab_sdio_write_ready(&s));
    assert(response(&s, 52, WRITE | ADDR(6) | 1) == (TRN | 1));
    assert(!lab_sdio_write_ready(&s));
    assert(response(&s, 52, FN1) == (CMD | 0x99)); /* abort keeps committed data */
    assert(response(&s, 53, FN1 | 4) == TRN);
    assert(response(&s, 52, WRITE | ADDR(2)) == TRN);
    assert(!lab_sdio_read_ready(&s) && cia(&s, 3) == 0);
    assert(response(&s, 52, WRITE | ADDR(2) | 2) == (CMD | 2));
    assert(response(&s, 52, FN1) == CMD);
    assert(response(&s, 52, WRITE | ADDR(7) | 0x82) == (CMD | 0x82));
    assert(response(&s, 53, FN1 | 4) == TRN);
    assert(response(&s, 52, WRITE | RAW | ADDR(6) | 8) == TRN);
    assert(!lab_sdio_read_ready(&s));
    silent(&s, 52, FN1);
    enumerate(&s);
    assert(cia(&s, 7) == 0x80 && cia(&s, 2) == 0);
    lab_sdio_reset(&s);
    enumerate(&s);
    assert(cia(&s, 7) == 0);
}

static void test_primary(void)
{
    LabSdio s;
    lab_sdio_hsp_reset(&s);
    enumerate(&s);
    uint32_t cis = pointer(&s, 0);
    assert(cia(&s, cis + 2) == 0x2a && cia(&s, cis + 3) == 3);
    assert(cia(&s, cis + 4) == 0x19 && cia(&s, cis + 5) == 0);
    assert(response(&s, 52, WRITE | RAW | ADDR(0xf0) | 0x11) == (CMD | 0x11));
    assert(response(&s, 52, WRITE | ADDR(2) | 2) == (CMD | 2));
    assert(response(&s, 52, FN1 | ADDR(0x27)) == (CMD | 1));
    assert(response(&s, 52, FN1 | ADDR(0x21)) == (CMD | LAB_COMMAND));
    assert(response(&s, 52, FN1 | ADDR(0x22)) == (CMD | LAB_STATUS));
    assert(response(&s, 52, FN1 | ADDR(0x23)) == (CMD | LAB_CONTROL));
    uint8_t control[4] = {1, 2, 3, 4};
    assert(response(&s, 53, WRITE | FN1 | ADDR(LAB_CONTROL) | 4) == TRN);
    assert(lab_sdio_write(&s, control, sizeof control) == sizeof control);
    assert(response(&s, 52, FN1 | ADDR(LAB_CONTROL)) == CMD);
    assert(response(&s, 52, WRITE | ADDR(6) | 8) == (CMD | 8));
    enumerate(&s);
    assert(cia(&s, cis + 4) == 0x19 && cia(&s, 0xf0) == 0);
    lab_sdio_reset(&s);
    enumerate(&s);
    assert(cia(&s, cis + 4) == 0);
}

/* The primary lab function starts with an empty service list. Use separate
 * expected wire bytes so a change to either end of the dialogue is visible. */
static const uint8_t chip_init[] = {3, 0, 0, 2, 0x3f, 0};
static const uint8_t chip_ok[] = {3, 0, 0x10, 0, 0x40, 0};
static const uint8_t services[] = {3, 0, 0, 2, 0x17, 0, 0, 0, 0, 0, 0xff, 0x7f, 0, 1};
static const uint8_t no_services[] = {3, 0, 0x10, 0, 0x18, 0, 0, 0, 0, 0, 0, 0};
static const uint8_t one_service[] = {3, 0, 0x10, 0, 0x18, 0, 0, 0, 0, 0, 0, 0,
                                      1, 4, 0, 0};
static const uint8_t class_start[] = {3, 0, 0, 2, 0x19, 0, 1, 4, 0, 0};
static const uint8_t class_pending[] = {3, 0, 0x10, 0, 0x1a, 0, 1, 0, 1, 4, 0, 0};
static const uint8_t ready[] = {0, 0xff, 0, 2};
static const uint8_t init_event[256] = {[0] = 1, [8] = 0x10, LAB_REPLY, sizeof chip_ok};
static const uint8_t ack1[] = {0, 0, 1, 0}, ack2[] = {0, 0, 2, 0};
enum { STATUS_PAGE = 0x8000 | LAB_STATUS };

static void hsp_setup(LabSdio *s)
{
    lab_sdio_hsp_reset(s);
    enumerate(s);
    assert(response(s, 52, WRITE | ADDR(2) | 2) == (CMD | 2));
    assert(cia(s, 4) == 0 && cia(s, 5) == 0 && !lab_sdio_irq_pending(s));
}

static void hsp_send(LabSdio *s, unsigned fifo, const uint8_t *data, size_t n)
{
    assert(n > 1 && n < 512);
    assert(response(s, 53, WRITE | FN1 | ADDR(fifo) | (uint32_t)n) == TRN);
    assert(lab_sdio_write(s, data, n - 1) == n - 1 && lab_sdio_write_ready(s));
    assert(lab_sdio_write(s, data + n - 1, 1) == 1 && !lab_sdio_write_ready(s));
}

static void hsp_expect(LabSdio *s, unsigned fifo, const uint8_t *expected, size_t n)
{
    uint8_t out[257];
    assert(n > 1 && n < sizeof out);
    assert(response(s, 53, FN1 | ADDR(fifo) | (uint32_t)n) == TRN);
    memset(out, 0xaa, sizeof out);
    assert(lab_sdio_read(s, out, 1) == 1 && lab_sdio_read_ready(s));
    assert(lab_sdio_read(s, out + 1, sizeof out - 1) == n - 1);
    assert(!lab_sdio_read_ready(s) && out[n] == 0xaa);
    assert(memcmp(out, expected, n) == 0);
}

/* CCCR pending remains set independently of both enable bits. */
static void hsp_pending_masks(LabSdio *s)
{
    for (unsigned mask = 0; mask < 4; ++mask) {
        assert(response(s, 52, WRITE | ADDR(4) | mask) == (CMD | mask));
        assert(cia(s, 5) == 2 && lab_sdio_irq_pending(s) == (mask == 3));
    }
}

static void test_hsp_wake(void)
{
    LabSdio s;
    const uint8_t idle[256] = {0};
    for (unsigned status_first = 0; status_first < 2; ++status_first) {
        hsp_setup(&s);
        assert(response(&s, 52, WRITE | RAW | ADDR(0xf0) | 0x13) == (CMD | 0x13));
        assert(cia(&s, 5) == 2 && !lab_sdio_irq_pending(&s));
        hsp_pending_masks(&s);
        hsp_expect(&s, STATUS_PAGE, idle, sizeof idle);
        assert(cia(&s, 5) == 2 && lab_sdio_irq_pending(&s));
        assert(response(&s, 52, WRITE | RAW | ADDR(0xf0) | 0x11) == (CMD | 0x11));
        assert(cia(&s, 5) == 0 && !lab_sdio_irq_pending(&s));

        /* With both causes pending, clearing just one must leave IRQ asserted. */
        hsp_send(&s, LAB_COMMAND, chip_init, sizeof chip_init);
        assert(response(&s, 52, WRITE | ADDR(0xf0) | 0x13) == (CMD | 0x13));
        assert(cia(&s, 5) == 2 && lab_sdio_irq_pending(&s));
        if (status_first) {
            hsp_expect(&s, STATUS_PAGE, init_event, sizeof init_event);
        } else {
            assert(response(&s, 52, WRITE | ADDR(0xf0) | 0x11) == (CMD | 0x11));
        }
        assert(cia(&s, 5) == 2 && lab_sdio_irq_pending(&s));
        assert(cia(&s, 0xf0) == (status_first ? 0x13 : 0x11));
        if (status_first) {
            assert(response(&s, 52, WRITE | ADDR(0xf0) | 0x11) == (CMD | 0x11));
        } else {
            hsp_expect(&s, STATUS_PAGE, init_event, sizeof init_event);
        }
        assert(cia(&s, 5) == 0 && !lab_sdio_irq_pending(&s));
        hsp_send(&s, LAB_CONTROL, ack1, sizeof ack1);
        hsp_expect(&s, LAB_REPLY, chip_ok, sizeof chip_ok);
        assert(response(&s, 52, WRITE | ADDR(0xf0) | 0x13) == (CMD | 0x13));
        assert(response(&s, 52, WRITE | ADDR(2)) == CMD);
        assert(cia(&s, 5) == 0 && cia(&s, 0xf0) == 0 && !lab_sdio_irq_pending(&s));
    }
}

static void test_hsp_interrupt(void)
{
    LabSdio s;
    uint8_t page[256];
    hsp_setup(&s);
    assert(response(&s, 53, WRITE | FN1 | ADDR(LAB_COMMAND) | sizeof chip_init) == TRN);
    assert(lab_sdio_write(&s, chip_init, 5) == 5);
    assert(cia(&s, 5) == 0 && !lab_sdio_irq_pending(&s));
    assert(lab_sdio_write(&s, chip_init + 5, 1) == 1);
    assert(cia(&s, 5) == 2 && !lab_sdio_irq_pending(&s));
    hsp_pending_masks(&s);
    silent(&s, 7, 0);
    assert(!lab_sdio_irq_pending(&s));
    assert(response(&s, 7, 1u << 16) == 0x700 && lab_sdio_irq_pending(&s));

    /* Only a full status page clears the indication. The event survives. */
    hsp_expect(&s, STATUS_PAGE, init_event, 255);
    assert(cia(&s, 5) == 2 && lab_sdio_irq_pending(&s));
    assert(response(&s, 53, FN1 | ADDR(STATUS_PAGE) | 256) == TRN);
    assert(lab_sdio_read(&s, page, 255) == 255);
    assert(cia(&s, 5) == 2 && lab_sdio_irq_pending(&s));
    assert(response(&s, 52, WRITE | ADDR(4) | 1) == (TRN | 1));
    assert(!lab_sdio_irq_pending(&s) && cia(&s, 5) == 2);
    assert(response(&s, 52, WRITE | ADDR(4) | 3) == (TRN | 3));
    assert(lab_sdio_irq_pending(&s));
    assert(lab_sdio_read(&s, page + 255, 1) == 1);
    assert(memcmp(page, init_event, sizeof page) == 0);
    assert(cia(&s, 5) == 0 && !lab_sdio_irq_pending(&s));
    hsp_expect(&s, STATUS_PAGE, init_event, sizeof init_event);
}

static void test_hsp_dialogue(void)
{
    LabSdio s;
    const uint8_t zeros[256] = {0};
    uint8_t padded[sizeof no_services + 4] = {0};
    const uint8_t query_event[256] = {[0] = 2, [2] = 1, [16] = 0x10, LAB_REPLY,
                                      sizeof no_services};
    const uint8_t after_init[256] = {1, 0, 1};
    const uint8_t after_query[256] = {2, 0, 2};
    hsp_setup(&s);
    assert(response(&s, 52, WRITE | ADDR(4) | 3) == (CMD | 3));
    hsp_send(&s, LAB_COMMAND, services, sizeof services);
    hsp_send(&s, LAB_COMMAND, ready, sizeof ready);
    hsp_send(&s, LAB_COMMAND, chip_init, sizeof chip_init - 1);
    hsp_send(&s, LAB_COMMAND, chip_ok, sizeof chip_ok); /* right size, wrong direction */
    assert(s.hsp.phase == LAB_IDLE && !lab_sdio_irq_pending(&s));
    hsp_expect(&s, STATUS_PAGE, zeros, sizeof zeros);
    hsp_expect(&s, LAB_REPLY, zeros, sizeof chip_ok);

    hsp_send(&s, LAB_COMMAND, chip_init, sizeof chip_init);
    assert(s.hsp.phase == LAB_CHIP_INIT && lab_sdio_irq_pending(&s));
    hsp_expect(&s, STATUS_PAGE, init_event, sizeof init_event);
    hsp_send(&s, LAB_CONTROL, ack2, sizeof ack2); /* wrong cursor */
    hsp_expect(&s, STATUS_PAGE, init_event, sizeof init_event);
    hsp_send(&s, LAB_CONTROL, ack1, sizeof ack1);
    hsp_expect(&s, STATUS_PAGE, after_init, sizeof after_init);
    /* Cursor ACK removes the event, while a short read leaves the data queued.
     * Even the correct next command cannot replace the outstanding reply. */
    hsp_expect(&s, LAB_REPLY, chip_ok, sizeof chip_ok - 1);
    hsp_send(&s, LAB_COMMAND, services, sizeof services);
    assert(s.hsp.phase == LAB_CHIP_INIT && !lab_sdio_irq_pending(&s));
    hsp_expect(&s, LAB_REPLY, chip_ok, sizeof chip_ok);
    hsp_expect(&s, LAB_REPLY, zeros, sizeof chip_ok);
    hsp_send(&s, LAB_COMMAND, chip_init, sizeof chip_init);
    hsp_send(&s, LAB_COMMAND, ready, sizeof ready);
    assert(s.hsp.phase == LAB_CHIP_INIT && !lab_sdio_irq_pending(&s));

    hsp_send(&s, LAB_COMMAND, services, sizeof services);
    assert(s.hsp.phase == LAB_SERVICE_QUERY && lab_sdio_irq_pending(&s));
    hsp_expect(&s, STATUS_PAGE, query_event, sizeof query_event);
    assert(!lab_sdio_irq_pending(&s));
    hsp_send(&s, LAB_COMMAND, ready, sizeof ready);
    assert(s.hsp.phase == LAB_SERVICE_QUERY);
    /* Consume before ACK this time. Extra bus padding must contain no record. */
    memcpy(padded, no_services, sizeof no_services);
    hsp_expect(&s, LAB_REPLY, padded, sizeof padded);
    hsp_expect(&s, LAB_REPLY, zeros, sizeof no_services);
    hsp_send(&s, LAB_CONTROL, ack2, sizeof ack2);
    hsp_expect(&s, STATUS_PAGE, after_query, sizeof after_query);
    /* Host-ready is handled locally by the driver, never a card transition. */
    hsp_send(&s, LAB_COMMAND, ready, sizeof ready);
    assert(s.hsp.phase == LAB_SERVICE_QUERY && !lab_sdio_irq_pending(&s));
    hsp_send(&s, LAB_COMMAND, chip_init, sizeof chip_init);
    assert(s.hsp.phase == LAB_SERVICE_QUERY && cia(&s, 5) == 0);
    hsp_expect(&s, STATUS_PAGE, after_query, sizeof after_query);
    hsp_expect(&s, LAB_REPLY, zeros, sizeof no_services);
}

static void test_hsp_cancel(void)
{
    LabSdio s;
    const uint8_t zeros[256] = {0};
    uint8_t first;
    hsp_setup(&s);
    assert(response(&s, 52, WRITE | ADDR(4) | 3) == (CMD | 3));
    assert(response(&s, 53, WRITE | FN1 | ADDR(LAB_COMMAND) | sizeof chip_init) == TRN);
    assert(lab_sdio_write(&s, chip_init, 5) == 5);
    assert(response(&s, 52, WRITE | ADDR(6) | 1) == (TRN | 1));
    assert(!lab_sdio_write_ready(&s) && s.hsp.phase == LAB_IDLE);
    hsp_send(&s, LAB_COMMAND, chip_init, sizeof chip_init);
    assert(lab_sdio_irq_pending(&s));
    assert(response(&s, 53, FN1 | ADDR(STATUS_PAGE) | 256) == TRN);
    assert(lab_sdio_read(&s, &first, 1) == 1 && first == 1);
    assert(response(&s, 52, WRITE | ADDR(2)) == TRN); /* disable mid-status */
    assert(!lab_sdio_read_ready(&s) && !lab_sdio_irq_pending(&s));
    assert(cia(&s, 5) == 0 && cia(&s, 4) == 3 && s.hsp.phase == LAB_IDLE);
    assert(response(&s, 52, WRITE | ADDR(2) | 2) == (CMD | 2));
    hsp_expect(&s, STATUS_PAGE, zeros, sizeof zeros);
    hsp_expect(&s, LAB_REPLY, zeros, sizeof chip_ok);

    hsp_send(&s, LAB_COMMAND, chip_init, sizeof chip_init);
    assert(lab_sdio_irq_pending(&s));
    assert(response(&s, 53, FN1 | ADDR(LAB_REPLY) | sizeof chip_ok) == TRN);
    assert(lab_sdio_read(&s, &first, 1) == 1 && first == chip_ok[0]);
    assert(response(&s, 52, WRITE | ADDR(6) | 8) == (TRN | 8)); /* reset mid-reply */
    assert(!lab_sdio_read_ready(&s) && !lab_sdio_irq_pending(&s));
    enumerate(&s);
    assert(cia(&s, 4) == 0 && cia(&s, 5) == 0 && s.hsp.phase == LAB_IDLE);
    assert(response(&s, 52, WRITE | ADDR(2) | 2) == (CMD | 2));
    hsp_expect(&s, STATUS_PAGE, zeros, sizeof zeros);
    hsp_expect(&s, LAB_REPLY, zeros, sizeof chip_ok);
    hsp_send(&s, LAB_COMMAND, chip_init, sizeof chip_init);
    assert(cia(&s, 5) == 2 && !lab_sdio_irq_pending(&s));
}

/* Start with F1 disabled, check for stale state, then leave the advertised
 * service reply unread after advancing both status cursors. */
static void hsp_queue_services(LabSdio *s, uint8_t length)
{
    const uint8_t zeros[256] = {0};
    const uint8_t event[256] = {[0] = 2, [2] = 1, [16] = 0x10, LAB_REPLY, length};
    assert(cia(s, 3) == 0 && cia(s, 5) == 0 && !lab_sdio_irq_pending(s));
    assert(response(s, 52, WRITE | ADDR(2) | 2) == (CMD | 2));
    assert(response(s, 52, WRITE | ADDR(4) | 3) == (CMD | 3));
    hsp_expect(s, STATUS_PAGE, zeros, sizeof zeros);
    hsp_expect(s, LAB_REPLY, zeros, 16);
    hsp_send(s, LAB_COMMAND, chip_init, sizeof chip_init);
    hsp_expect(s, STATUS_PAGE, init_event, sizeof init_event);
    hsp_send(s, LAB_CONTROL, ack1, sizeof ack1);
    hsp_expect(s, LAB_REPLY, chip_ok, sizeof chip_ok);
    hsp_send(s, LAB_COMMAND, services, sizeof services);
    assert(lab_sdio_irq_pending(s));
    hsp_expect(s, STATUS_PAGE, event, sizeof event);
    assert(!lab_sdio_irq_pending(s));
    hsp_send(s, LAB_CONTROL, ack2, sizeof ack2);
}

static void test_hsp_class(void)
{
    LabSdio s;
    const uint8_t empty_padded[16] = {3, 0, 0x10, 0, 0x18};
    const uint8_t zeros[16] = {0};
    const uint8_t quiet[256] = {2, 0, 2};
    lab_sdio_bt_class_reset(&s);
    enumerate(&s);
    hsp_queue_services(&s, sizeof one_service);
    /* The first twelve bytes alone do not consume a sixteen-byte reply. */
    hsp_expect(&s, LAB_REPLY, no_services, sizeof no_services);
    hsp_expect(&s, LAB_REPLY, one_service, sizeof one_service);
    hsp_send(&s, LAB_COMMAND, ready, sizeof ready);
    hsp_send(&s, LAB_COMMAND, zeros, sizeof zeros); /* unrecognized request */
    hsp_send(&s, LAB_COMMAND, services, sizeof services);
    assert(s.hsp.phase == LAB_SERVICE_QUERY && !lab_sdio_irq_pending(&s));
    assert(cia(&s, 5) == 0);
    hsp_expect(&s, STATUS_PAGE, quiet, sizeof quiet);
    hsp_expect(&s, LAB_REPLY, zeros, sizeof zeros);

    /* Function disable and CCCR RES retain the selected model. RES must
     * discard the queued record, even if the host already acknowledged it. */
    assert(response(&s, 52, WRITE | ADDR(2)) == CMD);
    hsp_queue_services(&s, sizeof one_service);
    hsp_expect(&s, LAB_REPLY, one_service, sizeof one_service - 1);
    assert(response(&s, 52, WRITE | ADDR(6) | 8) == (CMD | 8));
    enumerate(&s);
    hsp_queue_services(&s, sizeof one_service);
    hsp_expect(&s, LAB_REPLY, one_service, sizeof one_service);

    /* Explicit model selection on the same instance clears the opt-in. */
    lab_sdio_hsp_reset(&s);
    enumerate(&s);
    hsp_queue_services(&s, sizeof no_services);
    hsp_expect(&s, LAB_REPLY, empty_padded, sizeof empty_padded);
    hsp_send(&s, LAB_COMMAND, class_start, sizeof class_start);
    assert(s.hsp.phase == LAB_SERVICE_QUERY && !lab_sdio_irq_pending(&s));
    hsp_expect(&s, STATUS_PAGE, quiet, sizeof quiet);
    hsp_expect(&s, LAB_REPLY, zeros, sizeof zeros);
    lab_sdio_bt_class_reset(&s);
    enumerate(&s);
    hsp_queue_services(&s, sizeof one_service);
    lab_sdio_reset(&s);
    enumerate(&s);
    assert(cia(&s, pointer(&s, 0) + 4) == 0);
    assert(response(&s, 52, WRITE | ADDR(2) | 2) == (CMD | 2));
    assert(response(&s, 52, WRITE | ADDR(4) | 3) == (CMD | 3));
    hsp_send(&s, LAB_COMMAND, chip_init, sizeof chip_init);
    hsp_send(&s, LAB_COMMAND, services, sizeof services);
    assert(!lab_sdio_irq_pending(&s) && cia(&s, 5) == 0);
    assert(response(&s, 53, FN1 | ADDR(STATUS_PAGE) | 256) == (CMD | RANGE));
    hsp_expect(&s, LAB_REPLY, zeros, sizeof zeros);
}

/* A complete payload and the matching cursor ACK are both required before
 * the next response can be posted or the class can enter its open phase. */
static void hsp_finish_class_event(LabSdio *s, uint8_t phase, uint8_t producer,
                                   const uint8_t *reply, uint8_t n, bool ack_first)
{
    const uint8_t consumer = (producer + 30u) % 31u;
    const uint8_t ack[] = {0, 0, producer, 0};
    const uint8_t stale[] = {0, 0, consumer, 0};
    uint8_t page[256] = {producer, 0, consumer};
    unsigned slot = 8 + 8 * consumer;
    page[slot] = 0x10;
    page[slot + 1] = LAB_REPLY;
    page[slot + 2] = n;
    assert(s->hsp.phase == phase && cia(s, 5) == 2 && lab_sdio_irq_pending(s));
    hsp_expect(s, STATUS_PAGE, page, sizeof page);
    if (ack_first) {
        hsp_send(s, LAB_CONTROL, ack, sizeof ack);
    }
    hsp_expect(s, LAB_REPLY, reply, n - 1);
    assert(s->hsp.phase == phase && cia(s, 5) == 0 && !lab_sdio_irq_pending(s));
    hsp_expect(s, LAB_REPLY, reply, n);
    if (!ack_first) {
        hsp_send(s, LAB_CONTROL, stale, sizeof stale);
        hsp_send(s, LAB_CONTROL, ack, sizeof ack - 1);
        assert(s->hsp.phase == phase && cia(s, 5) == 0 && !lab_sdio_irq_pending(s));
        hsp_send(s, LAB_CONTROL, ack, sizeof ack);
    }
}

static void test_hsp_start(void)
{
    LabSdio s;
    const uint8_t confirm[] = {3, 0, 0x10, 0, 0x23, 0, 1, 0};
    const uint8_t quiet[256] = {4, 0, 4};
    const uint8_t zeros[16] = {0};
    for (unsigned order = 0; order < 4; ++order) {
        lab_sdio_bt_class_reset(&s);
        enumerate(&s);
        hsp_queue_services(&s, sizeof one_service);
        hsp_send(&s, LAB_COMMAND, class_start, sizeof class_start); /* still queued */
        hsp_expect(&s, LAB_REPLY, one_service, sizeof one_service);
        hsp_send(&s, LAB_COMMAND, class_start, sizeof class_start - 1);
        assert(s.hsp.phase == LAB_SERVICE_QUERY && !lab_sdio_irq_pending(&s));

        hsp_send(&s, LAB_COMMAND, class_start, sizeof class_start);
        hsp_finish_class_event(&s, LAB_BT_REQUEST, 3, class_pending, sizeof class_pending, order & 1);
        hsp_finish_class_event(&s, LAB_BT_CONFIRM, 4, confirm, sizeof confirm, order & 2);
        assert(s.hsp.phase == LAB_BT_OPEN && !lab_sdio_irq_pending(&s));
        hsp_send(&s, LAB_COMMAND, class_start, sizeof class_start);
        assert(cia(&s, 5) == 0 && !lab_sdio_irq_pending(&s));
        hsp_expect(&s, STATUS_PAGE, quiet, sizeof quiet);
        hsp_expect(&s, LAB_REPLY, zeros, sizeof zeros);
    }
}

static void test_hsp_uart_lifecycle(void)
{
    LabSdio s;
    /* The 26-byte descriptor follows the tag. Check the unused tail too. */
    const uint8_t uart[34] = {3, 0, 0x10, 0, 0x23, 0, 1, 0, 2, 0x81, 2, 0};
    const uint8_t stop[] = {3, 0, 0, 2, 0x29, 0, 1, 0, 0, 0, 0, 0};
    const uint8_t stopped[] = {3, 0, 0x10, 0, 0x2e, 0, 1, 0};
    const uint8_t zeros[34] = {0};
    lab_sdio_bt_uart_reset(&s);
    for (unsigned pass = 0; pass < 2; ++pass) {
        if (pass) {
            /* RES must keep the transport selection across enumeration. */
            assert(response(&s, 52, WRITE | ADDR(6) | 8) == (CMD | 8));
        }
        enumerate(&s);
        hsp_queue_services(&s, sizeof one_service);
        hsp_expect(&s, LAB_REPLY, one_service, sizeof one_service);

        /* Restart without re-querying services. Cross the ring boundary
         * with a confirmation in the last slot and a stop in slot zero. */
        for (unsigned cycle = 0; cycle < 11; ++cycle) {
            unsigned next = 3 + 3 * cycle;
            bool ack_first = (pass + cycle) & 1;
            hsp_send(&s, LAB_COMMAND, stop, sizeof stop); /* not open yet */
            assert(s.hsp.phase == LAB_SERVICE_QUERY && !lab_sdio_irq_pending(&s));
            hsp_send(&s, LAB_COMMAND, class_start, sizeof class_start);
            hsp_finish_class_event(&s, LAB_BT_REQUEST, next % 31,
                                   class_pending, sizeof class_pending, ack_first);
            hsp_finish_class_event(&s, LAB_BT_CONFIRM, (next + 1) % 31,
                                   uart, sizeof uart, !ack_first);
            assert(s.hsp.phase == LAB_BT_OPEN && !lab_sdio_irq_pending(&s));
            hsp_send(&s, LAB_COMMAND, stop, sizeof stop - 1);
            assert(s.hsp.phase == LAB_BT_OPEN && cia(&s, 5) == 0);
            hsp_send(&s, LAB_COMMAND, stop, sizeof stop);
            hsp_send(&s, LAB_COMMAND, class_start, sizeof class_start); /* stop still queued */
            hsp_finish_class_event(&s, LAB_BT_STOP, (next + 2) % 31,
                                   stopped, sizeof stopped, ack_first);
            assert(s.hsp.phase == LAB_SERVICE_QUERY && !lab_sdio_irq_pending(&s));
            hsp_expect(&s, LAB_REPLY, zeros, sizeof zeros);
        }
    }
}

int main(void)
{
    test_boot();
    test_cis();
    test_bytes();
    test_blocks();
    test_abort_and_reset();
    test_primary();
    test_hsp_wake();
    test_hsp_interrupt();
    test_hsp_dialogue();
    test_hsp_cancel();
    test_hsp_class();
    test_hsp_start();
    test_hsp_uart_lifecycle();
    return 0;
}
