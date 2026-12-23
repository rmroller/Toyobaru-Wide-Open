# RFCOMM↔gateway wiring design (FEAT-003, scope item 2 / risk3 sub-gap b)

How `libaaam.so`'s iAP2-over-BT gateway joins the phone's RFCOMM channel to the local iAP2
consumers, how the FEAT-001 co-agent's accepted RFCOMM connection can join that path, and the
bench relay that proves the chosen join. Tags: [V] verified from dump disassembly, [I] inferred,
[GAP] unknown. Offsets are prelinked vaddrs (= file offsets + prelink base) unless noted.
Binaries: `libaaam.so` sha256 `26071F406DF3C25D7C2AD10E61DD15807BC50A55F930F112D75B6A9E0D5831AC`,
`libipod-bt-com.so`, `libipod-iap2_bluetooth_plugin.so` (extracts under
`local-data/wireless-plan-extract/`; analysis scripts `aaam_syms.py`, `aaam_disasm.py`,
`aaam_disasm2.py`, `aaam_xref.py`, `aaam_conrq_callers.py`, `aaam_conrq2.py`, `aaam_conrq3.py`
with `*.out.txt` outputs, same directory, uncommitted per convention).

## 1. Socket side: `/tmp/AAAM_plugin_sock` (server = libaaam in proc_tel)

Server creation `RfcomGw_socketcom_init` (0x3027c10fc0) [V]:

| Step | Evidence |
|---|---|
| `socket(AF_UNIX, SOCK_STREAM)` | call @0x3027c1102a |
| `SO_SNDBUF`/`SO_RCVBUF` = 0x10000, non-blocking | setsockopt @0x3027c11058/0x1107c; `ioctl(FIONBIO=0x5421, 1)` @0x3027c110b8 |
| `unlink("/tmp/AAAM_plugin_sock")` | @0x3027c110d1; path string @0x3027c15561 |
| sockaddr_un build | 0x3027c110c5–0x11100 (matches risk1 anchor) |
| `bind(fd, sa, 0x6e)` | @0x3027c11116 |
| `listen(fd, 20)` | @0x3027c1119e |

Connection manager `RfcomGw_socketmng_main` (0x3027c11710), spawned as a task by
`RfcomGw_socketmng_stathread` [V]:

- Global state is exactly two fds: listen fd @0x3027e19548, client fd @0x3027e19618
  (`RfcomGw_socketmng_init` 0x3027c11c70). **One active socket client at a time.**
- `select` (5 s) over {listen, client}; on listen readable it **force-closes any existing
  client** ("Socket Force Clo…" @0x3027c117c4) then `accept`s the new one (@0x3027c11810) and
  sets it non-blocking [V]. Backlog 20 only queues pending accepts; it is not 20 active clients.
- On client readable: `recv(client, buf, 0x3f3, MSG_NOSIGNAL|MSG_DONTWAIT=0x4002)` @0x3027c11ab7,
  then `RfcomGw_cb_socketrecv` (0x3027c12250) raises gateway event kind 3 — but only when
  `RfcomGw_asynccom_getbdflg()==1` (a CSR-side BT connection exists); otherwise the bytes are
  dropped silently [V].

Read/write API (used by the event task): `RfcomGw_socketcom_read` (0x3027c11520) and
`RfcomGw_socketcom_write` (0x3027c11310) both reject lengths **> 0x3f3 (1011)** with
"Socket Size Over"; `RfcomGw_socketcom_getproperty` (0x3027c116b0) reports 0x3f3 as the size
property [V]. Write retries short sends up to 3 times with `dlytsk(30)`.

### Framing table — socket hop [V]

| Field | Value |
|---|---|
| Transport | `AF_UNIX SOCK_STREAM`, byte stream |
| Header / length fields | **None.** Raw caller buffers both directions |
| Message types | **None at socket level** — payload is the iAP2 session byte stream [I: content] |
| Registration handshake | **None** — see correction below |
| Max bytes per op | 0x3f3 (1011) |
| Clients | 1 active (new accept force-closes previous) |

**Correction preserved (model update):** the plugin↔gateway STREAM hop does **not** use the
iap2_service-side `SOCK_SEQPACKET` 5-I model from `verify_wifi_phone.py` (header
`<5I>` kinds 0x97 register / 0x98 disconnect / 0x99 message / 3 request). That model describes
iap2_service's internal device-dispatch socketpair. On `/tmp/AAAM_plugin_sock` neither side
builds or parses any header: the client libraries send caller buffers verbatim and connect
without writing anything first (next section), and the gateway forwards the received bytes
verbatim into its RFCOMM-side frame (§3). There is no 0x97 registration on this hop.

## 2. Client side: libipod-bt-com.so / libipod-iap2_bluetooth_plugin.so

Identical logic in both libs (`Rfcom_socketClient_*` vs `Iap2datacomm_socketClient_*`) [V]:

| Function | bt-com vaddr | plugin vaddr | Behavior |
|---|---|---|---|
| `*_Open` | 0x302f8026a0 | 0x300e602650 | sun_path built on stack from immediates (`/tmp/AAA` @0x302f80270f, `M_plugin` @0x302f802719, `_soc` @0x302f802732, `k` @0x302f80273b); `socket`; `ioctl(FIONBIO,1)`; non-blocking `connect(len 0x6e)`; `select` 30 s + `SO_ERROR` check. **No bytes written after connect** → no registration |
| `*_Write` | 0x302f802bc0 | 0x300e602bd0 | `send(fd, buf, size, MSG_NOSIGNAL)` verbatim; no header added |
| `*_Read` | 0x302f802d00 | 0x300e602d10 | `poll(1 s)` + `recv(fd, buf, size, MSG_NOSIGNAL)` verbatim |
| `*_HandleEvent` | — | 0x300e6030b0 | plain `recv` into caller buffer |

So the wire format the gateway expects from clients is: *connect, then the raw iAP2 byte
stream, chunks ≤ 0x3f3 per read*.

## 3. RFCOMM side: WCP_asc bridge `/BTArbit/CP161`

The gateway does not touch RFCOMM fds directly. It uses the `WCP_asc_*` async-serial API
(imported; provided inside proc_tel's process — `libwcp.so` is in proc_tel's DT_NEEDED [V],
`libwcm.so` imports the same symbols [V]) around an internal "arbitrary channel" named
`/BTArbit/CP161` (string @0x3027c14e33):

- `RfcomGw_asynccom_crehandle` (0x3027c0fbe0): `WCP_asc_creh("/BTArbit/CP161", 1, &handle)`.
- `RfcomGw_asynccom_conrq` (0x3027c0fc40): `WCP_asc_conn(handle, RfcomGw_cb_asyncconn,
  RfcomGw_cb_asyncrecv, 0)` — **outbound** attach. It has **no direct caller inside libaaam**
  [V: xref scan]; a pointer to it is stored @0x3027e19900 inside a callback table that crosses
  the libiapad boundary [I: invoked by the CSR iAP module when its BT connection arrives].
- State byte @0x3027e1fde1: 0x11 init → 0x12 handle-created → 0x13 connecting → 0x21 connected
  → 0x22 sending [V].
- Events (queue in `RfcomGw_event_execevt` 0x3027c105e0): kind 1 = async connect result
  (`cb_asyncconn` 0x3027c12170), kind 2 = async data (`cb_asyncrecv` 0x3027c121e0),
  kind 3 = socket data (`cb_socketrecv` 0x3027c12250).

### Framing table — WCP_asc frame (TX built by `RfcomGw_asynccom_maksnddata` 0x3027c10220, buffer @0x3027e20220) [V]

| Offset | Size | Value |
|---|---|---|
| 0x0 | 2 | LE u16 = payload_len + 2 |
| 0x2 | 1 | 0x00 |
| 0x3 | 6 | peer bdaddr (set by `RfcomGw_asynccom_setbdadd` 0x3027c102c0 → @0x3027e1fdec) |
| 0x9 | 1 | direction: 0x10 request (gateway→CSR), 0x20 response, 0x30 notification |
| 0xa | 1 | 0x08 (constant) |
| 0xb | 1 | 0x00 |
| 0xc | 1 | message type (below) |
| 0xd | 2 | LE u16 = payload_len |
| 0xf | n | payload — **verbatim socket/RFCOMM bytes** |

Total frame = payload + 0xf; the 0x402-byte buffers fit exactly 0x3f3 payload + 0xf envelope.
RX parse in `RfcomGw_event_execevt` kind-2 handler (0x3027c106d8–0x10ae5): requires `[0xa]==8`;
direction 0x20 responses: type 1 = connect response, 3 = send-return (≤4 retries, then wake the
socket task), 4/5 = flow-control ON/OFF response, 2/6 logged; direction 0x30 notifications:
type 6 = **data → `RfcomGw_socketcom_write(LE u16 @[0xd], buf @[0xf])` @0x3027c10a1d —
raw passthrough**, 7/8 = flow-control ON/OFF → flow callback(1/0), 1/2 logged.

**Transformation verdict: raw passthrough.** The only reframe between RFCOMM bytes and socket
bytes is adding/stripping the 0xf-byte WCP_asc envelope (type 3 outbound / type 6 inbound).
The envelope is internal to proc_tel (libaaam ↔ libwcp ↔ CSR stack); it never appears on the
Unix socket or on the air interface.

Separately, `Aaam_ascSetup_Open` (0x3027c0aa60) listens on `/AAArbit/CP410` and
`aaam_ascSetup_cb_lstn` (0x3027c0afd0) accepts via `WCP_asc_acpt(handle, cb_conn, cb_recv, 0)`
— the CSR stack's own accept path, feeding the `Aaam_idev_*` device-id channel, not the socket
bridge.

## 4. External-accept question [V]

**An externally-accepted RFCOMM channel cannot be fed to the gateway.** Enumerating libaaam's
exported symbols and all xrefs to the accept path:

- `WCP_asc_acpt` is called only from `aaam_ascSetup_cb_lstn` (and once redundantly in
  `Aaam_ascRxTx_Send`) — i.e. only inside libwcp's own listener callback for a channel libwcp
  itself created. `WCP_asc` handles are opaque libwcp internals, not file descriptors; no
  export accepts an fd or foreign handle.
- The socket bridge's RFCOMM entry is the **outbound** `WCP_asc_conn` only; there is no
  "adopt this connection" API in either direction.
- The socket side is the only externally reachable entry point, and it is client-connect only.

## 5. Routing model [V]

```
phone ⇄ (CSR BT, libwcp WCP_asc "/BTArbit/CP161") ⇄ [0xf envelope, types 3/6]
      libaaam RfcomGw gateway (event task + socket task, one bdaddr, one handle)
      ⇄ raw byte stream, ≤0x3f3/op, ONE client (force-close on new accept)
/tmp/AAAM_plugin_sock ⇄ libipod-iap2_bluetooth_plugin.so / libipod-bt-com.so ⇄ iap2_service
```

Socket→RFCOMM forwarding is gated on the CSR-side connection flag (`getbdflg()==1`);
RFCOMM→socket flows whenever the bridge state is connected.

## 6. Chosen join: relay shim

**Design: the FEAT-001 co-agent owns a shim that serves `/tmp/AAAM_plugin_sock` and pumps
bytes raw between the accepted plugin client and the co-agent's `Profile1.NewConnection` fd.**
The co-agent (BlueZ, second radio) is where the phone's RFCOMM channel 18 terminates; the shim
presents exactly the server interface §1 documents (same path, stream, one client, ≤0x3f3
chunks, no registration), so the stock plugin talks to it unchanged.

Rejected alternatives:

- **Gateway-client injection (co-agent connects to libaaam's socket as a client).** Wrong end:
  the socket client slot *is* the plugin's. Injecting there impersonates the plugin, evicts the
  real one via the force-close rule [V §1], and routes the phone's bytes toward the CSR stack,
  which drops them whenever no CSR BT connection exists (`getbdflg()` gate [V §1]). The phone
  would never reach iap2_service.
- **WCP_asc-side handoff.** Impossible: no external-accept API exists [V §4], and the
  outbound-only `WCP_asc_conn` attaches to the CSR stack's channel, not to a BlueZ fd.

Deployment architecture (cites FEAT-002's verdict in `csr-codrive.md`): BlueZ cannot co-drive
the CSR link [V], so the co-agent runs on a **second, independent radio** (btvirt on the bench;
a USB BT dongle is the leading hardware candidate — FEAT-002 GAP-1, the on-hardware blocker).
The production CSR path (proc_tel, hydra ldisc 19, libwcm) stays untouched. The shim must own
`/tmp/AAAM_plugin_sock`, which stock libaaam also unlinks and binds at aaam module start
[V @0x3027c110d1]; arbitration options are (a) bind the shim before proc_tel's aaam module
starts and keep it bound (stock gateway's unlink+bind would evict it — ordering dependency), or
(b) run the co-agent stack with the stock gateway not serving (product cost per FEAT-002
architecture B). On the bench proc_tel does not exist, so the shim simply binds the path; a
fixture plays the plugin client.

## 7. Remaining [GAP] list

1. risk1 residual: when the production listener first opens (aaam module start vs first BT
   event) — observable only on hardware (`ss -x` over the existing root SSH), non-blocking.
2. Exact trigger of the stored `RfcomGw_asynccom_conrq` pointer @0x3027e19900 (which libiapad
   callback table entry invokes it) [I only].
3. Socket-path arbitration between the shim and stock libaaam on hardware (§6) — needs the
   boot-order measurement from GAP-1 first.
4. Whether the stock plugin needs `*_GetProperty`/`*_Abort` server-side behavior the shim does
   not reproduce [I: client-side helpers, likely no server impact].
5. Carried from FEAT-002: second-radio source on hardware (USB dongle enumeration/power),
   non-hydra HCI acceptance by the chip (written-only Phase B), PTAP mirror semantics (low
   value).

Hardware procedure note (written only, never executed): on the existing root SSH path with
`gr86-ssh-firewall.service` active, the listener timing (GAP-1) is checkable read-only:

```sh
ss -x | grep AAAM_plugin_sock
ls -l /tmp/AAAM_plugin_sock
```
