/* Functional x86_64 LD_PRELOAD shim for the proc_tel CSR SD registration path
   (step-8-architecture.md: FEAT-002 bench shim + the registration post).
   Constructor logs the same marker as the bench shim (gr86_wiap_shim.c), then
   resolves the real CsrBtCmSdsRegisterReqExtSend / CsrBtSdMessagePut /
   CsrPmemAlloc and interposes on the SDS send: when the stack registers its
   own SerialPort record, the copy already carries the live RFCOMM channel the
   stack read from the SPP instance state +0x2e (patched at record offset 0x18,
   spp_channel_trace.out.txt) — the shim captures that byte, reads the SD task
   qid from the cell the idle handler uses (@0x3016bdbba3, libwcm file offset
   0x841c18) and posts the registration message {u16 1, u16 app handle,
   u16 len @+8, record ptr @+0x10} with the 96-byte FEAT-001 record via
   CsrBtSdMessagePut (type 0x11e).

   CORRECTION applied 2026-12-21, second hardware test: the passive
   interposed-call trigger above fired zero times on hardware (no
   GR86_WIAP_SHIM_POST/REGISTERED/INERT line ever appeared in two live runs,
   constructor-only lines did). disassemble-csr-eir-trigger/report.md
   confirmed the EIR-rebuild chain is real and automatic once a record with a
   not-already-stored UUID is registered via CsrBtCmSdsRegisterReqExtSend --
   so the defect is that this shim's own call into that path never ran, not
   that the chain is missing. Two causes, both fixed below:
   (a) CsrBtCmSdsRegisterReqExtSend is the interposed symbol itself; a call
       libwcm.so makes to it INTERNALLY (a direct call, not through its own
       PLT) never reaches this shim's definition at all, so waiting to
       observe a forwarded SPP record is not reliable;
   (b) even if observed, the SD-task qid cell this file reads
       (WCM_SD_QID_CELL_OFF) may not be populated yet at the moment the SPP
       record is registered during early stack bring-up.
   Fix: spawn a background thread from the constructor that polls for the
   real CsrBtCmSdsRegisterReqExtSend symbol and a non-zero SD-task qid, then
   ACTIVELY CALLS the real function itself (report Q4 step 2) with the
   corrected 96-byte record, retrying on a short interval instead of waiting
   passively for an interposed call that may never arrive. The interposed
   CsrBtCmSdsRegisterReqExtSend definition is kept as a secondary, best-effort
   path (still useful if an external PLT call to it ever does occur) but is no
   longer the only way the record gets posted. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <syslog.h>
#include <time.h>
#include <unistd.h>

/* FEAT-001 item 2 assembly, sha256 4C18A2769C430EEB53675320D619DDD4573CD5E978E15213E67EB44F106940B8,
   WITH A CORRECTION applied 2026-12-21: the UUID at byte offset 6 has been
   swapped from 2d8d2466-e14d-451c-88bc-7301abea291a ("CarPlay iphone-side" per
   bluez/bluez#963 and confirmed in investigate-firmware-wirelesscarplay-strings
   report.md to be catplay's CARPLAY_EIR_PHONE, i.e. the WRONG role for an
   accessory) to ec884348-cd41-40a2-9727-575d50bf1fd3 (catplay's
   CARPLAY_EIR_ACCESSORY). Both UUIDs are 16 bytes; no other length field in
   this record changes. The service-name text ("Wireless iAP") is left as-is to
   avoid a length-field edit on an otherwise byte-for-byte-pinned structure;
   this is a live, on-hardware test of the UUID-only correction, independent of
   the still-open EIR-rebuild-trigger question (disassemble-csr-eir-trigger
   task). RFCOMM channel at offset 0x18 carries the traced value 3 [I]; patched
   live before posting. */
static uint8_t wireless_iap_record[96] = {
    0x09, 0x00, 0x01, 0x35, 0x11, 0x1c, 0xec, 0x88, 0x43, 0x48, 0xcd, 0x41,
    0x40, 0xa2, 0x97, 0x27, 0x57, 0x5d, 0x50, 0xbf, 0x1f, 0xd3, 0x09, 0x00,
    0x04, 0x35, 0x0c, 0x35, 0x03, 0x19, 0x01, 0x00, 0x35, 0x05, 0x19, 0x00,
    0x03, 0x08, 0x03, 0x09, 0x00, 0x05, 0x35, 0x03, 0x19, 0x10, 0x02, 0x09,
    0x00, 0x06, 0x35, 0x09, 0x09, 0x65, 0x6e, 0x09, 0x00, 0x6a, 0x09, 0x01,
    0x00, 0x09, 0x00, 0x08, 0x08, 0xff, 0x09, 0x00, 0x09, 0x35, 0x08, 0x35,
    0x06, 0x19, 0x11, 0x01, 0x09, 0x01, 0x00, 0x09, 0x01, 0x00, 0x25, 0x0c,
    0x57, 0x69, 0x72, 0x65, 0x6c, 0x65, 0x73, 0x73, 0x20, 0x69, 0x41, 0x50
};
#define RECORD_LEN 96
/* RFCOMM channel byte: offset 0x26 in the 96-byte "Wireless iAP" record (its
   uuid128 ServiceClassIDList shifts the stock SerialPort record's 0x18 field),
   offset 0x18 in the stock 0x33-byte SerialPort record (spp_channel_trace). */
#define RECORD_CHANNEL_OFF 0x26
#define STOCK_SPP_CHANNEL_OFF 0x18
/* Fallback channel if the active-call thread times out before observing a
   stock SPP registration (spp_channel_trace.out.txt traced value [I]). */
#define STOCK_SPP_CHANNEL_DEFAULT 3

/* Stock SerialPort record ServiceClassIDList prefix (uuid16 0x1101): marks the
   stack's own SPP registration inside CsrBtCmSdsRegisterReqExtSend. */
static const uint8_t spp_record_prefix[8] = { 0x09, 0x00, 0x01, 0x35, 0x03, 0x19, 0x11, 0x01 };

/* libwcm file offset of the SD-task qid-pointer cell (idle handler read
   @0x3016bdbba3: qid = *(u16*)*cell, sd_invoke_trace.out.txt). */
#define WCM_SD_QID_CELL_OFF 0x841c18u
/* Same convention (libwcm load base + offset), CM task qid cell:
   CsrBtCmMsgTransport @0x3016b565a0 loads it via rip-relative
   0x3016b565a7+0x4eac59 = VA 0x3017041200 (GLOB_DAT CSR_BT_CM_IFACEQUEUE,
   file offset 0x641200). */
#define WCM_CM_QID_CELL_OFF 0x841200u
#define WCM_MAP_BOUND 0x1000000u

typedef void *(*pmem_alloc_fn)(uint32_t size);
typedef void (*sd_put_fn)(uint16_t qid, void *msg);
typedef void (*sds_send_fn)(uint16_t qid, const void *record, uint16_t len, uint32_t flags);

static pmem_alloc_fn real_pmem_alloc;
static sd_put_fn real_sd_put;
static sds_send_fn real_sds_send;
static uint8_t *libwcm_base;
static volatile int posted;

/* Active-call retry loop (fix for the second hardware test): poll until the
   real CsrBtCmSdsRegisterReqExtSend symbol and a non-zero SD-task qid are
   both available, then call it directly with our own phandle instead of
   waiting for an interposed/forwarded call. disassemble-csr-eir-trigger
   report Q4 step 2: CsrBtCmSdsRegisterReqExtSend(phandle, record, len, 0) is
   itself the trigger (message type 0x11d) -- no CsrBtSdMessagePut needed. */
#define ACTIVE_RETRY_MAX 40
#define ACTIVE_RETRY_SLEEP_MS 250
/* The CM instance (and its EIR store at cm+0x118) is task-private scheduler
   instance data with no global pointer, so it cannot be polled; wait a fixed
   settle time after both task qids are live instead. Without the EIR store
   the CM silently skips EirExtractServicesFromRecord/EirAddServiceRecord. */
#define ACTIVE_SETTLE_MS 5000

static void shim_log(const char *line) {
    openlog("gr86-wiap-shim", LOG_PID, LOG_USER);
    syslog(LOG_INFO, "%s", line);
    closelog();
    FILE *log = fopen("/dev/shm/gr86_wiap_shim.log", "a");
    if (log) {
        fprintf(log, "%s\n", line);
        fclose(log);
    }
    fprintf(stderr, "%s\n", line);
}

static uint16_t task_qid(uint32_t cell_off) {
    if (!libwcm_base)
        return 0;
    uint8_t *ptr = *(uint8_t **)(libwcm_base + cell_off);
    if (ptr < libwcm_base || ptr >= libwcm_base + WCM_MAP_BOUND)
        return 0;
    return *(uint16_t *)ptr;
}

static uint16_t sd_task_qid(void) { return task_qid(WCM_SD_QID_CELL_OFF); }
static uint16_t cm_task_qid(void) { return task_qid(WCM_CM_QID_CELL_OFF); }

/* Directly call the real CsrBtCmSdsRegisterReqExtSend with our own record and
   phandle. This IS the trigger per disassemble-csr-eir-trigger report Q4
   step 2 (message type 0x11d -> EirExtractServicesFromRecord at request time
   -> on confirm, EirAddServiceRecord -> msg 0x3d -> EIR builder -> HCI
   0x0c52). Exported so the Unicorn bench can drive it with controlled
   inputs against the built artifact. */
int gr86_wiap_post_registration(uint8_t channel) {
    uint16_t phandle = cm_task_qid();
    if (!real_sds_send || !real_pmem_alloc || !phandle)
        return -1;
    /* The record pointer is queued across the CM and SDS tasks and kept in the
       SDS service-record list node, which CsrPmemFree()s it on unregister:
       it must be a CsrPmemAlloc block, never freed or reused here. */
    uint8_t *record = real_pmem_alloc(RECORD_LEN);
    if (!record)
        return -1;
    memcpy(record, wireless_iap_record, RECORD_LEN);
    record[RECORD_CHANNEL_OFF] = channel;
    real_sds_send(phandle, record, RECORD_LEN, 0);
    char line[160];
    snprintf(line, sizeof line,
             "GR86_WIAP_SHIM_POST channel=%u phandle=0x%x len=%u (direct call)",
             channel, phandle, RECORD_LEN);
    shim_log(line);
    return 0;
}

/* Background retry thread: poll until the real SDS-send symbol resolves and
   the stack looks up (SD-task qid cell populated), capture the live RFCOMM
   channel from the next observed stock SPP registration if one comes through
   the interposer below, else fall back to the traced default (3), then call
   the real function directly. Retries on a short interval because EIR init
   (CsrBtCmEirInitData, gated on the controller's reported HCI/LMP version)
   and SD-task bring-up are not guaranteed to have completed when proc_tel's
   other constructors (including this one) run. */
static volatile uint8_t observed_channel = 0xff; /* 0xff = not yet observed */

static void *active_call_thread(void *arg) {
    (void)arg;
    uint8_t channel = STOCK_SPP_CHANNEL_DEFAULT;
    for (int attempt = 0; attempt < ACTIVE_RETRY_MAX; attempt++) {
        struct timespec ts = { .tv_sec = 0, .tv_nsec = ACTIVE_RETRY_SLEEP_MS * 1000000L };
        nanosleep(&ts, NULL);
        if (observed_channel != 0xff)
            channel = observed_channel;
        if (real_sds_send && sd_task_qid() != 0 && cm_task_qid() != 0) {
            if (__sync_bool_compare_and_swap(&posted, 0, 1)) {
                struct timespec settle = { .tv_sec = ACTIVE_SETTLE_MS / 1000, .tv_nsec = ACTIVE_SETTLE_MS % 1000 * 1000000L };
                nanosleep(&settle, NULL);
                char line[160];
                snprintf(line, sizeof line,
                         "GR86_WIAP_SHIM_READY attempt=%d channel=%u sd_qid=0x%x cm_qid=0x%x settle_ms=%d",
                         attempt, channel, sd_task_qid(), cm_task_qid(), ACTIVE_SETTLE_MS);
                shim_log(line);
                gr86_wiap_post_registration(channel);
                return NULL;
            }
        }
    }
    if (!posted)
        shim_log("GR86_WIAP_SHIM_INERT active-call retries exhausted (sds_send or sd qid never ready)");
    return NULL;
}

/* Interposed SDS send (kept as a secondary, best-effort path: still useful if
   an external PLT call to this symbol occurs and observed before the active
   thread posts). Captures the live RFCOMM channel from the stock SPP record
   and forwards everything unmodified; no longer the only posting path. */
void CsrBtCmSdsRegisterReqExtSend(uint16_t qid, const void *record, uint16_t len, uint32_t flags) {
    const uint8_t *bytes = record;
    if (len >= 0x33 && !memcmp(bytes, spp_record_prefix, sizeof spp_record_prefix)) {
        observed_channel = bytes[STOCK_SPP_CHANNEL_OFF];
        char line[128];
        snprintf(line, sizeof line, "GR86_WIAP_SHIM_OBSERVED_SPP channel=%u qid=0x%x", observed_channel, qid);
        shim_log(line);
        if (!posted && real_sds_send && __sync_bool_compare_and_swap(&posted, 0, 1)) {
            gr86_wiap_post_registration(observed_channel);
        }
    } else if (len == RECORD_LEN && !memcmp(bytes, wireless_iap_record, 8)) {
        char line[160];
        snprintf(line, sizeof line, "GR86_WIAP_SHIM_REGISTERED sds forward observed qid=0x%x channel=%u",
                 qid, bytes[RECORD_CHANNEL_OFF]);
        shim_log(line);
    }
    if (real_sds_send)
        real_sds_send(qid, record, len, flags);
}

__attribute__((constructor)) static void gr86_wiap_shim_init(void) {
    char comm[64] = "?";
    FILE *f = fopen("/proc/self/comm", "r");
    if (f) {
        if (fgets(comm, sizeof comm, f))
            comm[strcspn(comm, "\n")] = 0;
        fclose(f);
    }
    void *probe = dlsym(RTLD_NEXT, "CsrBtSdRegisterServiceRecordReqSave");
    real_sds_send = (sds_send_fn)dlsym(RTLD_NEXT, "CsrBtCmSdsRegisterReqExtSend");
    real_sd_put = (sd_put_fn)dlsym(RTLD_NEXT, "CsrBtSdMessagePut");
    real_pmem_alloc = (pmem_alloc_fn)dlsym(RTLD_NEXT, "CsrPmemAlloc");
    Dl_info info;
    if (real_sd_put && dladdr((void *)real_sd_put, &info))
        libwcm_base = info.dli_fbase;
    char line[256];
    snprintf(line, sizeof line,
             "GR86_WIAP_SHIM_CONSTRUCTOR comm=%s pid=%d CsrBtSdRegisterServiceRecordReqSave=%s",
             comm, getpid(), probe ? "VISIBLE" : "HIDDEN");
    shim_log(line);
    snprintf(line, sizeof line,
             "GR86_WIAP_SHIM_FUNCTIONAL sds_send=%s sd_put=%s pmem_alloc=%s libwcm_base=%s",
             real_sds_send ? "RESOLVED" : "MISSING", real_sd_put ? "RESOLVED" : "MISSING",
             real_pmem_alloc ? "RESOLVED" : "MISSING", libwcm_base ? "RESOLVED" : "MISSING");
    shim_log(line);

    /* Only proc_tel itself can reach libwcm.so's real CSR symbols; other
       tel.service children (sh, sleep, ldattach, ...) inherit LD_PRELOAD too
       but resolve nothing, matching every prior hardware run's log pattern.
       Spawning the retry thread unconditionally is harmless there since it
       exits immediately once ACTIVE_RETRY_MAX is hit with sds_send missing. */
    pthread_t tid;
    if (pthread_create(&tid, NULL, active_call_thread, NULL) == 0)
        pthread_detach(tid);
    else
        shim_log("GR86_WIAP_SHIM_INERT pthread_create failed");
}
