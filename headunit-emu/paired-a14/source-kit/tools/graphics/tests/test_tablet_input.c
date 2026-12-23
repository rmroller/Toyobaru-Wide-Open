/* Host-only tablet regression. No display, USB device, guest or radio.
 * From the project root, TMPDIR points to a new scratch directory.
 *   wayland-scanner server-header /usr/share/wayland-protocols/unstable/fullscreen-shell/fullscreen-shell-unstable-v1.xml "$TMPDIR/fullscreen-shell.h"
 *   gcc -std=c11 -Wall -Wextra -Werror -O2 -ffunction-sections -fdata-sections \
 *       -I"$TMPDIR" tools/graphics/tests/test_tablet_input.c -Wl,--gc-sections \
 *       -lwayland-server -o "$TMPDIR/test_tablet_input"
 *   "$TMPDIR/test_tablet_input"
 */
#define _GNU_SOURCE
#include <assert.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <sys/ioctl.h>
#include <time.h>
#include <unistd.h>

static int fake_ioctl(int, unsigned long, void *);
static int fake_close(int);
static int fake_clock(clockid_t, struct timespec *);
static int fake_marker(int, const char *, ...);
#define ioctl fake_ioctl
#define close fake_close
#include "../tablet_backend.c"
#undef close
#undef ioctl
#define dprintf fake_marker
#define clock_gettime fake_clock
#define main unused_compositor_main
#include "../mini_compositor.c"
#undef main
#undef clock_gettime
#undef dprintf

enum { TEST_FD = 8011 };
static unsigned char hid[6];
static int length = 6, error;
static unsigned polls, closes, timers, reports, presses, dispatches, flushes, releases[2];
static uint32_t now_ms, serial, events[96];
static unsigned event_count;
static int last_x, last_y;
static struct wl_resource *last_surface;
struct handle { void *data; int foreign; };
static struct handle screen, other, touch, new_touch, auxiliary;
#define RES(h) ((struct wl_resource *)(void *)&(h))

static int fake_ioctl(int fd, unsigned long op, void *data)
{
    struct usbdevfs_ctrltransfer *r = data;
    assert(fd == TEST_FD && op == USBDEVFS_CONTROL);
    assert(r->bRequestType == 0xa1 && r->bRequest == 1 && r->wValue == 0x100);
    assert(r->wIndex == 0 && r->wLength == 8 && r->timeout == 25);
    ++polls;
    memcpy(r->data, hid, sizeof hid);
    errno = error;
    return length;
}

static int fake_close(int fd)
{
    assert(fd == TEST_FD);
    ++closes;
    return 0;
}

static int fake_clock(clockid_t clock, struct timespec *ts)
{
    assert(clock == CLOCK_MONOTONIC);
    ts->tv_sec = now_ms / 1000;
    ts->tv_nsec = (long)(now_ms % 1000) * 1000000;
    return 0;
}

static int fake_marker(int fd, const char *format, ...)
{
    char line[96], expected[96], still[96], moved[96];
    assert(fd == STDOUT_FILENO);
    va_list ap;
    va_start(ap, format);
    int size = vsnprintf(line, sizeof line, format, ap);
    va_end(ap);
    assert(size > 0 && (size_t)size < sizeof line);
    snprintf(expected, sizeof expected, "GR86_TABLET_DISPATCH ms=%u\n", now_ms);
    snprintf(still, sizeof still, "GR86_TABLET_RELEASE ms=%u moved=0\n", now_ms);
    snprintf(moved, sizeof moved, "GR86_TABLET_RELEASE ms=%u moved=1\n", now_ms);
    if (!strcmp(line, expected)) ++dispatches;
    else if (!strcmp(line, still)) ++releases[0];
    else if (!strcmp(line, moved)) ++releases[1];
    else if (!strcmp(line, "GR86_TABLET_PRESS touch=1 surface=1\n")) ++presses;
    else if (!strcmp(line, "GR86_TABLET_REPORT=1\n")) ++reports;
    else assert(!strcmp(line, "GR86_TABLET_PRESS touch=1 surface=0\n") ||
                !strcmp(line, "GR86_TABLET_PRESS touch=0 surface=0\n"));
    return size;
}

struct wl_client *wl_resource_get_client(struct wl_resource *r)
{
    struct handle *h = (void *)r;
    return (struct wl_client *)(void *)(h->foreign ? &other : &screen);
}

void *wl_resource_get_user_data(struct wl_resource *r)
{
    return ((struct handle *)(void *)r)->data;
}

uint32_t wl_display_next_serial(struct wl_display *display)
{
    assert(display == server_display);
    return ++serial;
}

void wl_display_flush_clients(struct wl_display *display)
{
    assert(display == server_display);
    ++flushes;
}

int wl_event_source_timer_update(struct wl_event_source *s, int delay)
{
    assert(s == tablet_timer && delay == 16);
    ++timers;
    return 0;
}

void wl_resource_post_event(struct wl_resource *r, uint32_t op, ...)
{
    assert(r == touch_resource && event_count < sizeof events / sizeof events[0]);
    events[event_count++] = op;
    va_list ap;
    va_start(ap, op);
    if (op == WL_TOUCH_DOWN || op == WL_TOUCH_UP) assert(va_arg(ap, uint32_t) == serial);
    if (op == WL_TOUCH_DOWN || op == WL_TOUCH_UP || op == WL_TOUCH_MOTION) {
        assert(va_arg(ap, uint32_t) == now_ms);
        if (op == WL_TOUCH_DOWN) {
            last_surface = va_arg(ap, struct wl_resource *);
            assert(last_surface == presented_surface);
        }
        assert(va_arg(ap, int32_t) == 0);
        if (op != WL_TOUCH_UP) {
            last_x = wl_fixed_to_int(va_arg(ap, wl_fixed_t));
            last_y = wl_fixed_to_int(va_arg(ap, wl_fixed_t));
        }
    } else assert(op == WL_TOUCH_FRAME || op == WL_TOUCH_CANCEL);
    va_end(ap);
}

/* The fake surfaces only exercise null-buffer commits. */
int gr86_vga_ready(void) { assert(0); return 0; }
void gr86_vga_draw(const void *p, size_t stride, int w, int h)
{ (void)p; (void)stride; (void)w; (void)h; assert(0); }

static void sample(int x, int y, int left)
{
    hid[0] = left;
    hid[1] = x; hid[2] = x >> 8;
    hid[3] = y; hid[4] = y >> 8;
}

static void tick(int x, int y, int left)
{
    sample(x, y, left);
    now_ms += 16;
    unsigned before = timers;
    assert(!tablet_tick(NULL));
    assert(timers == before + (tablet_active ? 1u : 0u));
}

#define EXPECT(...) do { \
    const uint32_t wanted[] = {__VA_ARGS__}; \
    assert(event_count == sizeof wanted / sizeof wanted[0]); \
    assert(!memcmp(wanted, events, sizeof wanted)); \
    event_count = 0; \
} while (0)

static void calibration(void)
{
    for (int y = 0; y < 480; ++y) for (int x = 0; x < 800; ++x) {
        int px, py, edge;
        sample(x * 32767 / 800, y * 32767 / 480, 0);
        assert(gr86_tablet_poll(&px, &py, &edge) && !edge);
        assert(px <= x && px >= x - 1 && py <= y && py >= y - 2);
    }
    int x, y, edge;
    assert(unsetenv("GR86_QEMU_CROP_LEFT") == 0);
    sample(32767, 32767, 1);
    assert(gr86_tablet_poll(&x, &y, &edge) && edge && x == 1599 && y == 479);
    assert(gr86_tablet_poll(&x, &y, &edge) && !edge);
    sample(0, 0, 0);
    assert(gr86_tablet_poll(&x, &y, &edge) && !edge);
    assert(setenv("GR86_QEMU_CROP_LEFT", "1", 1) == 0);
}

static void lifecycle(void)
{
    tick(16465, 28671, 1);
    EXPECT(WL_TOUCH_DOWN, WL_TOUCH_FRAME);
    assert(last_x == 401 && last_y == 419 && flushes == 1);
    assert(reports == 1 && presses == 1 && dispatches == 1 && scanout_since_press);
    /* The headless probe releases on seeing the press marker. */
    tick(16465, 28671, 0);
    EXPECT(WL_TOUCH_UP, WL_TOUCH_FRAME);
    assert(serial == 2 && flushes == 2 && releases[0] == 1 && releases[1] == 0);

    scanout_since_press = 0;
    tick(0, 0, 1);
    EXPECT(WL_TOUCH_DOWN, WL_TOUCH_FRAME);
    assert(!last_x && !last_y && scanout_since_press);
    scanout_since_press = 0;
    for (int i = 0; i < 80; ++i) tick(0, 0, 1);
    length = 5;
    tick(100, 100, 0);
    length = -1;
    const int transient[] = {EINTR, EAGAIN, ETIMEDOUT, EIO};
    for (unsigned i = 0; i < sizeof transient / sizeof transient[0]; ++i) {
        error = transient[i];
        tick(100, 100, 0);
    }
    length = 6; error = 0;
    tick(32768, 0, 0);
    tick(0, 32768, 0);
    assert(!event_count && !scanout_since_press && flushes == 3);
    tick(4956, 22185, 1);
    EXPECT(WL_TOUCH_MOTION, WL_TOUCH_FRAME);
    assert(last_x == 120 && last_y == 324 && serial == 3);
    tick(4956, 22185, 1);
    tick(32767, 32767, 0);
    EXPECT(WL_TOUCH_MOTION, WL_TOUCH_UP, WL_TOUCH_FRAME);
    assert(last_x == 799 && last_y == 479 && serial == 4 && flushes == 5);
    tick(0, 0, 0);
    assert(!event_count && reports == 1 && presses == 2 && dispatches == 2);
    assert(releases[0] == 1 && releases[1] == 1);

    /* Moving back to the starting point is still a drag. */
    tick(0, 0, 1);
    tick(32767, 32767, 1);
    tick(0, 0, 1);
    tick(0, 0, 0);
    EXPECT(WL_TOUCH_DOWN, WL_TOUCH_FRAME, WL_TOUCH_MOTION, WL_TOUCH_FRAME,
           WL_TOUCH_MOTION, WL_TOUCH_FRAME, WL_TOUCH_UP, WL_TOUCH_FRAME);
    assert(releases[0] == 1 && releases[1] == 2);
}

static void focus_changes(void)
{
    input_surface(NULL);
    tick(0, 0, 1);
    input_surface(RES(screen));
    tick(100, 100, 1);
    tick(100, 100, 0);
    other.foreign = 1;
    input_surface(RES(other));
    tick(0, 0, 1);
    tick(0, 0, 0);
    assert(!event_count);
    other.foreign = 0;

    tick(0, 0, 1);
    input_surface(RES(screen));
    EXPECT(WL_TOUCH_DOWN, WL_TOUCH_FRAME, WL_TOUCH_CANCEL);
    assert(last_surface == RES(other));
    tick(100, 100, 1);
    tick(100, 100, 0);
    assert(!event_count);

    screen.data = calloc(1, sizeof(struct surface));
    assert(screen.data);
    tick(0, 0, 1);
    EXPECT(WL_TOUCH_DOWN, WL_TOUCH_FRAME);
    surface_commit(NULL, RES(screen));
    surface_attach(NULL, RES(screen), NULL, 0, 0);
    assert(!event_count);
    surface_commit(NULL, RES(screen));
    EXPECT(WL_TOUCH_CANCEL);
    assert(!presented_surface);
    tick(0, 0, 0);

    input_surface(RES(screen));
    tick(0, 0, 1);
    static unsigned aux = 1;
    auxiliary.data = &aux;
    assign_output(NULL, RES(auxiliary));
    EXPECT(WL_TOUCH_DOWN, WL_TOUCH_FRAME);
    assign_output(RES(screen), RES(auxiliary));
    EXPECT(WL_TOUCH_CANCEL);
    assert(!presented_surface);
    tick(0, 0, 0);

    assign_output(RES(screen), NULL);
    input_surface(RES(screen));
    tick(0, 0, 1);
    surface_free(RES(screen));
    screen.data = NULL;
    EXPECT(WL_TOUCH_DOWN, WL_TOUCH_FRAME, WL_TOUCH_CANCEL);
    input_surface(RES(other));
    tick(0, 0, 0);
    assert(!event_count);

    tick(0, 0, 1);
    touch_free(RES(touch));
    touch_resource = RES(new_touch);
    tick(32767, 32767, 1);
    tick(32767, 32767, 0);
    EXPECT(WL_TOUCH_DOWN, WL_TOUCH_FRAME);
    assert(!contact.touch);
}

int main(void)
{
    tablet_fd = TEST_FD;
    tablet_console = tablet_active = scanout_only = 1;
    server_display = (struct wl_display *)(void *)&screen;
    tablet_timer = (struct wl_event_source *)(void *)&auxiliary;
    touch_resource = RES(touch);
    input_surface(RES(screen));
    assert(setenv("GR86_QEMU_CROP_LEFT", "1", 1) == 0);
    calibration();
    lifecycle();
    focus_changes();
    tick(100, 100, 1);
    length = -1; error = ENODEV;
    tick(100, 100, 1);
    EXPECT(WL_TOUCH_DOWN, WL_TOUCH_FRAME, WL_TOUCH_CANCEL);
    assert(!tablet_active && tablet_fd == -1 && closes == 1 && !last_left);
    int x, y, edge;
    unsigned before = polls;
    assert(!gr86_tablet_poll(&x, &y, &edge) && polls == before);
    assert(presses == dispatches && reports == 1);
    assert(releases[0] == 1 && releases[1] == 2);
    puts("PASS: USB tablet calibration, press, hold, motion, release, cancel and recovery");
    return 0;
}
