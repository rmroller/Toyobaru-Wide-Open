/* Native x86-64 Linux test. Only the synthetic memfd below is readable.
 * Compile this translation unit on its own, without a production entry point. */
#define _GNU_SOURCE
#include <assert.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <unistd.h>

#ifdef NDEBUG
#error This test requires assertions
#endif

/* Absolute file positions derived independently from the WCCM block map in
 * analysis/graphics/a14-bt-service-registration.md. Do not use the observer's
 * offset expressions to construct the oracle. */
enum { FILE_BYTES = 27932880, FIRST = 0xa90460, LAST = 0xb5d464 };
struct field {
    off_t position;
    size_t width;
    uint32_t value;
};
static const struct field layout[] = {
    {FIRST,    4, 0xaaaaaaaa},
    {0xa90490, 2, 0x5101},     /* TEL */
    {0xa90492, 2, 0x6220},     /* AV */
    {0xa9f550, 4, 0x1738495a}, /* selection */
    {0xaa53d0, 4, 0x28394a5b}, /* module */
    {0xaa5928, 4, 0x394a5b6c}, /* detected */
    {0xaa5930, 4, 0x4a5b6c7d}, /* available */
    {0xac170d, 1, 0x35},       /* component */
    {0xac170e, 1, 0x46},       /* enabled */
    {0xac239c, 2, 0x7340},     /* internal */
    {0xac239e, 2, 0x8480},     /* active */
    {0xac23b0, 2, 0x9541},     /* boot */
    {0xac23b2, 2, 0xa681},     /* started */
    {0xac271a, 2, 0xb7c0},     /* requested */
    {LAST,     4, 0xaaaaaaaa},
};
/* Independent absolute offsets. No adjacent field or whole-row read is valid. */
enum { CMA_NOW=0xa90484, BTMC_NOW=0xac1672, COMPONENT=0xac170d, ENABLED=0xac170e };
static const struct field reg_layout[] = {
    {FIRST, 4, 0xaaaaaaaa},
    {COMPONENT, 1, 1}, {ENABLED, 1, 1},
    {CMA_NOW, 2, 0xa5}, {BTMC_NOW, 2, 7},
    {0xaa53d4, 1, 1}, {0xaa53f4, 1, 0}, {0xaa5414, 1, 0},
    {0xaa5434, 1, 0}, {0xaa5454, 1, 1},
    {0xaa55b4, 1, 1}, {0xaa55d4, 1, 0}, {0xaa55f4, 1, 1},
    {0xaa5614, 1, 1}, {0xaa5634, 1, 0},
    {LAST, 4, 0xaaaaaaaa},
};
enum { COUNT = sizeof(layout) / sizeof(layout[0]),
       REG_COUNT = sizeof(reg_layout) / sizeof(reg_layout[0]) };
static int memory_fd = -1;
static unsigned visits[COUNT], reg_visits[REG_COUNT];
static int registration_only, rotate_rows, change_phase;
static off_t short_at = -1, invalidate = -1;

static void put(off_t position, size_t width, uint32_t value) {
    unsigned char bytes[4];
    for (size_t i = 0; i < sizeof(bytes); ++i)
        bytes[i] = (unsigned char)(value >> (8 * i));
    assert(width <= sizeof(bytes));
    assert(pwrite(memory_fd, bytes, width, position) == (ssize_t)width);
}

static ssize_t synthetic_read(int fd, void *buf, size_t length, off_t offset) {
    assert(fd == memory_fd && fd >= 0);
    const struct field *allowed = registration_only ? reg_layout : layout;
    size_t count = registration_only ? REG_COUNT : COUNT;
    size_t i = 0;
    while (i < count && allowed[i].position != offset) ++i;
    assert(i < count && length == allowed[i].width);
    if (registration_only) ++reg_visits[i];
    else ++visits[i];
    if (offset == short_at)
        return pread(fd, buf, length - 1, offset);
    ssize_t result = pread(fd, buf, length, offset);
    if (invalidate != -1 && offset != FIRST && offset != LAST) {
        /* Damage the memfd after the first guard check, before the second. */
        put(invalidate, 4, 0);
        invalidate = -1;
    }
    if (offset == 0xaa5634 && rotate_rows) {
        put(0xaa53d4, 1, 0);
        put(0xaa53f4, 1, 1);
        rotate_rows = 0;
    }
    if (offset == 0xaa5634 && change_phase) {
        put(CMA_NOW, 2, 0xa8);
        change_phase = 0;
    }
    return result;
}

/* The production entry point is never called. Refuse any path-based open in
 * this test build, even if a future change adds one inside a sampling helper. */
#define open(...) (abort(), -1)
#define pread synthetic_read
#define main unused_observer_main
#include "telephone-profile.c"
#undef main
#undef pread
#undef open

static void verify_layout(void) {
    struct snapshot s = {0};
    assert(ftruncate(memory_fd, FILE_BYTES) == 0);
    assert(!sample(memory_fd, &s));  /* Equal, all-zero guards are invalid. */
    for (size_t i = 0; i < COUNT; ++i)
        put(layout[i].position, layout[i].width, layout[i].value);
    memset(visits, 0, sizeof(visits));
    assert(sample(memory_fd, &s));
    for (size_t i = 0; i < COUNT; ++i)
        assert(visits[i] == (i == 0 || i == COUNT - 1 ? 2u : 1u));
    assert(s.tel == 0x5101 && s.av == 0x6220);
    assert(s.selection == 0x1738495a && s.module == 0x28394a5b);
    assert(s.detected == 0x394a5b6c && s.available == 0x4a5b6c7d);
    assert(s.component == 0x35 && s.enabled == 0x46);
    assert(s.internal == 0x7340 && s.active == 0x8480);
    assert(s.boot == 0x9541 && s.started == 0xa681 && s.requested == 0xb7c0);
    assert(mask(s.tel) == 100 && mask(s.internal) == 10 && mask(s.active) == 1);
    assert(mask(s.boot) == 110 && mask(s.started) == 101 && mask(s.requested) == 11);
}

static void check_line(const struct registration *reg, const char *expected) {
    char bytes[128] = {0};
    FILE *stream = fmemopen(bytes, sizeof(bytes), "w");
    assert(stream);
    report_registration(stream, 43, reg);
    assert(fclose(stream) == 0);
    assert(strcmp(bytes, expected) == 0);
}

static void verify_registration(void) {
    struct registration r;
    registration_only = 1;
    for (size_t i = 0; i < REG_COUNT; ++i)
        put(reg_layout[i].position, reg_layout[i].width, reg_layout[i].value);
    assert(stable_registration(memory_fd, &r));
    for (size_t i = 0; i < REG_COUNT; ++i)
        assert(reg_visits[i] == (i == 0 || i == REG_COUNT - 1 ? 4u : 2u));
    check_line(&r, "GR86_TEL_REG t=43 status=ok list1=2 list4=3 cma=a5 btmc=sdp\n");
    check_line(NULL, "GR86_TEL_REG t=43 status=unknown\n");

    /* Membership changes with unchanged totals and transitions both invalidate. */
    rotate_rows = 1;
    assert(!stable_registration(memory_fd, &r) && !rotate_rows);
    change_phase = 1;
    assert(!stable_registration(memory_fd, &r) && !change_phase);
    assert(stable_registration(memory_fd, &r));
    check_line(&r, "GR86_TEL_REG t=43 status=ok list1=2 list4=3 cma=a8 btmc=sdp\n");
    for (size_t i = 0; i < REG_COUNT; ++i) {
        short_at = reg_layout[i].position;
        assert(!stable_registration(memory_fd, &r));
    }
    short_at = -1;
    invalidate = LAST;
    assert(!stable_registration(memory_fd, &r) && invalidate == -1);
    put(LAST, 4, 0xaaaaaaaa);
    for (size_t i = 0; i < REG_COUNT; ++i) {
        const struct field *f = &reg_layout[i];
        if (f->width != 1) continue;
        put(f->position, 1, 2);
        assert(!stable_registration(memory_fd, &r));
        if (f->position == COMPONENT || f->position == ENABLED) {
            put(f->position, 1, 0);
            assert(!stable_registration(memory_fd, &r));
        }
        put(f->position, 1, 1);
    }
    put(CMA_NOW, 2, 0xab);
    put(BTMC_NOW, 2, 5);
    assert(stable_registration(memory_fd, &r));
    check_line(&r, "GR86_TEL_REG t=43 status=ok list1=5 list4=5 cma=ab btmc=wait\n");
    put(CMA_NOW, 2, 0x1ab);
    assert(!stable_registration(memory_fd, &r));
    put(CMA_NOW, 2, 0);
    for (size_t i = 0; i < REG_COUNT; ++i)
        if (reg_layout[i].width == 1 && reg_layout[i].position < COMPONENT)
            put(reg_layout[i].position, 1, 0);
    const unsigned unready[] = {0, 1, 0x25, 0x107};
    for (size_t i = 0; i < sizeof(unready)/sizeof(unready[0]); ++i) {
        put(BTMC_NOW, 2, unready[i]);
        assert(!stable_registration(memory_fd, &r));
    }
    put(BTMC_NOW, 2, 2);
    assert(stable_registration(memory_fd, &r));
    check_line(&r, "GR86_TEL_REG t=43 status=ok list1=0 list4=0 cma=other btmc=other\n");
    assert(!strcmp(cma_phase(0xa0), "reg") && !strcmp(cma_phase(0xaa), "reg"));
    assert(!strcmp(cma_phase(0xa4), "a4") && !strcmp(cma_phase(0xa6), "a6"));
    assert(!strcmp(cma_phase(0x9f), "other") && !strcmp(cma_phase(0xac), "other"));
    assert(!strcmp(btmc_phase(3), "reg") && !strcmp(btmc_phase(4), "reg"));
    assert(!strcmp(btmc_phase(6), "connect") && !strcmp(btmc_phase(8), "finish"));
    assert(!strcmp(btmc_phase(9), "cancel") && !strcmp(btmc_phase(10), "other"));
    registration_only = 0;
}

static void verify_rejections(void) {
    struct snapshot s = {0};
    const off_t guards[] = {FIRST, LAST};
    for (size_t i = 0; i < 2; ++i) {
        put(guards[i], 4, 0xaaaaaaab);
        assert(!sample(memory_fd, &s));
        put(guards[i], 4, 0xaaaaaaaa);
        invalidate = guards[i];
        assert(!sample(memory_fd, &s));
        assert(invalidate == -1);
        put(guards[i], 4, 0xaaaaaaaa);
        assert(sample(memory_fd, &s));
    }
    for (size_t i = 0; i < COUNT; ++i) {
        short_at = layout[i].position;
        assert(!sample(memory_fd, &s));
    }
    short_at = -1;
    assert(sample(memory_fd, &s));
    /* Both guards and every scalar still exist at the first three sizes. */
    const off_t invalid_sizes[] = {FILE_BYTES + 1, FILE_BYTES - 1, LAST + 4, LAST + 3, 0};
    for (size_t i = 0; i < sizeof(invalid_sizes) / sizeof(invalid_sizes[0]); ++i) {
        assert(ftruncate(memory_fd, invalid_sizes[i]) == 0);
        assert(!sample(memory_fd, &s));
    }
}

static void verify_projection(void) {
    /* HFP, SPP, iAP order. The other thirteen bits must never affect output. */
    const unsigned expected[8] = {0, 100, 10, 110, 1, 101, 11, 111};
    for (unsigned value = 0; value <= UINT16_MAX; ++value) {
        unsigned index = value % 2 + 2 * ((value / 64) % 4);
        assert(mask((uint16_t)value) == expected[index]);
        assert(flag(value) == (value < 2 ? (char)('0' + value) : '?'));
    }
    assert(flag(0x10000) == '?' && flag(0x10001) == '?' && flag(UINT32_MAX) == '?');
}

int main(void) {
    assert(isolated_run((char[]){"console=x gr86.bench_compare=1 root=/dev/vda\n"}));
    assert(isolated_run((char[]){"gr86.controller_fixture=1\n"}));
    assert(!isolated_run((char[]){"gr86.bench_compare=10 xgr86.bench_compare=1\n"}));
    assert(!isolated_run((char[]){"console=x root=/dev/vda\n"}));
    memory_fd = memfd_create("telephone-profile-synthetic", MFD_CLOEXEC);
    assert(memory_fd >= 0);
    verify_layout();
    verify_registration();
    verify_rejections();
    verify_projection();
    assert(close(memory_fd) == 0);
    puts("telephone profile synthetic checks passed");
    return 0;
}
