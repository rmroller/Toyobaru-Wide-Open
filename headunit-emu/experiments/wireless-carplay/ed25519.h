#ifndef ED25519_H
#define ED25519_H

#include <stddef.h>
#include <stdint.h>

/* sk is 64 bytes (seed || public key), matching the TweetNaCl layout. */
void ed25519_create_keypair(uint8_t *pk, uint8_t *sk, const uint8_t *seed);
void ed25519_sign(uint8_t *sig, const uint8_t *msg, size_t msglen,
                  const uint8_t *sk, const uint8_t *pk);
int ed25519_verify(const uint8_t *sig, const uint8_t *msg, size_t msglen, const uint8_t *pk);

#endif
