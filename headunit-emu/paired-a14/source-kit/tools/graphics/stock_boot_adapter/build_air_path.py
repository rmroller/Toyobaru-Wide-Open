"""Build a private A14 execution observer using the paired QEMU's plugin API.

WSL only. Stage from verified local references. Keep both generated files
private since they include small instruction fragments from the local build.
"""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
CACHE = ROOT / "tmp/a14/disassembly"
QEMU = ROOT / "tmp/qemu-vmvga-composite-src"
# See analysis/graphics/a14-air-foreground-prerequisites.md for A14 offsets.
# Each entry describes execution at the named point, not subsequent success.
SITES = [
    # Observe only the stock branches, without reading any service values.
    # See a14-post-caution.md and a14-clock-readiness.md.
    ("16466-system_setting", "683b531620837381237d724018011409d92e453a48e35600a27e6024250e2657", {
        0x3C342: "sss_exfm", 0x3C3BC: "sss_open", 0x17B7A0: "sss_inf",
        0x17BE14: "sss_stc", 0x17BE21: "sss_stc_error",
        0x17C2E5: "sss_backup", 0x17C2F2: "sss_backup_error",
        0x17CA92: "sss_init", 0x17CA9F: "sss_init_error", 0x17CB70: "sss_init_ok",
        0x18D47A: "sss_service", 0x18D487: "sss_service_ok", 0x18DC60: "sss_service_error",
        0x18DB7C: "sss_start", 0x18DB89: "sss_start_error", 0x18DED0: "sss_start_ok",
        0x19EB38: "sss_scroll_request", 0x19EC40: "sss_scroll_send",
        0x18D0DC: "sss_scroll_reply", 0x18D0E5: "sss_scroll_ok", 0x18D148: "sss_scroll_error",
    }),
    ("16467-tmm", "2077969459abb2c67d26530fa207d29f1095ffb3fbc9d380ae2ae056a0c2a455", {
        0xC21F: "tmm_begin", 0x2EEA0: "tmm_rtc_read", 0x2F0E9: "tmm_rtc_validate",
        0x2F0A9: "tmm_rtc_fallback", 0x2FEE2: "tmm_set_clock", 0x2FEEC: "tmm_set_ok",
        0x2FF1A: "tmm_set_error", 0x2D117: "tmm_local_time", 0x291CC: "tmm_minute_set",
    }),
    ("16474-windowrouter", "8ef66049e2bbef49a5a55ebe220c69a0fe2d25835708131395c9b098474dafda", {
        0x94C34: "router_init", 0x922E7: "router_start", 0x9B8A0: "mode_request",
        0x1076D0: "linux_launch", 0x1076F0: "linux_foreground",
        0x92979: "status_update", 0x925E3: "status_remove",
        0x930C0: "ready_bus", 0x8F300: "ready_handler", 0x8F4A2: "ready_wildcard",
        0x8F4B2: "ready_signal", 0xD3360: "check_wait", 0xDE2E0: "app_ready",
        0xDDBE0: "sync", 0xDDD3D: "sync_wait", 0xDDDAE: "sync_wait_route",
        0xDD0F0: "foreground_target", 0xDD283: "foreground_call",
        0x7100F: "touch_timer", 0x5FD46: "touch_timeout_ready",
        0x5CD00: "opening_timeout", 0x7ACE0: "active_request",
        0x12C20B: "wm_create", 0x12C224: "wm_post", 0x12A220: "wm_owner",
        0x12A3A5: "wm_queue", 0x12DFC4: "wm_dispatch", 0x1407E0: "wm_created",
        0x1404B0: "wm_creating", 0x140980: "wm_miss", 0x14094A: "wm_hit",
        0xEAA61: "wm_first", 0xEAAB1: "wm_signal", 0xDE209: "wait_ready",
        0xD3D3B: "native_launch", 0x140452: "native_spawn", 0xEA820: "native_pid",
    }),
    ("16410-WindowProxy", "883cb3a3df0c90013b5ea61dc33637b3824ebb28d39cb45f92f0c7fae3bb2cf8", {
        0x74BD: "proxy_group", 0x762B: "proxy_post", 0x7D44: "proxy_rx_start",
        0x7D9C: "proxy_rx_wait", 0x7B4A: "proxy_created", 0x7B90: "proxy_error",
        0x80C5: "proxy_retry", 0xA609: "proxy_init", 0xA5A4: "proxy_rx_error",
        0xA668: "proxy_init_error", 0x9EBE: "proxy_start", 0x9F3F: "proxy_started",
        0x9F12: "proxy_start_error", 0x84F1: "proxy_status", 0x84FF: "proxy_touch",
        0x7880: "proxy_availability", 0x78C1: "proxy_subscribe", 0x7910: "proxy_sub_ok",
        0x78CA: "proxy_sub_error", 0x8410: "proxy_delivery",
        0x85C9: "proxy_pending", 0x8286: "proxy_notify", 0x828F: "proxy_notify_ok",
        0x82C0: "proxy_notify_err",
        0x7232: "rc_context", 0x7241: "rc_window", 0x7338: "rc_display",
        0x7396: "rc_format", 0x73D5: "rc_usage", 0x73E6: "rc_size",
        0x741F: "rc_buffers", 0x7467: "rc_render_buffers", 0x74C2: "rc_group",
        0x74FE: "rc_fill", 0x7630: "rc_post",
        0x6E1D: "rc_touch_window", 0x6F6E: "rc_touch_format", 0x6FAD: "rc_touch_usage",
        0x6FF7: "rc_touch_buffers", 0x709A: "rc_touch_join", 0x70D6: "rc_touch_fill",
        0x70F2: "rc_touch_post",
    }),
    ("16733-libreceiver.so", "75a72f78b25c3064215febc7502d6934290d6ba49f016bb0244860d31727f1fa", {
        0x155DF: "rx_surface", 0x140DD: "rx_error_created",
    }),
    ("16403-OpeningAnimation_CID", "570217d4e796494945e251513da2e8d632a8467c3ad8c55eaa5d459cd02136e2", {
        0x122C4: "opening_status", 0x11CED: "opening_ready", 0x124D6: "opening_play",
        0x12050: "opening_off",
    }),
    ("16691-libRouterApplicationServicesvcontainer.so", "2f229959050750a5a3063cb8c0598a8123d389d0920bb1f451157d42239aba6f", {
        0xB0E0: "status_unbound", 0xB0C9: "status_bound", 0xA4A0: "status_serialize",
    }),
    # These are system-wide paths. Never assign an error here to a particular
    # request based solely on event order.
    ("17079-libservice_container.so", "fcb3ba5ed63670f9fdfb8f86cb48918fe19cbcaa5d7644510c40127f2814eea0", {
        0x542F6: "sc_serialize_error", 0x59C3D: "sc_aggregate_error",
        0x59D41: "sc_fallback_error", 0x65983: "sc_target_error",
    }),
    ("16461-service_bus", "a716011091538768408cd011c441fe39574684c59a4024dc3002863286d8b658", {
        0x256C: "bus_send_missing", 0x2645: "bus_set_missing",
        0x7B7A: "bus_send_failed", 0x7CCD: "bus_set_failed",
        0x6986: "bus_queue1_limit", 0x7082: "bus_queue2_limit", 0x7358: "bus_queue3_limit",
    }),
]


# Input and UI events only. Use a separate list to avoid the cost of all
# graphics sites on a panel run. Nothing here sets a mode or reads user data.
PANEL_SITES = [
    ("16419-diag_service", "914a104dd3425f01cbca8e83661606d774960c1d68f48b3b7624bf15b5f63fb5", {
        0x1E2F1: "du_prcm", 0xA48C0: "du_activation",
        0x3841C: "du_init", 0x206F0: "du_buttons", 0x20818: "du_subscribe",
        0x2081B: "rc_du_subscribe",
        0xAC80B: "du_mediator_change", 0xAC8E8: "du_mediator_up",
        0xAC967: "du_mediator_up_verbose",
        0xAC980: "du_notify_sub_error", 0xAC9B0: "du_active_sub_error",
        0xAC83C: "du_mediator_down", 0x7605B: "du_mediator_notice",
        0x20060: "du_down", 0x201D0: "du_up",
        0x2015C: "du_forward_down", 0x202CC: "du_forward_up",
        0x200D0: "du_alt_forward_down",
        0xA0562: "du_edge_post", 0x7485F: "du_edge_read",
        0x74680: "du_seek_a", 0x7486E: "du_seek_b",
        0x74841: "du_chord_check", 0x74A85: "du_increment_a", 0x74B2D: "du_increment_b",
        0x75252: "du_timer_arm", 0x752A6: "du_timer_elapsed",
        0x74DB0: "du_release_count", 0x74F99: "du_check_twelve", 0x750CF: "du_check_four",
        0x74F69: "du_dealer_mode", 0x74F39: "du_dealer_service",
        0x75094: "du_factory_mode", 0x7506A: "du_factory_service",
        0x74EE9: "du_request_dealer", 0x7501A: "du_request_factory",
        0xA0670: "du_mode_handler", 0xAD7D0: "du_mode_dispatch",
        0xADA04: "du_request_mode", 0xADA09: "rc_du_request_mode",
    }),
]


def rows(sites=SITES):
    seen = set()
    for name, digest, markers in sites:
        stem = f"{name}-{digest[:10]}"
        data = (CACHE / (stem + ".elf")).read_bytes()
        if sha256(data).hexdigest() != digest or data[:6] != b"\x7fELF\x02\x01":
            raise ValueError(f"unexpected A14 reference for {name}")
        phoff = struct.unpack_from("<Q", data, 32)[0]
        stride, count = struct.unpack_from("<HH", data, 54)
        executable = []
        for i in range(count):
            kind, flags, offset, start, _, size = struct.unpack_from(
                "<IIQQQQ", data, phoff + i * stride)
            if kind == 1 and flags & 1:
                executable.append((start, start + size, offset))
        with (CACHE / (stem + ".asm")).open(encoding="utf-8", errors="replace") as f:
            code = {int(m[1], 16) for line in f if (m := re.match(r"^([a-f0-9]+):", line))}
        for addr, label in markers.items():
            if addr not in code or label in seen or not re.fullmatch(r"[a-z0-9_]+", label):
                raise ValueError(f"check {name} {label} {addr:x}")
            seen.add(label)
            pos, = [offset + addr - start for start, end, offset in executable
                    if start + 7 <= addr and addr + 9 <= end]
            fingerprint = data[pos - 7:pos + 9]
            if len(fingerprint) != 16:
                raise ValueError("incomplete code window")
            octets = ",".join(map(str, fingerprint))
            page = pos - (addr & 127)
            if not any(start <= (addr & ~127) and (addr & ~127) + 128 <= end
                       for start, end, _ in executable):
                raise ValueError(f"code witness outside executable for {label}")
            witness = sha256(data[page:page + 128]).hexdigest()
            result = int(label.startswith("rc_"))
            if label == "rc_du_subscribe":
                if name != "16419-diag_service" or data[pos - 3:pos] != b"\x41\xff\xd6":
                    raise ValueError("expected the panel listener call through r14")
            elif result and data[pos - 5] != 0xe8:
                raise ValueError(f"expected return from a direct Screen call at {label}")
            yield (f'{{.label="{label}", .offset={addr & 4095}, .screen_result={result}, '
                   f'.code={{{octets}}}, .digest="{witness}"}},\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel", action="store_true", help="only the QNX front-panel listener")
    args = parser.parse_args()
    lines = list(rows(PANEL_SITES if args.panel else SITES))
    if (QEMU / "VERSION").read_text().strip() != "11.1.1":
        raise ValueError("expected the paired QEMU headers")
    work = Path(tempfile.mkdtemp(dir=ROOT / "tmp", prefix="qemu-air-path."))
    (work / "air_sites.inc").write_text("".join(lines), encoding="ascii")
    out = work / "libgr86-air-path.so"
    cflags = subprocess.check_output(["pkg-config", "--cflags", "glib-2.0"], text=True).split()
    subprocess.run(["cc", "-O2", "-fPIC", "-shared", "-std=c11", "-Wall", "-Wextra", "-Werror",
                    "-fvisibility=hidden", "-I", QEMU / "include/plugins", "-I", work, *cflags,
                    HERE / "air_path.c", "-o", out], check=True, cwd=work, env=dict(os.environ, TMPDIR=str(work)))
    print(f"AIR_PATH_PLUGIN={out.relative_to(ROOT)} {sha256(out.read_bytes()).hexdigest()} sites={len(lines)}")


if __name__ == "__main__":
    main()
