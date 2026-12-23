/* X25519 (RFC 7748) for the GR86 pair bench, vendored because the stock
   OpenSSL 1.0.2 has no Curve25519. Derived from TweetNaCl (public domain;
   Bernstein, van Gastel, Janssen, Lange, Schwabe, Smetsers —
   https://tweetnacl.cr.yp.to/), the same field arithmetic the stock core's
   curve25519_donna implements. */
#include <string.h>
#include "curve25519_donna.h"

typedef int64_t gf[16];

static const gf gf1 = {1};
static const gf c121665 = {0xDB41, 1};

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

static void unpack25519(gf o, const uint8_t *n) {
    int i;
    for (i = 0; i < 16; i++) o[i] = n[2 * i] + ((int64_t)n[2 * i + 1] << 8);
    o[15] &= 0x7fff;
}

static void add(gf o, const gf a, const gf b) { int i; for (i = 0; i < 16; i++) o[i] = a[i] + b[i]; }
static void sub(gf o, const gf a, const gf b) { int i; for (i = 0; i < 16; i++) o[i] = a[i] - b[i]; }

static void mul(gf o, const gf a, const gf b) {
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

static void sqr(gf o, const gf a) { mul(o, a, a); }

static void inv25519(gf o, const gf in) {
    gf c;
    int a;
    for (a = 0; a < 16; a++) c[a] = in[a];
    for (a = 253; a >= 0; a--) {
        sqr(c, c);
        if (a != 2 && a != 4) mul(c, c, in);
    }
    for (a = 0; a < 16; a++) o[a] = c[a];
}

void curve25519_donna(uint8_t *out, const uint8_t *secret, const uint8_t *basepoint) {
    uint8_t z[32];
    int64_t r, i;
    gf a, b, c, d, e, f, x;
    for (i = 0; i < 31; i++) z[i] = secret[i];
    z[31] = (secret[31] & 127) | 64;
    z[0] &= 248;
    unpack25519(x, basepoint);
    for (i = 0; i < 16; i++) {
        b[i] = x[i];
        d[i] = a[i] = c[i] = 0;
    }
    a[0] = d[0] = 1;
    for (i = 254; i >= 0; --i) {
        r = (z[i >> 3] >> (i & 7)) & 1;
        select25519(a, b, r);
        select25519(c, d, r);
        add(e, a, c);
        sub(a, a, c);
        add(c, b, d);
        sub(b, b, d);
        sqr(d, e);
        sqr(f, a);
        mul(a, c, a);
        mul(c, b, e);
        add(e, a, c);
        sub(a, a, c);
        sqr(b, a);
        sub(c, d, f);
        mul(a, c, c121665);
        add(a, a, d);
        mul(c, c, a);
        mul(a, d, f);
        mul(d, b, x);
        sqr(b, e);
        select25519(a, b, r);
        select25519(c, d, r);
    }
    inv25519(c, c);
    mul(a, a, c);
    (void)gf1;
    pack25519(out, a);
}

void curve25519_donna_base(uint8_t *out, const uint8_t *secret) {
    static const uint8_t nine[32] = {9};
    curve25519_donna(out, secret, nine);
}
