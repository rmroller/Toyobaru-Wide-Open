/* Ed25519 (RFC 8032) for the GR86 pair bench, vendored because the stock
   OpenSSL 1.0.2 has no Ed25519. Derived from TweetNaCl (public domain;
   Bernstein, van Gastel, Janssen, Lange, Schwabe, Smetsers —
   https://tweetnacl.cr.yp.to/), self-contained with its own SHA-512. */
#include <stdlib.h>
#include <string.h>
#include "ed25519.h"

typedef int64_t gf[16];

static const gf gf0 = {0};
static const gf gf1 = {1};
static const gf D = {0x78a3, 0x1359, 0x4dca, 0x75eb, 0xd8ab, 0x4141, 0x0a4d, 0x0070,
                     0xe898, 0x7779, 0x4079, 0x8cc7, 0xfe73, 0x2b6f, 0x6cee, 0x5203};
static const gf D2 = {0xf159, 0x26b2, 0x9b94, 0xebd6, 0xb156, 0x8283, 0x149a, 0x00e0,
                      0xd130, 0xeef3, 0x80f2, 0x198e, 0xfce7, 0x56df, 0xd9dc, 0x2406};
static const gf X = {0xd51a, 0x8f25, 0x2d60, 0xc956, 0xa7b2, 0x9525, 0xc760, 0x692c,
                     0xdc5c, 0xfdd6, 0xe231, 0xc0a4, 0x53fe, 0xcd6e, 0x36d3, 0x2169};
static const gf Y = {0x6658, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666,
                     0x6666, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666};
static const gf I = {0xa0b0, 0x4a0e, 0x1b27, 0xc4ee, 0xe478, 0xad2f, 0x1806, 0x2f43,
                     0xd7a7, 0x3dfb, 0x0099, 0x2b4d, 0xdf0b, 0x4fc1, 0x2480, 0x2b83};

/* ---- SHA-512 ---- */

static const uint64_t sha512_k[80] = {
    0x428a2f98d728ae22ULL, 0x7137449123ef65cdULL, 0xb5c0fbcfec4d3b2fULL, 0xe9b5dba58189dbbcULL,
    0x3956c25bf348b538ULL, 0x59f111f1b605d019ULL, 0x923f82a4af194f9bULL, 0xab1c5ed5da6d8118ULL,
    0xd807aa98a3030242ULL, 0x12835b0145706fbeULL, 0x243185be4ee4b28cULL, 0x550c7dc3d5ffb4e2ULL,
    0x72be5d74f27b896fULL, 0x80deb1fe3b1696b1ULL, 0x9bdc06a725c71235ULL, 0xc19bf174cf692694ULL,
    0xe49b69c19ef14ad2ULL, 0xefbe4786384f25e3ULL, 0x0fc19dc68b8cd5b5ULL, 0x240ca1cc77ac9c65ULL,
    0x2de92c6f592b0275ULL, 0x4a7484aa6ea6e483ULL, 0x5cb0a9dcbd41fbd4ULL, 0x76f988da831153b5ULL,
    0x983e5152ee66dfabULL, 0xa831c66d2db43210ULL, 0xb00327c898fb213fULL, 0xbf597fc7beef0ee4ULL,
    0xc6e00bf33da88fc2ULL, 0xd5a79147930aa725ULL, 0x06ca6351e003826fULL, 0x142929670a0e6e70ULL,
    0x27b70a8546d22ffcULL, 0x2e1b21385c26c926ULL, 0x4d2c6dfc5ac42aedULL, 0x53380d139d95b3dfULL,
    0x650a73548baf63deULL, 0x766a0abb3c77b2a8ULL, 0x81c2c92e47edaee6ULL, 0x92722c851482353bULL,
    0xa2bfe8a14cf10364ULL, 0xa81a664bbc423001ULL, 0xc24b8b70d0f89791ULL, 0xc76c51a30654be30ULL,
    0xd192e819d6ef5218ULL, 0xd69906245565a910ULL, 0xf40e35855771202aULL, 0x106aa07032bbd1b8ULL,
    0x19a4c116b8d2d0c8ULL, 0x1e376c085141ab53ULL, 0x2748774cdf8eeb99ULL, 0x34b0bcb5e19b48a8ULL,
    0x391c0cb3c5c95a63ULL, 0x4ed8aa4ae3418acbULL, 0x5b9cca4f7763e373ULL, 0x682e6ff3d6b2b8a3ULL,
    0x748f82ee5defb2fcULL, 0x78a5636f43172f60ULL, 0x84c87814a1f0ab72ULL, 0x8cc702081a6439ecULL,
    0x90befffa23631e28ULL, 0xa4506cebde82bde9ULL, 0xbef9a3f7b2c67915ULL, 0xc67178f2e372532bULL,
    0xca273eceea26619cULL, 0xd186b8c721c0c207ULL, 0xeada7dd6cde0eb1eULL, 0xf57d4f7fee6ed178ULL,
    0x06f067aa72176fbaULL, 0x0a637dc5a2c898a6ULL, 0x113f9804bef90daeULL, 0x1b710b35131c471bULL,
    0x28db77f523047d84ULL, 0x32caab7b40c72493ULL, 0x3c9ebe0a15c9bebcULL, 0x431d67c49c100d4cULL,
    0x4cc5d4becb3e42b6ULL, 0x597f299cfc657e2aULL, 0x5fcb6fab3ad6faecULL, 0x6c44198c4a475817ULL
};

static const uint8_t sha512_iv[64] = {
    0x6a, 0x09, 0xe6, 0x67, 0xf3, 0xbc, 0xc9, 0x08, 0xbb, 0x67, 0xae, 0x85, 0x84, 0xca, 0xa7, 0x3b,
    0x3c, 0x6e, 0xf3, 0x72, 0xfe, 0x94, 0xf8, 0x2b, 0xa5, 0x4f, 0xf5, 0x3a, 0x5f, 0x1d, 0x36, 0xf1,
    0x51, 0x0e, 0x52, 0x7f, 0xad, 0xe6, 0x82, 0xd1, 0x9b, 0x05, 0x68, 0x8c, 0x2b, 0x3e, 0x6c, 0x1f,
    0x1f, 0x83, 0xd9, 0xab, 0xfb, 0x41, 0xbd, 0x6b, 0x5b, 0xe0, 0xcd, 0x19, 0x13, 0x7e, 0x21, 0x79
};

static uint64_t load64_be(const uint8_t *x) {
    uint64_t u = 0;
    int i;
    for (i = 0; i < 8; i++) u = (u << 8) | x[i];
    return u;
}

static void store64_be(uint8_t *x, uint64_t u) {
    int i;
    for (i = 7; i >= 0; --i) { x[i] = (uint8_t)u; u >>= 8; }
}

#define ROTR64(x, c) (((x) >> (c)) | ((x) << (64 - (c))))
#define SHA_CH(x, y, z) (((x) & (y)) ^ (~(x) & (z)))
#define SHA_MAJ(x, y, z) (((x) & (y)) ^ ((x) & (z)) ^ ((y) & (z)))
#define SHA_SUM0(x) (ROTR64(x, 28) ^ ROTR64(x, 34) ^ ROTR64(x, 39))
#define SHA_SUM1(x) (ROTR64(x, 14) ^ ROTR64(x, 18) ^ ROTR64(x, 41))
#define SHA_SIG0(x) (ROTR64(x, 1) ^ ROTR64(x, 8) ^ ((x) >> 7))
#define SHA_SIG1(x) (ROTR64(x, 19) ^ ROTR64(x, 61) ^ ((x) >> 6))

static int sha512_blocks(uint8_t *state, const uint8_t *in, uint64_t inlen) {
    uint64_t z[8], b[8], a[8], w[16], t;
    int i, j;
    for (i = 0; i < 8; i++) z[i] = a[i] = load64_be(state + 8 * i);
    while (inlen >= 128) {
        for (i = 0; i < 16; i++) w[i] = load64_be(in + 8 * i);
        for (i = 0; i < 80; i++) {
            for (j = 0; j < 8; j++) b[j] = a[j];
            t = a[7] + SHA_SUM1(a[4]) + SHA_CH(a[4], a[5], a[6]) + sha512_k[i] + w[i % 16];
            b[7] = t + SHA_SUM0(a[0]) + SHA_MAJ(a[0], a[1], a[2]);
            b[3] += t;
            for (j = 0; j < 8; j++) a[(j + 1) % 8] = b[j];
            if (i % 16 == 15)
                for (j = 0; j < 16; j++)
                    w[j] += w[(j + 9) % 16] + SHA_SIG0(w[(j + 1) % 16]) + SHA_SIG1(w[(j + 14) % 16]);
        }
        for (i = 0; i < 8; i++) { a[i] += z[i]; z[i] = a[i]; }
        in += 128;
        inlen -= 128;
    }
    for (i = 0; i < 8; i++) store64_be(state + 8 * i, z[i]);
    return (int)inlen;
}

static void sha512(uint8_t *out, const uint8_t *in, uint64_t inlen) {
    uint8_t h[64], x[256];
    uint64_t i, bits = inlen;
    for (i = 0; i < 64; i++) h[i] = sha512_iv[i];
    sha512_blocks(h, in, inlen);
    in += inlen;
    inlen &= 127;
    in -= inlen;
    for (i = 0; i < 256; i++) x[i] = 0;
    for (i = 0; i < inlen; i++) x[i] = in[i];
    x[inlen] = 128;
    inlen = 256 - 128 * (inlen < 112);
    x[inlen - 9] = (uint8_t)(bits >> 61);
    store64_be(x + inlen - 8, bits << 3);
    sha512_blocks(h, x, inlen);
    for (i = 0; i < 64; i++) out[i] = h[i];
}

/* ---- field arithmetic ---- */

static void carry25519(gf o) {
    int i;
    int64_t c;
    for (i = 0; i < 16; i++) {
        o[i] += (1LL << 16);
        c = o[i] >> 16;
        o[(i + 1) * (i < 15)] += c - 1 + 37 * (c - 1) * (i == 15);
        o[i] -= c << 16;
    }
}

static void select25519(gf p, gf q, int b) {
    int64_t t, c = ~(b - 1);
    int i;
    for (i = 0; i < 16; i++) {
        t = c & (p[i] ^ q[i]);
        p[i] ^= t;
        q[i] ^= t;
    }
}

static void pack25519(uint8_t *o, const gf n) {
    int i, j, b;
    gf m, t;
    for (i = 0; i < 16; i++) t[i] = n[i];
    carry25519(t);
    carry25519(t);
    carry25519(t);
    for (j = 0; j < 2; j++) {
        m[0] = t[0] - 0xffed;
        for (i = 1; i < 15; i++) {
            m[i] = t[i] - 0xffff - ((m[i - 1] >> 16) & 1);
            m[i - 1] &= 0xffff;
        }
        m[15] = t[15] - 0x7fff - ((m[14] >> 16) & 1);
        b = (m[15] >> 16) & 1;
        m[14] &= 0xffff;
        select25519(t, m, 1 - b);
    }
    for (i = 0; i < 16; i++) {
        o[2 * i] = t[i] & 0xff;
        o[2 * i + 1] = t[i] >> 8;
    }
}

static int verify32(const uint8_t *x, const uint8_t *y) {
    uint32_t d = 0;
    int i;
    for (i = 0; i < 32; i++) d |= x[i] ^ y[i];
    return (1 & ((d - 1) >> 8)) - 1;
}

static int neq25519(const gf a, const gf b) {
    uint8_t c[32], d[32];
    pack25519(c, a);
    pack25519(d, b);
    return verify32(c, d);
}

static uint8_t par25519(const gf a) {
    uint8_t d[32];
    pack25519(d, a);
    return d[0] & 1;
}

static void unpack25519(gf o, const uint8_t *n) {
    int i;
    for (i = 0; i < 16; i++) o[i] = n[2 * i] + ((int64_t)n[2 * i + 1] << 8);
    o[15] &= 0x7fff;
}

static void fadd(gf o, const gf a, const gf b) { int i; for (i = 0; i < 16; i++) o[i] = a[i] + b[i]; }
static void fsub(gf o, const gf a, const gf b) { int i; for (i = 0; i < 16; i++) o[i] = a[i] - b[i]; }
static void fset(gf o, const gf a) { int i; for (i = 0; i < 16; i++) o[i] = a[i]; }

static void fmul(gf o, const gf a, const gf b) {
    int64_t t[31];
    int i, j;
    for (i = 0; i < 31; i++) t[i] = 0;
    for (i = 0; i < 16; i++)
        for (j = 0; j < 16; j++) t[i + j] += a[i] * b[j];
    for (i = 0; i < 15; i++) t[i] += 38 * t[i + 16];
    for (i = 0; i < 16; i++) o[i] = t[i];
    carry25519(o);
    carry25519(o);
}

static void fsqr(gf o, const gf a) { fmul(o, a, a); }

static void inv25519(gf o, const gf in) {
    gf c;
    int a;
    for (a = 0; a < 16; a++) c[a] = in[a];
    for (a = 253; a >= 0; a--) {
        fsqr(c, c);
        if (a != 2 && a != 4) fmul(c, c, in);
    }
    for (a = 0; a < 16; a++) o[a] = c[a];
}

static void pow2523(gf o, const gf in) {
    gf c;
    int a;
    for (a = 0; a < 16; a++) c[a] = in[a];
    for (a = 250; a >= 0; a--) {
        fsqr(c, c);
        if (a != 1) fmul(c, c, in);
    }
    for (a = 0; a < 16; a++) o[a] = c[a];
}

/* ---- group operations ---- */

static const uint8_t L[32] = {0xed, 0xd3, 0xf5, 0x5c, 0x1a, 0x63, 0x12, 0x58,
                              0xd6, 0x9c, 0xf7, 0xa2, 0xde, 0xf9, 0xde, 0x14,
                              0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0x10};

static void modL(uint8_t *r, int64_t x[64]) {
    int64_t carry;
    int i, j;
    for (i = 63; i >= 32; --i) {
        carry = 0;
        for (j = i - 32; j < i - 12; ++j) {
            x[j] += carry - 16 * x[i] * L[j - (i - 32)];
            carry = (x[j] + 128) >> 8;
            x[j] -= carry << 8;
        }
        x[j] += carry;
        x[i] = 0;
    }
    carry = 0;
    for (j = 0; j < 32; j++) {
        x[j] += carry - (x[31] >> 4) * L[j];
        carry = x[j] >> 8;
        x[j] &= 255;
    }
    for (j = 0; j < 32; j++) x[j] -= carry * L[j];
    for (i = 0; i < 32; i++) {
        x[i + 1] += x[i] >> 8;
        r[i] = x[i] & 255;
    }
}

static void reduce(uint8_t *r) {
    int64_t x[64];
    int i;
    for (i = 0; i < 64; i++) x[i] = (uint64_t)r[i];
    for (i = 0; i < 64; i++) r[i] = 0;
    modL(r, x);
}

static void point_add(gf p[4], gf q[4]) {
    gf a, b, c, d, t, e, f, g, h;
    fsub(a, p[1], p[0]);
    fsub(t, q[1], q[0]);
    fmul(a, a, t);
    fadd(b, p[0], p[1]);
    fadd(t, q[0], q[1]);
    fmul(b, b, t);
    fmul(c, p[3], q[3]);
    fmul(c, c, D2);
    fmul(d, p[2], q[2]);
    fadd(d, d, d);
    fsub(e, b, a);
    fsub(f, d, c);
    fadd(g, d, c);
    fadd(h, b, a);
    fmul(p[0], e, f);
    fmul(p[1], h, g);
    fmul(p[2], g, f);
    fmul(p[3], e, h);
}

static void cswap(gf p[4], gf q[4], uint8_t b) {
    int i;
    for (i = 0; i < 4; i++) select25519(p[i], q[i], b);
}

static void pack_point(uint8_t *r, gf p[4]) {
    gf tx, ty, zi;
    inv25519(zi, p[2]);
    fmul(tx, p[0], zi);
    fmul(ty, p[1], zi);
    pack25519(r, ty);
    r[31] ^= par25519(tx) << 7;
}

static void scalarmult(gf p[4], gf q[4], const uint8_t *s) {
    int i;
    fset(p[0], gf0);
    fset(p[1], gf1);
    fset(p[2], gf1);
    fset(p[3], gf0);
    for (i = 255; i >= 0; --i) {
        uint8_t b = (s[i / 8] >> (i & 7)) & 1;
        cswap(p, q, b);
        point_add(q, p);
        point_add(p, p);
        cswap(p, q, b);
    }
}

static void scalarbase(gf p[4], const uint8_t *s) {
    gf q[4];
    fset(q[0], X);
    fset(q[1], Y);
    fset(q[2], gf1);
    fmul(q[3], X, Y);
    scalarmult(p, q, s);
}

static int unpackneg(gf r[4], const uint8_t p[32]) {
    gf t, chk, num, den, den2, den4, den6;
    fset(r[2], gf1);
    unpack25519(r[1], p);
    fsqr(num, r[1]);
    fmul(den, num, D);
    fsub(num, num, r[2]);
    fadd(den, r[2], den);
    fsqr(den2, den);
    fsqr(den4, den2);
    fmul(den6, den4, den2);
    fmul(t, den6, num);
    fmul(t, t, den);
    pow2523(t, t);
    fmul(t, t, num);
    fmul(t, t, den);
    fmul(t, t, den);
    fmul(r[0], t, den);
    fsqr(chk, r[0]);
    fmul(chk, chk, den);
    if (neq25519(chk, num)) fmul(r[0], r[0], I);
    fsqr(chk, r[0]);
    fmul(chk, chk, den);
    if (neq25519(chk, num)) return -1;
    if (par25519(r[0]) == (p[31] >> 7)) fsub(r[0], gf0, r[0]);
    fmul(r[3], r[0], r[1]);
    return 0;
}

/* ---- public API ---- */

void ed25519_create_keypair(uint8_t *pk, uint8_t *sk, const uint8_t *seed) {
    uint8_t d[64];
    gf p[4];
    int i;
    memcpy(sk, seed, 32);
    sha512(d, seed, 32);
    d[0] &= 248;
    d[31] &= 127;
    d[31] |= 64;
    scalarbase(p, d);
    pack_point(pk, p);
    for (i = 0; i < 32; i++) sk[32 + i] = pk[i];
}

void ed25519_sign(uint8_t *sig, const uint8_t *msg, size_t msglen,
                  const uint8_t *sk, const uint8_t *pk) {
    uint8_t d[64], h[64], r[64];
    int64_t x[64];
    gf p[4];
    size_t i;
    int j;
    sha512(d, sk, 32);
    d[0] &= 248;
    d[31] &= 127;
    d[31] |= 64;
    {
        uint8_t *sm = malloc(64 + msglen);
        if (!sm) { memset(sig, 0, 64); return; }
        /* r = H(d[32..64] || msg) */
        memcpy(sm, d + 32, 32);
        memcpy(sm + 32, msg, msglen);
        sha512(r, sm, 32 + msglen);
        reduce(r);
        scalarbase(p, r);
        pack_point(sig, p);
        /* h = H(R || pk || msg) */
        memcpy(sm, sig, 32);
        memcpy(sm + 32, pk, 32);
        memcpy(sm + 64, msg, msglen);
        sha512(h, sm, 64 + msglen);
        free(sm);
    }
    reduce(h);
    for (i = 0; i < 64; i++) x[i] = 0;
    for (i = 0; i < 32; i++) x[i] = (uint64_t)r[i];
    for (i = 0; i < 32; i++)
        for (j = 0; j < 32; j++) x[i + j] += h[i] * (uint64_t)d[j];
    modL(sig + 32, x);
}

int ed25519_verify(const uint8_t *sig, const uint8_t *msg, size_t msglen, const uint8_t *pk) {
    uint8_t t[32], h[64];
    gf p[4], q[4];
    uint8_t *sm;
    size_t i;
    int rc = -1;
    if (unpackneg(q, pk)) return -1;
    sm = malloc(64 + msglen);
    if (!sm) return -1;
    for (i = 0; i < 32; i++) sm[i] = sig[i];
    for (i = 0; i < 32; i++) sm[32 + i] = pk[i];
    for (i = 0; i < msglen; i++) sm[64 + i] = msg[i];
    sha512(h, sm, 64 + msglen);
    reduce(h);
    scalarmult(p, q, h);
    scalarbase(q, sig + 32);
    point_add(p, q);
    pack_point(t, p);
    if (!verify32(sig, t)) rc = 0;
    free(sm);
    return rc;
}
