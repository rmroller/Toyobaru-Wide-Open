/* One synthetic event queue per invocation. No loader or named endpoint. */
#define _GNU_SOURCE
#include <assert.h>
#include <dlfcn.h>
#include <errno.h>
#include <string.h>
#include <unistd.h>
#include "../observe/iap-route.h"

static void *test_lookup(void *, const char *);
static int test_socket(int, int, int);
static int test_connect(int, const struct sockaddr *, socklen_t);

/* Stub only these calls in this translation unit. Successful notifications
 * use the production send/retire path on an already connected socketpair. */
#define dlsym test_lookup
#define socket test_socket
#define connect test_connect
#include "../observe/iap-detection.c"
#undef connect
#undef socket
#undef dlsym

static const uint8_t local[6] = {2, 0, 0, 0, 0, 1};
static const uint8_t remote[6] = {2, 0, 0, 0, 0, 2};
static const unsigned app = 0x12345678;
static int x, y;
static int observer = -1;
static unsigned lookups, calls, opens, connects;
static bool no_listener, drop_peer;
static struct {
    uint16_t type;
    unsigned event, before;
    uint64_t number;
    int result;
} expected;

static int test_socket(int family, int type, int protocol)
{
    assert(family == AF_UNIX && type == (SOCK_SEQPACKET | SOCK_CLOEXEC | SOCK_NONBLOCK));
    assert(protocol == 0);
    opens++;
    if (!no_listener) {
        errno = EMFILE;
        return -1;
    }
    int fds[2];
    assert(socketpair(AF_UNIX, type, protocol, fds) == 0);
    close(fds[1]);
    return fds[0];
}

static int test_connect(int fd, const struct sockaddr *name, socklen_t length)
{
    assert(no_listener && fd == endpoint && length == GR86_NAME_LEN);
    assert(memcmp(name, &gr86_local, length) == 0);
    connects++;
    errno = ECONNREFUSED;
    return -1;
}

static void expect_offer(unsigned action, uint64_t number)
{
    struct gr86_offer got;
    struct gr86_offer want = {.number = number, .action = action};
    if (action == GR86_ADD) {
        memcpy(want.local, local, sizeof local);
        memcpy(want.remote, remote, sizeof remote);
    }
    assert(recv(observer, &got, sizeof got, MSG_DONTWAIT | MSG_TRUNC) == (ssize_t)sizeof got);
    assert(memcmp(&got, &want, sizeof got) == 0);
}

static void expect_empty(void)
{
    uint8_t byte;
    assert(recv(observer, &byte, 1, MSG_DONTWAIT) == -1);
    assert(errno == EAGAIN || errno == EWOULDBLOCK);
}

static int stock(uint16_t type, unsigned id, unsigned event, const uint8_t *r,
                 const uint8_t *l, const void *a, const void *b)
{
    assert(errno == ERANGE);
    assert(type == expected.type && id == app && event == expected.event);
    assert(r == remote && l == local && a == &x && b == &y);
    calls++;
    if (expected.before) expect_offer(expected.before, expected.number);
    if (observer >= 0) expect_empty(); /* No early SUBMITTED. */
    if (drop_peer) {
        assert(close(observer) == 0);
        observer = -1;
        drop_peer = false;
    }
    errno = EINTR;
    return expected.result;
}

static void *test_lookup(void *handle, const char *name)
{
    assert(handle == RTLD_NEXT && strcmp(name, "Aaam_iap_DeviceDetection") == 0);
    lookups++;
    errno = EIO; /* Loader side effects must not reach stock. */
    return (void *)stock;
}

static void invoke(uint16_t type, unsigned event, int result, unsigned before, uint64_t number)
{
    unsigned previous = calls;
    expected.type = type;
    expected.event = event;
    expected.before = before;
    expected.number = number;
    expected.result = result;
    errno = ERANGE;
    int rc = Aaam_iap_DeviceDetection(type, app, event, remote, local, &x, &y);
    assert(errno == EINTR && rc == result);
    assert(calls == previous + 1 && lookups == calls);
}

int main(int argc, char **argv)
{
    assert(argc == 2);
    if (!strcmp(argv[1], "no-listener") || !strcmp(argv[1], "unavailable")) {
        no_listener = !strcmp(argv[1], "no-listener");
        invoke(1, 1, 0, 0, 0);
        invoke(1, 0, -7, 0, 0);
        invoke(1, 1, 9, 0, 0);
        assert(endpoint == -1 && opens == 1 && connects == (unsigned)no_listener);
        return 0;
    }

    int fds[2];
    assert(socketpair(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC | SOCK_NONBLOCK, 0, fds) == 0);
    endpoint = fds[0];
    observer = fds[1];
    if (!strcmp(argv[1], "forward")) {
        invoke(0x4321, 1, 13, 0, 0);
        invoke(1, 1, 0, GR86_ADD, 1);
        expect_offer(GR86_SUBMITTED, 1);
        expect_empty();
        invoke(1, 0, 0, GR86_WITHDRAW, 1);
        expect_empty();
        invoke(1, 1, -23, GR86_ADD, 2);
        expect_offer(GR86_WITHDRAW, 2);
        expect_empty();
        invoke(1, 0, 0, 0, 0);
    } else {
        assert(!strcmp(argv[1], "observer-lost"));
        drop_peer = true;
        invoke(1, 1, 0, GR86_ADD, 1);
        assert(endpoint == -1);
        invoke(1, 0, -5, 0, 0);
        invoke(1, 1, 0, 0, 0);
    }
    assert(opens == 0 && connects == 0);
    retire();
    if (observer >= 0) close(observer);
    return 0;
}
