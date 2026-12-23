"""Exercise the QNX paths observer against synthetic procfs and RAM samples."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "tools/graphics/stock_boot_adapter/boot_events.c"

FIXTURE = r"""
#include <assert.h>
#include <errno.h>
#include <setjmp.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define __QNXNTO__ 1
#define COUNT(a) (sizeof(a) / sizeof((a)[0]))
#define O_RDONLY 0
#define DCMD_PROC_INFO 1
#define DCMD_PROC_MAPDEBUG_BASE 2
#define PROCMGR_VALUE_FREE_MEM 3
#define PTHREAD_MUTEX_INITIALIZER 0
#define SIGEV_NONE_INIT(p) ((p)->none = 1)
typedef int pid_t, DIR, pthread_t, pthread_mutex_t;
typedef struct { int pid, num_threads; unsigned long long start_time; } procfs_info;
typedef struct { char path[64]; } procfs_debuginfo;
struct dirent { char d_name[16]; };
struct sigevent { int none; };
struct stat { int unused; };
static int mode, tick, scans, cursor, opens, queries, readers, workers, lock;
static jmp_buf stop;
static long uptime(void) { return tick; }
static int procmgr_value_notify_add(int kind, int low, int flags, struct sigevent *event) {
    assert(kind == PROCMGR_VALUE_FREE_MEM && low == 1 && !flags && event->none);
    if (tick == 2) { errno = EIO; return -1; }
    ++readers;
    return 7;
}
static uint64_t procmgr_value_current(int id) {
    assert(id == 7);
    if (tick == 4) { errno = EIO; return UINT64_MAX; }
    return 8193;
}
static void procmgr_event_notify_delete(int id) { assert(id == 7); --readers; }
static int pthread_create(int *id, void *unused, void *(*fn)(void *), void *arg) {
    assert(!unused && !lock);
    *id = ++workers;
    fn(arg);
    return 0;
}
static void pthread_mutex_lock(int *p) { assert(!*p && !lock); *p = lock = 1; }
static void pthread_mutex_unlock(int *p) { assert(*p && lock); *p = lock = 0; }
#define pthread_detach(id) assert((id) == workers)
static DIR *opendir(const char *path) {
    assert(lock && !strcmp(path, "/proc") && ++scans == 1);
    return &scans;
}
static struct dirent *readdir(DIR *dir) {
    static struct dirent e;
    assert(dir == &scans);
    if (++cursor > 8 && mode != 4) return NULL;
    snprintf(e.d_name, sizeof(e.d_name), "%d", 7000 + cursor);
    return &e;
}
static int open(const char *path, int flags) {
    int id;
    assert(lock && flags == O_RDONLY && sscanf(path, "/proc/%d/as", &id) == 1);
    if (tick >= 2 && mode == 0) {
        if (id == 7001) { errno = ENOENT; return -1; }
        if (id == 7002) { errno = EACCES; return -1; }
    }
    ++opens;
    return id;
}
static int devctl(int fd, int op, void *out, size_t size, void *extra) {
    static const char *const images[] = {
        "pps", "mqueue", "PDMD", "devc-metermid", "screen", "gpu_drv", "unlisted", "MIDDraw"
    };
    assert(!extra && lock);
    if (op == DCMD_PROC_MAPDEBUG_BASE) {
        assert(size >= sizeof(procfs_debuginfo));
        ++queries;
        const char *name = fd > 7007 && mode == 4 ? "unlisted" : images[fd - 7001];
        snprintf(((procfs_debuginfo *)out)->path, 64, "/sbin/%s", name);
        return 0;
    }
    assert(op == DCMD_PROC_INFO && size == sizeof(procfs_info) && fd != 7007);
    procfs_info *info = out;
    *info = (procfs_info){fd, 1, 999999};
    if (tick >= 2 && mode == 0) {
        if (fd == 7003) ++info->start_time;
        if (fd == 7004) info->num_threads = 0;
        if (fd == 7005) return EIO;
        if (fd == 7006) ++info->pid;
    }
    return 0;
}
static int fake_stat(const char *path, struct stat *unused) {
    (void)unused;
    errno = ENOENT;
    if (!strcmp(path, "/dev/shmem/slm_complete")) return mode == 1 && tick >= 1 ? 0 : -1;
    if (!strcmp(path, "/dev/shmem/platform/firstMeterDrawing"))
        return mode == 2 || (mode == 3 && tick < 60) ? -1 : 0;
    if (!strcmp(path, "/dev/ser3") && tick >= 2) { errno = ESRCH; return -1; }
    if (!strcmp(path, "/pps")) return tick == 1 ? 0 : -1;
    if (!strcmp(path, "/dev/can")) return tick ? -1 : 0;
    errno = EIO;
    return tick ? -1 : 0;
}
#define stat(path, st) fake_stat(path, st)
#define sleep(s) do { assert((s) == 1); if (++tick == 67) longjmp(stop, 1); } while (0)
#define closedir(dir) assert((dir) == &scans)
#define close(fd) do { assert((fd) >= 7001); --opens; } while (0)
#define limit_ipc() ((void)0)
#define read_sc_events() ((void)0)
#define read_stc_events() ((void)0)
#define read_canmid_events() ((void)0)
#define observe_router() ((void)0)
#define receiver_waiting() 0
"""

MAIN = r"""
int main(int argc, char **argv) {
    static const char *const paths[] = {
        "/dev/shmem/platform/firstMeterDrawing", "/dev/shmem/slm_complete",
        "/dev/can", "/dev/MeterCom", "/pps", "/dev/ser3"
    };
    assert(argc == 2);
    mode = atoi(argv[1]);
    unsigned n = mode == 3 ? 4 : COUNT(paths);
    if (!setjmp(stop)) sample_paths(paths, n, mode == 5);
    assert(!readers && !opens && !lock && workers <= 3);
    assert(queries == (mode == 4 ? 192 : (mode == 3 || mode == 5 ? 0 : 8)));
    return 0;
}
"""


class EarlyReadiness(unittest.TestCase):
    def test_existing_paths_observer(self):
        src = SOURCE.read_text(encoding="utf-8")
        names = src[src.index("static const char *program("):src.index("/* For listed board processes")]
        observer = src[src.index("#ifdef __QNXNTO__\n/* As in the stock pidin reader"):
                       src.index("static const char *const component[]")]
        with tempfile.TemporaryDirectory(prefix="qnx-early.", dir=ROOT / "tmp") as folder:
            exe = Path(folder) / "early.exe"
            env = dict(os.environ, TMPDIR=folder, TMP=folder, TEMP=folder)
            subprocess.run(["gcc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror",
                            "-x", "c", "-", "-o", str(exe)], cwd=folder, env=env,
                           text=True, input=FIXTURE + names + observer + MAIN, check=True, timeout=30)

            def run(mode):
                out = subprocess.run([str(exe), str(mode)], cwd=folder, env=env, text=True,
                                     check=True, capture_output=True, timeout=5).stdout
                return [s for s in out.splitlines() if s.startswith("GR86_TRACE_EARLY")]

            base = "GR86_TRACE_EARLY t=0 phase=meter initial=1 free_kib=8 "
            ready = "pps=1 mqueue=1 pdmd=1 metermid=1 screen=1 gpu=1 mid=1"
            lost = "pps=0 mqueue=-1 pdmd=0 metermid=0 screen=-1 gpu=-1 mid=1"
            self.assertEqual(run(0), [
                base + ready,
                "GR86_TRACE_EARLY t=2 phase=loss initial=0 free_kib=-1 " + lost,
                "GR86_TRACE_EARLY t=4 phase=follow initial=0 free_kib=-1 " + lost,
            ])
            self.assertEqual(run(1), [base + ready])  # stop on SLM completion
            self.assertEqual(run(2), [  # no meter baseline before loss
                "GR86_TRACE_EARLY t=2 phase=loss initial=1 free_kib=-1 " + ready,
                "GR86_TRACE_EARLY t=4 phase=follow initial=0 free_kib=-1 " + ready,
            ])
            self.assertEqual(run(3), [])  # late meter, untracked loss, and EIO only
            capped = run(4)
            self.assertEqual(len(capped), 3)
            self.assertTrue(all(s.endswith(" mid=-1") for s in capped))
            self.assertEqual(run(5), [])  # controller observer remains independent


if __name__ == "__main__":
    unittest.main()
