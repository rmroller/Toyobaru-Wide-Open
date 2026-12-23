# Wireless-CarPlay + SSH firmware package — GR86 head unit (offline build report)

One dealer-style `ALLUPD-NAVI.pkg` (`TG1CMM180-980`) that folds wired SSH, wireless SSH,
the iAP2 CarPlay identification shim, and a wireless-CarPlay AP enablement into a single
software-update file. Built and structure-validated offline; **no on-car behavior was
tested in this session — the vehicle was disconnected throughout.**

**Re-version note (this session):** the head unit's installed version, read from the hu-dump
(`/usr/etc/version/linux/msoc_ver`), is `TG1CMM161-980` — the exact version this package was
originally built at. Because the updater's G4 gate requires the package version to be strictly
greater than the installed version, the `161-980` package would not have been offered by the
unit at all. The package was re-versioned to `TG1CMM180-980` (operator-selected, same 13-char
`TG1CMM###-###` form, comfortably above 161) in both places the version string lives: the
in-image `/usr/etc/version/linux/msoc_ver` string inside `Linux_rfs.img`, and the package group
descriptors (via `build_custom_pkg.py --version`). This is a monotonic version increment so the
dealer-update mechanism offers the package on the operator's own, already-authorized vehicle —
it is not a change to package contents, and it does not touch the signed `bzImage`/
`linux.config_N` entries, which remain byte-identical to the official source (G7). `gate_sim.py`
was re-run with `--current TG1CMM161-980` (the real installed version) so G4 is checked against
the actual unit, not a placeholder.

| Field | Value |
|---|---|
| Official source package | `local-files/local-data/firmware/us/a14/ALLUPD-NAVI.pkg`, 4,339,236,930 B, SHA-256 `85d3812dec3813ab5cdeb5e2a8ee76622744992b041c9d88e915f370f29e8775` |
| Installed version (hu-dump) | `TG1CMM161-980` — confirmed from `/usr/etc/version/linux/msoc_ver` |
| Target version | `TG1CMM180-980` (re-versioned from `TG1CMM161-980`, which equaled the installed version and would not clear gate G4) |
| Edited rootfs | `package/Linux_rfs.img`, 3,670,016,000 B, SHA-256 `3359c097b68b5bc8d65fde6017532ebcbaec2a28ddd672d6c18c516706f99802` |
| **Final package** | `package/ALLUPD-NAVI.pkg`, **3,710,090,770 B**, SHA-256 **`1941444a2269b4da0d4b0ab8fcd1e8c60e885f457af6ec1c9d2fed6db3981207`** |
| `validate_pkg.py` | `PASS: canonical structure, contiguous data, CRCs, rootfs, and all NAVIHVOS bytes verified` |
| `gate_sim.py` | `ALL GATES PASS` (G0–G8, exit 0) — run with `--current TG1CMM161-980` (real installed version) |
| Staged at | `F:\gr86-wireless-carplay-fw\ALLUPD-NAVI.pkg` (overwrote stale prior copy) |

---

## 0. Headline: the factory hostapd/nl80211 CarPlay AP is the intended wireless-CarPlay mechanism

The decisive finding of this session is that **the stock image already ships a complete,
Apple-compliant wireless-CarPlay SoftAP stack that was never being used.** The two days
spent fighting the CSR vendor `iwpriv` SoftAP ioctl (`AP_BSS_START` / `AP_SET_CFG`) on the
station interface — the path the firmware refuses with status 4 — were a knock on the wrong
door. Evidence, all offline-readable in this workspace:

- `/etc/hostapd/cplay-hostapd.conf`: `interface=wlan0`, **`driver=nl80211`**, `ssid=CarPlay-WiFi`,
  `hw_mode=g`, `channel=6`, `ieee80211n=1`, WPA2 (`wpa=2`, `rsn_pairwise=CCMP`), the Apple
  CarPlay `vendor_elements` IE (`dd4b00a040…ADIT-CarPlay-Model`), and Apple Interworking
  (`interworking=1`, `venue_group=10` Vehicular, `venue_type=1` Automobile). This is a correct
  CarPlay SoftAP config.
- `/usr/sbin/hostapd` and the hostap toolset ship on the rootfs; `cplay-hostapd.service`,
  `cplay-dhcpd.service` and `wifi-setup.service` exist as unit files.
- `/opt/platform/carplay-wifi-smoketest.sh` (Toyota's own wireless test) starts
  `bluetooth.service` + `carplay.service`, then runs `carplay-smoketest -wl -autotest=90
  -ssid=MyAccess -passphrase=MyPassphrase -channel=6`. Wireless CarPlay via `carplayd` +
  hostapd-over-nl80211 is a shipping product path on this exact hardware.
- The QNX side carries `libWifiHotspotServicesvcontainer.so`, a hotspot product feature.

`hostapd` drives AP through **nl80211/cfg80211**, a different entry point into the WLAN stack
than the CSR vendor ioctl. On this image the nl80211 WLAN device `wlan0` is produced by the
**Marvell `mwifiex_pcie`** module (named in `/etc/kmodule_loader_cfg/wifi-setup.conf`, renamed
`mlan0`→`wlan0` by `wifi-setup.service`), **not** the CSR `unifi_sdio` chip that FEAT-001
patched. That reconciles the long-standing contradiction recorded in the v3 SSH report
("hostapd/nl80211 is dead by construction … `unifi_sdio.ko` has zero cfg80211/nl80211
symbols"): that conclusion was true *for the CSR driver*, which is simply the wrong chip for
the factory CarPlay AP. The CSR station interface and the Marvell AP interface are different
radios.

**This package therefore ships BOTH mechanisms, with the factory hostapd/nl80211 path as the
intended PRIMARY and FEAT-001's hand-authored CSR VIF client as a DOCUMENTED FALLBACK** (see
§3). What gates the factory path on the US unit, as far as is offline-determinable, is only
that its systemd units are **not enabled by default** — a readable config fact, flipped in
the package by adding the stock `.wants` enable symlinks (no new code, no binary patch). This
is NOT the status-4 refusal; that refusal was on the CSR vendor-ioctl path and does not gate
hostapd. What remains unverifiable offline is whether, once enabled, the Marvell radio +
`carplayd -wl` actually bring a CarPlay client up end-to-end on this variant (MFi auth-chip
presence, region behavior, `carplayd` wired-vs-wireless selection) — that is the next-session
test in §5.

---

## 1. The driver rewrite (FEAT-001) — what it did, what it proves, what it does not

FEAT-001 produced, against the CSR `unifi_sdio` WLAN driver:

- **Patch C** on top of the already-fielded Patch-A driver: a 1-byte flip of `unifi_open`'s
  exclusivity branch so a second RouterCtrl-capable client can open `/dev/unifi0` while
  `proc_tel` (and therefore Bluetooth) keeps running. The authoritative patched driver is
  `driver/unifi_sdio.ko.patched`, SHA-256
  `bada7570d65a1f9519910177c00633ca41c62198eac6fa84440049558028807f`, length 913960 (unchanged).
  (FEAT-001's recorded correction supersedes the vif-disassociate report's documented 0x28C42
  offset / `2374c2a0…c171` hash as a byte-level authoring error; the authoritative patched
  hash FEAT-002 embeds is the `bada7570…` value above.)
- **`gr86_ap_vif_bringup`** — a small static C RouterCtrl client that writes the documented
  `InterfaceAddReq(tag 1)` / `VifAddReq(tag 1, vif 2)` / `ModeSetReq(tag 1, mode 3/AP)` wire
  sequence to `/dev/unifi0`. ELF x86-64, SHA-256
  `7bcbde19ac7abdc2a801501bc8e0b5e2570a167f9909adaa602c38de61fd3f34`.
- **`gr86-ap-vif-bringup.service`** — a boot-time unit (ordered `After=unifi_sdio_load.service
  wifi-setup.service`) that runs the client once.
- A **Unicorn emulation harness** that loads the real driver's `.text`/`.rodata`, calls
  `CsrWifiHipVifModeSetReq` with `mode=3` on a tag whose packet-scheduler slot starts NULL,
  and asserts (a) `CsrWifiHipPacketSchedulerVIFAssociate` populated the slot and (b) a
  subsequent `mode=0` teardown returns 0, not the `0xFFFF` "instance does not exist" branch.

**What the emulation proves:** the host-side driver bookkeeping is internally consistent — a
mode-3 bring-up creates the packet-scheduler VIF instance it would later tear down, so the
documented `0xFFFF` disassociate-failure line cannot occur after this sequence runs.

**What it explicitly does NOT prove** (carried verbatim from FEAT-001's findings): whether the
**firmware** accepts `ApStartReq` on tag 1 at all. Per Q6-D of
`investigate-vif-disassociate/report.md` this is an on-car-only discriminator. No on-car
behavior was verified here. And, per §0, this CSR vendor-ioctl path is now believed to be the
**wrong door** for wireless CarPlay on this hardware; it is shipped as a fallback, not the
primary vector.

---

## 2. The package contents and validation

Two-group canonical layout matching the already-accepted wired-SSH package:
`NAVIHVOS,NAVILRFS`, offsets `0x64,0xbf8`, header size `0xd74`, total 3,710,090,770 B.

**NAVIHVOS is copied byte-for-byte from the official source** (the signed `bzImage`,
`bzImage.sign`, and `linux.config_1..6` + `.sign` are provably untouched). The builder only
replaces `NAVILRFS/Linux_rfs.img` and recomputes `NAVILRFS/HASHLISTEX.DAT`'s CRC record. The
group version string was bumped `TG1CMM160-980 → TG1CMM161-980` in the session that built this
package, then re-versioned `TG1CMM161-980 → TG1CMM180-980` in a later session (see the
re-version note above) once the hu-dump showed the head unit was already installed at
`161-980`. Both bumps touch the same two places: both group descriptors and the in-image
`/usr/etc/version/linux/msoc_ver` string (single occurrence, patched in place, length
unchanged — 13 bytes in, 13 bytes out).

Rootfs edits (via loop-mounted ext4 in WSL; `e2fsck -fn` clean afterward):

| Path | Change | Purpose |
|---|---|---|
| `/lib/modules/denso/unifi_sdio.ko` | replaced with FEAT-001 patched driver (`bada7570…`) | Patch A+C |
| `/usr/lib64/gr86_cp_ident_shim.so` | installed (rebuilt, `e78380ca…`) | iAP2 CarPlay identification shim |
| `/etc/systemd/system/ipod-player.service.d/cpident.conf` | installed | LD_PRELOADs the shim into `ipod-player.service` |
| `/etc/ssh/sshd_config` | replaced (`PermitRootLogin yes`) | wired + wireless root SSH |
| `/home/root/.ssh/authorized_keys` | installed (owner ed25519 key, 700/600) | key auth |
| `/usr/bin/gr86-ssh-firewall.sh` + `.service` (+ enable symlink) | installed | keep SSH 5657/ICMP open past firewall reloads |
| `/usr/bin/gr86_ap_vif_bringup` + `gr86-ap-vif-bringup.service` (+ enable symlink) | installed | CSR VIF bring-up (FALLBACK) |
| `multi-user.target.wants/{wifi-setup,cplay-hostapd,cplay-dhcpd}.service` | enable symlinks added | **factory hostapd/nl80211 CarPlay AP (PRIMARY)** |
| `/lib/firmware/CSR_XXXXXXXX_subsys2_config2.hcf` | 0x8042 AP-capable role-table record added (`a1 08 11 03 0f f3 11 01 02 03`), roundtrip byte-exact | CSR AP role table (supports the fallback path) |
| `/etc/pfcfg/carplay.cfg` | `extended-features-1 vocoderInfo` uncommented | required for CarPlay-over-wireless |

Wired SSH (`sshd.socket` `ListenStream=0.0.0.0:5657`) and the wired-CarPlay / BT / `proc_tel`
paths are left intact — no stock unit is disabled, only new ones enabled.

**Validation** (`evidence/package_validation.txt`, `evidence/package_gate_sim.txt`):

- `validate_pkg.py … --version TG1CMM180-980` → `PASS: canonical structure, contiguous data,
  CRCs, rootfs, and all NAVIHVOS bytes verified` (exit 0). `validate_hvos_identity` confirms
  all 19 NAVIHVOS entries byte-identical to the official source.
- `gate_sim.py … --current TG1CMM161-980` → `ALL GATES PASS` (G0–G8, exit 0). G4 version gate
  `180-980 > 161-980` (the real installed version, so this proves the re-versioned package
  clears the gate that the original `161-980` build could not); G6 every HASHLISTEX CRC
  (`Linux_rfs.img` CRC `0x07d63c2c` after the in-image version edit); G7 all 14 signed entries
  byte-identical to official base; G8 assy `468700478*`→`TG1CMM`.
- `e2fsck -fn` on the edited rootfs: clean, exit 0 (`evidence/package_e2fsck.txt`,
  re-confirmed after the `180-980` in-image edit).
- Every installed path was read back from the image and hashed
  (`evidence/package_rootfs_readback.txt`): driver `bada7570…`, client `7bcbde19…`, shim
  `e78380ca…`, vocoderInfo uncommented, 0x8042 record present. The in-image version string was
  separately re-read after the `180-980` edit and confirmed `TG1CMM180-980` (not `161`); all
  five enable symlinks remain present (the re-version touched only the version string, nothing
  else in the image).

---

## 3. Primary vs fallback AP mechanisms (both shipped)

**PRIMARY — factory hostapd/nl80211 CarPlay AP.** Enabled by adding the stock
`wifi-setup.service`, `cplay-hostapd.service`, and `cplay-dhcpd.service` into
`multi-user.target.wants`. No binary patch, no new code; the stock `cplay-hostapd.conf`
(already Apple-correct) and the Marvell `mwifiex_pcie` driver do the work. This is the
mechanism the hardware was built for.

**FALLBACK — CSR vendor-ioctl / RouterCtrl VIF client (FEAT-001).** The patched `unifi_sdio.ko`,
the `gr86_ap_vif_bringup` client, its boot unit, and the 0x8042 CSR role-table record ship and
are enabled, but they drive the *CSR* radio over the vendor path that hits the firmware's
status-4 refusal. They are retained as a clearly-marked experimental fallback in case the
nl80211 path is itself refused on this variant. They do not interfere with the hostapd path
(different radio) and keep `proc_tel`/BT up by construction (Patch C).

---

## 4. Open decisions from plan.md and their resolution

- **Driver delivery form** (binary patch vs rebuild): shipped as the fielded Patch-A + 1-byte
  Patch C binary patch — there is no driver source; a clean-room rebuild would be unverifiable.
  Resolution unchanged from plan.md. (Now reclassified as the fallback path per §0.)
- **VIF/interface layout** (tag 1 / vif 2 / mode 3): used as documented in the vif-disassociate
  report's Q6-C. Unchanged. (Fallback path.)
- **0x8042 role table + `carplay.cfg` vocoderInfo**: shipped as static file edits inside the
  rootfs (not boot scripts), as decided. 0x8042 added to the CSR `subsys2_config2.hcf` via
  `hcf_config.py set` (roundtrip byte-exact); `vocoderInfo` uncommented in `carplay.cfg`.
- **PTDL/ptest offline firmware vector**: confirmed closed (the ptest xbv is a non-AP RF-test
  personality; `libptest.so` is a live-SDIO bus-master tool). No new offline-authorable
  firmware vector. Unchanged.
- **NEW decision this session — AP vector re-scope** (operator-approved, Option 3 hybrid):
  make the factory hostapd/nl80211 path the intended PRIMARY and keep FEAT-001's client as a
  fallback. Rationale and evidence in §0. The `-wl`/hostapd gate on this unit is the
  disabled-units fact, flipped by enable symlinks; no fabricated gate was invented.
- **Builder/validator generalization**: `build_custom_pkg.py` now bumps the group version to a
  `--version` parameter (default `TG1CMM161-980`) and takes `--official-sha256`;
  `validate_pkg.py` takes `--version`; `gate_sim.py` takes `--current`, `--basepkg`, `--csv`
  (defaulting to this workspace's firmware store) instead of the old hardcoded GR86-workspace
  paths. No magic numbers edited in place.

---

## 5a. `TG1CMM181-980` — eth_debug (wired SSH) fix (this session)

`180-980` was flashed to the real car and verified installed (unit shows `180-980`), but wired
SSH on `eth_debug` (`root@192.168.3.55:5657`) did not come up — only SSH over the WiFi path
worked once the unit was joined to an iPhone-hotspot network (even then, SSH on 5657 still
timed out at `172.20.10.2`). Root cause, found by diffing the `180` rootfs against the
previous working wireless-SSH build's `do_edits.sh`: **the `180` package never patched
`/usr/bin/judge_kenpro.sh`.** That script's line 39, `exit ${KENPRO_BIT}`, is the eth_debug
gate — the prior working wireless-SSH build changed it to `exit 1` and that change was lost
when `180` was built from a different lineage. `sshd.socket` on `180` already listens on
`0.0.0.0:5657`, so the only missing piece was this gate script.

**`181-980` adds, on top of the already-edited `180` rootfs (all `180` payload preserved):**

| Path | Change |
|---|---|
| `/usr/bin/judge_kenpro.sh` | line 39 `exit ${KENPRO_BIT}` → `exit 1` (eth_debug enabler) |
| `/usr/bin/gr86-wifi-station.sh` (0:0, 755) | installed — joins `/etc/gr86-wifi.conf` on `unifi0`, DHCPs, never touches `tel.service` |
| `/lib/systemd/system/gr86-wifi-station.service` (0:0, 644) + `multi-user.target.wants` enable symlink | installed/enabled |
| `/etc/gr86-wifi.conf` (0:0, 600) | installed with placeholder SSID/PSK (must be edited before relying on it) |
| `/etc/ssh/sshd_config` | reconciled: global posture tightened to key-only (`PermitRootLogin no`, `PermitEmptyPasswords no`, `PasswordAuthentication no` — `180` shipped these as globally `yes`/`yes`/`yes`), plus one new `Match User root` block (`PermitRootLogin yes`, `PasswordAuthentication yes`) so root can still log in with its existing password hash and with the key already installed by `180`. No duplicate blocks; `180`'s existing `root` `authorized_keys` (owner key `gr86-headunit-owner`) was left untouched — not overwritten, not duplicated. |
| `/usr/etc/version/linux/msoc_ver` | `TG1CMM180-980` → `TG1CMM181-980` (13 bytes in, 13 bytes out) |

`adit-service`'s shadow/`.ssh` state from `180` was inspected and left as-is — out of this
change's scope, no duplication risk since nothing in `180` touched it beyond what was already
there.

Edited via WSL loop-mount of a working copy of `180`'s `Linux_rfs.img` (not debugfs — the
workspace path contains a space, `Kiro WorkSpaces`, which a prior session found corrupts
debugfs `-R` writes; loop-mount is block-level and unaffected). `e2fsck -fn` clean before and
after. `180`'s own payload (patched `unifi_sdio.ko` `bada7570…`, `gr86_cp_ident_shim.so`,
`cpident.conf`, the `cplay-hostapd`/`wifi-setup`/`cplay-dhcpd` AP symlinks, `gr86_ap_vif_bringup`
+ its unit, the `0x8042` hcf record, `carplay.cfg` `vocoderInfo`, the `gr86-ssh-firewall`
symlink) was read back byte-for-byte/bit-for-bit identical (`evidence/package_rootfs_readback_181.txt`).

**Validation:**

- `validate_pkg.py … --version TG1CMM181-980` → `PASS: canonical structure, contiguous data,
  CRCs, rootfs, and all NAVIHVOS bytes verified` (`evidence/package_validation_181.txt`).
- `gate_sim.py … --current TG1CMM180-980` → `ALL GATES PASS` (`evidence/package_gate_sim_181.txt`);
  G4 confirms `181-980 > 180-980` against the real on-car baseline; G7 confirms all 14 signed
  entries (`bzImage`/`bzImage.sign`/`linux.config_1..6`/`.sign`) remain byte-identical to the
  official source — untouched.
- `e2fsck -fn` on the edited rootfs: clean, exit 0 (`evidence/package_e2fsck_181.txt`).
- Final package: `package/ALLUPD-NAVI-181.pkg`, **3,710,090,770 B**, SHA-256
  **`2088aa2cb4f70f80b5d4568908a9c229cc72f99174c2e4d65868d6f805a0cc38`**
  (`evidence/package_hashes_181.txt`). The `180` package (`package/ALLUPD-NAVI.pkg`) was left
  untouched as a fallback.
- Staged to `F:\MSOC\TG1CMM\ALLUPD-NAVI.pkg` (overwriting the `180` copy — this is the path
  `REPRO_MNG.csv` maps assy `468700478*`/`468700480*` → `TG1CMM` to, the path the unit's
  updater reads). F: copy hash confirmed to match the built package
  (`evidence/stage_f_181.txt`). `F:\REPRO_MNG.csv` and `F:\AUDIO\` were left untouched; F: had
  no stale firmware backups or stray `ALLUPD-NAVI*` files before or after this change, so no
  cleanup was needed beyond the overwrite.

**Still unverified — the car was not touched in this session:** whether `181-980` actually
installs and whether `eth_debug` SSH (`root@192.168.3.55:5657`) comes up once flashed. The
`judge_kenpro.sh` fix matches exactly what the previously-working wireless-SSH build did, and
`sshd.socket` already listens on 5657 in this rootfs, but on-car behavior of the gate script —
and of the new `gr86-wifi-station` service, which ships with placeholder WiFi credentials that
must be edited before it can join a real network — is only provable by flashing and testing.

---

## 5b. `TG1CMM182-980` — root SSH key-mismatch fix (this session)

`181-980` was flashed and confirmed installed, and it proved the `judge_kenpro.sh` fix: wired
SSH on `eth_debug` (`root@192.168.3.55:5657`) now completes a full SSH handshake. But login
still fails. The cause, confirmed on-car: `181`'s `/home/root/.ssh/authorized_keys` was carried
forward from `180` unchanged and contains only the public key `gr86-headunit-owner`
(`<redacted public key>`). Nobody in this session's chain of
work holds that key's private half — it was never generated or stored locally — so pubkey auth
has no usable credential, and empty-password login was also rejected on-car (root's shadow
entry carries a real password hash on `181`, not an empty one), leaving no way in over `eth_debug`
despite the transport working.

**`182-980` adds, on top of the already-edited `181` rootfs (all `181` payload preserved,
nothing else changed):**

| Path | Change |
|---|---|
| `/home/root/.ssh/authorized_keys` | replaced with the `gr86-rootssh` public key (`<redacted public key>`) — the key whose private half the operator actually holds (`local-files/local-data/ssh-pkg-68rg/build/gr86_ssh_key.pub`). `/home/root/.ssh` stays 700, the file 600, both 0:0. |
| `/etc/shadow` root entry | password field cleared (`root::`) as a password-fallback belt-and-suspenders path, mirroring the known-good wireless-SSH build's root edit (`root-ssh/build-ssh-package-v3/work/guest-out/do_edits.sh`). `adit-service`'s existing shadow entry (already `adit-service:::…`) was left untouched — out of scope. |
| `/etc/ssh/sshd_config` | no structural change needed — `181`'s single `Match User root` block already set `PermitRootLogin yes` and `PasswordAuthentication yes`; it was missing `PermitEmptyPasswords yes`, which was added to that same block (one line, no new `Match` block) so the empty-password fallback actually works under the global `PermitEmptyPasswords no` posture. |
| `/usr/etc/version/linux/msoc_ver` | `TG1CMM181-980` → `TG1CMM182-980` (13 bytes in, 13 bytes out) |

Edited via WSL loop-mount of a working copy of `181`'s `Linux_rfs.img` (not debugfs — same
space-in-path reason as `181`). `e2fsck -fn` clean before and after
(`evidence/package_e2fsck_182.txt`). `181`'s payload — patched `unifi_sdio.ko` (`bada7570…`),
`judge_kenpro.sh` line 39 `exit 1`, `gr86-wifi-station` service + conf + enable symlink,
`gr86_cp_ident_shim.so` + `cpident.conf`, the `cplay-hostapd`/`wifi-setup`/`cplay-dhcpd`/
`gr86-ap-vif-bringup` AP enable symlinks, `gr86_ap_vif_bringup`, the `gr86-ssh-firewall` enable
symlink, and `carplay.cfg`'s `vocoderInfo` section — was read back and spot-checked present and
unchanged (`evidence/package_rootfs_readback_182.txt`).

**Validation:**

- `validate_pkg.py … --version TG1CMM182-980` → `PASS: canonical structure, contiguous data,
  CRCs, rootfs, and all NAVIHVOS bytes verified` (`evidence/package_validation_182.txt`).
- `gate_sim.py … --current TG1CMM181-980` → `ALL GATES PASS` (`evidence/package_gate_sim_182.txt`);
  G4 confirms `182-980 > 181-980`; G7 confirms all 14 signed entries (`bzImage`/`bzImage.sign`/
  `linux.config_1..6`/`.sign`) remain byte-identical to the official source — untouched.
- `e2fsck -fn` on the edited rootfs: clean (`evidence/package_e2fsck_182.txt`).
- Final package: `package/ALLUPD-NAVI-182.pkg`, **3,710,090,770 B**, SHA-256
  **`ef287789caf97e9653f9ee0e02fe3cb3b86d067f7f07b5abc737597d18204733`**
  (`evidence/package_hashes_182.txt`). The `181` package (`package/ALLUPD-NAVI-181.pkg`) and the
  `180` package were left untouched as fallbacks.
- Readback of `authorized_keys`: `<redacted public key>`,
  perms `700 0:0` (`/home/root/.ssh`) / `600 0:0` (`authorized_keys`). Root shadow: `root::`
  (empty password field). `sshd_config`'s only `Match User root` block: `PermitRootLogin yes`,
  `PasswordAuthentication yes`, `PermitEmptyPasswords yes`, under an unchanged global posture of
  `PermitRootLogin no` / `PasswordAuthentication no` / `PermitEmptyPasswords no`
  (`evidence/package_rootfs_readback_182.txt`).
- Staged to `F:\MSOC\TG1CMM\ALLUPD-NAVI.pkg` (overwriting the `181` copy). F: copy hash confirmed
  to match the built package byte-for-byte (`evidence/stage_f_182.txt`); F: drive is FAT32 on a
  removable USB flash drive, and an initial `Copy-Item`-based copy silently produced a
  size-correct but hash-mismatched file twice in a row before an explicit read/write-with-fsync
  copy matched — the final staged copy was independently re-hashed and confirmed identical to the
  built package, so this is recorded as a verified-good copy, not an assumed one.
  `F:\REPRO_MNG.csv` and `F:\AUDIO\` were left untouched; the whole drive was walked afterward and
  contains exactly one `ALLUPD-NAVI*` file, at `F:\MSOC\TG1CMM\ALLUPD-NAVI.pkg`.

**Still unverified — the car was not touched in this session:** whether `182-980` actually
installs and whether `ssh -p 5657 root@192.168.3.55` (with the `gr86-rootssh` private key, or
with `-o PubkeyAuthentication=no` and an empty password) succeeds once flashed. The key and
shadow edits are structurally correct and read back exactly as written, and `sshd_config`'s
`Match User root` block is coherent (single block, no duplicates, all three directives needed
for the dual key/empty-password path), but sshd's actual accept/reject decision — and whether
sshd's own strict-permissions check on `/home/root/.ssh` and `authorized_keys` is satisfied by
the 700/600 0:0 values set here — is only provable by flashing and testing.

---

## 5. Honest offline limits and the exact next-car-session steps

**Nothing in this package's on-car behavior was verified. The car was disconnected for the
entire task.** Specifically unproven offline:

- Whether the factory hostapd/nl80211 AP, once its units are enabled, actually beacons and
  carries a CarPlay session on the US variant (MFi auth-chip presence, `carplayd -wl`
  selection, region behavior). **This is the primary open question and it is on-car-only.**
- Whether the CSR firmware accepts `ApStartReq` on tag 1 (the FEAT-001 fallback) — per Q6-D,
  on-car-only. The status-4 analysis in `investigate-vif-disassociate/report.md` was on the
  CSR *vendor-ioctl* path and is NOT the gate for the hostapd path.
- Whether the real head unit accepts, installs, boots, and exposes SSH from this package.
  Structure validation proves canonical shape, CRCs, signed-byte identity, and a clean rootfs
  — nothing about hardware acceptance.
- The optional WLAN firmware-personality byte patch (R2 hcf) to
  `CSR_4422XXXX_subsys2_patch0_fw000006EA.hcf` remains a documented, **not-offline-verifiable**
  open-dependency option, relevant only if the CSR fallback is pursued (Q6-D → route D).

### Next-car-session steps (ordered; test the factory path first)

0. **Factory wireless-CarPlay path (PRIMARY — do this first).** With the package flashed,
   confirm `wifi-setup.service` loaded the Marvell driver and `wlan0` exists; start/confirm
   `cplay-hostapd.service` on `wlan0` and verify beacons carry SSID `CarPlay-WiFi` and the
   Apple CarPlay vendor IE (`dd4b00a040…`); confirm `cplay-dhcpd` serves 10.0.0.0/24; then run
   `carplayd` in wireless mode (as `carplay-wifi-smoketest.sh` does:
   `carplay-smoketest -wl -ssid=… -passphrase=… -channel=6`) and watch DLT for an iOS
   connection. If AP beacons and a client associates, wireless CarPlay works through the
   factory path and the CSR fallback below is moot.

Only if the nl80211 AP is itself refused, fall back to the CSR path, using
`investigate-vif-disassociate/report.md`'s Q6 steps verbatim:

1. **Q6-A (zero cost):** "with the a′ blob active, sweep ApStartReq configs (SEC=open,
   CHANNEL=1/6/11, MAX_SCB=1). Any status ≠ 4 ⇒ config was the gate; AP starts or the error
   moves. All 4 ⇒ interface-type gate ⇒ go to 3."
2. **Q6-B (zero risk):** "enable driver signal tracing (`trace_levels` module parameter) and
   re-run AP_BSS_START to capture the exact wire signal ids proc_tel emits (info-level
   `udi_send_signal_raw: signal 0x…`) — pins the sigid namespace needed for raw messages and
   shows whether the firmware asks proc_tel for anything before the refusal."
3. **Q6-C (1-byte driver patch + small client):** "AP-on-tag-1 bring-up: patch `unifi_open`'s
   exclusivity check … so a second RouterCtrl-capable client can open `/dev/unifi0` while
   proc_tel keeps running; then RouterCtrl InterfaceAdd(tag 1)/VifAdd(tag 1,vif 2)/
   ModeSet(tag 1, mode 3)" — i.e. run the shipped `gr86_ap_vif_bringup` client (Patch C is
   already in the package). If the interface add is refused → Q6-D firmware route.

Rollback for all CSR steps is a reboot (RAM-only client actions) and restoring the stock
module; the stock-vs-patched `.orig` backup convention from Patch A/C applies.
