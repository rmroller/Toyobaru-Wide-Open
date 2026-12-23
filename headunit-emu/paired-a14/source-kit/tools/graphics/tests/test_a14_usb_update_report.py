"""Synthetic, in-memory fixtures for the stopped-run USB update summary."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import a14_usb_update_report as report


def record(payload, optional=b""):
    header = b"\x3d\0" if optional else b"\x20\0"
    length = len(payload) + 4 + len(optional)
    return b"DLT\x01" + b"\0" * 12 + header + length.to_bytes(2, "big") + optional + payload


class UsbReportTests(unittest.TestCase):
    def test_two_drives_and_missing_assembly_match(self):
        request = (b"rpanz_fileope_check_file Call after mvup_common_make_path()|"
                   b"make_path:[/media/usb-sd%s1-123-4-1/REPRO_MNG.csv]")
        raw = record(request % b"a") + record(request % b"b")
        raw += record(b"rpanz_fileope_read_mnginfo_file assy_no: 0000000000, assy_len:10")
        raw += record(b"rpanz_fileope_check_media_directory MNG.csv file assy id not exist")
        raw += record(b"MVUPService: active DAG_SWU_806 private-marker")
        out = report.summarize([raw])
        self.assertTrue(out["ok"])
        for key in ("both_volumes_checked", "manifest_detected", "assembly_all_zero",
                    "assembly_unmatched"):
            self.assertTrue(out["flags"][key])
        self.assertEqual(out["counts"]["update_service_active"], 1)
        self.assertEqual(out["counts"]["scene_806"], 1)
        self.assertNotIn("private-marker", json.dumps(out))
        self.assertNotIn("/media", json.dumps(out))
        self.assertTrue(all(type(x) is int for x in out["counts"].values()))
        self.assertTrue(all(type(x) is bool for x in out["flags"].values()))

    def test_check_alone_and_nonzero_text_never_print_content(self):
        raw = record(b"rpanz_fileope_check_file Call after mvup_common_make_path() "
                     b"/media/usb-sdb1-2-3-1/REPRO_MNG.csv]")
        raw += record(b"mvup_info_manager_renew_assy_no Change ASSY Number : 0123456789")
        raw += record(b"MVUPService not active DAG_SWU_802 DAG_SWU_8018")
        out = report.summarize([raw])
        self.assertTrue(out["flags"]["second_volume_checked"])
        self.assertFalse(out["flags"]["manifest_detected"])
        self.assertFalse(out["flags"]["both_volumes_checked"])
        self.assertTrue(out["flags"]["assembly_nonzero"])
        self.assertNotIn("0123456789", json.dumps(out))
        self.assertEqual(out["counts"]["update_service_active"], 0)
        self.assertEqual(out["counts"]["scene_801"], 0)
        self.assertNotIn("scene_802", out["counts"])

    def test_indata_groups_must_be_complete_in_one_capture(self):
        seq = [record(b"mvup_info_manager_renew_assy_no TY_PARAM_INDATA_STC ASSY Number[%d] : 00" % n)
               for n in range(8)]
        self.assertTrue(report.summarize(seq)["flags"]["assembly_missing"])
        self.assertTrue(report.summarize([b"".join(seq)])["flags"]["assembly_all_zero"])
        seq[4] = seq[4][:-2] + b"ff"
        self.assertTrue(report.summarize([b"".join(seq)])["flags"]["assembly_nonzero"])

    def test_failure_is_distinct_from_progress(self):
        raw = record(b"Rpfaw_posix_lseek errno:[0x00000016]")
        raw += record(b"mvup_control_mirror_write 8858 seek_result:-1")
        raw += record(b"mvup_control_mirror_write part_size=400 resume_size=0 count=4")
        raw += record(b"unrelated errno:22 8858 seek_result:-1")
        out = report.summarize([raw])
        self.assertEqual(out["counts"]["seek_errno_22"], 1)
        self.assertEqual(out["counts"]["mirror_seek_failed_8858"], 1)
        self.assertFalse(out["flags"]["mirror_progress_seen"])
        resumed = report.summarize([raw.replace(b"resume_size=0", b"resume_size=2")])
        self.assertTrue(resumed["flags"]["mirror_progress_seen"])

    def test_copy_markers_can_precede_a_failed_configuration_switch(self):
        data = record(b"mvup_control_mirror_write QNX_UPDATE finished.")
        data += record(b"mvup_control_mirror_write Linux_UPDATE finished.")
        data += record(b"Mvup_tcpcom_request_config_switch|365|error status")
        data += record(b"mvup_control_mirror_write|9205|ret:3")
        data += record(b"mvup_mirror_thread_main|9720|u1_mirror_ret:0")
        data += record(b"unrelated|9720|u1_mirror_ret:1")
        result = report.summarize([data])
        self.assertTrue(result["flags"]["both_mirror_finish_markers_seen"])
        self.assertTrue(result["flags"]["mirror_failure_seen"])
        self.assertEqual(result["counts"]["mirror_switch_status_error"], 1)
        self.assertEqual(result["counts"]["mirror_worker_false"], 1)
        self.assertEqual(result["counts"]["mirror_worker_true"], 0)

    def test_scene_order_is_local_to_one_capture_and_one_mirror_request(self):
        qnx = record(b"mvup_control_mirror_write QNX_UPDATE finished.")
        linux = record(b"mvup_control_mirror_write Linux_UPDATE finished.")
        new = record(b"mvup_control_mirror_write MIRROR_UPDATE_QNX : TRUE")
        first = record(b"DAG_SWU_806")
        after = record(b"DAG_SWU_801")
        counts = report.summarize([first + qnx + first + linux + after + new + first])["counts"]
        self.assertEqual(counts["scene_806"], 3)
        self.assertEqual(counts["scene_806_after_both_markers"], 0)
        self.assertEqual(counts["scene_801_after_both_markers"], 1)
        for split in ([qnx, linux + after], [qnx + linux, after], [qnx + qnx + after]):
            counts = report.summarize(split)["counts"]
            self.assertEqual(counts["scene_801_after_both_markers"], 0)

    def test_headers_and_truncated_frames_cannot_supply_results(self):
        extended = b"DAG_SWU_805".ljust(22, b"\0")
        raw = record(b"DAG_SWU_801", extended) + record(b"DAG_SWU_804 trailing")[:-2]
        out = report.summarize([raw])
        self.assertTrue(out["flags"]["capture_incomplete"])
        self.assertEqual(out["counts"]["scene_801"], 1)
        self.assertEqual(out["counts"]["scene_805"], 0)
        self.assertEqual(out["counts"]["scene_804"], 0)
        self.assertFalse(report.summarize([b"DAG_SWU_801"])["ok"])

    def test_only_numeric_regular_files_can_be_read(self):
        root = b"/2/040755/0/0/.//\n"
        valid = b"/3/100600/0/0/gr86-observe.123.dlt/25/\n"
        listing = root + valid + valid.replace(b"100600", b"120777")
        listing += valid.replace(b"123", b"abc") + valid.replace(b"123", b"123; ls")
        self.assertEqual(report._capture_names(listing), {"gr86-observe.123.dlt": 25})
        with self.assertRaises(ValueError):
            report._capture_names(root + valid + valid)

    def test_cli_discloses_no_exception_or_argument_text(self):
        out, err = StringIO(), StringIO()
        with patch.object(report.sys, "platform", "linux"), patch.object(
                report, "inspect_disk", side_effect=OSError("private-message")
        ), redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(report.main(["some/private-path"]), 1)
        self.assertFalse(json.loads(out.getvalue())["ok"])
        self.assertNotIn("private", out.getvalue() + err.getvalue())


if __name__ == "__main__":
    unittest.main()
