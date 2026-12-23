/* Minimal x86_64 LD_PRELOAD probe for the proc_tel CSR SD registration path.
   Constructor-only: logs a marker (with the loading process name) and probes
   dlsym(RTLD_NEXT) visibility of the registration entry. No functional
   registration - FEAT-002 bench shim (step-8-architecture.md: the functional
   shim adds the CsrBtSdMessagePut post; this bench proves the vehicle). */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdio.h>
#include <string.h>
#include <syslog.h>
#include <unistd.h>

__attribute__((constructor)) static void gr86_wiap_shim_init(void) {
    char comm[64] = "?";
    FILE *f = fopen("/proc/self/comm", "r");
    if (f) {
        if (fgets(comm, sizeof comm, f))
            comm[strcspn(comm, "\n")] = 0;
        fclose(f);
    }
    void *sym = dlsym(RTLD_NEXT, "CsrBtSdRegisterServiceRecordReqSave");
    openlog("gr86-wiap-shim", LOG_PID, LOG_USER);
    syslog(LOG_INFO,
           "GR86_WIAP_SHIM_CONSTRUCTOR comm=%s pid=%d CsrBtSdRegisterServiceRecordReqSave=%s",
           comm, getpid(), sym ? "VISIBLE" : "HIDDEN");
    closelog();
    /* The stock image has no journalctl (DLT-bridged journal), so also append
       the marker to a tmpfs file the bench can grep. */
    FILE *log = fopen("/dev/shm/gr86_wiap_shim.log", "a");
    if (log) {
        fprintf(log,
                "GR86_WIAP_SHIM_CONSTRUCTOR comm=%s pid=%d CsrBtSdRegisterServiceRecordReqSave=%s\n",
                comm, getpid(), sym ? "VISIBLE" : "HIDDEN");
        fclose(log);
    }
    fprintf(stderr,
            "GR86_WIAP_SHIM_CONSTRUCTOR comm=%s pid=%d CsrBtSdRegisterServiceRecordReqSave=%s\n",
            comm, getpid(), sym ? "VISIBLE" : "HIDDEN");
}
