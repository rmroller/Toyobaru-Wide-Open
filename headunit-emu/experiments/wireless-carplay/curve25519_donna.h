#ifndef CURVE25519_DONNA_H
#define CURVE25519_DONNA_H

#include <stdint.h>

/* X25519 shared secret: out = secret * basepoint. basepoint of all-9s is the
   standard base point. */
void curve25519_donna(uint8_t *out, const uint8_t *secret, const uint8_t *basepoint);
void curve25519_donna_base(uint8_t *out, const uint8_t *secret);

#endif
