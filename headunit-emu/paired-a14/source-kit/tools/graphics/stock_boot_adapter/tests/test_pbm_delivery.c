/* Offline Linux pthread test for the emulator-only PBM delivery adapter.
 * From the checkout root, with TMPDIR set to a private build directory:
 * cc -std=c11 -O2 -Wall -Wextra -Werror -pthread \
 *   tools/graphics/stock_boot_adapter/tests/test_pbm_delivery.c -o "$TMPDIR/pbm-test"
 * timeout 10s "$TMPDIR/pbm-test"
 *
 * The native timer, clock, dynamic loader and marker operations below are
 * in-memory stubs. No preload, wall-clock delay, QEMU or QNX device is used.
 */
#define _GNU_SOURCE 1
#define _QNX_SOURCE 1
#include <assert.h>
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <semaphore.h>
#include <signal.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#ifdef NDEBUG
#error The test requires assertions
#endif

/* QNX 7.0 time.h and sys/siginfo.h. The stock x86-64 PBM supplies 2
 * and 0x87 at 0x2ed0 and 0x2ed5. Keep the high-bit absolute time flag. */
#undef CLOCK_MONOTONIC
#define CLOCK_MONOTONIC 2
#undef SIGEV_THREAD
#define SIGEV_THREAD 0x87
#undef TIMER_ABSTIME
#define TIMER_ABSTIME 0x80000000u

#define MS UINT64_C(1000000)
#define PERIOD (500 * MS)
#define ORIGIN (2850 * MS + 3)

struct device {
    struct sigevent event;
    struct itimerspec spec;
    uint64_t due;
    unsigned sets, calls;
    int flags, deleted, fail_set, fail_delete;
};
static struct device devices[9];
static pthread_attr_t attributes;
static sem_t entered, release;
static uint64_t now_ns = ORIGIN;
static unsigned attempts, fail_create;
static int fail_clock, block_callbacks;
static atomic_uint eight_reports, overlap_reports, rearm_reports;

static struct timespec timestamp(uint64_t n) {
    struct timespec out = {n / 1000000000, n % 1000000000};
    return out;
}

static uint64_t nanos(struct timespec t) {
    assert(t.tv_sec >= 0 && t.tv_nsec >= 0 && t.tv_nsec < 1000000000);
    return t.tv_sec * UINT64_C(1000000000) + t.tv_nsec;
}

static int fake_clock(clockid_t clk, struct timespec *time) {
    assert(clk == CLOCK_MONOTONIC);
    if (fail_clock) {
        errno = EIO;
        return -1;
    }
    *time = timestamp(now_ns);
    return 0;
}

static int fake_create(clockid_t clk, struct sigevent *ev, timer_t *id) {
    assert(clk == CLOCK_MONOTONIC || clk == CLOCK_REALTIME);
    assert(attempts < 9);
    struct device *t = &devices[attempts++];
    if (attempts == fail_create) {
        errno = EAGAIN;
        return -1;
    }
    if (ev) t->event = *ev;
    *id = (timer_t)t;
    return 0;
}

static int fake_set(timer_t id, int flags, const struct itimerspec *spec,
                    struct itimerspec *old) {
    struct device *t = id;
    assert(!t->deleted);
    ++t->sets;
    if (t->fail_set) {
        errno = EINVAL;
        return -1;
    }
    if (old) *old = t->spec;
    t->spec = *spec;
    t->flags = flags;
    t->due = nanos(spec->it_value);
    if (t->due && !flags) t->due += now_ns;
    return 0;
}

static int fake_delete(timer_t id) {
    struct device *t = id;
    assert(!t->deleted);
    if (t->fail_delete) {
        errno = EINVAL;
        return -1;
    }
    t->deleted = 1;
    t->due = 0;
    return 0;
}

static int fake_open(const char *name, int flags, int mode) {
    assert(flags == (O_WRONLY | O_EXCL | O_CREAT) && mode == 0600);
    if (!strcmp(name, "/dev/shmem/gr86_pbm_eight")) ++eight_reports;
    else if (!strcmp(name, "/dev/shmem/gr86_pbm_overlap")) ++overlap_reports;
    else if (!strcmp(name, "/dev/shmem/gr86_pbm_rearm_failed")) ++rearm_reports;
    else assert(0 && "unknown adapter diagnostic");
    errno = EEXIST; /* Exercise errno preservation. Count attempted reports. */
    return -1;
}

static int fake_unsetenv(const char *name) {
    assert(!strcmp(name, "LD_PRELOAD"));
    return 0;
}

static void *fake_dlsym(void *handle, const char *name) {
    assert(handle == RTLD_NEXT);
    if (!strcmp(name, "timer_create")) return (void *)fake_create;
    if (!strcmp(name, "timer_settime")) return (void *)fake_set;
    if (!strcmp(name, "timer_delete")) return (void *)fake_delete;
    assert(0 && "unknown native timer operation");
}

#define timer_create observed_create
#define timer_settime observed_set
#define timer_delete observed_delete
#define clock_gettime fake_clock
#define open fake_open
#define unsetenv fake_unsetenv
#define dlsym fake_dlsym
#include "../pbm_delivery.c"
#undef timer_create
#undef timer_settime
#undef timer_delete
#undef clock_gettime
#undef open
#undef unsetenv
#undef dlsym

static void callback(union sigval value) {
    struct device *t = value.sival_ptr;
    assert(t >= devices && t < devices + 9);
    ++t->calls;
    if (block_callbacks) {
        assert(!sem_post(&entered));
        assert(!sem_wait(&release));
    }
}

static void create_one(unsigned i) {
    struct device *t = &devices[i];
    struct sigevent ev = {0};
    ev.sigev_notify = SIGEV_THREAD;
    ev.sigev_notify_function = callback;
    ev.sigev_value.sival_ptr = t;
    ev.sigev_notify_attributes = &attributes;
    timer_t id = NULL;
    errno = EDOM;
    int rc = observed_create(CLOCK_MONOTONIC, &ev, &id);
    assert(ev.sigev_notify_function == callback && ev.sigev_value.sival_ptr == t);
    if (i + 1 == fail_create) {
        assert(rc == -1 && errno == EAGAIN && !id);
        return;
    }
    assert(!rc && errno == EDOM && id == (timer_t)t);
    assert(t->event.sigev_notify == SIGEV_THREAD);
    assert(t->event.sigev_notify_attributes == &attributes);
    assert(t->event.sigev_notify_function != callback);
}

static void arm(struct device *t, uint64_t period) {
    struct itimerspec spec = {timestamp(period), timestamp(period)};
    assert(!observed_set(t, 0, &spec, NULL));
    assert(nanos(spec.it_interval) == period && nanos(spec.it_value) == period);
    assert(!t->flags && !nanos(t->spec.it_interval));
    assert(t->due == now_ns + period);
}

static void check_next(struct device *t, uint64_t due) {
    assert((unsigned)t->flags == TIMER_ABSTIME && !nanos(t->spec.it_interval));
    assert(t->due == due && due > now_ns);
}

static void *fire(void *ctx) {
    struct device *t = ctx;
    assert(!t->deleted && t->due && t->due <= now_ns && !nanos(t->spec.it_interval));
    t->due = 0; /* The native one-shot expires before delivering its event. */
    t->event.sigev_notify_function(t->event.sigev_value);
    return NULL;
}

static void phase(void) {
    struct device *t = devices;
    create_one(0);
    arm(t, PERIOD);
    now_ns = ORIGIN + PERIOD;
    fire(t);
    check_next(t, ORIGIN + 2 * PERIOD);
    now_ns = ORIGIN + 3 * PERIOD - 1;
    fire(t);
    check_next(t, ORIGIN + 3 * PERIOD);
    assert(!overlap_reports);
    now_ns = ORIGIN + 4 * PERIOD; /* Skip a tick exactly on the boundary. */
    fire(t);
    check_next(t, ORIGIN + 5 * PERIOD);
    assert(overlap_reports == 1);
    now_ns = ORIGIN + 10003 * PERIOD + 1;
    fire(t);
    check_next(t, ORIGIN + 10004 * PERIOD);
    assert(t->sets == 5 && t->calls == 4 && overlap_reports == 1 && !rearm_reports);
}

static void start_blocked(pthread_t *threads, unsigned count) {
    block_callbacks = 1;
    for (unsigned i = 0; i < count; ++i) {
        now_ns = ORIGIN + i * MS;
        create_one(i);
        arm(&devices[i], PERIOD);
    }
    now_ns += PERIOD;
    for (unsigned i = 0; i < count; ++i)
        assert(!pthread_create(&threads[i], NULL, fire, &devices[i]));
    for (unsigned i = 0; i < count; ++i) assert(!sem_wait(&entered));
    for (unsigned i = 0; i < count; ++i) {
        assert(devices[i].sets == 1 && devices[i].calls == 1);
        assert(!devices[i].due);
    }
}

static void finish_blocked(pthread_t *threads, unsigned count) {
    for (unsigned i = 0; i < count; ++i) assert(!sem_post(&release));
    for (unsigned i = 0; i < count; ++i) assert(!pthread_join(threads[i], NULL));
    block_callbacks = 0;
}

static void independent(void) {
    pthread_t threads[8];
    start_blocked(threads, 8);
    assert(eight_reports == 1);
    now_ns = ORIGIN + 2250 * MS;
    finish_blocked(threads, 8);
    for (unsigned i = 0; i < 8; ++i) {
        check_next(&devices[i], ORIGIN + i * MS + 5 * PERIOD);
        assert(devices[i].sets == 2 && devices[i].calls == 1);
    }
    assert(overlap_reports == 1 && !rearm_reports);
}

static void cancellation(void) {
    pthread_t threads[5];
    struct itimerspec stop = {0};
    start_blocked(threads, 5);
    assert(!observed_set(&devices[0], 0, &stop, NULL));
    assert(!observed_delete(&devices[1]));
    arm(&devices[2], 1250 * MS);
    devices[3].fail_set = 1;
    assert(observed_set(&devices[3], 0, &stop, NULL) == -1 && errno == EINVAL);
    devices[3].fail_set = 0;
    devices[4].fail_delete = 1;
    assert(observed_delete(&devices[4]) == -1 && errno == EINVAL);
    finish_blocked(threads, 5);
    assert(!devices[0].due && devices[0].sets == 2);
    assert(devices[1].deleted && !devices[1].due && devices[1].sets == 1);
    assert(devices[2].sets == 2 && devices[2].due == now_ns + 1250 * MS);
    check_next(&devices[3], ORIGIN + 3 * MS + 2 * PERIOD);
    check_next(&devices[4], ORIGIN + 4 * MS + 2 * PERIOD);
    now_ns = devices[2].due;
    fire(&devices[2]);
    check_next(&devices[2], now_ns + 1250 * MS);
    assert(!overlap_reports && !rearm_reports);
}

static void registration_failure(void) {
    for (unsigned i = 0; i < 8; ++i) create_one(i);
    assert(attempts == 8 && !eight_reports);
}

static void arm_failures(void) {
    struct itimerspec spec = {timestamp(PERIOD), timestamp(PERIOD)};
    for (unsigned i = 0; i < 8; ++i) create_one(i);
    assert(eight_reports == 1); /* Reports registrations, before any arms. */
    devices[0].fail_set = 1;
    assert(observed_set(&devices[0], 0, &spec, NULL) == -1 && errno == EINVAL);
    assert(!devices[0].due && !rearm_reports);
    for (unsigned i = 1; i <= 3; ++i) arm(&devices[i], PERIOD);
    now_ns += PERIOD;
    devices[1].fail_set = 1;
    fire(&devices[1]);
    assert(rearm_reports == 1 && !devices[1].due && devices[1].sets == 2);
    fail_clock = 1;
    fire(&devices[2]);
    assert(rearm_reports == 2 && !devices[2].due && devices[2].sets == 1);
    fail_clock = 0;
    fire(&devices[3]);
    check_next(&devices[3], ORIGIN + 2 * PERIOD);
    assert(rearm_reports == 2 && !overlap_reports);
}

static void initial_clock_failure(void) {
    struct itimerspec spec = {0};
    struct sigevent event = {0};
    timer_t id;
    event.sigev_notify = SIGEV_THREAD;
    event.sigev_notify_function = callback;
    event.sigev_value.sival_ptr = devices;
    assert(!observed_create(CLOCK_MONOTONIC, &event, &id));
    spec.it_value.tv_nsec = PERIOD;
    spec.it_interval = spec.it_value;
    fail_clock = 1;
    assert(observed_set(id, 0, &spec, NULL) == -1);
    assert(!devices[0].sets && rearm_reports == 1);
}

static void passthrough(void) {
    struct sigevent ev = {0};
    timer_t id;
    ev.sigev_notify = SIGEV_THREAD;
    ev.sigev_notify_function = callback;
    ev.sigev_value.sival_ptr = devices;
    assert(!observed_create(CLOCK_REALTIME, &ev, &id));
    assert(devices[0].event.sigev_notify_function == callback);
    ev.sigev_notify = SIGEV_NONE;
    assert(!observed_create(CLOCK_MONOTONIC, &ev, &id));
    assert(devices[1].event.sigev_notify_function == callback);
    create_one(2);
    struct itimerspec spec = {timestamp(PERIOD), timestamp(2 * PERIOD)}, old;
    assert(!observed_set(&devices[2], 0, &spec, NULL));
    assert(nanos(devices[2].spec.it_interval) == PERIOD);
    spec.it_value = timestamp(PERIOD);
    assert(!observed_set(&devices[2], 0, &spec, &old));
    assert(nanos(old.it_value) == 2 * PERIOD && nanos(devices[2].spec.it_interval) == PERIOD);
    assert(!observed_set(&devices[2], TIMER_ABSTIME, &spec, NULL));
    assert(nanos(devices[2].spec.it_interval) == PERIOD && devices[2].due == PERIOD);
}

/* Separate process per test, so the adapter starts with fresh static storage.
 * No test mutates the adapter's private fields. */
static void run(void (*test)(void), unsigned fail_at) {
    pid_t pid = fork();
    assert(pid >= 0);
    if (!pid) {
        fail_create = fail_at;
        assert(!pthread_attr_init(&attributes));
        assert(!sem_init(&entered, 0, 0) && !sem_init(&release, 0, 0));
        test();
        assert(!sem_destroy(&entered) && !sem_destroy(&release));
        assert(!pthread_attr_destroy(&attributes));
        _exit(0);
    }
    int status;
    assert(waitpid(pid, &status, 0) == pid);
    assert(WIFEXITED(status) && WEXITSTATUS(status) == 0);
}

int main(void) {
    run(phase, 0);
    run(independent, 0);
    run(cancellation, 0);
    for (unsigned i = 1; i <= 8; ++i) run(registration_failure, i);
    run(arm_failures, 0);
    run(initial_clock_failure, 0);
    run(passthrough, 0);
    puts("PASS PBM phase, eight concurrent timers, cancellation, failures and passthrough");
    return 0;
}
