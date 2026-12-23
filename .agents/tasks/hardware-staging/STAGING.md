# STAGING — GR86 wireless CarPlay payload to the physical head unit

Stages the digest-pinned payload to `/dev/shm/gr86-install/` on the physical 2023 GR86 head
unit over the wired root-SSH path. **Staging only — no activation.** The install/run steps
are NOT here; they live in the hardware procedures and must be run from there:

- Shim baseline + install + abort + teardown:
  `.agents/tasks/wireless-bt-stock-radio/hardware-procedure.md` (Phase A/B, single flagged
  install step; everything else /dev/shm-only)
- AP coexistence test: `.agents/tasks/resolve-wireless-risks/risk5-bt-ap-coexistence.md` §4
- File → phase mapping: `PAYLOAD.md` (same directory as this file)

## Unit-side constraints (plan around these)

- **BusyBox 1.24.1** on the unit: no GNU-only flags (no `cp -a`, no `install -D`, no GNU
  tar extensions); `sha256sum -c` is supported.
- **SSH session startup takes 1–3 min under stock load** — use few sessions, set a generous
  `ConnectTimeout`, and keep a ControlMaster session open for follow-up work (hardware
  procedure Phases A/B) where the client supports multiplexing.
- **The unit firewall permits 1 new SYN/min, burst 8, on the SSH port (TCP/5657)** — never
  open connections in parallel; after a failed attempt wait ≥60 s before retrying.
- **Everything staged under `/dev/shm` is reboot-clean** — staging alone changes nothing
  across a key cycle; the only persistent write is the flagged install step in
  hardware-procedure.md Phase B2.
- `gr86-ssh-firewall.service` on the unit re-inserts the TCP/5657 ACCEPT every ~15 s;
  nothing in staging touches the firewall.

## Path and credentials

- Target: `root@192.168.3.55`, port `5657` (wired debug path, `eth_debug`)
- Key: `local-data\ssh-pkg-68rg\build\gr86_ssh_key` (git-ignored; never print its contents)
- Payload: `local-data\hardware-staging\payload\` (git-ignored: `ap-profile.json` carries
  the AP passphrase — cite digests only, never print the file)

## Staging commands (run on the Windows host, PowerShell)

```powershell
$REPO = "D:\Downloads\Kiro WorkSpaces\Toyobaru-Open-Headunit"
$KEY  = "$REPO\local-data\ssh-pkg-68rg\build\gr86_ssh_key"
$OPTS = @("-i", $KEY, "-o", "StrictHostKeyChecking=accept-new", "-o", "ConnectTimeout=300")
```

**1. Pack the payload (host):**

```powershell
python -c "import tarfile, pathlib; p = pathlib.Path(r'$REPO\local-data\hardware-staging\payload'); \
t = tarfile.open(r'$REPO\local-data\hardware-staging\gr86-install.tar', 'w'); \
[(t.add(str(f), arcname=f.name)) for f in sorted(p.iterdir()) if f.is_file()]; t.close()"
```

(or `tar -cf gr86-install.tar -C local-data\hardware-staging\payload .` — bsdtar is fine;
BusyBox tar on the unit reads ustar)

**2. Optional ControlMaster (only if your ssh client supports multiplexing; skips the
1–3 min startup for every later session):**

```powershell
ssh @OPTS -o ControlMaster=yes -o ControlPath="$env:TEMP\gr86-ssh-ctl" -o ControlPersist=30m `
    -p 5657 root@192.168.3.55 true
```

Add `-o ControlPath="$env:TEMP\gr86-ssh-ctl"` to every later ssh/scp call. Win32-OpenSSH
without multiplexing support: skip this; the two sessions below are all staging needs.

**3. Copy the bundle (one scp session — expect 1–3 min before the transfer starts):**

```powershell
scp @OPTS -P 5657 "$REPO\local-data\hardware-staging\gr86-install.tar" `
    root@192.168.3.55:/dev/shm/gr86-install.tar
```

**4. Extract and verify every digest on the unit (one ssh session):**

```powershell
ssh @OPTS -p 5657 root@192.168.3.55 "mkdir -p /dev/shm/gr86-install && \
cd /dev/shm/gr86-install && tar xf /dev/shm/gr86-install.tar && \
chmod 755 ap-bringup.sh gr86-cplay-firewall.sh gr86_ap_answerer gr86_ap_profile_push && \
sha256sum -c MANIFEST.txt"
```

Expected: every line reports `<file>: OK`. **Stop on any FAILED line** — re-copy the bundle
(step 3) once; if it still fails, do not proceed to the hardware procedures.

Cleanup of the transport bundle (optional, /dev/shm is reboot-clean anyway):
`ssh @OPTS -p 5657 root@192.168.3.55 "rm -f /dev/shm/gr86-install.tar"`

## Staged file digests (sha256 — must equal the unit-side `sha256sum -c` output)

See `local-data\hardware-staging\payload\MANIFEST.txt` (the authoritative list, checked by
step 4). Current values:

<!-- MANIFEST-DIGESTS -->
```
87eac02b9bb6038c9e76aa92fe711287709de63a9968e60060893163437c1cfc  71-cplay-ap-net.rules
fb6907a37c28b9aa5a17f269a2b93cd74eadd644d0fcb6b918bba0acabb22cea  ap-bringup.sh
efd479ad95d0f0255c2e744e4b7294ca3e6d1057e15efdc32f826dca01081e91  ap-cfg.txt
6cbc0966476c996cb718b51a959a7b9bca33cf344c8a8bfaadb7818c55fd0c4c  ap-profile.json
46596d32299bb8bb5cdba9cc8d3344b28d2e2962d787869a11d08f94e43a711f  carplay-cfg-wireless.diff
176e9bbbd185baf2d646c95917d6aba62c9625f465f30b4657156f50fa33974f  carplay-wireless.cfg
35c72090582a7f443ecb303f6d6ad01d64afe8a2b00429ae0f31bb5d9d495b4e  cplay-ap.service
41f02d4f0d2c02b40c026c95b274c5ade8181eb8655395c5544584ccc4d73848  cplay-ap-dhcpd.service
ed22a492501d714d0c7d4f666be8cf6b2e81a5b6c84cd63e87450baab846dec8  gr86_ap_answerer
303f23808a2a6c4e1efdd7b8ee9303efbeffb7028b23413cc1b5e22d2681932a  gr86_ap_profile_push
3ee27236b6c87fb46d14ffd2fefde66747f4799effef6d7606385152bb0fe4b4  gr86_wiap_shim.so
c065af004ed0da7686017bc4865232efc060933118426552d8fc1a6be9157f27  gr86-cplay-firewall.service
7b5c3f432beeb29e0e7daffb957383e6e59cbada584f0e001a85b38719f1622e  gr86-cplay-firewall.sh
33b30a825de6086b06f554d9034a7b4a60a92d840cea4203587daecf679c974a  wiap.conf
```

Cross-checks against prior pins: `ap-profile.json` sha256 6CBC0966…0C4C and `ap-cfg.txt`
EFD479AD…1E91 match credential-handoff.md; the shim embeds the 96-byte record sha256
4C18A276…40B8 (verified byte-for-byte by the Unicorn bench); hardware-procedure.md Phase A/B2
independently pins `/usr/lib64/libwcm.so` sha256 66A79069…B9C on the unit.

## What staging does NOT do

No systemctl commands, no iwpriv, no writes outside `/dev/shm`, no firewall changes, no
answerer launch, no key-cycle requests. Those belong to the hardware procedures and the
later staging session.
