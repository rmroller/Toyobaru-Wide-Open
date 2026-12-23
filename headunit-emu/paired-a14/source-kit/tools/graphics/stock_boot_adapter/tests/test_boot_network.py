"""Compile the CPU pass against an in-memory procfs. No target SDK or guest."""

import os
from pathlib import Path
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]

STUBS = r"""
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define COUNT(a) (sizeof(a) / sizeof((a)[0]))
#define O_RDONLY 0
#define F_OK 0
#define DCMD_PROC_INFO 1
#define DCMD_PROC_TIDSTATUS 2
#define DCMD_PROC_MAPDEBUG_BASE 3
typedef int pid_t;
typedef struct { int pid, parent, priority; unsigned utime, stime, cutime, cstime; } procfs_info;
typedef struct { int tid, pid, state; } procfs_status;
typedef struct { char path[80]; } procfs_debuginfo;
typedef int DIR;
struct dirent { char d_name[16]; };
static int pass, queries, cursor, dir;
static long uptime(void) { return pass; }
static DIR *opendir(const char *path) {
    assert(!strcmp(path, "/proc"));
    cursor = 0;
    return ++pass == 9 ? NULL : &dir;
}
static struct dirent *readdir(DIR *d) {
    static struct dirent e;
    assert(d == &dir);
    if (++cursor > 6) {
        if (pass == 6) errno = EIO;
        return NULL;
    }
    snprintf(e.d_name, sizeof(e.d_name), "%d", 7000 + cursor);
    return &e;
}
static int open(const char *path, int flags) {
    int id = 0;
    assert(flags == O_RDONLY && sscanf(path, "/proc/%d/as", &id) == 1);
    return pass == 7 && id == 7005 ? -1 : id;
}
static const char *fake_image(int fd) {
    switch (fd) {
    case 7001: return pass < 3 ? "sh" : "inetd";
    case 7002: return "ntpd";
    case 7003: return "brconfig";
    case 7004: return pass == 4 ? NULL : "ksh";
    case 7005: return pass == 5 ? "ntpd" : (pass == 8 ? "touch" : "sh");
    default: return "inetd-other";
    }
}
static int devctl(int fd, int op, void *out, size_t len, void *extra) {
    assert(!extra);
    if (op == DCMD_PROC_INFO) {
        assert(len == sizeof(procfs_info));
        *(procfs_info *)out = (procfs_info){.pid=fd, .parent=fd == 7002 ? 7006 : 7004};
        return 0;
    }
    if (op == DCMD_PROC_MAPDEBUG_BASE) {
        procfs_debuginfo *info = out;
        const char *image = fake_image(fd);
        if (!image) return EIO;
        snprintf(info->path, sizeof(info->path), "/sbin/%s", image);
        return 0;
    }
    procfs_status *s = out;
    assert(op == DCMD_PROC_TIDSTATUS && len == sizeof(*s) && s->tid == 1);
    assert(fd == 7002 || fd == 7003 || (fd == 7001 && pass >= 3) ||
           (fd == 7005 && pass == 8));
    ++queries;
    s->pid = fd + (fd == 7003 && pass == 4);
    s->tid = (fd == 7001 && pass == 4) ? 2 : 1;
    s->state = 5;
    return fd == 7002 && pass == 4 ? EIO : 0;
}
#define access(...) (-1)
#define sleep(...) ((void)0)
#define closedir(...) ((void)0)
#define close(...) ((void)0)
#define limit_ipc() ((void)0)
#define sample_idle() ((void)0)
#define board_role(...) ((void)0)
#define report_mask(...) assert(0)
#define sample_bus(...) assert(0)
#define pipe_masks(...) assert(0)
"""


def test_boot_network():
    src = (HERE.parent / "boot_events.c").read_text(encoding="utf-8")
    # Include production code directly, without adding a test mode to the guest.
    program = src[src.index("static const char *program("):src.index("/* For listed board processes")]
    rows = src[src.index("struct cpu_row {"):src.index("/* Match A14 top")]
    scan = src[src.index("static const char *const net_names"):src.index("static int status_of(")]
    main = "int main(void) { sample_cpu(NULL); assert(pass == 9 && queries == 23); return 0; }"
    with tempfile.TemporaryDirectory(prefix="net-obs.", dir=ROOT / "tmp") as folder:
        exe = Path(folder) / "network-test.exe"
        env = dict(os.environ, TMPDIR=folder, TEMP=folder, TMP=folder)
        subprocess.run(["gcc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror",
                        "-x", "c", "-", "-o", str(exe)], cwd=folder, env=env, check=True,
                       input=STUBS + program + rows + scan + main, text=True, timeout=30)
        run = subprocess.run([str(exe)], cwd=folder, env=env, check=True,
                             capture_output=True, text=True, timeout=5)
    result = [line for line in run.stdout.splitlines() if line.startswith("GR86_TRACE_NET")]
    expected = [
        (1, "brconfig", 1, 1, 5), (1, "inetd", 0, -1, -1),
        (1, "ntpd", 1, 0, 5), (1, "touch", 0, -1, -1),
        # Pass 2 is identical. Pass 3 sees exec in a formerly cached shell.
        (3, "inetd", 1, 1, 5),
        # Bad PID, bad TID, failed query and unreadable parent, respectively.
        (4, "brconfig", 1, -1, -1), (4, "inetd", 1, -1, -1),
        (4, "ntpd", 1, 0, -1), (4, "touch", -1, -1, -1),
        (5, "brconfig", 1, 1, 5), (5, "inetd", 1, 1, 5),
        (5, "ntpd", 1, -1, -1), (5, "touch", 0, -1, -1),
        # readdir/open failures do not establish absence. Pass 7 stays quiet.
        (6, "ntpd", 1, 0, 5), (6, "touch", -1, -1, -1),
        (8, "touch", 1, 1, 5),
        *((9, name, -1, -1, -1) for name in ("brconfig", "inetd", "ntpd", "touch")),
    ]
    assert result == [
        f"GR86_TRACE_NET t={t} name={name} present={seen} shell={shell} state={state}"
        for t, name, seen, shell, state in expected
    ]


if __name__ == "__main__":
    test_boot_network()
