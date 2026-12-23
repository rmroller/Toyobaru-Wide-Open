# VIF disassociate 0xFFFF — why `CsrWifiHipVifModeSetReq: Failed to disassociate VIF in packet scheduler 0xFFFF` appears, and the minimal route to an AP

Unit: gr-mrb-64, US 2023 GR86, TG1CMM160-980 A14 image. Basis: desk/binary analysis only; no
hardware was touched by this session. Driver `unifi_sdio.ko` (sha256 588a9fe3…eafb; Patch A's
byte at 0x45DC5 is outside every function analyzed here), `csr_wifi_application`
(6beefa8a…), `proc_tel` (f30b33fe…, stripped). `.text` file offset = `.text` offset + 0x64.
Tags: [V] verified against binary/live evidence, [I] inferred, [GAP] unknown.

## Summary answer

**The 0xFFFF line is host-side and cosmetic; it is not the cause of the AP refusal.**
`CsrWifiHipVifModeSetReq` is a driver-local function that edits the driver's packet scheduler.
The failing branch is `mode = 0 (NONE)`, which calls
`CsrWifiHipPacketSchedulerVIFDisassociate(sched, vifIndex)`; that helper returns **0xFFFF when
no packet-scheduler VIF instance exists for the tag** — the production station never had one.
The message arrives from **userspace** (a RouterCtrl client write — proc_tel in production,
csr_wifi_application in the R4 test); only two call sites exist. There is **no VifModeSetCfm
message anywhere** (no Ser/Des/Sizeof in driver or app), so the firmware never learns of the
failure. The `22` from `AP_BSS_START` is the firmware's own `ApStartCfm status 4 (EINVAL)`,
relayed by proc_tel, exactly as 95 was status 6 before the a′ table change.

**The real blocker is a third firmware gate past the 0x8042 role table.** Before the a′ blob:
valid config → status 6 (role refused), invalid config → status 4 (config refused). After the
blob: valid config now passes the table and fails at a *later* check with status 4. Two live
candidates remain: (a) the AP role cannot start in place on the tag-0 **station** interface
(AP needs its own interface), or (b) a config parameter in the ApStartReq is still invalid.
They are separable on-car with existing tools (Q6-A).

**Architecture discovery that reshapes the plan:** the kernel SME is *not* wired to the
firmware. Every kernel-SME message (ApStartReq, MIB GET/SET) is queued to proc_tel's read
queue, and proc_tel relays it to the chip as a packed HIP signal; the firmware's replies come
back the same way, and only a userspace write can complete a kernel-SME request (the only
caller of the entire upstream dispatch is `unifi_write`). This is why killing proc_tel turned
AP_BSS_START into 110 (ETIMEDOUT) in R4: the relay was gone.

**Minimal next actions** (full spec in Q6):
1. **Q6-A (zero cost):** with the a′ blob active, sweep ApStartReq configs (SEC=open,
   CHANNEL=1/6/11, MAX_SCB=1). Any status ≠ 4 ⇒ config was the gate; AP starts or the
   error moves. All 4 ⇒ interface-type gate ⇒ go to 3.
2. **Q6-B (zero risk):** enable driver signal tracing (`trace_levels` module parameter) and
   re-run AP_BSS_START to capture the exact wire signal ids proc_tel emits (info-level
   `udi_send_signal_raw: signal 0x…`) — pins the sigid namespace needed for raw messages
   and shows whether the firmware asks proc_tel for anything before the refusal.
3. **Q6-C (1-byte driver patch + small client):** AP-on-tag-1 bring-up: patch
   `unifi_open`'s exclusivity check (file offset 0x28C42: `74`→`EB`, patched sha256
   2374c2a0…c171) so a second RouterCtrl-capable client can open `/dev/unifi0` while
   proc_tel keeps running; then RouterCtrl InterfaceAdd(tag 1)/VifAdd(tag 1,vif 2)/
   ModeSet(tag 1, mode 3) — exact bytes below — plus the firmware-side interface add and
   `iwpriv ethN AP_BSS_START` over the proven proc_tel relay. proc_tel/BT stay up.

R4's three identical lines are fully explained: the app's own SME answered the wifi-on
indication with `WifiOnRes status 0xFFFF` (chip already on from the driver's module-load
wifi-on), the driver's failure path ran `hal_wifi_off`, which loops `VifModeSetReq(NONE)`
over **three** tags — three failures on an empty packet scheduler.

---

## Q1 — origin and semantics of `CsrWifiHipVifModeSetReq: Failed to disassociate VIF in packet scheduler 0xFFFF`

### What the function is

`CsrWifiHipVifModeSetReq` (.text 0x38bd9, 0x3a5 B) is a **driver-local** packet-scheduler
editor. Despite the `Req` suffix it sends nothing to the firmware — no `CsrSchedMessagePut*`
call exists in its body. It is called with `(hip_priv, interfaceTag ≤ 2, newmode u8, …)`.
Dispatch on `newmode` [V]:

- always: `csrWifiHipResetVif(priv, &tag_vif, 0)` (.text 0x38c88) — resets per-tag VIF
  bookkeeping, disassociates that tag's queue sets, stops BA sessions; then stores
  `prev→0, newmode` into the tag struct (+0x2a/+0x2b).
- mode 3 or 6 (**AP modes**, matching the giwmode MASTER mapping): `VIFAssociate(sched, tag,
  csrWifiHipAutoConfirmSend, …)` + `QueueMulticastBurstEnable` → "Settings installed"
  (.text 0x38d5d–0x38e04).
- modes 2/4/5/7 (bitmask test `bt 0xb4` at .text 0x38e0e): `VIFAssociate` +
  `QueueSetAssociate` + `QueueSetActivate` (station-family bring-up).
- mode 0 (NONE): logs "None mode" (debug), then
  `CsrWifiHipPacketSchedulerVIFDisassociate(sched, vifIndex = u16 [priv + tag*0x35f0 + 0x28])`
  (.text 0x38f09–0x38f26). On non-zero return: **the observed line** (.text 0x38f2b,
  fmt .rodata.str1.1:0x132bf, level 8 = critical).
- mode 1 or >7: "Settings installed. No further actions."

The failing branch is reachable **only with newmode = 0** [V — exhaustive branch walk].

### What 0xFFFF is

`CsrWifiHipPacketSchedulerVIFDisassociate` (.text 0xe405, 0x1fc B) returns 0 on success and
`r13d | 0xffffffff` = **0xFFFF** on exactly three conditions [V]:

1. `vifIndex > 2` — "VIF ID (%d) out of range" (error level).
2. mutex lock failure.
3. **`[sched + vifIndex*8 + 0x720] == NULL` — "VIF ID (%d) instance does not exist"**
   (info level, .rodata.str1.1:0x57d4) — the expected live condition.

A packet-scheduler VIF instance (0x638 bytes) is created only by
`CsrWifiHipPacketSchedulerVIFAssociate` (.text 0xe0cb, alloc at 0xe176, slot store
`[sched + vif*8 + 0x720]`), which runs only from `VifModeSetReq` modes 2–7. So 0xFFFF means:
**"told to tear down a host packet-scheduler VIF that was never created"** — an idempotency
mismatch, not a busy/owner/queue-state conflict. The disassociate itself (when the instance
exists) disables and purges the VIF's queue sets, deinits the BA/circular lists, and frees
the instance [V, 0xe4c0–0xe5ec].

### Who sends it — userspace, not the firmware

`CsrWifiHipVifModeSetReq` has exactly two callers [V — exhaustive call/jmp scan]:

1. `hal_wifi_off` (.text 0x23e2d): loops tag 0..2 calling it with **mode = 0**
   (.text 0x23dad–0x23e37, `cmp r12,3` at 0x23e32), after logging "hal_wifi_off: Handling
   interface %u (%u)". Three calls per wifi-off.
2. `CsrWifiRouterCtrlModeSetReqHandler` (.text 0x26618): dispatched from
   `CsrWifiRouterTransportRecv` (.text 0x119f3) for **primType 0x401** messages via
   `CsrWifiRouterCtrlDownstreamStateHandlers` (.rodata 0x1e0, handler at index 0x13,
   entry .rodata 0x278) — i.e., **msgType 0x0013**. The handler copies tag=[msg+0x10],
   mode=[msg+0x14], a 6-byte field, etc., into the call and also stores the mode byte into
   the per-tag netdev struct (+0xf0).

`CsrWifiRouterTransportRecv` has exactly **one** caller [V]: `unifi_write` (.text 0x29d8e),
taken when the per-open handle's configuration has bit 0x20 set (`.text 0x29d7e`). The
upstream (firmware→host) path does **not** reach this dispatch — all four prim tables
(0x400/0x401/0x404/0x426) are referenced only from this function [V — full relocation scan].
Therefore the message source is a userspace RouterCtrl client: **proc_tel in production
(single line, tag 0, mode 0 — its SME's station-role teardown reaction to the AP attempt
[I] for the precise trigger; the mechanism [V])**, and **csr_wifi_application in R4** — see
the R4 section below.

### Is status 4 the ApStartCfm again, or a VifModeSetCfm failing first?

There is no VifModeSetCfm. Neither binary contains any `*ModeSetCfm*`/`ModeSetRes` symbol
[V — full symbol scan of driver symtab and app dynsym], and the handler sends nothing back
(no CsrSchedMessagePut call in its body [V]). The firmware cannot observe the failure. The
22 is delivered by the standard path: firmware `ApStartCfm(status=4)` → proc_tel → writes it
to the device → `CsrWifiRouterTransportRecv` (prim 0x426, msgType 0x8001) →
`CsrWifiNmeApUpstreamStateHandlers` → `CsrWifiNmeApStartCfmHandler` (.text 0x40fd9) →
`uf_sme_complete_request` (+0x564) → `convert_sme_error(4)` = −22 [V]. Same machinery as
the old 95; only the firmware's status byte changed (6 → 4) when the a′ table went in.

## Q2 — VIF lifecycle from the driver side, and the tag-1 question

The complete driver-side VIF machinery (all messages are userspace→driver RouterCtrl
prim 0x401 writes; the driver initiates none of it):

| message | msgType | driver handler | effect |
|---|---|---|---|
| InterfaceAddReq | 0x1c | .text 0x26f9f → `CsrWifiHipInterfaceAddReq` 0x39eab → `CsrWifiHipInterfaceRegisterInd` 0x26c7d | **local only**: `uf_register_netdev` for the tag (a new `eth%d`), Cfm 0x801c to the sender. **No firmware relay** — correction to the firmware-ap-enable report's "relays to the chip" claim [V — full body walk of both functions; no HIP send] |
| VifAddReq | 0x1e | .text 0x2721c → `CsrWifiHipVifAddReq` 0x39ff3 | tag↔vifIndex map ADD only (`csrWifiHipUpdateInterfaceTagAndVifIndexMap` action 0, .text 0x3cdc2); Cfm 0x801e with the map result [V] |
| ModeSetReq | 0x13 | .text 0x26618 → `CsrWifiHipVifModeSetReq` 0x38bd9 | creates/destroys the packet-scheduler VIF instance (Q1); no Cfm [V] |
| VifDelReq | 0x1f | .text 0x27317 | map DEL/flush + Cfm [V] |
| InterfaceDelReq | 0x1d | .text 0x27127 | unregister netdev [V] |

- Nothing in the driver creates a tag-1 VIF or netdev on its own. The kernel SME's
  interface-add handlers are all 0xb-byte stubs (`CsrWifiSmeInterfaceAddCfmHandler` 0x40f76,
  `…IndHandler` 0x40f6b, `…DelIndHandler` 0x40f81, `…DelCfmHandler` 0x40f8c) [V].
- The firmware-reported path exists as message formats only: the SME converter table
  (.data 0x10e0+, prim 0x404) has InterfaceAddReq = **msgType 0x15**, InterfaceAddInd =
  0x8024, InterfaceAddCfm = 0x8025, InterfaceDelCfm = 0x8027 [V]. The firmware sends
  InterfaceAddInd when an interface appears; proc_tel's SME then does the host plumbing
  above (that is how tag 0 got registered at boot [I]).
- So a tag-1 netdev is creatable: userspace InterfaceAddReq(tag 1) → new `eth%d` [V]; the
  firmware-side interface requires the SME-prim InterfaceAddReq (0x404/0x15) to the chip.
- The map: `csrWifiHipUpdateInterfaceTagAndVifIndexMap` (0x3cdc2): action 0 ADD validates
  vifIndex ∈ 1..8 and slot-free; action 1 DEL; action 2 FLUSH clears the tag's primary and
  reverse entries. The packet scheduler itself supports vifIndex ≤ 2 (3 slots) [V].

## Q3 — the second AP path: `unifi_cfg_set_ap_config` (UNIFI_CFG cmd 9) is a dead end

`unifi_ioctl` 0xc0087505 body (.text 0x2a498): u32 command at arg+0, jump table
.rodata 0xe60 (11 entries: 0=get_info, 1=power, 2=power_save, 3=packet_filters,
4=power_supply, 5=wmm_qos, 6=addts, 7=delts, 8=strict_draft_n, **9=set_ap_config at
.text 0x2a611 → call unifi_cfg_set_ap_config**, 10=CoexInfo/period-traffic which emits a
RouterCtrl 0x800b message) [V].

`unifi_cfg_set_ap_config` (.text 0x28672, 0x10f B) in full: `_copy_from_user` a **0x18-byte
struct from arg+8**, then plain stores into the os_priv AP-config block:
+0x890 (channel), +0x892, +0x894, +0x896, +0x898, +0x89a, +0x89b, +0x8a9=0, +0x8aa,
+0x8c0..+0x8c8, +0x8f2 [V]. **No firmware traffic, no sme_ap_config, no sme_ap_start, no
VIF creation** — it writes the same host-side block that `AP_SET_CFG` fills and
`sme_ap_start` later reads. It cannot start an AP and adds nothing over the existing iwpriv
path. The whole UNIFI_CFG family contains no AP-start capability [V — every case walked].

Userspace protocol (for completeness): `ioctl(fd, 0xc0087505, arg)` with `u32 cmd=9` at
arg+0 and the 0x18-byte struct at arg+8; returns 0 on copy success. Not useful.

## Q4 — RouterCtrl over /dev/unifiudi0: blocked by handle class, and the response-routing trap

Per-open handle classes (from `unifi_open` .text 0x28b11 → `ul_register_client` .text 0x2da68,
configuration stored at handle+0x10) [V]:

- `/dev/unifi%d` (even minor): "configuration client" — configuration **0x22**; exclusive:
  if `[priv+0x518] != 0` → "There is already a configuration client" → −EBUSY
  (.text 0x28bd7–0x28c15). proc_tel owns it; its handle is stored at `[priv+0x518]`.
- `/dev/unifiudi%d` (odd minor): data client — configuration **2**; multiple allowed.

`unifi_write` (.text 0x29c70) routes by handle configuration [V]:

- bit 0x20 → `CsrWifiRouterTransportRecv` (the RouterCtrl dispatch: prim 0x400/0x401
  handlers, the 0x453 raw-HIP wrapper, and the upstream tables).
- else bit 0x02 → `udi_send_signal_raw` (.text 0x28cb8): **packed HIP signals straight to
  the firmware** (`ul_send_signal_raw` → `CsrWifiHipPackedSignalReq`); parses
  `[u16 sigid][…][u16 dataref1_len @+8][u16 dataref2_len @+0xc]`; **no allowlist** — any
  sigid goes, except 0x44d which is special-cased to `CsrWifiHipMlmeIndInject`.
- else → the unpacked path (`write_pack` 0xa027, fixed sigid set 0x110–0x114/0x11b/0x11f/
  0x268–0x26d/0x803–0x80b/0x44d).

So: **a raw InterfaceAddReq cannot be written to /dev/unifiudi0 as a RouterCtrl message**
(handle lacks 0x20), and `/dev/unifi0` refuses a second opener. What unifiudi0 *can* do is
send arbitrary packed HIP signals to the chip.

Response routing [V]: `CsrSchedMessagePutStringLog` (.text 0x11db6) → `uf_sme_queue_message`
(.text 0x2ad0e) queues **everything** to `[priv+0x518]` — proc_tel's handle — and wakes its
waitqueue. Upstream firmware control signals likewise funnel to proc_tel:
`unifi_receive_event` (.text 0x34719) wraps them via `CsrWifiHipPackedSignalInd`
(.text 0x2d312, RouterCtrl HIP-IND msgType 0x8000) onto the same queue. `unifi_read`
(.text 0x29131) serves only the calling handle's own queue. **A second client receives
nothing back** — the RouterCtrl Cfms for its own messages land in proc_tel's read queue
(actions still execute; observation via dmesg only).

The 0x453 prim is proc_tel's raw-HIP envelope: `CsrWifiRouterCtrlHipReqHandler`
(.text 0x24437) sends the wrapped signal body to the chip via `CsrWifiHipPackedSignalReq`
— functionally the same channel as the unifiudi0 packed path, one privilege level up.

Wire format (userspace→driver, from `CsrWifiRouterTransportRecv` + the Des functions) [V]:
`[u16 prim][u16 senderId][u16 queue][u16 msgType][body…]`, all LE. Body layouts:

- InterfaceAddReq (msgType 0x1c, Des .text 0x15449): `u16 ifTag`, `u16 pad`, `u8 mac[6]` — 18 B total.
- VifAddReq (0x1e, Des .text 0x15630): `u16 ifTag`, `u16 pad`, `u16 vifIndex` — 14 B total.
- ModeSetReq (0x13, Des .text 0x14984): `u16 ifTag`, `u16 pad`, `u8 mode`, `u8 mac[6]`,
  `u8`, `u8`, `u16` — 23 B total.

## Q5 — host mode byte vs. firmware packet-scheduler role; what "teardown" would mean

- The host VIF mode byte (interface_priv+0x8b0) remains vestigial [V — prior report: sole
  store is wifi-off clearing it]; `CsrWifiHipVifModeSetReq` never touches it, and
  `sme_ap_start` never reads it [V]. The live packet-scheduler role state is the
  userspace-driven one above.
- "Disassociate VIF" needs exactly one thing: the packet-scheduler VIF instance for that
  tag must exist (a prior userspace ModeSet mode 2–7). It does **not** require carrier
  down, scan stopped, or an SME station-role end; no host action other than RouterCtrl
  ModeSetReq and `hal_wifi_off` creates/destroys that instance [V — exhaustive caller and
  store scans]. `ifconfig eth_wifi down` changes nothing (matches the live result).
- The production station has **no** such instance (the 0xFFFF proves it), so there is
  nothing host-side to tear down. The AP refusal cannot be a host VIF-state problem; the
  only VIF the firmware could mean is its own on-chip one, which the host cannot reach
  except through SME messages (proc_tel).
- The R4 "three lines" decode: app's `WifiOnRes status 0xFFFF` (its own SME answered the
  wifi-on indication with failure — the chip was already on from the driver's module-load
  wifi-on [I]) → `CsrWifiRouterCtrlWifiOnResHandler` (.text 0x2541b: status = u16 [msg+0x12];
  on non-zero with `[priv+8] > 1` → teardown at 0x25570) → `hal_wifi_off` → 3 ×
  VifModeSetReq(NONE) → 3 × 0xFFFF on an empty scheduler [V]. Cosmetic; not contention.

## Q6 — minimal next actions, ordered

### Q6-A. Characterize the third gate with the config sweep (zero cost, existing tools)

With the a′ config record in place (verify first):

```
mibtool get 8042            # expect a1 08 11 03 0f f3 11 01 02 03 (the sta_ap blob)
iwpriv eth_wifi AP_SET_CFG "ASCII_CMD=AP_CFG,SSID=GR86-CarPlay,SEC=open,CHANNEL=6,PREAMBLE=0,MAX_SCB=1,END"
iwpriv eth_wifi AP_BSS_START
# then repeat with SEC=wpa2-psk,KEY=<hexkey>; then CHANNEL=1 and CHANNEL=11
```

- Any run returning 0 / beacons on air (phone scan sees the SSID) ⇒ the third gate was
  config content; AP is up; proceed to the R1b productionization from firmware-ap-enable.
- All runs fail with 22 and the same single VifModeSet line ⇒ the gate is not config:
  interface-type gate is the live hypothesis ⇒ Q6-C.
- A new status value (e.g., 95 returning) ⇒ the blob wasn't active or was recomputed;
  re-check GET 8042 and the config-record serve line in dmesg.
- Rollback: none — everything is RAM-only.

### Q6-B. Signal-level trace of one AP-start attempt (zero risk; pins the wire sigid namespace)

The driver logs every packed signal it sends at info level
(`udi_send_signal_raw: signal 0x%.4X len:%d`, .rodata.str1.1:0xa4e0) and every firmware
signal it receives (`unifi_receive_event: Process signal 0x%.4X`, info). Levels are set by
the `trace_levels` module parameter ("List of trace levels for each origin and sub-origin",
modinfo). If `/sys/module/unifi_sdio/parameters/trace_levels` is writable (check first):

```
cat /sys/module/unifi_sdio/parameters/trace_levels   # record the old value
echo "ff ff ff ff ff ff ff ff" > /sys/module/unifi_sdio/parameters/trace_levels
iwpriv eth_wifi AP_BSS_START
dmesg | tail -100    # capture every signal proc_tel emits + every firmware signal
```

- Expected harvest: the exact wire sigid proc_tel uses for NME-AP-START-REQ (the kernel's
  relayed request), the sigid of the ApStartCfm, and — critically — **whether the firmware
  emits any signal to proc_tel before refusing** (e.g., a role-change request that explains
  proc_tel's ModeSetReq). If the firmware is silent except the Cfm, the ModeSet trigger is
  proc_tel-internal.
- If the parameter is not writable, the same trace requires a module reload with
  `trace_levels=` set (a reload is BT-disruptive — skip; Q6-A/Q6-C do not depend on it).
- Rollback: echo the recorded value back.

### Q6-C. AP-on-tag-1 bring-up (1-byte driver patch + small RouterCtrl client; proc_tel/BT stay up)

**Patch C** (same risk class as Patch A; enables a second RouterCtrl-capable client while
proc_tel keeps `/dev/unifi0` and `[priv+0x518]`):

```
verify: sha256sum /lib/modules/denso/unifi_sdio.ko == the Patch-A build currently fielded
byte:   file offset 0x28C42: 0x74 -> 0xEB
        (unifi_open .text 0x28bde: `je 0x28c1a` -> `jmp 0x28c1a` —
         skip the "already a configuration client" EBUSY; ul_register_client(…, 0x22) then
         runs for every /dev/unifi0 open; the [priv+0x518] store stays guarded [V 0x28c89])
expected sha256 over the ORIGINAL unpatched file with this byte: 2374c2a0e882a23ec3255336dd2de954da352db54e7ff2d63b8986862ca7c171
        (recompute against the Patch-A file before flashing; rollback = restore backup, reboot)
```

Then a small static client (same toolchain as mibtool) opens `/dev/unifi0` and writes three
RouterCtrl messages (prim 0x401, sender/queue words 0; dispatch ignores them [V]):

```
# 1. InterfaceAddReq(tag=1, mac=<new MAC, e.g. locally-administered 02:xx:xx:xx:xx:xx>)   18 bytes
01 04 00 00 00 00 1c 00  01 00 00 00 <mac6>
#    expect dmesg: "unifi%d: registering net device 1" then "unifi%d: Interface %d ready"-equivalent;
#    `ip link` shows a new ethN. (The 0x801c Cfm lands in proc_tel's queue — harmless [I].)
# 2. VifAddReq(tag=1, vifIndex=2)                                                        14 bytes
01 04 00 00 00 00 1e 00  01 00 00 00 02 00
#    expect silence (Cfm to proc_tel's queue); map entry added.
# 3. ModeSetReq(tag=1, mode=3(AP), mac)                                                  23 bytes
01 04 00 00 00 00 13 00  01 00 00 00 03 <mac6> 00 00 00 00
#    expect dmesg "CsrWifiHipVifModeSetReq: Settings installed" — and crucially NOT the
#    disassociate error: mode-3 creates the packet-scheduler VIF.
```

Firmware-side interface for tag 1, then start:

```
# 4. packed SME-prim InterfaceAddReq (0x404/0x15) over /dev/unifiudi0 (packed path, Q4).
#    Wire sigid: [GAP] — pin it from the Q6-B trace (same 0x2xx family as MIB-GET=0x204,
#    MIB-SET=0x208); frame = [u16 sigid][u16 0][u16 dr1len][u32 0][u32 0][u16 ?][6B mac]
#    per event_pack_hip_header (app 0x505257: 14-byte header) + the app's
#    CsrWifiSmeInterfaceAddReqSer (6-byte MAC body, 0x56d66f).
#    The InterfaceAddCfm/Ind goes to proc_tel's queue; watch dmesg for
#    "Process signal 0x…" and any InterfaceAddInd-triggered registration by proc_tel.
# 5. iwpriv ethN AP_SET_CFG "ASCII_CMD=AP_CFG,SSID=GR86-CarPlay,SEC=wpa2-psk,KEY=<hex>,CHANNEL=6,PREAMBLE=0,MAX_SCB=2,END"
# 6. iwpriv ethN AP_BSS_START     # ApStartReq on tag 1 via the proven proc_tel relay
```

- Success signature: no "AP START failed"; ApStartCfm status 0; beacons on air; then the
  R1b chain (ifconfig 10.0.0.1/24, stock dhcpd, scoped iptables, gr86_ap_answerer).
- Failure signatures: step 1-3 errors → host plumbing wrong (recheck bytes/patch);
  ApStartReq(tag 1) still status 4 ⇒ the refusal is content, not interface type — feed
  that back into Q6-A's matrix; firmware rejects the interface add (proc_tel-visible
  signal in the Q6-B trace) ⇒ the personality blocks multi-interface entirely → route D.
- Rollback: all client actions are RAM-only; `echo`-free — a reboot restores everything;
  restore the stock module to undo Patch C.

### Q6-D. If the interface add is refused or tag-1 start still fails: firmware route

The refusal is now demonstrably past the 0x8042 table, so the R2 hcf routes from
r2-hcf-patch-authoring remain but with a re-aimed target: locate the status-4 site in the
1885 shadow image (needs the one BT-down ptest readback session for a differential, or the
XAP5 decoder) and patch the refusal branch (route b there). The R4-style full app takeover
is settled as **not viable without proc_tel down** (Q1/Q5: its wifi-on collides with the
driver's boot wifi-on and its RouterCtrl needs are exclusive).

## Corrections to prior reports

- firmware-ap-enable/apstart reports: "CsrWifiRouterCtrlInterfaceAddReqHandler forwards the
  request to the firmware via CsrWifiHipInterfaceAddReq" is **wrong** — the chain is local
  netdev registration only (0x26f9f → 0x39eab → 0x26c7d → uf_register_netdev); no HIP send
  exists in any of them [V]. InterfaceAdd is the host half of interface bring-up; the
  firmware half is the SME-prim InterfaceAddReq (0x404/0x15).
- apstart report: "the RouterCtrl client attach stalls while proc_tel owns the chip" — the
  precise mechanism is the /dev/unifi0 exclusivity check in `unifi_open` (0x28bd7) plus the
  0x20 configuration gate in `unifi_write`; the MIB ioctls work over unifiudi0 because they
  bypass the handle-class routing entirely [V].
- The "Upstream" prim tables (0x404/0x426) are reachable **only** from `unifi_write` [V] —
  kernel-SME confirms are completed by userspace relay, not by a firmware ISR path.

## Remaining GAPs (explicit)

1. proc_tel's exact trigger for the ModeSetReq(NONE) (its SME is stripped, 255 dynsyms) —
   Q6-B's trace settles whether a firmware signal precedes it.
2. The firmware's third-gate identity (interface-type vs. config content) — Q6-A settles.
3. The wire sigid for SME-prim InterfaceAddReq (0x404/0x15) — Q6-B pins the namespace;
   fallback: unicorn-trace the app's scheduler consumer for (0x404, 0x15).
4. proc_tel's reaction to an unrequested InterfaceAddCfm/Ind in its read queue (expected:
   drop/log [I]) — observable during Q6-C.
5. Whether the firmware allows a second interface at all in this personality — Q6-C step 4.

## Evidence index

| Claim | Artifact / location |
|---|---|
| VifModeSetReq branch map + mode-0-only failure | unifi_sdio.ko .text 0x38bd9–0x38f7d; failure site 0x38f2b, fmt .rodata.str1.1:0x132bf |
| 0xFFFF = disassociate failure; "instance does not exist" | CsrWifiHipPacketSchedulerVIFDisassociate .text 0xe405; NULL check 0xe48e–0xe498; `or r13d,0xffffffff` 0xe47e |
| VIF instance creation (sole) | CsrWifiHipPacketSchedulerVIFAssociate .text 0xe0cb (slot [sched+vif*8+0x720], alloc 0xe176); called only from VifModeSetReq modes 3/6 (0x38d94) and 2/4/5/7 (0x38e2f) [V — caller scan] |
| Two callers only | hal_wifi_off .text 0x23e2d (3-tag loop 0x23dad–0x23e37); CsrWifiRouterCtrlModeSetReqHandler .text 0x26618 |
| Userspace-only dispatch | CsrWifiRouterTransportRecv .text 0x119f3, sole caller unifi_write 0x29d8e; prim dispatch 0x11cc3–0x11d65; handler tables .rodata 0x1c0/0x1e0 (ModeSet idx 0x13 @0x278); all 4 tables' sole refs .rela.text 0x11ce8/0x11d15/0x11d31/0x11d54 |
| msgType numbering | RouterCtrl table base .rodata 0x1e0 (reloc addend 0); ModeSet 0x13, InterfaceAdd 0x1c, VifAdd 0x1e, VifDel 0x1f, Cfm = Req\|0x8000 |
| Router wire format | Recv header reads .text 0x11a3f–0x11a7d; struct remap 0x11c90–0x11cc9; Des bodies: InterfaceAdd 0x15449, VifAdd 0x15630, ModeSet 0x14984; queue globals CSR_WIFI_{NME,SME,ROUTER}_IFACEQUEUE = 0xFFFF (.data 0x100/0x102/0x104) |
| Handle classes + exclusivity | unifi_open .text 0x28b11 (udi cfg=2 @0x28b71, unifi cfg=0x22 @0x28c24, [priv+0x518] set 0x28c93, EBUSY path 0x28bd7–0x28c15); ul_register_client .text 0x2da68; unifi_write routing 0x29d7e/0x29dc9 |
| Packed path to firmware | udi_send_signal_raw .text 0x28cb8 (sigid 0x44d special-case 0x28e9d; ul_send_signal_raw 0x28ed2); CsrWifiRouterCtrlHipReqHandler .text 0x24437 → CsrWifiHipPackedSignalReq 0x24598 |
| Responses go to proc_tel only | uf_sme_queue_message .text 0x2ad0e (queue [priv+0x518], wake +0x48); unifi_read .text 0x29131 (per-handle queue); CsrWifiHipPackedSignalInd .text 0x2d312 (HIP-IND 0x8000 wrap); unifi_receive_event .text 0x34719 |
| Kernel-SME relay architecture | CsrSchedMessagePutStringLog .text 0x11db6 → uf_sme_queue_message (sole caller of it, 0x11f24); kernel-SME handlers reachable only from unifi_write (caller scans of CsrWifiNmeApUpstreamStateHandlers/CsrWifiSmeUpstreamStateHandlers) |
| No VifModeSetCfm | full symtab/dynsym scans of both binaries; handler body 0x26540–0x2663b has no send |
| InterfaceAdd is local | CsrWifiRouterCtrlInterfaceAddReqHandler .text 0x26f9f → CsrWifiHipInterfaceAddReq 0x39eab → CsrWifiHipInterfaceRegisterInd 0x26c7d (uf_register_netdev 0x26d4f); sole caller chain [V] |
| Kernel SME interface-add stubs | CsrWifiSmeInterfaceAdd{Cfm,Ind,DelInd,DelCfm}Handler .text 0x40f76/0x40f6b/0x40f81/0x40f8c (0xb each) |
| SME prim message numbers | converter table .data 0x10e0+ (0x15=InterfaceAddReq, 0x8024/0x8025=Ind/Cfm, 0x800d/0x800e=Get/SetCfm ⇒ 0x0d/0x0e Reqs) |
| App-side formats | csr_wifi_application: CsrWifiSmeInterfaceAddReqSer 0x56d66f (8B hdr + 6B MAC); CsrWifiDemoBootSendAddInterface 0x48d4ab (msgType 0x15, prim 0x404); event_pack_hip_header 0x505257 (14-B packed header: sigid,0,dr1,dr2/u32 0,dr3/u32 0); MIB sigids 0x204/0x208 at mib_get/set_sub_fsm_start 0x5104cf/0x51036a |
| unifi_cfg_set_ap_config dead end | unifi_ioctl .text 0x2a498 (jump table .rodata 0xe60); body .text 0x28672 (0x18-B copy_from_user @arg+8, stores to os_priv+0x890..+0x8f2, no sends) |
| WifiOnRes 0xFFFF decode | CsrWifiRouterCtrlWifiOnResHandler .text 0x2541b (status [msg+0x12] @0x2544f; teardown branch 0x25570) → hal_wifi_off |
| Patch C site + hash | unifi_open .text 0x28bde `74 39` (file 0x28C42); patched sha256 2374c2a0e882a23ec3255336dd2de954da352db54e7ff2d63b8986862ca7c171 |
| trace_levels parameter | .modinfo `parm=trace_levels:List of trace levels for each origin and sub-origin`; info-level send/receive strings .rodata.str1.1:0xa4e0 / 0x10118 |
| Digests | unifi_sdio.ko 588a9fe3…eafb; csr_wifi_application 6beefa8a…; proc_tel f30b33fe…; new additive tools: vif_disasm.py 01e07361…, vif_tables.py a4e4ee25…, vif_refscan.py 383b07c6…, vif_disaddr.py 0e85f2b2…, app_xrefs.py b935e288…, app_sme_probe.py 7c5845de… (all in Toyobaru-Wide-Open\wireless-carplay\, read-only) |
