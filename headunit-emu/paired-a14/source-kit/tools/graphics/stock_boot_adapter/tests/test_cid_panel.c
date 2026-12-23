/* Offline Linux fixture. No loader interposition, QEMU, serial or file I/O.
 * cc -std=c11 -O2 -Wall -Wextra -Werror -pthread \
 *    tools/graphics/stock_boot_adapter/tests/test_cid_panel.c -o "$TMPDIR/cid-test"
 */
#define _GNU_SOURCE
#include <assert.h>
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>

#ifdef NDEBUG
#error This fixture uses assertions
#endif

static unsigned char image[0x2140e0 + 101];
static unsigned char *const buf = image + 0x2140e0;
static void *caller = image + 0x887c;
static const char *exe = "/usr/bin/ButtonPublisherForFHI";
static int lookup_ok = 1, forwards, connected, opens, closes, blocking, configured;
static int read_intr, write_intr, fail_at, expected_output;
static const char *incoming;
static char emitted[32];
static int count;
static int positions, interrupted;

static int fake_sleep(const struct timespec *duration, struct timespec *remaining)
{
    assert(!duration->tv_sec && duration->tv_nsec > 0 && duration->tv_nsec < 500000000);
    if (!interrupted) {
        interrupted = 1;
        remaining->tv_sec = 0;
        remaining->tv_nsec = 1000000;
        errno = EINTR;
        return -1;
    }
    if (!positions) assert(duration->tv_nsec == 1000000);
    ++positions;
    return 0;
}

static int fake_dladdr(void *pc, Dl_info *i)
{
    assert(pc == caller);
    errno = EBUSY;
    i->dli_fbase = image;
    i->dli_fname = exe;
    return lookup_ok;
}

static int pass_fd, pass_cmd, *pass_info;
static void *pass_data;
static size_t pass_n;
static int real_devctl(int fd, int cmd, void *data, size_t n, int *info)
{
    assert(fd == pass_fd && cmd == pass_cmd && data == pass_data);
    assert(n == pass_n && info == pass_info && errno == EDOM);
    ++forwards;
    errno = ERANGE;
    return ENOTTY;
}

static void *fake_dlsym(void *handle, const char *name)
{
    assert(handle == RTLD_NEXT && strcmp(name, "devctl") == 0);
    return (void *)real_devctl;
}

static int fake_open(const char *name, int flags)
{
    assert(!connected && !strcmp(name, "/dev/ser8"));
    assert(flags == (O_RDWR | O_NOCTTY | O_CLOEXEC | O_NONBLOCK));
    ++opens;
    if (fail_at == 1) {
        errno = ENOENT;
        return -1;
    }
    blocking = configured = 0;
    connected = 1;
    return 7;
}

static int fake_close(int fd)
{
    assert(fd == 7 && connected);
    connected = 0;
    ++closes;
    errno = EBADF; /* The adapter must preserve the preceding error. */
    return 0;
}

static int fake_get(int fd, struct termios *t)
{
    assert(fd == 7 && connected);
    if (fail_at == 2) {
        errno = ENOTTY;
        return -1;
    }
    memset(t, 0, sizeof(*t));
    t->c_lflag = ECHO | ICANON;
    t->c_iflag = IXON | ICRNL;
    t->c_oflag = OPOST;
    t->c_cflag = CSTOPB | PARENB | CRTSCTS;
    return 0;
}

static int fake_set(int fd, int op, const struct termios *t)
{
    assert(fd == 7 && connected && op == TCSANOW);
    assert(!t->c_iflag && !t->c_oflag && !t->c_lflag);
    assert((t->c_cflag & (CSIZE | CREAD | CLOCAL)) == (CS8 | CREAD | CLOCAL));
    assert(!(t->c_cflag & (CSTOPB | PARENB | CRTSCTS)));
    assert(t->c_cc[VMIN] == 1 && !t->c_cc[VTIME]);
    assert(cfgetispeed(t) == B115200 && cfgetospeed(t) == B115200);
    if (fail_at == 3) {
        errno = EINVAL;
        return -1;
    }
    configured = 1;
    return 0;
}

static int fake_fcntl(int fd, int cmd, ...)
{
    assert(fd == 7 && connected && configured);
    if (cmd == F_GETFL)
        return O_RDWR | O_NONBLOCK;
    assert(cmd == F_SETFL);
    __builtin_va_list args;
    __builtin_va_start(args, cmd);
    assert(__builtin_va_arg(args, int) == O_RDWR);
    __builtin_va_end(args);
    if (fail_at == 4) {
        errno = EACCES;
        return -1;
    }
    blocking = 1;
    return 0;
}

static ssize_t fake_write(int fd, const void *src, size_t n)
{
    assert(fd == 7 && connected && configured && blocking && n == 1);
    if (write_intr) {
        write_intr = 0;
        errno = EINTR;
        return -1;
    }
    if (fail_at == 5)
        return 0;
    if (fail_at == 6) {
        errno = EPIPE;
        return -1;
    }
    assert(count + 1 < (int)sizeof(emitted));
    emitted[count++] = *(const char *)src;
    return 1;
}

static ssize_t fake_read(int fd, void *dest, size_t n)
{
    assert(fd == 7 && connected && configured && blocking && n == 1);
    assert(count == expected_output); /* acknowledgement precedes blocking */
    if (read_intr) {
        read_intr = 0;
        errno = EINTR;
        return -1;
    }
    if (fail_at == 7) {
        errno = ENXIO;
        return -1;
    }
    if (!incoming || !*incoming)
        return 0;
    *(unsigned char *)dest = (unsigned char)*incoming++;
    return 1;
}

#define GR86_CID_FIXTURE 1
#define __builtin_return_address(n) (caller)
#define devctl panel_call
#define dladdr fake_dladdr
#define dlsym fake_dlsym
#define open fake_open
#define close fake_close
#define tcgetattr fake_get
#define tcsetattr fake_set
#define fcntl fake_fcntl
#define write fake_write
#define read fake_read
#define nanosleep fake_sleep
#include "../cid_panel.c"

static void pass(int fd, int cmd, void *data, size_t n, int *info)
{
    int forwarded = forwards, was_open = opens, written = count;
    pass_fd = fd;
    pass_cmd = cmd;
    pass_data = data;
    pass_n = n;
    pass_info = info;
    errno = EDOM;
    assert(panel_call(fd, cmd, data, n, info) == ENOTTY && errno == ERANGE);
    assert(forwards == forwarded + 1 && opens == was_open && count == written);
}

static int recv_result(void)
{
    errno = EDOM;
    int rc = panel_call(8, 0x40080584, buf, 100, NULL);
    assert(errno == EDOM);
    return rc;
}

static void frame(unsigned switches)
{
    uint32_t size = 0;
    memcpy(&size, buf, 4);
    assert(size == 35);
    const unsigned char *p = buf + 4;
    assert(p[0] == 0x81 && p[1] == 35 && p[2] == 1 && p[13] == 2);
    assert(p[24] == 3 && p[26] == 4 && p[28] == 5 && p[31] == 13);
    assert((p[29] | ((unsigned)p[30] << 8)) == switches);
    for (unsigned i = 0; i < 34; ++i)
        if (i != 0 && i != 1 && i != 2 && i != 13 && i != 24 &&
            i != 26 && i != 28 && i != 29 && i != 30 && i != 31)
            assert(p[i] == 0);
    assert(p[34] == (uint8_t)(0xc0 + (switches >> 8) + (switches & 0xff)));
    for (unsigned i = 39; i <= 100; ++i)
        assert(buf[i] == 0xa5);
}

static void chord(unsigned pushes)
{
    int before = positions;
    assert(recv_result() == 0);
    frame(0x0600);
    /* The host needs no further writes. No intermediate sample can
     * acknowledge completion or admit another switch. */
    for (unsigned i = 0; i < pushes; ++i) {
        assert(recv_result() == 0);
        frame(0x0640);
        assert(recv_result() == 0);
        frame(0x0600);
    }
    assert(recv_result() == 0);
    frame(0);
    assert(count == expected_output);
    assert(positions == before + (int)(pushes * 2 + 1));
}

int main(void)
{
    int info = 0;
    memset(buf + 4, 0xa5, 97);
    buf[0] = 31;
    pass(8, CID_RECV, buf, 100, NULL);
    buf[0] = 35;
    pass(-1, CID_RECV, buf, 100, NULL);
    pass(8, CID_RECV, NULL, 100, NULL);
    pass(8, CID_RECV, buf + 1, 100, NULL);
    pass(8, CID_RECV, buf, 99, NULL);
    pass(8, CID_RECV, buf, 100, &info);
    pass(8, 0x40080582, buf, 8, NULL);
    caller = image + 0x8eca;
    pass(8, CID_RECV, buf, 100, NULL);
    caller = image + 0x887c;
    exe = "/usr/bin/other";
    pass(8, CID_RECV, buf, 100, NULL);
    exe = "ButtonPublisherForFHI";
    lookup_ok = 0;
    pass(8, CID_RECV, buf, 100, NULL);
    lookup_ok = 1;
    assert(!opens && forwards == 10);

    const int errors[] = {0, ENOENT, ENOTTY, EINVAL, EACCES, EIO, EPIPE};
    unsigned char old[100];
    memcpy(old, buf, sizeof(old));
    for (fail_at = 1; fail_at <= 6; ++fail_at) {
        assert(recv_result() == errors[fail_at]);
        assert(!connected && !count && !memcmp(buf, old, sizeof(old)));
    }
    fail_at = 0;
    write_intr = read_intr = 1;
    expected_output = 1;
    incoming = "XbB\r\nHhH";
    assert(recv_result() == 0 && !strcmp(emitted, "M"));
    frame(0x2000);
    pass(8, 0x40080582, buf, 8, NULL);
    assert(!strcmp(emitted, "M"));
    expected_output = 2;
    assert(recv_result() == 0 && !strcmp(emitted, "MH"));
    frame(0);
    expected_output = 3;
    assert(recv_result() == 0 && !strcmp(emitted, "MHh"));
    frame(0x2000);
    expected_output = 4;
    assert(recv_result() == EIO && !strcmp(emitted, "MHhH"));
    assert(!connected);
    frame(0x2000);

    fail_at = 7;
    expected_output = 5;
    assert(recv_result() == ENXIO && !strcmp(emitted, "MHhHM"));
    assert(!connected);
    fail_at = 0;
    incoming = "hFD";
    expected_output = 6;
    assert(recv_result() == 0 && !strcmp(emitted, "MHhHMM"));
    frame(0);
    assert(positions == 0);
    expected_output = 7;
    chord(2);
    assert(!strcmp(emitted, "MHhHMMh"));
    expected_output = 8;
    chord(6);
    assert(!strcmp(emitted, "MHhHMMhF"));
    expected_output = 9;
    assert(recv_result() == EIO && !strcmp(emitted, "MHhHMMhFD"));
    frame(0);
    incoming = "D";
    expected_output = 10;
    chord(6);
    fail_at = 6;
    assert(recv_result() == EPIPE && !connected);
    frame(0);
    assert(closes + 1 == opens && forwards == 11);
    puts("CID panel stub checks passed");
    return 0;
}
