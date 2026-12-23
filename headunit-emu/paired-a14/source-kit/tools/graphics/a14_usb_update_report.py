"""Count fixed update events in a stopped paired Linux observer disk.

Run from GR86 with Python 3 on Linux/WSL, passing the log copy as the
sole argument. For the original stopped vdf.img, add --journal-only to
replay the journal on an anonymous memory copy. Never mount the input.
Only aggregate booleans and counts reach stdout. "Official" and "second"
refer to the paired bench's expected first and second drives. A path check
does not identify or authenticate the contents of either volume.
"""
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[2]
DISK_BYTES = 64 * 1024 * 1024
SCENES = (801, 803, 804, 805, 806)
_CAPTURE = re.compile(rb"/[0-9]+/10[0-7]{4}/[0-9]+/[0-9]+/"
                      rb"(gr86-observe\.[0-9]{1,10}\.dlt)/([0-9]{1,10})/")
_VOLUME = re.compile(rb"/media/usb-sd([ab])1-[0-9]{1,10}-[0-9]{1,10}-1\b")
_MANIFEST = re.compile(_VOLUME.pattern + rb"/REPRO_MNG\.csv(?:\]|[\x00\s]|$)")
_ASSY_BYTE = re.compile(rb"TY_PARAM_INDATA_STC ASSY Number\[([0-7])\]\s*:\s*"
                        rb"([a-fA-F0-9]{2})\b")
_ASSY_TEXT = re.compile(rb"(?:Change ASSY Number|assy_no)\s*:\s*\[?([0-9]{10})\b")
_SEEK_ERRNO = re.compile(rb"\berrno[ :=\[]+(?:0x0*16|0*22)\b", re.I)
_SEEK_FAILED = re.compile(rb"\bseek_result\s*:\s*-1\b")
_MIRROR_PLAN = re.compile(rb"\bpart_size=[0-9]+ resume_size=([0-9]+) count=[0-9]+\b")
_SERVICE_ACTIVE = re.compile(rb"\bmvupservice\s*[:= ]+\s*active\b", re.I)
_SCENE = re.compile(rb"DAG_SWU_(80[13456])(?![0-9])")


def _capture_names(listing):
    """Only regular, bounded, numeric PID captures can become debugfs requests."""
    found = {}
    root_seen = False
    total = 0
    for row in listing.splitlines():
        fields = row.split(b"/")
        if len(fields) > 6 and fields[1] == b"2" and fields[5] == b".":
            root_seen = True
        match = _CAPTURE.fullmatch(row)
        if match is None:
            continue
        name, length = match[1].decode("ascii"), int(match[2])
        total += length
        if name in found or total > DISK_BYTES or len(found) >= 128:
            raise ValueError
        found[name] = length
    if not root_seen or not found:
        raise ValueError
    return found


def _child(args, fd, *, replay=False):
    p = subprocess.run(args + [f"/proc/self/fd/{fd}"], pass_fds=(fd,),
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=45)
    if replay:
        # e2fsck bit 0 means successful corrections. All other bits are errors.
        if p.returncode not in (0, 1):
            raise ValueError
    elif p.returncode or any(not line.startswith(b"debugfs ")
                             for line in p.stderr.splitlines() if line.strip()):
        # debugfs can return success even when the requested file was unreadable.
        raise ValueError
    return p.stdout


def _captures(fd):
    listing = _child(["debugfs", "-R", "ls -p /"], fd)
    for name, expected in _capture_names(listing).items():
        data = _child(["debugfs", "-R", "cat /" + name], fd)
        if len(data) != expected:
            raise ValueError
        yield data


def _summarize_capture(raw, counts):
    """Read DLT storage and standard headers, excluding IDs from matching."""
    pos = 0
    byte_index = 0
    any_nonzero = False
    # Never infer an ordering between independent files or across a new request.
    finished = set()
    while pos + 20 <= len(raw) and raw.startswith(b"DLT\x01", pos):
        start = pos + 16
        htyp = raw[start]
        length = int.from_bytes(raw[start + 2:start + 4], "big")
        # DLT v1. Optional ECU, session, timestamp each occupy four bytes.
        header = 4 + 4 * bin(htyp & 0x1C).count("1") + (10 if htyp & 1 else 0)
        if htyp >> 5 != 1 or length < header or start + length > len(raw):
            break
        pos = start + length
        data = raw[start + header:pos]
        counts["dlt_records"] += 1
        if b"DAG_SWU_" in data:
            for scene in set(_SCENE.findall(data)):
                counts["scene_" + scene.decode("ascii")] += 1
                if len(finished) == 2:
                    counts["scene_" + scene.decode("ascii") + "_after_both_markers"] += 1
        lower = data.lower()
        counts["updater_mentions"] += b"soft_vup" in lower
        counts["update_service_active"] += bool(_SERVICE_ACTIVE.search(data))
        counts["diagnostic_view_mentions"] += b"VIEW_MODE_SOFTWARE_UPDATE_DIAG" in data

        if b"/media/usb-" in data:
            for slot in set(_VOLUME.findall(data)):
                role = "official" if slot == b"a" else "second"
                counts[role + "_volume_mentions"] += 1
                counts[role + "_mount_references"] += b"/dev/sd" + slot + b"1" in data
            if b"rpanz_fileope_check_file" in data and b"REPRO_MNG.csv" in data:
                if b"Call before mvup_common_make_path" in data:
                    counts["manifest_path_requests"] += 1
                if b"Call after mvup_common_make_path" in data:
                    for slot in set(_MANIFEST.findall(data)):
                        role = "official" if slot == b"a" else "second"
                        counts[role + "_manifest_checks"] += 1

        if b"rpanz_fileope_read_mnginfo_file" in data:
            counts["manifest_reader"] += 1
            counts["manifest_assembly_lookup"] += b"assy_no:" in data
            counts["assembly_match"] += b"check assy id ok" in data
        if (b"rpanz_fileope_check_media_directory" in data
                and b"MNG.csv file assy id not exist" in data):
            counts["assembly_no_match"] += 1

        if b"mvup_info_manager_renew_assy_no" in data:
            part = _ASSY_BYTE.search(data)
            if part:
                index = int(part[1])
                if index == 0:
                    byte_index, any_nonzero = 0, False
                if byte_index == index:
                    any_nonzero |= part[2] != b"00"
                    byte_index += 1
                    if byte_index == 8:
                        counts["assembly_bytes_nonzero" if any_nonzero
                               else "assembly_bytes_all_zero"] += 1
                        byte_index = 0
                else:
                    byte_index = 0
        if (b"mvup_info_manager_renew_assy_no" in data
                or b"rpanz_fileope_read_mnginfo_file" in data):
            number = _ASSY_TEXT.search(data)
            if number:
                counts["assembly_text_all_zero" if number[1] == b"0" * 10
                       else "assembly_text_nonzero"] += 1

        if b"mvup_control_mirror_write" in data:
            if b"MIRROR_UPDATE_QNX : TRUE" in data or b"MIRROR_UPDATE_Linux : TRUE" in data:
                finished.clear()
            if b"QNX_UPDATE finished." in data:
                finished.add("qnx")
            if b"Linux_UPDATE finished." in data:
                finished.add("linux")
            counts["mirror_worker"] += 1
            counts["mirror_qnx_requested"] += b"MIRROR_UPDATE_QNX : TRUE" in data
            counts["mirror_qnx_finished"] += b"QNX_UPDATE finished." in data
            counts["mirror_linux_requested"] += b"MIRROR_UPDATE_Linux : TRUE" in data
            counts["mirror_linux_finished"] += b"Linux_UPDATE finished." in data
            if b"mvup_control_mirror_write|9205|" in data and re.search(rb"\bret:\s*3\b", data):
                counts["mirror_return_3"] += 1
            plan = _MIRROR_PLAN.search(data)
            if plan:
                counts["mirror_copy_plans"] += 1
                counts["mirror_resume_nonzero"] += bool(plan[1].strip(b"0"))
            if _SEEK_FAILED.search(data):
                counts["mirror_seek_failed"] += 1
                counts["mirror_seek_failed_8858"] += bool(re.search(rb"\b8858\b", data))
        if b"Rpfaw_posix_lseek" in data and _SEEK_ERRNO.search(data):
            counts["seek_errno_22"] += 1
        if b"Mvup_tcpcom_request_config_switch|365|" in data and b"error status" in data:
            counts["mirror_switch_status_error"] += 1
        if b"mvup_mirror_thread_main|9720|" in data:
            counts["mirror_worker_false"] += bool(re.search(rb"\bu1_mirror_ret:\s*0\b", data))
            counts["mirror_worker_true"] += bool(re.search(rb"\bu1_mirror_ret:\s*1\b", data))
    counts["incomplete_captures"] += pos != len(raw)


def summarize(captures):
    """Each marker counts matching records, not distinct user actions."""
    keys = ("dlt_records incomplete_captures updater_mentions update_service_active "
            "diagnostic_view_mentions official_volume_mentions second_volume_mentions "
            "official_mount_references second_mount_references manifest_path_requests "
            "official_manifest_checks second_manifest_checks manifest_reader manifest_assembly_lookup "
            "assembly_match assembly_no_match assembly_bytes_all_zero assembly_bytes_nonzero "
            "assembly_text_all_zero assembly_text_nonzero mirror_worker mirror_linux_requested "
            "mirror_linux_finished mirror_qnx_requested mirror_qnx_finished mirror_return_3 "
            "mirror_copy_plans mirror_resume_nonzero mirror_switch_status_error "
            "mirror_worker_false mirror_worker_true "
            "mirror_seek_failed mirror_seek_failed_8858 seek_errno_22")
    counts = dict.fromkeys(keys.split(), 0)
    counts.update({f"scene_{n}": 0 for n in SCENES})
    counts.update({f"scene_{n}_after_both_markers": 0 for n in SCENES})
    counts["captures"] = 0
    for raw in captures:
        counts["captures"] += 1
        _summarize_capture(raw, counts)
    zero = bool(counts["assembly_bytes_all_zero"] or counts["assembly_text_all_zero"])
    nonzero = bool(counts["assembly_bytes_nonzero"] or counts["assembly_text_nonzero"])
    first, second = counts["official_manifest_checks"], counts["second_manifest_checks"]
    flags = {
        "capture_incomplete": bool(counts["incomplete_captures"]),
        "volume_roles_assumed_from_bench_order": True,
        "official_volume_checked": bool(first),
        "second_volume_checked": bool(second),
        "both_volumes_checked": bool(first and second),
        "manifest_detected": bool(counts["manifest_assembly_lookup"] or counts["assembly_match"]
                                  or counts["assembly_no_match"]),
        "assembly_missing": not (zero or nonzero),
        "assembly_all_zero": zero and not nonzero,
        "assembly_nonzero": nonzero,
        "assembly_mixed_observations": zero and nonzero,
        "assembly_unmatched": bool(counts["assembly_no_match"]),
        "mirror_failure_seen": bool(counts["mirror_seek_failed"] or counts["mirror_return_3"]
                                    or counts["mirror_switch_status_error"] or counts["mirror_worker_false"]),
        "both_mirror_finish_markers_seen": bool(counts["mirror_linux_finished"] and
                                                counts["mirror_qnx_finished"]),
        "mirror_progress_seen": bool(counts["mirror_resume_nonzero"] or counts["mirror_linux_finished"]),
    }
    return {"ok": bool(counts["dlt_records"]), "counts": counts, "flags": flags}


def inspect_disk(image, journal_only=False):
    path = Path(image)
    if (path.is_symlink() or path.parent.is_symlink()
            or path.resolve(strict=True).parent.parent != ROOT / "tmp"
            or not re.fullmatch(r"stock-linux-pair\.[a-zA-Z0-9_]{8}", path.parent.name)
            or path.name not in ("usb-log-copy.img", "vdf.img")
            or (path.name == "vdf.img" and not journal_only)):
        raise ValueError
    mode = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
    with os.fdopen(os.open(path, mode), "rb") as src:
        info = os.fstat(src.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size != DISK_BYTES:
            raise ValueError
        if journal_only:
            with os.fdopen(os.memfd_create("stopped-log-copy"), "w+b") as ram:
                for _ in range(DISK_BYTES // (1024 * 1024)):
                    block = src.read(1024 * 1024)
                    if len(block) != 1024 * 1024:
                        raise ValueError
                    ram.write(block)
                ram.flush()
                _child(["e2fsck", "-p", "-E", "journal_only"], ram.fileno(), replay=True)
                result = summarize(_captures(ram.fileno()))
        else:
            result = summarize(_captures(src.fileno()))
        after = os.fstat(src.fileno())
        if (after.st_size, after.st_mtime_ns) != (info.st_size, info.st_mtime_ns):
            raise ValueError
    result["flags"]["journal_replayed_in_memory"] = journal_only
    return result


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    journal_only = "--journal-only" in args
    if journal_only:
        args.remove("--journal-only")
    try:
        if len(args) != 1 or sys.platform != "linux":
            raise ValueError
        result = inspect_disk(args[0], journal_only)
    except (OSError, ValueError, AttributeError, RuntimeError, subprocess.SubprocessError):
        # Never include a command, input path, device name or debugfs error text.
        result = {"ok": False, "flags": {"input_or_read_error": True}}
    print(json.dumps(result, sort_keys=True))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
