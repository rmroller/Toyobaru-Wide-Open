/* Ubuntu x86-64, from the project root:
 *   export TMPDIR="$PWD/tmp/home-display-review/vga-test"
 *   mkdir -p "$TMPDIR"
 *   gcc -std=gnu11 -Wall -Wextra -Werror -O2 tools/graphics/tests/test_vga_backend.c \
 *       -o "$TMPDIR/test_vga_backend" && "$TMPDIR/test_vga_backend"
 *
 * Compile this file alone. Include the real implementation below, redirecting
 * all discovery, mount and BAR operations to in-memory fixtures. No devices,
 * files, virtual machines or graphics libraries are needed at run time.
 */
#define _GNU_SOURCE
#include "../vga_backend.h"
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <time.h>
#include <unistd.h>

#define CHECK(c) do { if (!(c)) { \
    fprintf(stderr, "%s:%d: %s\n", __FILE__, __LINE__, #c); exit(1); \
} } while (0)

enum { W = 1600, H = 480, BGA = 0x500 / 2, YOFF = 9, GUARD = 16,
       CONTROL = 41, WC = 42, PLAIN = 43 };
#define TEST_PCI "0000:00:01.0"
#define TEST_PATH "/sys/bus/pci/devices/" TEST_PCI "/"
#define UNTOUCHED 0xccccccccu

static struct {
    int width, opened, control_mapped, pixel_fd, listed;
    size_t words, mapped;
    off_t reported_length;
    unsigned wc_limit, plain_limit, wc_attempts, plain_attempts;
    uint16_t control[4096 / 2];
    uint32_t *allocation, *pixels;
    unsigned reject_offset, rejected, reject_frame;
} sim;
static struct dirent device = { .d_name = TEST_PCI };

static char *fake_getenv(const char *key)
{
    if (!strcmp(key, "GR86_QEMU_CROP_LEFT")) return sim.width == W / 2 ? "1" : NULL;
    CHECK(!strcmp(key, "GR86_QEMU_TABLET_INPUT"));
    return NULL;
}

static DIR *fake_opendir(const char *path)
{
    CHECK(!strcmp(path, "/sys/bus/pci/devices"));
    sim.listed = 0;
    return (DIR *)(void *)&device;
}

static struct dirent *fake_readdir(DIR *dir)
{
    CHECK(dir == (DIR *)(void *)&device);
    return sim.listed++ ? NULL : &device;
}

static FILE *fake_fopen(const char *path, const char *mode)
{
    static char vendor[] = "0x1234\n", model[] = "0x1111\n";
    CHECK(!strcmp(mode, "r"));
    CHECK(!strcmp(path, TEST_PATH "vendor") || !strcmp(path, TEST_PATH "device"));
    return fmemopen(!strcmp(path, TEST_PATH "vendor") ? vendor : model,
                    sizeof vendor - 1, "r");
}

static int fake_open(const char *path, int flags)
{
    CHECK(flags == (O_RDWR | O_SYNC));
    ++sim.opened;
    if (!strcmp(path, TEST_PATH "resource2")) return CONTROL;
    if (!strcmp(path, TEST_PATH "resource0_wc")) return WC;
    CHECK(!strcmp(path, TEST_PATH "resource0"));
    return PLAIN;
}

static int fake_close(int fd)
{
    CHECK(fd >= CONTROL && fd <= PLAIN && sim.opened > 0);
    --sim.opened;
    return 0;
}

static off_t fake_lseek(int fd, off_t offset, int whence)
{
    CHECK((fd == WC || fd == PLAIN) && offset == 0 && whence == SEEK_END);
    return sim.reported_length;
}

static void *fake_mmap(void *addr, size_t len, int prot, int flags, int fd, off_t offset)
{
    CHECK(!addr && !offset && prot == (PROT_READ | PROT_WRITE) && flags == MAP_SHARED);
    if (fd == CONTROL) {
        CHECK(!sim.control_mapped && len == sizeof sim.control);
        sim.control_mapped = 1;
        return sim.control;
    }
    CHECK((fd == WC || fd == PLAIN) && !sim.allocation);
    CHECK(len && len % (sim.words * 4) == 0);
    CHECK(sim.reported_length <= 0 || len <= (size_t)sim.reported_length);
    if (fd == WC) ++sim.wc_attempts;
    else ++sim.plain_attempts;
    if (len > sim.words * 4 * (fd == WC ? sim.wc_limit : sim.plain_limit)) {
        errno = ENOMEM;
        return MAP_FAILED;
    }
    sim.allocation = malloc(len + GUARD * 8);
    CHECK(sim.allocation);
    memset(sim.allocation, 0xcc, len + GUARD * 8);
    sim.mapped = len;
    sim.pixel_fd = fd;
    sim.pixels = sim.allocation + GUARD;
    return sim.pixels;
}

static int fake_munmap(void *addr, size_t len)
{
    if (addr == sim.control) {
        CHECK(sim.control_mapped && len == sizeof sim.control);
        sim.control_mapped = 0;
    } else {
        CHECK(sim.allocation && addr == sim.pixels && len == sim.mapped);
        for (unsigned i = 0; i < GUARD; ++i) {
            CHECK(sim.allocation[i] == UNTOUCHED);
            CHECK(sim.pixels[len / 4 + i] == UNTOUCHED);
        }
        free(sim.allocation);
        sim.allocation = sim.pixels = NULL;
    }
    return 0;
}

static uint32_t pixel(unsigned frame, int x, int y)
{
    return (frame << 24) | ((unsigned)y << 12) | (unsigned)x;
}

/* An ordinary array echoes a volatile store. For one selected flip, simulate
 * a device that clamps Y before the driver's immediate readback. The hook
 * below runs before branch conditions in the included source only. It has
 * no effect until the selected offset was written. No thread or race is used.
 */
static void simulate_readback(void)
{
    if (!sim.reject_offset || sim.control[BGA + YOFF] != sim.reject_offset) return;
    uint32_t *page = sim.pixels + (size_t)sim.reject_offset * sim.width;
    CHECK(page[0] == pixel(sim.reject_frame, 0, 0));
    CHECK(page[sim.words - 1] == pixel(sim.reject_frame, sim.width - 1, H - 1));
    sim.control[BGA + YOFF] = 0;
    sim.reject_offset = 0;
    ++sim.rejected;
}

#define getenv fake_getenv
#define mount(...) 0
#define opendir fake_opendir
#define readdir fake_readdir
#define closedir(dir) ((void)(dir))
#define fopen fake_fopen
#define open fake_open
#define close fake_close
#define lseek fake_lseek
#define mmap fake_mmap
#define munmap fake_munmap
#define if(...) if ((simulate_readback(), (__VA_ARGS__)))
#include "../vga_backend.c"
#undef if
#undef munmap
#undef mmap
#undef lseek
#undef close
#undef open
#undef fopen
#undef closedir
#undef readdir
#undef opendir
#undef mount
#undef getenv

static void configure(int width, int slots, int rows)
{
    CHECK(!gr86_vga_ready() && !sim.opened && !sim.control_mapped && !sim.allocation);
    memset(&sim, 0, sizeof sim);
    sim.width = width;
    sim.words = (size_t)width * H;
    sim.reported_length = (off_t)slots * (off_t)sim.words * 4;
    sim.wc_limit = sim.plain_limit = 3;
    sim.control[BGA] = 0xb0c5;
    sim.control[BGA + 6] = width;
    sim.control[BGA + 7] = rows;
}

static void start(unsigned expected_pages)
{
    CHECK(gr86_vga_open() == 0 && gr86_vga_ready() && !sim.opened);
    CHECK(gr86_vga_open() == -1);
    CHECK(sim.control[BGA + 1] == sim.width && sim.control[BGA + 2] == H);
    CHECK(sim.control[BGA + 3] == 32 && sim.control[BGA + 4] == 0x41);
    CHECK(pages == expected_pages && !front_page && !draws);
    CHECK(framebuffer == sim.pixels && mapped_bytes == sim.mapped);
}

static void finish(void)
{
    gr86_vga_close();
    gr86_vga_close();
    CHECK(!gr86_vga_ready() && !sim.opened && !sim.control_mapped && !sim.allocation);
}

static void draw_frame(unsigned frame, size_t padding)
{
    const size_t stride = W * 4 + padding;
    const size_t len = (H - 1) * stride + W * 4;
    unsigned char *input = malloc(len);
    CHECK(input);
    memset(input, 0xee, len);
    for (int y = 0; y < H; ++y) for (int x = 0; x < W; ++x) {
        uint32_t value = pixel(frame, x, y);
        memcpy(input + y * stride + x * 4, &value, sizeof value);
    }
    gr86_vga_draw(input, stride, W, H);
    free(input);
}

/* Frame zero denotes an untouched page. Optional cursor coordinates refer
 * to this page, so an old cursor cannot be mistaken for new source pixels. */
static void check_page(unsigned page, unsigned frame, int cx, int cy)
{
    CHECK((page + 1) * sim.words * 4 <= sim.mapped);
    const uint32_t *base = sim.pixels + page * sim.words;
    for (int y = 0; y < H; ++y) for (int x = 0; x < sim.width; ++x) {
        uint32_t value = frame ? pixel(frame, x, y) : UNTOUCHED;
        if ((x == cx && abs(y - cy) <= 7) || (y == cy && abs(x - cx) <= 7))
            value = 0x00ffffff;
        CHECK(base[y * sim.width + x] == value);
    }
}

static void rotation(unsigned count)
{
    unsigned contents[3] = {0};
    start(count);
    CHECK(sim.mapped <= 3 * sim.words * 4);
    for (unsigned frame = 1; frame <= count + 1; ++frame) {
        unsigned visible = frame % count;
        draw_frame(frame, frame % 2 ? 19 : 0);
        CHECK(front_page == visible && draws == frame);
        CHECK(sim.control[BGA + YOFF] == visible * H);
        CHECK(framebuffer == sim.pixels + sim.words * visible);
        contents[visible] = frame;
        for (unsigned p = 0; p < sim.mapped / (4 * sim.words); ++p)
            check_page(p, contents[p], -1, -1);
    }
    finish();
}

static void invalid_frames(void)
{
    configure(W / 2, 3, 3 * H);
    start(3);
    draw_frame(1, 0);
    uint32_t sample = 0;
    gr86_vga_draw(NULL, W * 4, W, H);
    gr86_vga_draw(&sample, W * 4, W / 2, H);
    gr86_vga_draw(&sample, W * 4, W + 1, H);
    gr86_vga_draw(&sample, W * 4, W, H - 1);
    gr86_vga_draw(&sample, W * 4, W, H + 1);
    gr86_vga_draw(&sample, W * 4 - 1, W, H);
    gr86_vga_draw(&sample, 0, W, H);
    CHECK(draws == 1 && front_page == 1 && sim.control[BGA + YOFF] == H);
    check_page(0, 0, -1, -1);
    check_page(1, 1, -1, -1);
    check_page(2, 0, -1, -1);
    finish();
    gr86_vga_draw(&sample, W * 4, W, H);
    CHECK(!draws && !gr86_vga_ready());
}

static void rejected_flip(int width)
{
    configure(width, 3, 3 * H);
    start(3);
    draw_frame(1, 0);
    gr86_vga_pointer(100, 100);
    sim.reject_offset = 2 * H;
    sim.reject_frame = 2;
    draw_frame(2, 23);
    CHECK(sim.rejected == 1 && pages == 1 && front_page == 0);
    CHECK(framebuffer == sim.pixels && sim.control[BGA + YOFF] == 0);
    check_page(0, 2, 100, 100);
    check_page(1, 1, 100, 100);
    check_page(2, 2, 100, 100);
    gr86_vga_pointer(-1, H);
    check_page(0, 2, 0, H - 1);
    draw_frame(3, 7);
    CHECK(sim.control[BGA + YOFF] == 0 && draws == 3 && front_page == 0);
    check_page(0, 3, 0, H - 1);
    check_page(1, 1, 100, 100);
    check_page(2, 2, 100, 100);
    finish();
}

/* A stale nonzero offset must be reset before the first frame. */
static void initial_offset(void)
{
    configure(W, 3, 3 * H);
    sim.control[BGA + YOFF] = H;
    sim.control[BGA + 8] = 4;
    start(3);
    CHECK(sim.control[BGA + YOFF] == 0 && sim.control[BGA + 8] == 0);
    draw_frame(1, 11);
    CHECK(front_page == 1 && framebuffer == sim.pixels + sim.words);
    CHECK(sim.control[BGA + YOFF] == H);
    check_page(0, 0, -1, -1);
    check_page(1, 1, -1, -1);
    check_page(2, 0, -1, -1);
    finish();
}

int main(void)
{
    for (int width = W; width >= W / 2; width /= 2) {
        configure(width, 4, 4 * H);
        rotation(3);
        configure(width, 3, 3 * H - 1);
        rotation(2);
        configure(width, 3, 3 * H);
        --sim.control[BGA + 6];
        CHECK(gr86_vga_open() == -1);
        finish();
        configure(width, 3, H - 1);
        CHECK(gr86_vga_open() == -1);
        finish();
        rejected_flip(width);
    }
    configure(W, 3, 3 * H);
    --sim.reported_length;
    rotation(2);
    CHECK(sim.mapped == sim.words * 8);
    configure(W, 3, 3 * H);
    sim.wc_limit = 2;
    rotation(2);
    CHECK(sim.pixel_fd == WC && sim.wc_attempts == 2 && !sim.plain_attempts);
    configure(W, 3, 3 * H);
    sim.wc_limit = 0;
    sim.plain_limit = 1;
    rotation(1);
    CHECK(sim.pixel_fd == PLAIN && sim.wc_attempts == 3 && sim.plain_attempts == 3);
    configure(W, 3, 3 * H);
    sim.reported_length = -1;
    rotation(1);
    CHECK(sim.mapped == sim.words * 4);
    configure(W, 1, H);
    --sim.reported_length;
    CHECK(gr86_vga_open() == -1 && !sim.wc_attempts && !sim.plain_attempts);
    finish();
    configure(W, 3, 3 * H);
    sim.control[BGA] = 0xb0c6;
    CHECK(gr86_vga_open() == -1);
    finish();
    initial_offset();
    invalid_frames();
    puts("PASS: VGA page rotation, stride, crop, padding, fallback and invalid sizes");
    return 0;
}
