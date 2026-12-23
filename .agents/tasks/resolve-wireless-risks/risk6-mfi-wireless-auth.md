# Risk 6 — MFi authentication for wireless CarPlay

**Verdict: RESOLVED** — the wireless pairing path (pair-setup/pair-verify → MFiSAP) requires exactly two
primitives from the Apple auth coprocessor — the accessory MFi certificate and ECDSA signatures — and obtains
them through the *same* library chain that serves the wired iAP2 path. Every element of that chain is already
linked into the stock `carplayd`, the chip device node exists on the live unit, chip access is serialized
against the wired consumer by design, and no stock config key gates or blocks wireless pairing. Nothing in the
stock image blocks it. [V]

Basis: sha256-verified dump `local-data/hu-dump-2026-12-20` (rootfs.tar.gz sha256 B00662E36D…, unit gr-mrb-64,
US 2023 GR86, TG1CMM160-980 image); static analysis of extracted members under
`local-data/wireless-plan-extract/` (pyelftools 0.33 + capstone 5.0.7); no hardware touched. Analysis date
2026-12-21. Tags: [V] verified from dump or bench, [I] inferred, [GAP] unknown.

## The wireless pairing path, end to end [V]

| Stage | Component | Evidence (member of rootfs.tar.gz; offsets are file offsets) |
|---|---|---|
| HTTP endpoints | `/pair-setup` (0x135092), `/pair-verify` (0x13509e), `/auth-setup` (0x1351d0) in the Apple core | `rootfs/lib64/libcarplay-plugin-core.so` |
| Pairing crypto | full pair-setup (M1–M5) / pair-verify (M1–M4) string sets incl. `MFi-Pair-Setup-Info/Salt` (0x11c58d/0x11c5a1), `Pair-Setup-Accessory-Sign-Info` (0x11c050), `Pair-Verify-ECDH-Info/Salt` (0x11ba49/0x11ba5f), `### Pair-verify server bad auth tag` (0x11bd70) | same |
| MFi exchange | `MFiSAP_Create` 0x302acba060, `MFiSAP_Exchange` 0x302acba160 (1114 B), `MFiSAP_CopyCertificate`, `MFiSAP_Encrypt/Decrypt`, `MFiSAP_Delete` — defined and exported in the core (string table 0x14f75–0x14ff1) | same |
| Platform hooks | core imports `MFiPlatform_Initialize`, `MFiPlatform_CopyCertificate`, `MFiPlatform_CreateSignature` (undefined dynsyms; string table 0x11922/0x1193e/0x178bc) | same |
| Platform implementation | `libcarplay-plugin.so` exports all three plus `MFiPlatform_Finalize` and `_Certificate::Create/Check/Release`; DT_NEEDED `libipod-auth.so` + `libipod-auth-com.so` | `rootfs/lib64/libcarplay-plugin.so` |
| Chip driver | `AuthenticationGetCertificate`, `AuthenticationGetSignatureData`, `AuthenticationGetSerialNumber`, `AuthenticationCPAutoDetect`, … exported; config read via `libpfcfg` keys `IPOD_AUTH_*` (0x432c–0x43cd) | `rootfs/lib64/libipod-auth.so` |
| I2C transport | `iPodAuthComOpen/Read/Write/Ioctl` on the configured device, `I2C_SLAVE_ADDR` (0x20eb), GPIO via `/sys/class/gpio` (0x1e60), `flock` imported | `rootfs/lib64/libipod-auth-com.so` |
| Chip config | `IPOD_AUTH_DEV_NAME /dev/i2c-1`, `IPOD_AUTH_IOCTL_REG 16`, GPIOs `-1` (unused), `IPOD_AUTH_CP_AUTODETECT 1` (auto-detect for coprocessor 2.0C and above, per in-file comment; `…cannot be read for 2.0B Copro` string at libipod-auth.so 0x3d70 confirms 2.0B/2.0C handling) | `etc/pfcfg/IPOD_AUTH.cfg` |
| Factory selftest | `kns_appleic` → `AuthenticationSelftest` ("Success"/"Failed", 0xaf0/0xb10) | `rootfs/usr/bin/kns_appleic` |

Disassembly verification of the delegation chain (capstone, call-target resolution through PLT):

- `MFiSAP_Exchange` performs ECDH (`curve25519_donna` ×2), SHA-1 key derivation, then calls
  `MFiPlatform_CreateSignature` (0x302acba352) and `MFiPlatform_CopyCertificate` (0x302acba36c), then
  AES-CTR — i.e. the auth chip signs the MFiSAP handshake; the chip is not optional on this path.
- `PairingSessionSavePeer` also calls `MFiPlatform_CreateSignature` (0x302ac6484b) and
  `MFiPlatform_CopyCertificate` (0x302ac648a2) — accessory identity is re-anchored to the chip when a peer
  pairing record is saved.
- `MFiPlatform_Initialize` is called once from the `AirPlayReceiverServer` create path (0x302acee193, first
  static function after exported `AirPlayReceiverServerSetLogLevel`) — chip/cert init happens at `carplayd`
  server startup, not per session.
- In `libcarplay-plugin.so`: `MFiPlatform_CopyCertificate` → `AuthenticationGetCertificate`;
  `MFiPlatform_CreateSignature` → `AuthenticationGetSignatureData` (direct call targets, verified). Startup
  logs confirm the semantics: `MFi cert is not initialized yet!!`, `Error in MFi certificate initialization.
  Please check gpio settings`, `MFi cert was already initialized` (0x178aa–0x17ec8) — the cert is fetched
  from the chip once and cached by `_Certificate::Create`.

So the wireless path requires from the auth chip: **(1) the accessory MFi X.509 certificate and (2) ECDSA
signatures over pairing challenges** — the identical two primitives the wired iAP2 path uses
(`libipod-iap2-session.so` imports the same `AuthenticationGetCertificate`/`AuthenticationGetSignatureData`
and links `libipod-auth.so`; DT_NEEDED verified).

## Nothing in the stock image blocks it [V]

- **Link closure is complete.** `carplayd` → `libcarplay-plugin-core.so` → `libcarplay-plugin.so` →
  `libipod-auth.so` → `libipod-auth-com.so` → `/dev/i2c-1`. All DT_NEEDED entries resolve to stock members;
  no wireless-only dependency is missing. The wired and wireless auth consumers coexist: `iap2_service` links
  `libipod-auth.so` via `libipod-iap2-session.so`, `carplayd` via the platform plugin.
- **Chip node exists live.** `/dev/i2c-1` (char 89:1) present in `inventory/dev_full_ls.txt`; `carplayd`
  (PID 1459) and `iap2_service` (PID 1273) running in `inventory/ps_aux.txt`; `ipod-auth.target` drives the
  wired path in production [V]. The plan report records that the final authenticated iPhone session was not
  yet verified on the bench, so chip *success* at runtime is [I] from the presence of the running production
  auth services and the factory selftest tool — not from a captured session.
- **Concurrent chip access is designed for, not blocked.** `libipod-auth.so` serializes chip transactions
  with a named POSIX semaphore `/iPodAuthSyncSem` (exported `g_iPodAuthSyncSem`; `sem_open`/`sem_wait`/
  `sem_post` imports; name string at 0x171c; `Semaphore Lock Error` 0x3b20), and `libipod-auth-com.so` takes
  `flock` on the device. A wired iAP2 auth in progress can delay, but not prevent, a wireless pair-verify. [V]
- **No config gate on pairing.** `etc/pfcfg/carplay.cfg` contains no auth/pairing keys at all. The only
  wireless-flagged item, the commented `#extended-features-1 vocoderInfo //Required when accessory supports
  CarPlay over wireless.`, gates codec advertisement, not pairing or MFi auth. `IPOD_AUTH.cfg` is
  transport-agnostic. [V]
- **Pairing records persist.** `core-keychain-Path /data`; live `inventory/mount.txt` shows `/dev/vdd on
  /data type ext4 (rw,noatime,…)` — pairing keys survive reboot, no per-boot re-pairing forced by the image.
  [V]
- **Failure behavior is non-fatal at init.** A failed chip init logs `Error in MFi certificate
  initialization` and leaves the cert uninitialized; pairing then fails at `MFiPlatform_CopyCertificate`
  with `MFi cert is not initialized yet!!`. This is a diagnosable runtime state (DLT), not a silent or
  permanent block; confirming the chip answers on this unit is a one-command bench check (`kns_appleic`
  selftest), not new software. [V for the code paths and log strings; I for the composite runtime behavior]

## Residual gaps (do not change the verdict)

- **End-to-end proof** [GAP → bench]: an actual iPhone completing pair-setup/pair-verify over the emulated
  wireless session. This is already the plan's validation step 8/full-stack rehearsal; the auth-chip question
  itself is answered statically above.
- **`MFiSAP_*` internal dispatch** [I]: no direct `call` sites of `MFiSAP_Create/Exchange` were found in the
  core — they are reached indirectly (function pointers from the HomeKit-style pairing handlers, consistent
  with the exported symbols and the `/pair-setup`/`/pair-verify` endpoints). The delegation chain
  `MFiSAP_Exchange → MFiPlatform_* → AuthenticationGet* → /dev/i2c-1` is nonetheless call-verified at every
  hop. [V for the hops, I for the indirect entry]
- **Chip timing under load** [GAP → bench]: pair-verify adds chip transactions on top of any concurrent
  wired iAP2 auth; semaphore wait behavior under contention is unmeasured. Worst case is a retried/delayed
  pair-verify, per the retry loops in `iap_authentication.c` (`…failed with maximum retries %d`,
  libipod-auth.so 0x3aa0/0x3af0). [V for the retry logic, GAP for measured behavior]

## Evidence artifacts

All offsets above are reproducible against `local-data/wireless-plan-extract/rootfs/…` members of the
sha256-verified `rootfs.tar.gz` (B00662E36D…, MANIFEST.txt). Analysis scripts were ephemeral
(pyelftools/capstone, `%TEMP%`); re-derivation: dump `.dynsym`/`.rela.plt` of the three libraries, then
linear-sweep `.text` for `call rel32` targets into the `MFiSAP_*`/`MFiPlatform_*` stubs. Live-unit citations:
`inventory/dev_full_ls.txt` (i2c-1), `inventory/mount.txt` (/data), `inventory/ps_aux.txt` (PIDs),
`inventory/netstat_tlnp.txt` (:7000) — all sha256-listed in MANIFEST.txt.
