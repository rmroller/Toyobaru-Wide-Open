/* LD_PRELOAD-style interposer of the libipod-auth exports (FEAT-001): the
   stock MFiPlatform_* delegation chain in libcarplay-plugin.so executes
   against a bench fixture instead of the absent I2C auth chip. Prototypes
   confirmed against the libipod-auth.so definitions and the
   libcarplay-plugin.so call sites (pyelftools + capstone, 2026-12-22):
     int AuthenticationGetCertificate(uint16_t *outLen, uint8_t *outCert);
       caller allocates 0x780, reads a host-order u16 length word
     int AuthenticationGetSignatureData(const uint8_t *in20, uint16_t *outLen, uint8_t *outSig);
       caller enforces a 20-byte input, allocates 0x80, requires return == 0 and u16 length
     int AuthenticationGetSerialNumber(char *outSerial);
       writes up to 0x1f bytes, returns 0 on success
   The chip signs the 20-byte value directly as a digest; the shim does the
   same with ECDSA P-256 via the stock libcrypto. Fixture paths come from
   GR86_MFI_FIXTURE_DIR so no key material enters the repo. The
   MFiPlatform_* set is also exported as a fallback, used only if the real
   libcarplay-plugin.so will not ctypes-load (a recorded divergence). */
#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <syslog.h>
#include <unistd.h>

typedef struct ec_key_st EC_KEY;
extern EC_KEY *d2i_ECPrivateKey(EC_KEY **key, const unsigned char **in, long len);
extern void EC_KEY_free(EC_KEY *key);
extern int ECDSA_sign(int type, const unsigned char *dgst, int dgstlen,
                      unsigned char *sig, unsigned int *siglen, EC_KEY *eckey);

#define CERT_MAX 0x780
#define SIG_MAX 0x80
#define SERIAL_MAX 0x1f

static EC_KEY *g_key;
static int g_key_state; /* 0 untried, 1 loaded, -1 failed */

static void shim_log(const char *detail) {
    char comm[64] = "?";
    FILE *f = fopen("/proc/self/comm", "r");
    if (f) {
        if (fgets(comm, sizeof comm, f))
            comm[strcspn(comm, "\n")] = 0;
        fclose(f);
    }
    openlog("gr86-mfi-shim", LOG_PID, LOG_USER);
    syslog(LOG_INFO, "GR86_MFI_SHIM %s comm=%s pid=%d", detail, comm, getpid());
    closelog();
    FILE *log = fopen("/dev/shm/gr86_mfi_shim.log", "a");
    if (log) {
        fprintf(log, "GR86_MFI_SHIM %s comm=%s pid=%d\n", detail, comm, getpid());
        fclose(log);
    }
    fprintf(stderr, "GR86_MFI_SHIM %s comm=%s pid=%d\n", detail, comm, getpid());
}

static int fixture_path(char *out, size_t size, const char *name) {
    const char *dir = getenv("GR86_MFI_FIXTURE_DIR");
    if (!dir || !*dir)
        return -1;
    if (snprintf(out, size, "%s/%s", dir, name) >= (int)size)
        return -1;
    return 0;
}

static long read_fixture(const char *name, unsigned char *out, long max) {
    char path[512];
    if (fixture_path(path, sizeof path, name))
        return -1;
    FILE *f = fopen(path, "rb");
    if (!f)
        return -1;
    long got = fread(out, 1, max, f);
    fclose(f);
    return got;
}

static EC_KEY *fixture_key(void) {
    if (g_key_state)
        return g_key_state == 1 ? g_key : NULL;
    unsigned char der[256];
    long len = read_fixture("mfi-key.der", der, sizeof der);
    const unsigned char *cursor = der;
    g_key = len > 0 ? d2i_ECPrivateKey(NULL, &cursor, len) : NULL;
    g_key_state = g_key ? 1 : -1;
    shim_log(g_key ? "fixture-key=LOADED" : "fixture-key=FAILED");
    return g_key;
}

int AuthenticationGetCertificate(uint16_t *outLen, uint8_t *outCert) {
    if (!outLen || !outCert) {
        shim_log("certificate=BADARGS");
        return -22;
    }
    *outLen = 0;
    long got = read_fixture("mfi-cert.der", outCert, CERT_MAX);
    char detail[96];
    snprintf(detail, sizeof detail, "certificate=%s len=%ld", got > 0 ? "FIXTURE" : "FAILED", got);
    shim_log(detail);
    if (got <= 0)
        return -1;
    *outLen = (uint16_t)got;
    return 0;
}

int AuthenticationGetSignatureData(const uint8_t *inData, uint16_t *outLen, uint8_t *outSig) {
    if (!inData || !outLen || !outSig) {
        shim_log("signature=BADARGS");
        return -22;
    }
    *outLen = 0;
    EC_KEY *key = fixture_key();
    unsigned int siglen = SIG_MAX;
    /* The caller (MFiPlatform_CreateSignature) enforces a 20-byte input; the
       chip signs it as a raw digest, so sign it the same way. */
    int rc = key ? ECDSA_sign(0, inData, 20, outSig, &siglen, key) : 0;
    char detail[96];
    snprintf(detail, sizeof detail, "signature=%s len=%u", rc == 1 ? "FIXTURE" : "FAILED", rc == 1 ? siglen : 0);
    shim_log(detail);
    if (rc != 1)
        return -1;
    *outLen = (uint16_t)siglen;
    return 0;
}

int AuthenticationGetSerialNumber(char *outSerial) {
    if (!outSerial) {
        shim_log("serial=BADARGS");
        return -22;
    }
    memset(outSerial, 0, SERIAL_MAX);
    long got = read_fixture("fixture-serial.txt", (unsigned char *)outSerial, SERIAL_MAX - 1);
    if (got > 0 && outSerial[got - 1] == '\n')
        outSerial[got - 1] = 0;
    shim_log(got > 0 ? "serial=FIXTURE" : "serial=FAILED");
    return got > 0 ? 0 : -1;
}

/* MFiPlatform_* fallback set: same out-param contract as the stock plugin
   (malloc'd buffers, 0 on success). Only built with -DGR86_MFI_FALLBACK
   (gr86_mfi_fallback.so): with the exports present, the AirPlay core binds
   them instead of the real plugin's when the shim loads RTLD_GLOBAL first,
   bypassing the delegation chain FEAT-001 exists to prove — so the normal
   gr86_mfi_shim.so must not carry them. Using the fallback is a recorded
   divergence. */
#ifdef GR86_MFI_FALLBACK
int MFiPlatform_Initialize(void) {
    shim_log("platform-initialize=FALLBACK");
    return fixture_key() ? 0 : -1;
}

int MFiPlatform_CopyCertificate(uint8_t **outCert, size_t *outLen) {
    if (!outCert || !outLen)
        return -1;
    uint8_t *buffer = malloc(CERT_MAX);
    uint16_t len = 0;
    if (!buffer || AuthenticationGetCertificate(&len, buffer) || !len) {
        free(buffer);
        return -1;
    }
    *outCert = buffer;
    *outLen = len;
    return 0;
}

int MFiPlatform_CreateSignature(const uint8_t *inData, size_t inLen, uint8_t **outSig, size_t *outLen) {
    if (!inData || inLen != 20 || !outSig || !outLen)
        return -1;
    uint8_t *buffer = malloc(SIG_MAX);
    uint16_t len = 0;
    if (!buffer || AuthenticationGetSignatureData(inData, &len, buffer) || !len) {
        free(buffer);
        return -1;
    }
    *outSig = buffer;
    *outLen = len;
    return 0;
}

void MFiPlatform_Finalize(void) {
    if (g_key_state == 1) {
        EC_KEY_free(g_key);
        g_key = NULL;
        g_key_state = 0;
    }
}
#endif /* GR86_MFI_FALLBACK */

__attribute__((constructor)) static void gr86_mfi_shim_init(void) {
    char comm[64] = "?";
    FILE *f = fopen("/proc/self/comm", "r");
    if (f) {
        if (fgets(comm, sizeof comm, f))
            comm[strcspn(comm, "\n")] = 0;
        fclose(f);
    }
    const char *dir = getenv("GR86_MFI_FIXTURE_DIR");
    char detail[600];
    snprintf(detail, sizeof detail, "CONSTRUCTOR comm=%s fixture-dir=%s",
             comm, dir && *dir ? "SET" : "MISSING");
    shim_log(detail);
}
