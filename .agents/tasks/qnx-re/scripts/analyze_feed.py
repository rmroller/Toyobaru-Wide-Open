"""HU -> cluster feed chain: DISPLIB_Met_Send (/dev/MeterCom), MeterService ->
MeterCore message passing, the nav-image socket path, and the per-app map.

Usage: analyze_feed.py <libdispmet.so> <MeterService>
The qnx-extract root, MeterCore, basefs-swfs and headunit-emu/linux-hmi are
located relative to the libdispmet.so path.
"""
import collections
import os
import re
import struct
import sys
import zlib

from elftools.elf.elffile import ELFFile

from analyze_middraw import IMM, fn_body, metercore_map
from qnxelf import QnxElf

LEA_RIP = re.compile(rb"[\x48\x4c]\x8d[\x05\x0d\x15\x1d\x25\x2d\x35\x3d]")
SWF_PKG = re.compile(rb"model\.service\.([a-z_]+)\.([a-z_]+)")
# App -> (MeterService service-container lib, MeterCore MET name pattern, Director SWF service package).
APPS = [
    ("Stock navigation", "libNaviService", r"^(?!.*_(AA|CP)_)(?:.*)(?:NAVIGATION_CONDITION|ROAD_INFO|GUIDANCE|VEHICLE_POSITION|ROUTE_GUIDANCE|NAVI_IMAGE|SPEED_LIMIT|TBT)", "navi"),
    ("Android Auto (nav + audio)", "libAndroidAutoService", r"_AA_|ANDROIDAUTO", "androidauto"),
    ("CarPlay (nav + audio + call)", "libCarPlayService", r"_CP_|CARPLAY", "carplay"),
    ("FM/AM/HD radio", "libUsRadioSvc", r"_AM_|_FM_|USRADIO|STATION_NAME|HD_SETTING|TRAFFIC_INFO|BANKINFO", "usradio"),
    ("SiriusXM", "libSdarsSvc", r"SDARS", "sdars"),
    ("DAB", "libDabSvc", r"_DAB_", "dab"),
    ("DTV", "libDtvSvc", r"_DTV_", "dtv"),
    ("Bluetooth audio", "libBTAudioSvc", r"BTAUDIO", "btaudio"),
    ("iPod", "libIpodSvc", r"IPOD", "ipod"),
    ("USB audio/video", "libSolidMVSvc", r"AUDIO_FILE|VIDEO_FILE|PLAYING_SELECTIONS|_USB_", "solidmv"),
    ("CD/DVD deck", "libDeckSvc", r"_DECK_", "deck"),
    ("AUX", "libExtinSvc", r"_AUX_", "extin"),
    ("Starlink", "libStarlink", r"STARLINK", "starlink_app"),
    ("CarLife", "libCarLifeApi", r"CARLIFE", "carlife"),
    ("WeLink", "libWeLinkApi", r"WELINK", "welink"),
    ("Phone", "libTelephoneService", r"TELEPHONESERVICE", "telephone"),
    ("Voice recognition", "libVoiceRecognition", r"_VR_", "voicerecognition"),
    ("Volume popup", "libVolumeDisp", r"VOLUME_DISPLAY", "voldisp"),
    ("Audio source", "libModeMediatorService", r"MODEMEDIATOR", "mediator"),
    ("Driver attention (DRUF)", "libDruf", r"DRUF", "druf"),
    ("Clock", "libClockSetting", r"DATE_TIME", "clocktime"),
    ("Connection service", "libConnectionService", r"CONNECTION_SERVICE", "connection"),
    ("Layout control", "libLayoutControlService", r"LAYER_CONFIGURATION|LAYOUT", "viewmanager"),
]


def plt_names(qe):
    """PLT stub vaddr -> imported symbol, from `jmp [rip+GOT]` stubs and DT_JMPREL."""
    dyn = {t.entry.d_tag: t.entry.d_val
           for t in next(s for s in qe.elf.iter_segments() if s["p_type"] == "PT_DYNAMIC").iter_tags()}
    names = [n for n, _ in qe.dynsyms()]
    got = {o: names[info >> 32] for o, info, _ in struct.iter_unpack("<QQq", qe.read_va(dyn["DT_JMPREL"], dyn["DT_PLTRELSZ"]))}
    out = {}
    for m in re.finditer(rb"\xff\x25", qe.data[:qe.text["p_filesz"]]):
        va = qe.off_to_vaddr(m.start())
        t = va + 6 + struct.unpack_from("<i", qe.data, m.start() + 2)[0]
        if t in got:
            out[va] = got[t]
    return out


def xrefs(qe, target):
    d, hi = qe.data, qe.text["p_filesz"]
    return [qe.off_to_vaddr(m.start()) for m in LEA_RIP.finditer(d, 0, hi)
            if m.start() + 7 + struct.unpack_from("<i", d, m.start() + 3)[0] == qe.vaddr_to_off(target)]


def find_str(qe, s):
    off = qe.data.find(s.encode() + b"\0")
    return None if off < 0 else qe.off_to_vaddr(off)


def needed(path):
    try:
        with open(path, "rb") as fh:
            if fh.read(4) != b"\x7fELF":
                return None
            fh.seek(0)
            dyn = next((s for s in ELFFile(fh).iter_segments() if s["p_type"] == "PT_DYNAMIC"), None)
            return [t.needed for t in dyn.iter_tags() if t.entry.d_tag == "DT_NEEDED"] if dyn else []
    except Exception as exc:  # carved files can carry truncated headers
        print("  skip %s: %s" % (path, exc))
        return None


def calls_before(body, plt, name, reg):
    """Immediates loaded into `reg` before each call to the named import."""
    hits = []
    for n, i in enumerate(body):
        if i.mnemonic == "call" and plt.get(int(i.op_str, 16) if i.op_str.startswith("0x") else -1) == name:
            imm = next((int(IMM.search(p.op_str)[1], 0) for p in reversed(body[max(0, n - 8):n])
                        if p.mnemonic == "mov" and p.op_str.startswith(reg + ",") and IMM.search(p.op_str)), None)
            hits.append((i.address, imm))
    return hits


def analyze_libdispmet(path):
    qe = QnxElf(path)
    syms = {n: v for n, v in qe.dynsyms() if v}
    plt = plt_names(qe)
    print("== libdispmet.so %s: %d dynamic symbols" % (path, len(syms)))
    for n in ("DISPLIB_Met_Init", "DISPLIB_Met_Send", "DISPLIB_Met_End", "displib_met_open", "C_ConvertSndIdBytePos"):
        print("  %-24s %#x" % (n, syms[n]))
    dev = find_str(qe, "/dev/MeterCom")
    print("  '/dev/MeterCom' at %#x, referenced from %s" % (dev, [hex(x) for x in xrefs(qe, dev)]))
    send = qe.disasm(syms["DISPLIB_Met_Send"], syms["DISPLIB_Met_End"] - syms["DISPLIB_Met_Send"])
    dcmd = calls_before(send, plt, "devctl", "esi")
    size = calls_before(send, plt, "devctl", "ecx")
    id_max = next(int(IMM.search(i.op_str)[1], 0) for i in send if i.mnemonic == "cmp" and i.op_str.startswith("cl,"))
    n_ent = next(int(IMM.search(i.op_str)[1], 0) for i in fn_body(qe, syms["Displib_met_get_ConvertSndIdBytePos_Size"], 0x20)
                 if i.mnemonic == "mov" and i.op_str.startswith("eax,"))
    tab = [struct.unpack("<iHB", qe.read_va(syms["C_ConvertSndIdBytePos"] + 8 * k, 7)) for k in range(n_ent)]
    print("  DISPLIB_Met_Send(int snd_num, const item[snd_num] /*8-byte {u8 id; u8 data; ...}*/, ctx*):")
    print("    id must be <= %#x; looked up in C_ConvertSndIdBytePos (%d x {int id; u16 pos; u8 mask})" % (id_max, n_ent))
    print("    buffer 0xf0: +0x08+pos = data, +0x80+pos = mask (rest of +0x80..0xf0 preset 0xff)")
    print("    devctl(fd, dcmd=%s, buf, size=%s, NULL), 4 tries 20 ms apart" % (
        sorted({hex(v) for _, v in dcmd if v}), sorted({hex(v) for _, v in size if v})))
    print("    id->pos/mask:", " ".join("%d:%#x/%#04x" % t for t in tab))
    return {"symbols": {n: hex(syms[n]) for n in ("DISPLIB_Met_Init", "DISPLIB_Met_Send", "DISPLIB_Met_End")},
            "dcmd": [hex(v) for _, v in dcmd if v], "buffer": 0xf0, "id_max": id_max, "table": tab}


def analyze_meterservice(path):
    qe = QnxElf(path)
    plt = plt_names(qe)
    libs = needed(path)
    print("\n== MeterService %s" % path)
    for s in ("/dev/MeterCom", "meter_msg_passing", "/core_service", "/tmp/naviImage%d.png"):
        va = find_str(qe, s)
        print("  %-22s %s" % (repr(s), "absent" if va is None else "%#x, xrefs %s" % (va, [hex(x) for x in xrefs(qe, va)])))
    img = xrefs(qe, find_str(qe, "/tmp/naviImage%d.png"))[0]
    block = qe.disasm(img - 0x20, 0x120)
    ops = [plt.get(int(i.op_str, 16)) for i in block if i.mnemonic == "call" and i.op_str.startswith("0x")]
    after_memset = next(n for n, i in enumerate(block) if i.mnemonic == "call" and i.op_str.startswith("0x") and plt.get(int(i.op_str, 16)) == "memset")
    met_id = next(int(IMM.search(i.op_str)[1], 0) for i in block[after_memset:] if i.mnemonic == "mov" and i.op_str.startswith("dword ptr [rbp"))
    msg_size = next(int(IMM.search(i.op_str)[1], 0) for i in block if i.mnemonic == "mov" and i.op_str == "edx, 0x3ec")
    print("  SocketTask image block %#x: calls %s; MET message {int32 id=%d; char path[]} size %#x"
          % (img, [o for o in ops if o], met_id, msg_size))
    tmo = xrefs(qe, find_str(qe, "[MsgPassingTask]MsgSend Timeout[%s(%d)]"))[0]
    body = qe.disasm(tmo - 0x80, 0x80)
    send = calls_before(body, plt, "MsgSend", "edx")
    print("  MsgPassingTask MsgSend sites %s (sbytes); MET message copied at +0x18 of that buffer" % [(hex(a), hex(v or 0)) for a, v in send])
    svc = [l for l in libs if l.endswith("svcontainer.so")]
    print("  NEEDED service-container libs (%d): %s" % (len(svc), ", ".join(svc)))
    return {"svc_libs": svc, "navi_image_met_id": met_id, "met_msg_bytes": msg_size, "msgsend": [hex(v or 0) for _, v in send]}


def libdispmet_users(root):
    users = []
    for sub in ("extract-boot", "extract-image3"):
        for d, _, files in os.walk(os.path.join(root, sub, "usr", "bin")):
            for f in files:
                libs = needed(os.path.join(d, f))
                if libs and "libdispmet.so" in libs:
                    users.append("%s/%s" % (sub, f))
    print("\n== /dev/MeterCom users: libdispmet.so is NEEDED by %s" % users)
    return users


def swf_survey(swf_dir):
    print("\n== Director/AIR SWFs %s" % swf_dir)
    pkgs = collections.Counter()
    for f in sorted(os.listdir(swf_dir)):
        with open(os.path.join(swf_dir, f), "rb") as fh:
            raw = fh.read()
        body = raw[8:]
        if raw[:3] == b"CWS":
            try:
                body = zlib.decompressobj().decompress(body)
            except zlib.error as exc:
                print("  %-36s CWS header but body is not zlib (%s); same-size FWS copy is surveyed instead" % (f, exc))
                continue
        hits = collections.Counter(m.group(1).decode() for m in SWF_PKG.finditer(body))
        pkgs.update(hits)
        print("  %-36s %s v%d %8d B, model.service packages %d" % (f, raw[:3].decode(), raw[3], len(raw), len(hits)))
    print("  service packages (refs):", ", ".join("%s(%d)" % kv for kv in sorted(pkgs.items())))
    return pkgs


def linux_hmi_survey(hmi_dir):
    hits = []
    for d, _, files in os.walk(hmi_dir):
        for f in files:
            if f.endswith((".py", ".cpp", ".sh", ".md")):
                text = open(os.path.join(d, f), encoding="utf-8", errors="replace").read()
                found = sorted(set(re.findall(r"service_bus|svcontainer|ServiceContainer|pps_meter|MeterCom|meter_msg_passing", text)))
                if found:
                    hits.append((os.path.relpath(os.path.join(d, f), hmi_dir), found))
    print("\n== headunit-emu/linux-hmi references:")
    for f, found in hits:
        print("  %-32s %s" % (f, found))
    return hits


def main(libdispmet, meterservice):
    root = os.path.abspath(os.path.join(os.path.dirname(libdispmet), "..", "..", ".."))
    repo = os.path.abspath(os.path.join(root, "..", "..", ".."))
    analyze_libdispmet(libdispmet)
    ms = analyze_meterservice(meterservice)
    libdispmet_users(root)
    mc = metercore_map(os.path.join(root, "extract-image3", "usr", "bin", "MeterCore"))
    pkgs = swf_survey(os.path.join(root, "basefs-swfs"))
    linux_hmi_survey(os.path.join(repo, "headunit-emu", "linux-hmi"))
    print("\n== Per-app feed: Director SWF service pkg -> service container -> MeterService lib -> MET id -> /pps/pps_meter")
    for app, lib, pat, pkg in APPS:
        libs = [l for l in ms["svc_libs"] if l.startswith(lib)]
        ids = [(i, v["name"]) for i, v in sorted(mc["met"].items()) if v["name"] and re.search(pat, v["name"])]
        fields = sorted({f for i, _ in ids for f in mc["met"][i]["pps_fields"]} - {"linux_reset_state"})
        refs = sum(n for p, n in pkgs.items() if pkg in p)
        print("  %-28s swf:*%s*(%d) lib:%s MET:%s" % (app, pkg, refs, libs or "-", [i for i, _ in ids]))
        print("  %-28s   pps: %s" % ("", ", ".join(fields) or "-"))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
