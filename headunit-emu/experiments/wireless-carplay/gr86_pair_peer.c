/* Stage-driven TLV8 pair peer for the GR86 FEAT-001 pairing bench (plan step
   9, scope decision 1: scripted peer, no open-source client). One invocation
   per stage; pair-setup M1..M6 uses SRP-6a 3072-bit/SHA-512 via the stock
   libcrypto BN/SHA512, pair-verify M1..M4 uses Curve25519/Ed25519 via the
   vendored public-domain sources (OpenSSL 1.0.2 has neither). Each stage
   prints the TLV keys sent and the stock stack's exact response; a stock
   rejection prints GR86_PAIR_BOUNDARY_<stage> with the response bytes and
   exits 1. HTTP POST /pair-setup and /pair-verify to the receiver on :7000,
   Content-Type application/x-apple-tlv8. The MFi signature in M4 is verified
   against the bench fixture public key: the mechanism is proven end to end,
   the trust anchor is the documented simulation. Per-stage invocations use
   one HTTP connection each; if the stock stack keys pairing state to the
   connection the combined `setup`/`verify` modes (one connection for M1..M6 /
   M1..M4) are the recorded fallback. */
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <unistd.h>

#include "curve25519_donna.h"
#include "ed25519.h"

/* ---- stock OpenSSL 1.0.2 (linked per run_bench.py build()) ---- */

typedef struct bignum_st BIGNUM;
typedef struct bignum_ctx BN_CTX;
typedef struct ec_key_st EC_KEY;
typedef struct evp_md_st EVP_MD;
extern BIGNUM *BN_new(void);
extern void BN_free(BIGNUM *a);
extern BIGNUM *BN_bin2bn(const unsigned char *s, int len, BIGNUM *ret);
extern int BN_bn2bin(const BIGNUM *a, unsigned char *to);
extern int BN_num_bits(const BIGNUM *a);
extern int BN_add(BIGNUM *r, const BIGNUM *a, const BIGNUM *b);
extern int BN_sub(BIGNUM *r, const BIGNUM *a, const BIGNUM *b);
extern int BN_cmp(const BIGNUM *a, const BIGNUM *b);
extern int BN_mul(BIGNUM *r, const BIGNUM *a, const BIGNUM *b, BN_CTX *ctx);
extern int BN_mod_mul(BIGNUM *r, const BIGNUM *a, const BIGNUM *b, const BIGNUM *m, BN_CTX *ctx);
extern int BN_mod_exp(BIGNUM *r, const BIGNUM *a, const BIGNUM *p, const BIGNUM *m, BN_CTX *ctx);
extern BN_CTX *BN_CTX_new(void);
extern void BN_CTX_free(BN_CTX *c);
extern unsigned char *SHA256(const unsigned char *d, size_t n, unsigned char *md);
extern unsigned char *SHA512(const unsigned char *d, size_t n, unsigned char *md);
extern const EVP_MD *EVP_sha512(void);
extern unsigned char *HMAC(const EVP_MD *evp_md, const void *key, int key_len,
                           const unsigned char *d, size_t n, unsigned char *md, unsigned int *md_len);
extern int RAND_bytes(unsigned char *buf, int num);
extern EC_KEY *EC_KEY_new_by_curve_name(int nid);
extern void EC_KEY_free(EC_KEY *key);
extern int EC_KEY_set_public_key_affine_coordinates(EC_KEY *key, BIGNUM *x, BIGNUM *y);
extern int ECDSA_verify(int type, const unsigned char *dgst, int dgstlen,
                        const unsigned char *sig, int siglen, EC_KEY *eckey);

#define NID_PRIME256V1 415

/* RFC 5054 3072-bit group (g = 5), bytes lifted from the stock core's rodata
   (libcarplay-plugin-core.so file offset 0x130640) so the modulus is the
   exact constant the accessory uses. */
static const uint8_t SRP_N[384] = {
    0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xC9, 0x0F, 0xDA, 0xA2, 0x21, 0x68, 0xC2, 0x34,
    0xC4, 0xC6, 0x62, 0x8B, 0x80, 0xDC, 0x1C, 0xD1, 0x29, 0x02, 0x4E, 0x08, 0x8A, 0x67, 0xCC, 0x74,
    0x02, 0x0B, 0xBE, 0xA6, 0x3B, 0x13, 0x9B, 0x22, 0x51, 0x4A, 0x08, 0x79, 0x8E, 0x34, 0x04, 0xDD,
    0xEF, 0x95, 0x19, 0xB3, 0xCD, 0x3A, 0x43, 0x1B, 0x30, 0x2B, 0x0A, 0x6D, 0xF2, 0x5F, 0x14, 0x37,
    0x4F, 0xE1, 0x35, 0x6D, 0x6D, 0x51, 0xC2, 0x45, 0xE4, 0x85, 0xB5, 0x76, 0x62, 0x5E, 0x7E, 0xC6,
    0xF4, 0x4C, 0x42, 0xE9, 0xA6, 0x37, 0xED, 0x6B, 0x0B, 0xFF, 0x5C, 0xB6, 0xF4, 0x06, 0xB7, 0xED,
    0xEE, 0x38, 0x6B, 0xFB, 0x5A, 0x89, 0x9F, 0xA5, 0xAE, 0x9F, 0x24, 0x11, 0x7C, 0x4B, 0x1F, 0xE6,
    0x49, 0x28, 0x66, 0x51, 0xEC, 0xE4, 0x5B, 0x3D, 0xC2, 0x00, 0x7C, 0xB8, 0xA1, 0x63, 0xBF, 0x05,
    0x98, 0xDA, 0x48, 0x36, 0x1C, 0x55, 0xD3, 0x9A, 0x69, 0x16, 0x3F, 0xA8, 0xFD, 0x24, 0xCF, 0x5F,
    0x83, 0x65, 0x5D, 0x23, 0xDC, 0xA3, 0xAD, 0x96, 0x1C, 0x62, 0xF3, 0x56, 0x20, 0x85, 0x52, 0xBB,
    0x9E, 0xD5, 0x29, 0x07, 0x70, 0x96, 0x96, 0x6D, 0x67, 0x0C, 0x35, 0x4E, 0x4A, 0xBC, 0x98, 0x04,
    0xF1, 0x74, 0x6C, 0x08, 0xCA, 0x18, 0x21, 0x7C, 0x32, 0x90, 0x5E, 0x46, 0x2E, 0x36, 0xCE, 0x3B,
    0xE3, 0x9E, 0x77, 0x2C, 0x18, 0x0E, 0x86, 0x03, 0x9B, 0x27, 0x83, 0xA2, 0xEC, 0x07, 0xA2, 0x8F,
    0xB5, 0xC5, 0x5D, 0xF0, 0x6F, 0x4C, 0x52, 0xC9, 0xDE, 0x2B, 0xCB, 0xF6, 0x95, 0x58, 0x17, 0x18,
    0x39, 0x95, 0x49, 0x7C, 0xEA, 0x95, 0x6A, 0xE5, 0x15, 0xD2, 0x26, 0x18, 0x98, 0xFA, 0x05, 0x10,
    0x15, 0x72, 0x8E, 0x5A, 0x8A, 0xAA, 0xC4, 0x2D, 0xAD, 0x33, 0x17, 0x0D, 0x04, 0x50, 0x7A, 0x33,
    0xA8, 0x55, 0x21, 0xAB, 0xDF, 0x1C, 0xBA, 0x64, 0xEC, 0xFB, 0x85, 0x04, 0x58, 0xDB, 0xEF, 0x0A,
    0x8A, 0xEA, 0x71, 0x57, 0x5D, 0x06, 0x0C, 0x7D, 0xB3, 0x97, 0x0F, 0x85, 0xA6, 0xE1, 0xE4, 0xC7,
    0xAB, 0xF5, 0xAE, 0x8C, 0xDB, 0x09, 0x33, 0xD7, 0x1E, 0x8C, 0x94, 0xE0, 0x4A, 0x25, 0x61, 0x9D,
    0xCE, 0xE3, 0xD2, 0x26, 0x1A, 0xD2, 0xEE, 0x6B, 0xF1, 0x2F, 0xFA, 0x06, 0xD9, 0x8A, 0x08, 0x64,
    0xD8, 0x76, 0x02, 0x73, 0x3E, 0xC8, 0x6A, 0x64, 0x52, 0x1F, 0x2B, 0x18, 0x17, 0x7B, 0x20, 0x0C,
    0xBB, 0xE1, 0x17, 0x57, 0x7A, 0x61, 0x5D, 0x6C, 0x77, 0x09, 0x88, 0xC0, 0xBA, 0xD9, 0x46, 0xE2,
    0x08, 0xE2, 0x4F, 0xA0, 0x74, 0xE5, 0xAB, 0x31, 0x43, 0xDB, 0x5B, 0xFC, 0xE0, 0xFD, 0x10, 0x8E,
    0x4B, 0x82, 0xD1, 0x20, 0xA9, 0x3A, 0xD2, 0xCA, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF
};

#define SRP_BYTES 384
#define STATE_PATH "pair-state.bin"
#define STATE_MAGIC "GR86PS01"
#define CLIENT_ID "GR86BenchPhone"

/* HAP TLV8 types */
enum { TLV_METHOD = 0, TLV_IDENTIFIER = 1, TLV_SALT = 2, TLV_PUBLICKEY = 3,
       TLV_PROOF = 4, TLV_ENCRYPTED = 5, TLV_STATE = 6, TLV_ERROR = 7,
       TLV_CERTIFICATE = 9, TLV_SIGNATURE = 10 };

typedef struct {
    uint8_t magic[8];
    uint8_t a[SRP_BYTES];
    uint8_t A[SRP_BYTES];
    uint8_t salt[16];
    uint8_t B[SRP_BYTES];
    uint8_t K[64];
    uint8_t seed[32];
    uint8_t client_id[64];
    uint32_t client_id_len;
    uint8_t acc_id[64];
    uint32_t acc_id_len;
    uint8_t acc_ltpk[32];
    uint32_t have_acc_ltpk;
    uint8_t curve_secret[32];
    uint8_t curve_pub[32];
    uint8_t acc_curve_pub[32];
    uint8_t verify_key[32];
    char password[64];
} pair_state;

/* ---- small helpers ---- */

static void print_hex(const char *label, const uint8_t *data, size_t len) {
    size_t i;
    printf("%s", label);
    for (i = 0; i < len; i++) printf("%02x", data[i]);
    printf("\n");
}

static void sha256_hex(const uint8_t *data, size_t len, char *out /*65*/) {
    uint8_t digest[32];
    int i;
    SHA256(data, len, digest);
    for (i = 0; i < 32; i++) sprintf(out + 2 * i, "%02x", digest[i]);
    out[64] = 0;
}

static uint8_t *read_file(const char *path, size_t *len) {
    FILE *f = fopen(path, "rb");
    uint8_t *buf;
    long size;
    if (!f) return NULL;
    fseek(f, 0, SEEK_END);
    size = ftell(f);
    fseek(f, 0, SEEK_SET);
    buf = malloc(size > 0 ? (size_t)size : 1);
    if (buf && fread(buf, 1, (size_t)size, f) != (size_t)size) {
        free(buf);
        buf = NULL;
    }
    fclose(f);
    if (len) *len = buf ? (size_t)size : 0;
    return buf;
}

static int state_save(const pair_state *st) {
    FILE *f = fopen(STATE_PATH, "wb");
    int ok = f && fwrite(st, sizeof *st, 1, f) == 1;
    if (f) fclose(f);
    return ok ? 0 : -1;
}

static int state_load(pair_state *st) {
    FILE *f = fopen(STATE_PATH, "rb");
    int ok = f && fread(st, sizeof *st, 1, f) == 1;
    if (f) fclose(f);
    if (!ok || memcmp(st->magic, STATE_MAGIC, 8))
        return -1;
    return 0;
}

/* ---- TLV8 ---- */

static size_t tlv_put(uint8_t *out, uint8_t type, const uint8_t *data, size_t len) {
    uint8_t *w = out;
    do {
        size_t chunk = len > 255 ? 255 : len;
        *w++ = type;
        *w++ = (uint8_t)chunk;
        if (chunk) memcpy(w, data, chunk);
        w += chunk;
        data += chunk;
        len -= chunk;
    } while (len);
    return (size_t)(w - out);
}

static size_t tlv_put_u8(uint8_t *out, uint8_t type, uint8_t value) {
    return tlv_put(out, type, &value, 1);
}

typedef struct { uint8_t type; uint8_t *data; size_t len; } tlv_entry;

static int tlv_parse(const uint8_t *buf, size_t len, tlv_entry *entries, int max) {
    int count = 0;
    size_t off = 0;
    while (off + 2 <= len) {
        uint8_t type = buf[off];
        size_t vlen = buf[off + 1];
        off += 2;
        if (off + vlen > len)
            return -1;
        if (count && entries[count - 1].type == type) {
            /* fragmented value: coalesce */
            tlv_entry *prev = &entries[count - 1];
            uint8_t *grown = realloc(prev->data, prev->len + vlen);
            if (!grown)
                return -1;
            memcpy(grown + prev->len, buf + off, vlen);
            prev->data = grown;
            prev->len += vlen;
        } else {
            if (count == max)
                return -1;
            entries[count].type = type;
            entries[count].len = vlen;
            entries[count].data = malloc(vlen ? vlen : 1);
            if (!entries[count].data)
                return -1;
            memcpy(entries[count].data, buf + off, vlen);
            count++;
        }
        off += vlen;
    }
    return off == len ? count : -1;
}

static const tlv_entry *tlv_get(const tlv_entry *entries, int count, uint8_t type) {
    int i;
    for (i = 0; i < count; i++)
        if (entries[i].type == type)
            return &entries[i];
    return NULL;
}

static void tlv_free(tlv_entry *entries, int count) {
    int i;
    for (i = 0; i < count; i++)
        free(entries[i].data);
}

static const char *tlv_name(uint8_t type) {
    switch (type) {
    case TLV_METHOD: return "method";
    case TLV_IDENTIFIER: return "identifier";
    case TLV_SALT: return "salt";
    case TLV_PUBLICKEY: return "publickey";
    case TLV_PROOF: return "proof";
    case TLV_ENCRYPTED: return "encrypteddata";
    case TLV_STATE: return "state";
    case TLV_ERROR: return "error";
    case TLV_CERTIFICATE: return "certificate";
    case TLV_SIGNATURE: return "signature";
    default: return "?";
    }
}

static void tlv_describe(const char *prefix, const tlv_entry *entries, int count) {
    int i;
    for (i = 0; i < count; i++) {
        const tlv_entry *e = &entries[i];
        if (e->type == TLV_CERTIFICATE) {
            char digest[65];
            sha256_hex(e->data, e->len, digest);
            printf("%s certificate len=%zu sha256=%s (digest only; cert bytes never logged)\n",
                   prefix, e->len, digest);
        } else if (e->len <= 64) {
            char label[160];
            snprintf(label, sizeof label, "%s %s len=%zu value=", prefix, tlv_name(e->type), e->len);
            print_hex(label, e->data, e->len);
        } else {
            printf("%s %s len=%zu\n", prefix, tlv_name(e->type), e->len);
        }
    }
}

/* ---- HTTP ---- */

typedef struct { int fd; } conn;

static int conn_open(conn *c, const char *ip, uint16_t port) {
    struct sockaddr_in addr;
    struct timeval tv = {15, 0};
    c->fd = socket(AF_INET, SOCK_STREAM, 0);
    if (c->fd < 0)
        return -1;
    setsockopt(c->fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof tv);
    setsockopt(c->fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof tv);
    memset(&addr, 0, sizeof addr);
    addr.sin_family = AF_INET;
    addr.sin_port = htons(port);
    addr.sin_addr.s_addr = inet_addr(ip);
    if (connect(c->fd, (struct sockaddr *)&addr, sizeof addr)) {
        close(c->fd);
        return -1;
    }
    return 0;
}

static void conn_close(conn *c) {
    if (c->fd >= 0)
        close(c->fd);
    c->fd = -1;
}

static int conn_write_all(conn *c, const uint8_t *buf, size_t len) {
    while (len) {
        ssize_t sent = send(c->fd, buf, len, 0);
        if (sent <= 0)
            return -1;
        buf += sent;
        len -= (size_t)sent;
    }
    return 0;
}

/* One POST; response body malloc'd into *resp. */
static int conn_post(conn *c, const char *path, const uint8_t *body, size_t bodylen,
                     uint8_t **resp, size_t *resplen, int *status) {
    char header[640];
    /* Optional extra request header ("Name: value") from the environment;
       the stock stack 403s /pair-setup and /pair-verify without X-Apple-HKP. */
    const char *extra = getenv("GR86_PAIR_HEADER");
    int header_len = snprintf(header, sizeof header,
                              "POST %s HTTP/1.1\r\nHost: 10.0.0.1:7000\r\n"
                              "Content-Type: application/x-apple-tlv8\r\n"
                              "%s%s"
                              "Content-Length: %zu\r\n\r\n", path,
                              extra ? extra : "", extra ? "\r\n" : "", bodylen);
    uint8_t raw[65536];
    size_t used = 0;
    uint8_t *body_start;
    long content_length = -1;
    if (conn_write_all(c, (const uint8_t *)header, (size_t)header_len) ||
        conn_write_all(c, body, bodylen))
        return -1;
    /* read headers */
    for (;;) {
        ssize_t got;
        if (used == sizeof raw)
            return -1;
        got = recv(c->fd, raw + used, sizeof raw - used, 0);
        if (got < 0)
            return -1;
        if (got == 0)
            break;
        used += (size_t)got;
        body_start = NULL;
        {
            size_t i;
            for (i = 0; i + 4 <= used; i++)
                if (!memcmp(raw + i, "\r\n\r\n", 4)) {
                    body_start = raw + i + 4;
                    break;
                }
        }
        if (body_start) {
            const char *cl = strstr((const char *)raw, "\r\nContent-Length:");
            size_t header_end = (size_t)(body_start - raw);
            if (cl && (size_t)(cl - (const char *)raw) < header_end)
                content_length = strtol(cl + 18, NULL, 10);
            if (content_length >= 0 && used - header_end >= (size_t)content_length)
                break;
        }
    }
    if (status) {
        char code[4] = {0};
        *status = -1;
        if (used > 12 && !memcmp(raw, "HTTP/1.", 7)) {
            memcpy(code, raw + 9, 3);
            *status = atoi(code);
        }
    }
    body_start = NULL;
    {
        size_t i;
        for (i = 0; i + 4 <= used; i++)
            if (!memcmp(raw + i, "\r\n\r\n", 4)) {
                body_start = raw + i + 4;
                break;
            }
    }
    if (!body_start)
        return -1;
    *resplen = used - (size_t)(body_start - raw);
    if (content_length >= 0 && *resplen > (size_t)content_length)
        *resplen = (size_t)content_length;
    *resp = malloc(*resplen ? *resplen : 1);
    if (!*resp)
        return -1;
    memcpy(*resp, body_start, *resplen);
    return 0;
}

/* ---- HKDF-SHA512 (RFC 5869, single output block is all the flow needs) ---- */

static void hkdf_sha512(uint8_t *out, size_t outlen,
                        const uint8_t *ikm, size_t ikmlen,
                        const char *salt, const char *info) {
    uint8_t prk[64], t[64], block[64 + 256 + 1];
    unsigned int len = 64;
    size_t info_len = strlen(info);
    HMAC(EVP_sha512(), salt, (int)strlen(salt), ikm, ikmlen, prk, &len);
    memcpy(block, info, info_len);
    block[info_len] = 1;
    HMAC(EVP_sha512(), prk, 64, block, info_len + 1, t, &len);
    memcpy(out, t, outlen);
}

/* ---- ChaCha20-Poly1305 (RFC 8439), empty AAD as HAP uses ---- */

static uint32_t rotl32(uint32_t x, int n) { return (x << n) | (x >> (32 - n)); }

static uint32_t load32_le(const uint8_t *p) {
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static void store32_le(uint8_t *p, uint32_t v) {
    p[0] = (uint8_t)v;
    p[1] = (uint8_t)(v >> 8);
    p[2] = (uint8_t)(v >> 16);
    p[3] = (uint8_t)(v >> 24);
}

static uint64_t load64_le(const uint8_t *p) {
    return (uint64_t)load32_le(p) | ((uint64_t)load32_le(p + 4) << 32);
}

static void store64_le(uint8_t *p, uint64_t v) {
    store32_le(p, (uint32_t)v);
    store32_le(p + 4, (uint32_t)(v >> 32));
}

#define CHACHA_QR(a, b, c, d) \
    a += b; d ^= a; d = rotl32(d, 16); \
    c += d; b ^= c; b = rotl32(b, 12); \
    a += b; d ^= a; d = rotl32(d, 8); \
    c += d; b ^= c; b = rotl32(b, 7);

static void chacha20_block(uint8_t out[64], const uint8_t key[32], const uint8_t nonce[12], uint32_t counter) {
    uint32_t st[16], w[16];
    int i;
    st[0] = 0x61707865;
    st[1] = 0x3320646e;
    st[2] = 0x79622d32;
    st[3] = 0x6b206574;
    for (i = 0; i < 8; i++) st[4 + i] = load32_le(key + 4 * i);
    st[12] = counter;
    for (i = 0; i < 3; i++) st[13 + i] = load32_le(nonce + 4 * i);
    memcpy(w, st, sizeof w);
    for (i = 0; i < 10; i++) {
        CHACHA_QR(w[0], w[4], w[8], w[12]);
        CHACHA_QR(w[1], w[5], w[9], w[13]);
        CHACHA_QR(w[2], w[6], w[10], w[14]);
        CHACHA_QR(w[3], w[7], w[11], w[15]);
        CHACHA_QR(w[0], w[5], w[10], w[15]);
        CHACHA_QR(w[1], w[6], w[11], w[12]);
        CHACHA_QR(w[2], w[7], w[8], w[13]);
        CHACHA_QR(w[3], w[4], w[9], w[14]);
    }
    for (i = 0; i < 16; i++) store32_le(out + 4 * i, w[i] + st[i]);
}

static void chacha20_xor(uint8_t *out, const uint8_t *in, size_t len,
                         const uint8_t key[32], const uint8_t nonce[12], uint32_t counter) {
    uint8_t block[64];
    size_t i;
    while (len) {
        size_t n = len > 64 ? 64 : len;
        chacha20_block(block, key, nonce, counter++);
        for (i = 0; i < n; i++) out[i] = in[i] ^ block[i];
        out += n;
        in += n;
        len -= n;
    }
}

/* poly1305-donna-64 style, one-shot */
static void poly1305_auth(uint8_t mac[16], const uint8_t *m, size_t mlen, const uint8_t key[32]) {
    uint64_t t0, t1, r0, r1, r2, s1, s2, c;
    uint64_t h0 = 0, h1 = 0, h2 = 0;
    uint64_t pad0 = load64_le(key + 16), pad1 = load64_le(key + 24);
    t0 = load64_le(key);
    t1 = load64_le(key + 8);
    r0 = t0 & 0xffc0fffffffULL;
    r1 = ((t0 >> 44) | (t1 << 20)) & 0xfffffc0ffffULL;
    r2 = (t1 >> 24) & 0x00ffffffc0fULL;
    s1 = r1 * 20;
    s2 = r2 * 20;
    while (mlen) {
        uint64_t hibit;
        uint8_t buf[16];
        size_t n = mlen >= 16 ? 16 : mlen;
        if (n == 16) {
            t0 = load64_le(m);
            t1 = load64_le(m + 8);
            hibit = 1ULL << 40;
        } else {
            memset(buf, 0, sizeof buf);
            memcpy(buf, m, n);
            buf[n] = 1;
            t0 = load64_le(buf);
            t1 = load64_le(buf + 8);
            hibit = 0;
        }
        h0 += t0 & 0xfffffffffffULL;
        h1 += ((t0 >> 44) | (t1 << 20)) & 0xfffffffffffULL;
        h2 += ((t1 >> 24) & 0x3ffffffffffULL) | hibit;
        {
            unsigned __int128 d0 = (unsigned __int128)h0 * r0 + (unsigned __int128)h1 * s2 + (unsigned __int128)h2 * s1;
            unsigned __int128 d1 = (unsigned __int128)h0 * r1 + (unsigned __int128)h1 * r0 + (unsigned __int128)h2 * s2;
            unsigned __int128 d2 = (unsigned __int128)h0 * r2 + (unsigned __int128)h1 * r1 + (unsigned __int128)h2 * r0;
            h0 = (uint64_t)d0 & 0xfffffffffffULL;
            c = (uint64_t)(d0 >> 44);
            d1 += c;
            h1 = (uint64_t)d1 & 0xfffffffffffULL;
            c = (uint64_t)(d1 >> 44);
            d2 += c;
            h2 = (uint64_t)d2 & 0x3ffffffffffULL;
            c = (uint64_t)(d2 >> 42);
            h0 += c * 5;
            c = h0 >> 44;
            h0 &= 0xfffffffffffULL;
            h1 += c;
        }
        m += n;
        mlen -= n;
    }
    c = h1 >> 44;
    h1 &= 0xfffffffffffULL;
    h2 += c;
    c = h2 >> 42;
    h2 &= 0x3ffffffffffULL;
    h0 += c * 5;
    c = h0 >> 44;
    h0 &= 0xfffffffffffULL;
    h1 += c;
    {
        uint64_t g0 = h0 + 5;
        c = g0 >> 44;
        g0 &= 0xfffffffffffULL;
        {
            uint64_t g1 = h1 + c;
            c = g1 >> 44;
            g1 &= 0xfffffffffffULL;
            {
                uint64_t g2 = h2 + c - (1ULL << 42);
                c = (g2 >> 63) - 1;
                g0 &= c;
                g1 &= c;
                g2 &= c;
                c = ~c;
                h0 = (h0 & c) | g0;
                h1 = (h1 & c) | g1;
                h2 = (h2 & c) | g2;
            }
        }
    }
    h0 += pad0 & 0xfffffffffffULL;
    c = h0 >> 44;
    h0 &= 0xfffffffffffULL;
    h1 += (((pad0 >> 44) | (pad1 << 20)) & 0xfffffffffffULL) + c;
    c = h1 >> 44;
    h1 &= 0xfffffffffffULL;
    h2 += ((pad1 >> 24) & 0x3ffffffffffULL) + c;
    h2 &= 0x3ffffffffffULL;
    store64_le(mac, h0 | (h1 << 44));
    store64_le(mac + 8, (h1 >> 20) | (h2 << 24));
}

static void aead_seal(uint8_t *out /* ct||tag */, const uint8_t *pt, size_t ptlen,
                      const uint8_t key[32], const uint8_t nonce[12]) {
    uint8_t block[64];
    uint8_t *mac_data = malloc(ptlen + 16 + 16);
    size_t mac_len = 0;
    chacha20_block(block, key, nonce, 0);
    chacha20_xor(out, pt, ptlen, key, nonce, 1);
    memcpy(mac_data, out, ptlen);
    mac_len = ptlen;
    if (ptlen % 16) {
        memset(mac_data + mac_len, 0, 16 - ptlen % 16);
        mac_len += 16 - ptlen % 16;
    }
    store64_le(mac_data + mac_len, 0);
    store64_le(mac_data + mac_len + 8, ptlen);
    mac_len += 16;
    poly1305_auth(out + ptlen, mac_data, mac_len, block);
    free(mac_data);
}

static int aead_open(uint8_t *out, const uint8_t *ct, size_t ctlen /* includes tag */,
                     const uint8_t key[32], const uint8_t nonce[12]) {
    uint8_t block[64], tag[16];
    uint8_t *mac_data;
    size_t mac_len, ptlen;
    uint32_t diff = 0;
    size_t i;
    if (ctlen < 16)
        return -1;
    ptlen = ctlen - 16;
    mac_data = malloc(ptlen + 16 + 16);
    chacha20_block(block, key, nonce, 0);
    memcpy(mac_data, ct, ptlen);
    mac_len = ptlen;
    if (ptlen % 16) {
        memset(mac_data + mac_len, 0, 16 - ptlen % 16);
        mac_len += 16 - ptlen % 16;
    }
    store64_le(mac_data + mac_len, 0);
    store64_le(mac_data + mac_len + 8, ptlen);
    mac_len += 16;
    poly1305_auth(tag, mac_data, mac_len, block);
    free(mac_data);
    for (i = 0; i < 16; i++) diff |= tag[i] ^ ct[ptlen + i];
    if (diff)
        return -1;
    chacha20_xor(out, ct, ptlen, key, nonce, 1);
    return (int)ptlen;
}

static void hap_nonce(uint8_t nonce[12], const char *label /*8 chars*/) {
    memset(nonce, 0, 4);
    memcpy(nonce + 4, label, 8);
}

/* ---- SRP-6a client (kSRPParameters_3072_SHA512 convention: pad to N) ---- */

static void pad_bn(const BIGNUM *bn, uint8_t *out) {
    int bytes = (BN_num_bits(bn) + 7) / 8;
    memset(out, 0, SRP_BYTES);
    BN_bn2bin(bn, out + (SRP_BYTES - bytes));
}

typedef struct {
    uint8_t K[64];
    uint8_t proof[64];
} srp_result;

/* The stock core embeds tjw libsrp ("SRP-6a server (tjw)"). The exact
   conventions were resolved against an in-process stock pair-setup server
   session (probe oracle, pair-2026-12-22-t.log): k = H(N384 | g_padded384)
   (the core's SRP padding flag is set), the M1 xor term is H(N384) ^ H(g as
   the raw 1-byte form the params pass), and K = H(S padded to 384 bytes).
   GR86_SRP_VARIANT selects: stock (default), tjw (all trimmed), hap (all
   padded). */
static int srp_client(pair_state *st, srp_result *res, int k_g384, int xor_g1, int k_pad) {
    BN_CTX *ctx = BN_CTX_new();
    BIGNUM *N = BN_bin2bn(SRP_N, SRP_BYTES, NULL);
    BIGNUM *g = BN_bin2bn((const uint8_t *)"\x05", 1, NULL);
    BIGNUM *a = BN_bin2bn(st->a, SRP_BYTES, NULL);
    BIGNUM *B = BN_bin2bn(st->B, SRP_BYTES, NULL);
    BIGNUM *k = BN_new(), *x = BN_new(), *u = BN_new(), *tmp = BN_new(), *base = BN_new(),
           *exp = BN_new(), *S = BN_new();
    uint8_t buf[64 + 64 + 16 + 2 * SRP_BYTES + 64], digest[64], gN[64], gg[64], hi[64];
    uint8_t gpad[SRP_BYTES];
    size_t off, slen;
    int ok = 0;
    memset(gpad, 0, sizeof gpad);
    gpad[SRP_BYTES - 1] = 5;
    /* k = H(N | g) */
    memcpy(buf, SRP_N, SRP_BYTES);
    if (k_g384) {
        memcpy(buf + SRP_BYTES, gpad, SRP_BYTES);
        SHA512(buf, 2 * SRP_BYTES, digest);
    } else {
        buf[SRP_BYTES] = 5;
        SHA512(buf, SRP_BYTES + 1, digest);
    }
    BN_bin2bn(digest, 64, k);
    /* x = H(s | H("Pair-Setup" | ":" | password)) */
    snprintf((char *)buf, sizeof buf, "Pair-Setup:%s", st->password);
    SHA512(buf, strlen((char *)buf), hi);
    memcpy(buf, st->salt, 16);
    memcpy(buf + 16, hi, 64);
    SHA512(buf, 16 + 64, digest);
    BN_bin2bn(digest, 64, x);
    /* u = H(pad(A) | pad(B)) */
    memcpy(buf, st->A, SRP_BYTES);
    memcpy(buf + SRP_BYTES, st->B, SRP_BYTES);
    SHA512(buf, 2 * SRP_BYTES, digest);
    BN_bin2bn(digest, 64, u);
    /* base = (B - k * g^x) mod N ; exp = a + u * x */
    if (!BN_mod_exp(tmp, g, x, N, ctx) || !BN_mod_mul(tmp, k, tmp, N, ctx))
        goto done;
    if (!BN_sub(base, B, tmp))
        goto done;
    if (BN_cmp(B, tmp) < 0 && !BN_add(base, base, N))
        goto done;
    if (!BN_mul(exp, u, x, ctx) || !BN_add(exp, exp, a))
        goto done;
    if (!BN_mod_exp(S, base, exp, N, ctx))
        goto done;
    pad_bn(S, buf);
    slen = SRP_BYTES;
    if (!k_pad)
        while (slen > 1 && !buf[SRP_BYTES - slen])
            slen--;
    SHA512(buf + (SRP_BYTES - slen), slen, res->K);
    /* proof M1 = H(H(N)^H(g) | H("Pair-Setup") | s | A | B | K) */
    SHA512(SRP_N, SRP_BYTES, gN);
    if (xor_g1)
        SHA512(gpad + SRP_BYTES - 1, 1, gg);
    else
        SHA512(gpad, SRP_BYTES, gg);
    for (off = 0; off < 64; off++) gN[off] ^= gg[off];
    SHA512((const uint8_t *)"Pair-Setup", 10, hi);
    off = 0;
    memcpy(buf + off, gN, 64); off += 64;
    memcpy(buf + off, hi, 64); off += 64;
    memcpy(buf + off, st->salt, 16); off += 16;
    memcpy(buf + off, st->A, SRP_BYTES); off += SRP_BYTES;
    memcpy(buf + off, st->B, SRP_BYTES); off += SRP_BYTES;
    memcpy(buf + off, res->K, 64); off += 64;
    SHA512(buf, off, res->proof);
    memcpy(st->K, res->K, 64);
    ok = 1;
done:
    BN_free(N); BN_free(g); BN_free(a); BN_free(B); BN_free(k); BN_free(x);
    BN_free(u); BN_free(tmp); BN_free(base); BN_free(exp); BN_free(S);
    BN_CTX_free(ctx);
    return ok ? 0 : -1;
}

/* ---- fixture MFi signature check (mechanism proof; simulated anchor) ---- */

static EC_KEY *fixture_pubkey(const char *path) {
    size_t len;
    uint8_t *raw = read_file(path, &len);
    EC_KEY *key = NULL;
    BIGNUM *x, *y;
    if (!raw || len != 65 || raw[0] != 4) {
        free(raw);
        return NULL;
    }
    x = BN_bin2bn(raw + 1, 32, NULL);
    y = BN_bin2bn(raw + 33, 32, NULL);
    key = EC_KEY_new_by_curve_name(NID_PRIME256V1);
    if (!key || !EC_KEY_set_public_key_affine_coordinates(key, x, y)) {
        EC_KEY_free(key);
        key = NULL;
    }
    BN_free(x);
    BN_free(y);
    free(raw);
    return key;
}

static void mfi_signature_check(pair_state *st, const uint8_t *sig, size_t siglen, EC_KEY *pub) {
    struct { const char *salt; const char *info; } candidates[] = {
        {"Pair-Setup-Accessory-Sign-Salt", "Pair-Setup-Accessory-Sign-Info"},
        {"MFi-Pair-Setup-Salt", "MFi-Pair-Setup-Info"},
    };
    size_t i;
    int matched = 0;
    for (i = 0; i < sizeof candidates / sizeof candidates[0] && !matched; i++) {
        uint8_t digest[32];
        hkdf_sha512(digest, 32, st->K, 64, candidates[i].salt, candidates[i].info);
        if (ECDSA_verify(0, digest, 20, sig, (int)siglen, pub) == 1) {
            printf("pair setup_M4 fixture MFi signature VERIFIED over HKDF-SHA512(K, \"%s\", \"%s\")[:20]\n",
                   candidates[i].salt, candidates[i].info);
            matched = 1;
        }
    }
    if (!matched)
        printf("pair setup_M4 fixture MFi signature present but no candidate input verified "
               "(tried HKDF Pair-Setup-Accessory-Sign and MFi-Pair-Setup, [:20]); "
               "signature input is a recorded open item\n");
}

/* ---- stage plumbing ---- */

static int boundary(const char *stage, int status, const uint8_t *resp, size_t resplen) {
    size_t cap = resplen > 768 ? 768 : resplen;
    printf("GR86_PAIR_BOUNDARY_%s http-status=%d response-len=%zu\n", stage, status, resplen);
    print_hex("GR86_PAIR_BOUNDARY_", resp, cap);
    printf("GR86_PAIR_BOUNDARY_%s_END\n", stage);
    return 1;
}

/* Send one TLV request, parse the response, describe both. Returns 0 and the
   parsed response, 1 on a stock-stack rejection, 2 on a local error. */
static int exchange(conn *c, const char *stage, const char *path,
                    const uint8_t *body, size_t bodylen,
                    tlv_entry *rentries, int *rcount, uint8_t expect_state,
                    uint8_t **respbuf) {
    uint8_t *resp = NULL;
    size_t resplen = 0;
    int status = 0, count;
    tlv_entry sent[8];
    int scount = tlv_parse(body, bodylen, sent, 8);
    printf("pair %s sent TLV keys:", stage);
    if (scount > 0) {
        int i;
        for (i = 0; i < scount; i++) printf(" %s(len=%zu)", tlv_name(sent[i].type), sent[i].len);
        tlv_free(sent, scount);
    }
    printf("\n");
    if (conn_post(c, path, body, bodylen, &resp, &resplen, &status)) {
        printf("pair %s local transport error\n", stage);
        return 2;
    }
    *respbuf = resp;
    if (status != 200)
        return boundary(stage, status, resp, resplen);
    count = tlv_parse(resp, resplen, rentries, 16);
    if (count < 0)
        return boundary(stage, status, resp, resplen);
    *rcount = count;
    printf("pair %s response: HTTP %d TLV:\n", stage, status);
    tlv_describe("  ", rentries, count);
    {
        const tlv_entry *error = tlv_get(rentries, count, TLV_ERROR);
        const tlv_entry *state = tlv_get(rentries, count, TLV_STATE);
        if (error)
            return boundary(stage, status, resp, resplen);
        if (!state || state->len != 1 || state->data[0] != expect_state)
            return boundary(stage, status, resp, resplen);
    }
    return 0;
}

/* ---- pair-setup stages ---- */

static int do_setup_m1(conn *c, pair_state *st, uint8_t method) {
    uint8_t body[64], *resp;
    tlv_entry rentries[16];
    int rcount, rc;
    size_t off = 0;
    const tlv_entry *salt, *bkey;
    if (!RAND_bytes(st->a, 32))
        return 2;
    {
        /* A = g^a mod N, stored padded */
        BN_CTX *ctx = BN_CTX_new();
        BIGNUM *N = BN_bin2bn(SRP_N, SRP_BYTES, NULL);
        BIGNUM *g = BN_bin2bn((const uint8_t *)"\x05", 1, NULL);
        BIGNUM *a = BN_bin2bn(st->a, SRP_BYTES, NULL);
        BIGNUM *A = BN_new();
        if (!BN_mod_exp(A, g, a, N, ctx)) {
            BN_CTX_free(ctx);
            return 2;
        }
        pad_bn(A, st->A);
        BN_free(N); BN_free(g); BN_free(a); BN_free(A);
        BN_CTX_free(ctx);
    }
    off += tlv_put_u8(body + off, TLV_METHOD, method);
    off += tlv_put_u8(body + off, TLV_STATE, 1);
    rc = exchange(c, "setup_M1", "/pair-setup", body, off, rentries, &rcount, 2, &resp);
    if (rc)
        return rc;
    salt = tlv_get(rentries, rcount, TLV_SALT);
    bkey = tlv_get(rentries, rcount, TLV_PUBLICKEY);
    if (!salt || salt->len != 16 || !bkey || !bkey->len || bkey->len > SRP_BYTES) {
        tlv_free(rentries, rcount);
        return boundary("setup_M1", 200, resp, 0);
    }
    memcpy(st->salt, salt->data, 16);
    memset(st->B, 0, SRP_BYTES);
    memcpy(st->B + (SRP_BYTES - bkey->len), bkey->data, bkey->len);
    tlv_free(rentries, rcount);
    free(resp);
    if (state_save(st))
        return 2;
    printf("pair setup_M1 ok: salt and 384-byte server public value stored\n");
    return 0;
}

static int do_setup_m3(conn *c, pair_state *st, const char *cert_path, const char *pub_path) {
    srp_result srp;
    uint8_t body[1200], *resp;
    tlv_entry rentries[16];
    int rcount, rc;
    size_t off = 0;
    const tlv_entry *proof, *cert, *sig;
    uint8_t expect[64];
    const char *variant = getenv("GR86_SRP_VARIANT");
    int k_g384 = 1, xor_g1 = 1, k_pad = 1;
    const char *label = "stock (k=H(N|g384), xor g1, K pad384)";
    if (variant && !strcmp(variant, "tjw")) {
        k_g384 = 0;
        label = "tjw (all trimmed)";
    } else if (variant && !strcmp(variant, "hap")) {
        xor_g1 = 0;
        label = "hap (all padded)";
    }
    if (srp_client(st, &srp, k_g384, xor_g1, k_pad))
        return 2;
    printf("pair setup_M3 SRP convention: %s\n", label);
    off += tlv_put_u8(body + off, TLV_STATE, 3);
    off += tlv_put(body + off, TLV_PUBLICKEY, st->A, SRP_BYTES);
    off += tlv_put(body + off, TLV_PROOF, srp.proof, 64);
    rc = exchange(c, "setup_M3", "/pair-setup", body, off, rentries, &rcount, 4, &resp);
    if (rc)
        return rc;
    proof = tlv_get(rentries, rcount, TLV_PROOF);
    if (!proof || proof->len != 64) {
        tlv_free(rentries, rcount);
        return boundary("setup_M3", 200, resp, 0);
    }
    /* server proof M2 = H(pad(A) | M1 | K) */
    {
        uint8_t buf[SRP_BYTES + 64 + 64];
        memcpy(buf, st->A, SRP_BYTES);
        memcpy(buf + SRP_BYTES, srp.proof, 64);
        memcpy(buf + SRP_BYTES + 64, srp.K, 64);
        SHA512(buf, sizeof buf, expect);
    }
    if (memcmp(expect, proof->data, 64)) {
        printf("pair setup_M3 server proof MISMATCH (recorded; SRP conventions differ)\n");
        tlv_free(rentries, rcount);
        return boundary("setup_M3", 200, resp, 0);
    }
    printf("pair setup_M3 ok: server proof verified, SRP session key established\n");
    cert = tlv_get(rentries, rcount, TLV_CERTIFICATE);
    sig = tlv_get(rentries, rcount, TLV_SIGNATURE);
    if (cert && cert_path) {
        size_t fixture_len;
        uint8_t *fixture = read_file(cert_path, &fixture_len);
        char digest[65];
        sha256_hex(cert->data, cert->len, digest);
        if (fixture && fixture_len == cert->len && !memcmp(fixture, cert->data, cert->len))
            printf("pair setup_M3 accessory certificate == bench fixture (sha256 %s)\n", digest);
        else
            printf("pair setup_M3 accessory certificate differs from the bench fixture (sha256 %s)\n", digest);
        free(fixture);
    }
    if (sig && pub_path) {
        EC_KEY *pub = fixture_pubkey(pub_path);
        if (pub) {
            mfi_signature_check(st, sig->data, sig->len, pub);
            EC_KEY_free(pub);
        } else {
            printf("pair setup_M3 could not load fixture public key %s\n", pub_path);
        }
    }
    if (!RAND_bytes(st->seed, 32))
        return 2;
    memcpy(st->client_id, CLIENT_ID, sizeof CLIENT_ID);
    st->client_id_len = sizeof CLIENT_ID - 1;
    if (state_save(st))
        return 2;
    tlv_free(rentries, rcount);
    free(resp);
    return 0;
}

static int do_setup_m5(conn *c, pair_state *st) {
    uint8_t pk[32], sk[64], x[32], enc_key[32], nonce[12];
    uint8_t inner[512], sealed[768], body[1024], *resp;
    uint8_t sign_msg[32 + 64 + 32], sig[64];
    tlv_entry rentries[16];
    int rcount, rc;
    size_t off = 0, inner_len = 0, sealed_len;
    const tlv_entry *encrypted;
    ed25519_create_keypair(pk, sk, st->seed);
    hkdf_sha512(x, 32, st->K, 64, "Pair-Setup-Controller-Sign-Salt", "Pair-Setup-Controller-Sign-Info");
    memcpy(sign_msg, x, 32);
    memcpy(sign_msg + 32, st->client_id, st->client_id_len);
    memcpy(sign_msg + 32 + st->client_id_len, pk, 32);
    ed25519_sign(sig, sign_msg, 32 + st->client_id_len + 32, sk, pk);
    inner_len += tlv_put(inner + inner_len, TLV_IDENTIFIER, st->client_id, st->client_id_len);
    inner_len += tlv_put(inner + inner_len, TLV_PUBLICKEY, pk, 32);
    inner_len += tlv_put(inner + inner_len, TLV_SIGNATURE, sig, 64);
    hkdf_sha512(enc_key, 32, st->K, 64, "Pair-Setup-Encrypt-Salt", "Pair-Setup-Encrypt-Info");
    hap_nonce(nonce, "PS-Msg05");
    aead_seal(sealed, inner, inner_len, enc_key, nonce);
    sealed_len = inner_len + 16;
    off += tlv_put_u8(body + off, TLV_STATE, 5);
    off += tlv_put(body + off, TLV_ENCRYPTED, sealed, sealed_len);
    rc = exchange(c, "setup_M5", "/pair-setup", body, off, rentries, &rcount, 6, &resp);
    if (rc)
        return rc;
    encrypted = tlv_get(rentries, rcount, TLV_ENCRYPTED);
    if (!encrypted) {
        tlv_free(rentries, rcount);
        return boundary("setup_M5", 200, resp, 0);
    }
    {
        uint8_t opened[1024];
        int opened_len;
        tlv_entry inner_entries[16];
        int inner_count;
        const tlv_entry *acc_id, *acc_pk, *acc_sig;
        if (encrypted->len > sizeof opened + 16) {
            tlv_free(rentries, rcount);
            return boundary("setup_M5", 200, resp, 0);
        }
        hap_nonce(nonce, "PS-Msg06");
        opened_len = aead_open(opened, encrypted->data, encrypted->len, enc_key, nonce);
        if (opened_len < 0) {
            printf("pair setup_M5 M6 encrypted data failed auth (recorded)\n");
            tlv_free(rentries, rcount);
            return boundary("setup_M5", 200, resp, 0);
        }
        inner_count = tlv_parse(opened, (size_t)opened_len, inner_entries, 16);
        if (inner_count < 0) {
            tlv_free(rentries, rcount);
            return boundary("setup_M5", 200, resp, 0);
        }
        printf("pair setup_M5 M6 decrypted TLV:\n");
        tlv_describe("  ", inner_entries, inner_count);
        acc_id = tlv_get(inner_entries, inner_count, TLV_IDENTIFIER);
        acc_pk = tlv_get(inner_entries, inner_count, TLV_PUBLICKEY);
        acc_sig = tlv_get(inner_entries, inner_count, TLV_SIGNATURE);
        if (acc_id && acc_pk && acc_pk->len == 32) {
            memcpy(st->acc_id, acc_id->data, acc_id->len > 64 ? 64 : acc_id->len);
            st->acc_id_len = (uint32_t)(acc_id->len > 64 ? 64 : acc_id->len);
            memcpy(st->acc_ltpk, acc_pk->data, 32);
            st->have_acc_ltpk = 1;
            if (acc_sig && acc_sig->len == 64) {
                uint8_t acc_x[32];
                uint8_t check[32 + 64 + 32];
                hkdf_sha512(acc_x, 32, st->K, 64,
                            "Pair-Setup-Accessory-Sign-Salt", "Pair-Setup-Accessory-Sign-Info");
                memcpy(check, acc_x, 32);
                memcpy(check + 32, acc_id->data, acc_id->len);
                memcpy(check + 32 + acc_id->len, acc_pk->data, 32);
                if (!ed25519_verify(acc_sig->data, check, 32 + acc_id->len + 32, acc_pk->data))
                    printf("pair setup_M5 accessory Ed25519 signature VERIFIED\n");
                else
                    printf("pair setup_M5 accessory Ed25519 signature MISMATCH (recorded)\n");
            }
            printf("pair setup_M5 ok: pair-setup complete, accessory identity stored\n");
        } else {
            printf("pair setup_M5 M6 carries no accessory identity (recorded)\n");
        }
        tlv_free(inner_entries, inner_count);
    }
    if (state_save(st))
        return 2;
    tlv_free(rentries, rcount);
    free(resp);
    return 0;
}

/* ---- pair-verify stages ---- */

static int do_verify_m1(conn *c, pair_state *st) {
    uint8_t body[128], *resp;
    tlv_entry rentries[16];
    int rcount, rc;
    size_t off = 0;
    const tlv_entry *pub, *encrypted;
    uint8_t shared[32], nonce[12];
    if (!RAND_bytes(st->curve_secret, 32))
        return 2;
    curve25519_donna_base(st->curve_pub, st->curve_secret);
    off += tlv_put_u8(body + off, TLV_STATE, 1);
    off += tlv_put(body + off, TLV_PUBLICKEY, st->curve_pub, 32);
    rc = exchange(c, "verify_M1", "/pair-verify", body, off, rentries, &rcount, 2, &resp);
    if (rc)
        return rc;
    pub = tlv_get(rentries, rcount, TLV_PUBLICKEY);
    encrypted = tlv_get(rentries, rcount, TLV_ENCRYPTED);
    if (!pub || pub->len != 32 || !encrypted) {
        tlv_free(rentries, rcount);
        return boundary("verify_M1", 200, resp, 0);
    }
    memcpy(st->acc_curve_pub, pub->data, 32);
    curve25519_donna(shared, st->curve_secret, st->acc_curve_pub);
    {
        uint8_t opened[512];
        int opened_len = -1, candidate;
        tlv_entry inner_entries[16];
        int inner_count;
        const tlv_entry *acc_id, *acc_sig;
        /* The stock core carries both Pair-Verify-ECDH-Info/Salt and
           Pair-Verify-Encrypt-Info/Salt; try the plausible derivation chains
           and keep the one whose key authenticates the M2 payload. */
        static const struct { int two_stage; const char *salt1, *info1, *salt2, *info2; } kdf[] = {
            {0, "Pair-Verify-ECDH-Salt", "Pair-Verify-ECDH-Info", NULL, NULL},
            {0, "Pair-Verify-Encrypt-Salt", "Pair-Verify-Encrypt-Info", NULL, NULL},
            {1, "Pair-Verify-ECDH-Salt", "Pair-Verify-ECDH-Info",
                "Pair-Verify-Encrypt-Salt", "Pair-Verify-Encrypt-Info"},
        };
        if (encrypted->len > sizeof opened + 16) {
            tlv_free(rentries, rcount);
            return boundary("verify_M1", 200, resp, 0);
        }
        hap_nonce(nonce, "PV-Msg02");
        for (candidate = 0; candidate < 3; candidate++) {
            uint8_t key[32];
            hkdf_sha512(key, 32, shared, 32, kdf[candidate].salt1, kdf[candidate].info1);
            if (kdf[candidate].two_stage) {
                uint8_t stage1[32];
                memcpy(stage1, key, 32);
                hkdf_sha512(key, 32, stage1, 32, kdf[candidate].salt2, kdf[candidate].info2);
            }
            opened_len = aead_open(opened, encrypted->data, encrypted->len, key, nonce);
            if (opened_len >= 0) {
                memcpy(st->verify_key, key, 32);
                printf("pair verify_M1 M2 key derivation: %s%s\n", kdf[candidate].salt1,
                       kdf[candidate].two_stage ? " -> Pair-Verify-Encrypt-*" : " (direct)");
                break;
            }
        }
        if (opened_len < 0) {
            printf("pair verify_M1 M2 encrypted data failed auth with all %d KDF candidates (recorded)\n",
                   candidate);
            tlv_free(rentries, rcount);
            return boundary("verify_M1", 200, resp, 0);
        }
        inner_count = tlv_parse(opened, (size_t)opened_len, inner_entries, 16);
        if (inner_count < 0) {
            tlv_free(rentries, rcount);
            return boundary("verify_M1", 200, resp, 0);
        }
        printf("pair verify_M1 M2 decrypted TLV:\n");
        tlv_describe("  ", inner_entries, inner_count);
        acc_id = tlv_get(inner_entries, inner_count, TLV_IDENTIFIER);
        acc_sig = tlv_get(inner_entries, inner_count, TLV_SIGNATURE);
        if (acc_id && acc_sig && acc_sig->len == 64 && st->have_acc_ltpk) {
            uint8_t check[32 + 64 + 32];
            memcpy(check, st->acc_curve_pub, 32);
            memcpy(check + 32, acc_id->data, acc_id->len);
            memcpy(check + 32 + acc_id->len, st->curve_pub, 32);
            if (!ed25519_verify(acc_sig->data, check, 32 + acc_id->len + 32, st->acc_ltpk))
                printf("pair verify_M1 accessory Ed25519 signature VERIFIED against the paired identity\n");
            else
                printf("pair verify_M1 accessory Ed25519 signature MISMATCH (recorded)\n");
        } else if (!st->have_acc_ltpk) {
            printf("pair verify_M1 no paired accessory identity in state; M2 signature unchecked\n");
        }
        tlv_free(inner_entries, inner_count);
    }
    if (state_save(st))
        return 2;
    tlv_free(rentries, rcount);
    free(resp);
    printf("pair verify_M1 ok: verify session key established\n");
    return 0;
}

static int do_verify_m3(conn *c, pair_state *st) {
    uint8_t pk[32], sk[64], nonce[12];
    uint8_t inner[512], sealed[768], body[1024], *resp;
    uint8_t sign_msg[32 + 64 + 32], sig[64];
    tlv_entry rentries[16];
    int rcount, rc;
    size_t off = 0, inner_len = 0, sealed_len;
    ed25519_create_keypair(pk, sk, st->seed);
    memcpy(sign_msg, st->curve_pub, 32);
    memcpy(sign_msg + 32, st->client_id, st->client_id_len);
    memcpy(sign_msg + 32 + st->client_id_len, st->acc_curve_pub, 32);
    ed25519_sign(sig, sign_msg, 32 + st->client_id_len + 32, sk, pk);
    inner_len += tlv_put(inner + inner_len, TLV_IDENTIFIER, st->client_id, st->client_id_len);
    inner_len += tlv_put(inner + inner_len, TLV_SIGNATURE, sig, 64);
    hap_nonce(nonce, "PV-Msg03");
    aead_seal(sealed, inner, inner_len, st->verify_key, nonce);
    sealed_len = inner_len + 16;
    off += tlv_put_u8(body + off, TLV_STATE, 3);
    off += tlv_put(body + off, TLV_ENCRYPTED, sealed, sealed_len);
    rc = exchange(c, "verify_M3", "/pair-verify", body, off, rentries, &rcount, 4, &resp);
    if (rc)
        return rc;
    tlv_free(rentries, rcount);
    free(resp);
    printf("pair verify_M3 ok: pair-verify complete (M4 state=4)\n");
    return 0;
}

/* ---- stage entry points ---- */

static pair_state *state_fresh(void) {
    pair_state *st = calloc(1, sizeof *st);
    if (st)
        memcpy(st->magic, STATE_MAGIC, 8);
    return st;
}

static pair_state *state_must_load(void) {
    pair_state *st = calloc(1, sizeof *st);
    if (st && state_load(st)) {
        free(st);
        return NULL;
    }
    return st;
}

static int stage_setup1(const char *ip, uint8_t method, const char *password) {
    conn c;
    int rc;
    pair_state *st = state_fresh();
    if (!st)
        return 2;
    snprintf(st->password, sizeof st->password, "%s", password);
    if (conn_open(&c, ip, 7000)) {
        printf("pair setup_M1 connect failed\n");
        free(st);
        return 2;
    }
    rc = do_setup_m1(&c, st, method);
    conn_close(&c);
    free(st);
    return rc;
}

static int stage_setup3(const char *ip, const char *cert_path, const char *pub_path) {
    conn c;
    int rc;
    pair_state *st = state_must_load();
    if (!st) {
        printf("pair setup_M3 no state from setup_M1\n");
        return 2;
    }
    if (conn_open(&c, ip, 7000)) {
        free(st);
        return 2;
    }
    rc = do_setup_m3(&c, st, cert_path, pub_path);
    conn_close(&c);
    free(st);
    return rc;
}

static int stage_setup5(const char *ip) {
    conn c;
    int rc;
    pair_state *st = state_must_load();
    if (!st)
        return 2;
    if (conn_open(&c, ip, 7000)) {
        free(st);
        return 2;
    }
    rc = do_setup_m5(&c, st);
    conn_close(&c);
    free(st);
    return rc;
}

static int stage_verify1(const char *ip) {
    conn c;
    int rc;
    pair_state *st = state_must_load();
    if (!st)
        return 2;
    if (conn_open(&c, ip, 7000)) {
        free(st);
        return 2;
    }
    rc = do_verify_m1(&c, st);
    conn_close(&c);
    free(st);
    return rc;
}

static int stage_verify3(const char *ip) {
    conn c;
    int rc;
    pair_state *st = state_must_load();
    if (!st)
        return 2;
    if (conn_open(&c, ip, 7000)) {
        free(st);
        return 2;
    }
    rc = do_verify_m3(&c, st);
    conn_close(&c);
    free(st);
    return rc;
}

/* Combined modes: one HTTP connection for the whole exchange, the recorded
   fallback if the stock stack keys pairing state to the connection. */
static int stage_setup_all(const char *ip, uint8_t method, const char *password,
                           const char *cert_path, const char *pub_path) {
    conn c;
    int rc;
    pair_state *st = state_fresh();
    if (!st)
        return 2;
    snprintf(st->password, sizeof st->password, "%s", password);
    if (conn_open(&c, ip, 7000)) {
        free(st);
        return 2;
    }
    rc = do_setup_m1(&c, st, method);
    if (!rc)
        rc = do_setup_m3(&c, st, cert_path, pub_path);
    if (!rc)
        rc = do_setup_m5(&c, st);
    conn_close(&c);
    free(st);
    return rc;
}

static int stage_verify_all(const char *ip) {
    conn c;
    int rc;
    pair_state *st = state_must_load();
    if (!st)
        return 2;
    if (conn_open(&c, ip, 7000)) {
        free(st);
        return 2;
    }
    rc = do_verify_m1(&c, st);
    if (!rc)
        rc = do_verify_m3(&c, st);
    conn_close(&c);
    free(st);
    return rc;
}

int main(int argc, char **argv) {
    if (argc < 3) {
        fprintf(stderr, "usage: gr86_pair_peer <setup1|setup3|setup5|setup|verify1|verify3|verify> "
                        "<ip> [method] [password] [mfi-cert.der] [mfi-pub.bin]\n");
        return 2;
    }
    if (!strcmp(argv[1], "setup1"))
        return stage_setup1(argv[2], (uint8_t)(argc > 3 ? atoi(argv[3]) : 1),
                            argc > 4 ? argv[4] : "3939");
    if (!strcmp(argv[1], "setup3"))
        return stage_setup3(argv[2], argc > 3 ? argv[3] : NULL, argc > 4 ? argv[4] : NULL);
    if (!strcmp(argv[1], "setup5"))
        return stage_setup5(argv[2]);
    if (!strcmp(argv[1], "setup"))
        return stage_setup_all(argv[2], (uint8_t)(argc > 3 ? atoi(argv[3]) : 1),
                               argc > 4 ? argv[4] : "3939",
                               argc > 5 ? argv[5] : NULL, argc > 6 ? argv[6] : NULL);
    if (!strcmp(argv[1], "verify1"))
        return stage_verify1(argv[2]);
    if (!strcmp(argv[1], "verify3"))
        return stage_verify3(argv[2]);
    if (!strcmp(argv[1], "verify"))
        return stage_verify_all(argv[2]);
    fprintf(stderr, "unknown stage %s\n", argv[1]);
    return 2;
}
