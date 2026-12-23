"""Synthetic, memory-only projection report fixtures."""

from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
import json
from pathlib import Path
import stat
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import a14_projection_report as report


def sample(lines="", *, check=None, counts=None, shutdown=None, peer=None, phone_link=None):
    uart_peer = None if peer is None else BytesIO(peer.encode())
    return report.summarize(check or {}, counts or {}, shutdown or {}, BytesIO(lines.encode()),
                            uart_peer, phone_link=phone_link)


def phone(t, accepted, v4=1):
    return (f"GR86_PHONE_SERVICES t={t} hydra=1 ptap=1 aaam_listen=1 control_listen=1 "
            f"control_accepted={accepted} tcp7000_v4={v4} tcp7000_v6=0 owner=unknown client=unknown\r\n")


def surface(ms, frames=0, *, present=1, created=1, visible=-1, stats=1, draw=0, errors=0):
    return (f"GR86_IVI_SURFACE ms={ms} id=5633 present={present} created={created} destroyed=0 "
            f"width=800 height=480 visible={visible} stats={stats} frames={frames} draw={draw} errors={errors}\n")


USB = ("GR86_USB_SUMMARY uptime=30 sysok=1 mountsok=1 interfaces=2 disks=2 partitions=2 "
       "mounted=2 readonly=2 visible=2 source=1 sink=1 distinct=1\n")


class ReportTests(unittest.TestCase):
    def test_optional_paired_progress_uses_bounded_local_json(self):
        snapshot = dict(attempt=1, last="worker_done", elapsed_ms=1200, first_stop="ap_start",
                        result="unconfirmed", observations_ms={"phone_accepted": 800, "worker_done": 1200})
        raw = json.dumps(snapshot).encode("ascii")

        def view(payload):
            def local(path, *, directory=False):
                if directory or (path.name == "paired-progress.json" and payload is not None):
                    return path
                raise FileNotFoundError

            with patch.object(report, "_local", local), patch.object(Path, "glob", return_value=[]), \
                    patch.object(Path, "open", return_value=BytesIO(payload or b"")):
                return report.report("test_001")

        self.assertEqual(view(raw)["paired_progress"], snapshot)
        for invalid in (None, b"{", b"[]", raw.ljust(16385),
                        json.dumps(dict(snapshot, private="synthetic-extra")).encode()):
            result = view(invalid)
            self.assertNotIn("paired_progress", result)
            self.assertNotIn("synthetic-extra", json.dumps(result))

    def test_paired_progress_rejects_unknown_fields_labels_and_types(self):
        boot = dict(attempt=0, last="boot", elapsed_ms=0, first_stop=None,
                    result=None, observations_ms={"boot": 0})
        stopped = dict(boot, attempt=65535, first_stop="ap_start", last="ap_start",
                       result="timeout_unknown", observations_ms={})
        for snapshot in (boot, stopped):
            self.assertEqual(report._paired_progress(snapshot), snapshot)
        for key in boot:
            self.assertIsNone(report._paired_progress({k: v for k, v in boot.items() if k != key}))
        for key, values in (
                ("attempt", (True, -1, 65536, 1.0)),
                ("elapsed_ms", (False, -1, 2**32, "0")),
                ("last", (None, [], "synthetic-extra")),
                ("first_stop", (None, False, [], "synthetic-extra")),
                ("result", (None, True, {}, "synthetic-extra")),
                ("observations_ms", ([], None, {"boot": False}, {"boot": -1}, {"boot": 1},
                                     {"boot": {"private": 0}}, {"synthetic-extra": 0}))):
            for value in values:
                with self.subTest(key=key, value=value):
                    self.assertIsNone(report._paired_progress(dict(stopped, **{key: value})))

    def test_cooperation_is_an_independent_complete_armed_sample(self):
        ready = "GR86_SDP_OBSERVER state=ready\n"
        row = ("GR86_COOP_COUNTS t=91 iap_submit=0 iap_indication=0 tel_update=1 coop_activate=2 "
               "coop_reply=0 apple_check=2 iap_control=0 coop_request=1 iap_plan=0 iap_request=0\n")
        counts = sample(ready + row)["cooperation_counters"]
        self.assertEqual((counts["t"], counts["apple_check"], counts["iap_submit"]), (91, 2, 0))
        for data in (row, ready + row[:-1], ready + row + "GR86_SDP_OBSERVER state=unknown\n",
                     ready + row.replace("tel_update=1", "tel_update=err")):
            self.assertTrue(all(x is None for x in sample(data)["cooperation_counters"].values()))

    def test_qnx_boot_uses_one_real_child_only(self):
        folder = Path("paired-run")
        peer = folder / "qnx-stockpair-vmvga.abcdefgh"
        fixed = (b"GR86_TRACE_CANMID ms=36779 event=ioc_resolve attempt=1 "
                 b"status=route_unavailable elapsed_us=2000\r\n"
                 b"GR86_TRACE_STC ms=43084 event=can_mask sign=1 error=22\r\n"
                 b"GR86_TRACE_PATH t=64 errno=0 /dev/shmem/slm_complete\r\n")
        with patch.object(Path, "glob", return_value=[peer, folder / "qnx-stockpair-vmvga.bad"]), \
                patch.object(report, "_local", return_value=peer) as checked, \
                patch.object(report, "_optional_stream", return_value=BytesIO(fixed)) as stream:
            boot = report._qnx_boot(folder)
            checked.assert_called_once_with(peer, directory=True)
            stream.assert_called_once_with(peer / "serial.log")
            self.assertEqual(boot["ioc_resolve"], "route_unavailable")
            self.assertEqual(boot["can_mask_error"], 22)
            self.assertIs(boot["slm_complete_seen"], True)
            self.assertIsNone(boot["loop_enter"])
        for matches in ([], [peer, folder / "qnx-stockpair-vmvga.ijklmno_"]):
            with patch.object(Path, "glob", return_value=matches), \
                    patch.object(report, "_optional_stream") as stream:
                self.assertIsNone(report._qnx_boot(folder))
                stream.assert_not_called()
        with patch.object(Path, "glob", return_value=[peer]), \
                patch.object(report, "_local", side_effect=ValueError), \
                patch.object(report, "_optional_stream") as stream:
            with self.assertRaises(ValueError):
                report._qnx_boot(folder)
            stream.assert_not_called()

    def test_sdp_counts_require_complete_named_observer_sample(self):
        armed = "GR86_SDP_OBSERVER state=ready\n"
        record = ("GR86_SDP_COUNTS t=61 start=1 incoming=1 allowed=0 server=0 server_cfm=0 "
                  "gap=1 request=1 config_in=2 config_cfm=2 configured=1 confirm=2 opened=1 "
                  "failed=0 notify=1 search=0 attributes=1 dispatch=1 build=1 submit=1 written=1 close=0\n")
        result = sample(armed + record)["sdp_counters"]
        self.assertIsNone(result["sample"]["hci_done"])
        tx = (" response=1 auto_reply=1 conn_reply=1 result_ok=1 result_no=0 config_out=1 "
              "signals=4 queued=4 credit_check=2 shim_tx=2 hci_tx=2 hci_done=2 chan_done=2 reserve=0 header=2")
        full = sample(armed + record.rstrip() + tx + "\n")["sdp_counters"]
        self.assertEqual(full["sample"]["hci_done"], 2)
        self.assertIsNone(sample(armed + record.rstrip() + " response=1\n")["sdp_counters"]["sample"])
        self.assertEqual((result["state"], result["sample"]["configured"], result["sample"]["notify"]),
                         ("ready", 1, 1))
        for lines in (record, armed + record[:-1], armed + record.replace("t=61", "t=-1"),
                      armed + record.replace("opened=1", "opened=unknown"),
                      armed + record + "GR86_SDP_OBSERVER state=inactive\n",
                      armed + record.replace("submit=1", "submit=1 extra=0")):
            self.assertIsNone(sample(lines)["sdp_counters"]["sample"])

    def test_player_presence_and_counts_leave_registration_unknown(self):
        record = ("GR86_PLAYER_STATUS t=31 broker_running=1 player_running=1 usb_root=1 "
                  "broker_listen=1 broker_accepted=2 player_seqpacket=1 over_listen=0 player_registered=unknown\n")
        self.assertEqual(sample(record)["player_status"], dict(
            t=31, broker_running=1, player_running=1, usb_root=1, broker_listen=1,
            broker_accepted=2, player_seqpacket=1, over_listen=0, player_registered=None))
        for invalid in ("", record.replace("usb_root=1", "usb_root=2"),
                        record.replace("registered=unknown", "registered=1"), record[:-1],
                        record.replace("player_seqpacket=1", "player_seqpacket=untrusted")):
            self.assertEqual(sample(invalid)["player_status"], {"player_registered": None})
        partial = record.replace("t=31", "t=61").replace("=1 ", "=unknown ")
        latest = sample(record + partial)["player_status"]
        self.assertEqual(latest["t"], 61)
        self.assertIsNone(latest["player_running"])
        self.assertIsNone(latest["player_seqpacket"])
        self.assertIsNone(latest["player_registered"])

    def test_paired_dlc_events_are_independent_of_serial_and_virtual_link_success(self):
        for terminal in ("iap_link_ack", "iap_phone_unknown", "iap_phone_first_request"):
            marks = ["iap_rfcomm", "iap_detect", terminal]
            raw = "".join(f"GR86_BENCH {e}=1\n" for e in marks)
            raw += "GR86_BENCH iap_phone_first_request=1 extra=untrusted_fixture\n"
            result = report.summarize({}, {}, {}, BytesIO(), bench_host=BytesIO(raw.encode()))
            bench = result["virtual_host_events"]
            self.assertIs(bench[terminal], True)
            self.assertIs(bench["iap_phone_first_request"],
                          True if terminal == "iap_phone_first_request" else None)
            self.assertIsNone(result["phone_link"]["paired_first_request"])
            self.assertNotIn("untrusted_fixture", str(result))

    def test_virtual_capabilities_need_a_complete_unambiguous_local_observation(self):
        def result(markers):
            raw = "".join(f"GR86_BENCH iap_{m}=1\n" for m in markers)
            return report.summarize({}, {}, {}, BytesIO(),
                                    bench_host=BytesIO(raw.encode()))["virtual_advertisement"]
        stock = ["link_ack", "cap_request", "cap_bluetooth_yes", "cap_wireless_no",
                 "cap_wifi_send_no", "cap_wifi_request_no", "cap_updates_no", "cap_complete"]
        self.assertEqual(result(stock), dict(bluetooth=True, wireless=False, wifi_send=False,
                                              wifi_request=False, updates=False))
        for markers in ([], stock[:-1], stock[1:], stock + ["phone_attempt"],
                        stock + ["cap_wireless_yes"], stock[:3] + stock[4:]):
            self.assertTrue(all(v is None for v in result(markers).values()))

    def test_iap_library_entries_are_typed_and_independent_of_phone_and_projection(self):
        arm = "GR86_SDP_OBSERVER state=ready\n"
        row = ("GR86_IAP_PATH t=91 scope=library_global discovery=1 transport=2 bt_init=1 "
               "detect=3 usb_host=0 usb_device=0 over_carplay=unknown session_start=0\n")
        observed = sample(arm + row)
        self.assertEqual(observed["iap_library_entries"], dict(t=91, discovery=1, transport=2,
            bt_init=1, detect=3, usb_host=0, usb_device=0, over_carplay=None, session_start=0))
        self.assertIsNone(observed["virtual_host_events"]["iap_link_ack"])
        self.assertIsNone(observed["player_status"]["player_registered"])
        for data in (row, arm + row[:-1], arm + row + arm, arm + row.replace("library_global", "pid"),
                     arm + row.replace("=3 ", "=-1 "), arm + row.replace("=0\n", "=0 untrusted=1\n")):
            self.assertTrue(all(v is None for v in sample(data)["iap_library_entries"].values()))

    def test_broker_observation_requires_a_client_and_a_list_before_the_route(self):
        def trace(*states):
            lines = "".join(f"GR86_IAP_CLIENT t={n} state={s}\n" for n, s in enumerate(states))
            return sample(lines)

        evidence = trace("ready", "list", "bluetooth", "cleared", "closed")
        self.assertEqual(evidence["iap_client"], dict(ready_s=0, first_list_s=1, first_bluetooth_s=2,
            cleared_s=3, closed_s=4, last_state="closed", last_s=4, error=None))
        self.assertIsNone(evidence["player_status"]["player_registered"])
        self.assertIsNone(evidence["virtual_host_events"]["iap_phone_first_request"])
        for events in (("list", "bluetooth"), ("ready", "bluetooth"),
                       ("ready", "list", "closed", "bluetooth"),
                       ("ready", "list", "stream_unknown", "bluetooth"),
                       ("ready", "list", "bluetooth extra=untrusted_fixture")):
            self.assertIsNone(trace(*events)["iap_client"]["first_bluetooth_s"])

    def test_iap_route_keeps_serial_order_and_repeated_states(self):
        states = "ready attached offered submitted matched withdrawn lost late ignored unknown".split()
        lines = "".join(f"GR86_IAP_ROUTE t={i // 2} state={state}\r\n"
                        for i, state in enumerate(states))
        client = "GR86_IAP_CLIENT t=0 state=ready\nGR86_IAP_CLIENT t=1 state=list\n"
        result = sample(lines + client + "GR86_IAP_ROUTE t=8 state=offered\n")
        route = result["iap_route"]
        self.assertEqual(set(route), set(states))
        for i, state in enumerate(states):
            repeat = state == "offered"
            self.assertEqual(route[state], dict(
                count=2 if repeat else 1, first_s=i // 2, first_order=i + 1,
                last_s=8 if repeat else i // 2, last_order=11 if repeat else i + 1))
        self.assertEqual(result["iap_client"], sample(client)["iap_client"])

    def test_selected_wifi_events_are_separate_from_route_and_media_evidence(self):
        lines = ("GR86_IAP_ROUTE t=11 state=matched\n"
                 "GR86_IAP_PROJECTION t=11 state=listening\r\n"
                 "GR86_IAP_PROJECTION t=12 state=requested\n"
                 "GR86_IAP_PROJECTION t=12 state=queued PRIVATE\n"
                 "GR86_IAP_PROJECTION t=13 state=withdrawn\n"
                 "GR86_IAP_ROUTE t=13 state=withdrawn\n"
                 "GR86_IAP_PROJECTION t=35 state=listening\n"
                 "GR86_IAP_PROJECTION t=36 state=queued")
        data = sample(lines)
        events = data["iap_projection"]
        self.assertIsNone(events["queued"])
        self.assertEqual(events["listening"], dict(count=2, first_s=11, first_order=1,
                                                   last_s=35, last_order=4))
        self.assertEqual(events["withdrawn"]["last_order"], 3)
        self.assertEqual(data["iap_route"]["withdrawn"]["last_order"], 2)
        self.assertNotIn("PRIVATE", str(data))

    def test_iap_route_never_backfills_or_crosses_sources(self):
        empty = sample()
        self.assertTrue(all(value is None for value in empty["iap_route"].values()))
        row = "GR86_IAP_ROUTE t=0 state=matched\n"
        result = sample(row)
        self.assertEqual(result["iap_route"].pop("matched"),
                         dict(count=1, first_s=0, last_s=0, first_order=1, last_order=1))
        self.assertTrue(all(value is None for value in result.pop("iap_route").values()))
        empty.pop("iap_route")
        self.assertEqual(result, empty)
        other = report.summarize({}, {}, {}, BytesIO(), BytesIO(row.encode()), BytesIO(row.encode()))
        self.assertTrue(all(value is None for value in other["iap_route"].values()))

    def test_iap_route_rejects_partial_and_unrecognized_markers(self):
        row = "GR86_IAP_ROUTE t=12 state=attached"
        bad = [row + " untrusted_fixture=1", row + " ", row.replace("attached", "untrusted_fixture"),
               row.replace("attached", "Attached"), row.replace("12", "-1"), row.replace("12", "+1"),
               row.replace("12", "12345678901"), row.replace("12", "１"), "x" * 1024 + row,
               "GR86_IAP_ROUTE state=attached t=12", row.replace(" t=", "  t=")]
        self.assertEqual(sample("\n".join([*bad, row])), sample())

    def test_phone_link_success_is_specific_to_the_confirmed_scope(self):
        for scope, state, line in (("local", "link_ack", 2), ("paired", "first_request", 3)):
            marker = f"GR86_PHONE_LINK scope={scope} state={state} line={line}\r\n"
            host = dict(scope=scope, state=state, connected=True, other="synthetic-extra")
            result = sample(marker, phone_link=host)
            self.assertEqual(result["phone_link"], dict(
                host_scope=scope, guest_scope=scope, host=state, guest=state, line=line,
                local_link_ack=True if scope == "local" else None,
                paired_first_request=True if scope == "paired" else None))
            self.assertEqual(result["diagnostic_serial"], sample()["diagnostic_serial"])
            self.assertIsNone(result["virtual_host_events"]["authenticated"])
            self.assertNotIn("synthetic-extra", json.dumps(result))

    def test_phone_link_requires_matching_evidence_from_both_endpoints(self):
        local = "GR86_PHONE_LINK scope=local state=link_ack line=2\n"
        paired = "GR86_PHONE_LINK scope=paired state=first_request line=3\n"
        host = dict(scope="paired", state="first_request", connected=True)
        for marker, check in (
                (local, host), (paired, dict(scope="local", state="link_ack", connected=True)),
                (local + paired, host), (paired + local + paired, host),
                (paired, dict(scope="paired", connected=True)),
                (paired, dict(host, state="unknown")), (paired, dict(host, state="link_ack")),
                (paired, dict(host, connected=1)), (paired, dict(host, connected=False)),
                (paired.replace("first_request", "timeout"), host),
                (paired.replace("first_request", "request"), host),
                ("GR86_PHONE_PORT state=confirmed line=2\n", host)):
            result = sample(marker, phone_link=check)["phone_link"]
            self.assertIsNone(result["local_link_ack"])
            self.assertIsNone(result["paired_first_request"])
        timeout = sample("GR86_PHONE_LINK scope=local state=timeout line=unknown\n")["phone_link"]
        self.assertEqual(timeout["guest"], "timeout")
        self.assertIsNone(timeout["line"])

    def test_phone_link_rejects_unvalidated_states_and_incomplete_markers(self):
        marker = "GR86_PHONE_LINK scope=local state=link_ack line=2\n"
        for bad in (marker.rstrip(), "prefix " + marker, marker.rstrip() + " other=extra\n",
                    marker.replace("line=2", "line=1"), marker.replace("line=2", "line=unknown"),
                    marker.replace("local", "other"), marker.replace("local", "paired"),
                    marker.replace("link_ack", "request"), marker.replace("link_ack", "first_request"),
                    marker.replace("link_ack", "synthetic-extra")):
            self.assertEqual(sample(bad), sample())
        for scope, state in (("synthetic-extra", "link_ack"), ("local", "synthetic-extra"),
                             ("local", ["link_ack"]), (["local"], "link_ack")):
            host = dict(connected=True, scope=scope, state=state)
            result = sample(marker, phone_link=host)["phone_link"]
            self.assertIsNone(result["host"])
            self.assertIsNone(result["local_link_ack"])
            self.assertNotIn("synthetic-extra", json.dumps(result))

    def test_phone_link_files_are_optional_and_json_is_bounded(self):
        files = {}

        def local(path, *, directory=False):
            if not directory and path.name not in files:
                raise FileNotFoundError
            return path

        def view():
            with patch.object(report, "_local", local), patch.object(
                    Path, "open", autospec=True, side_effect=lambda path, mode: BytesIO(files[path.name])):
                return report.report("test_001")["phone_link"]

        self.assertTrue(all(value is None for value in view().values()))
        host = b'{"scope":"paired","state":"first_request","connected":true}'
        files["phone-link-check.json"] = host
        self.assertIsNone(view()["paired_first_request"])
        files["linux-serial.log"] = b"GR86_PHONE_LINK scope=paired state=first_request line=2\n"
        self.assertIs(view()["paired_first_request"], True)
        del files["phone-link-check.json"]
        guest_only = view()
        self.assertEqual(guest_only["guest"], "first_request")
        self.assertIsNone(guest_only["paired_first_request"])
        for bad in (b"{", b"[]", host.ljust(16385)):
            files["phone-link-check.json"] = bad
            self.assertEqual(view(), guest_only)

    def test_private_port_and_interface_are_separate_from_phone_status(self):
        result = sample("GR86_PHONE_PORT state=confirmed line=2\r\n"
                        "GR86_RECEIVER_IFACE t=60 ifindex=3\n"
                        "GR86_PHONE_PORT state=confirmed line=1\n"
                        "GR86_PHONE_PORT state=unexpected line=3 extra=data\n")
        self.assertEqual(result["diagnostic_serial"], {"guest": "confirmed", "line": 2})
        self.assertEqual(result["receiver_interface"], {"last_s": 60, "ifindex": 3})
        self.assertIsNone(sample("GR86_PHONE_PORT state=confirmed line=unknown\n")["diagnostic_serial"]["guest"])

    def test_acl_delivery_is_independent_of_event_sampling(self):
        row = ("GR86_ACL_FLOW acl_incoming=3 acl_written=3 acl_ack=2 completed_incoming=3 "
               "completed_written=2 completed_ack=2 pending=acl depth=1\n")
        def view(text):
            return sample(peer=text)["bluetooth"]["acl_flow"]
        self.assertEqual(view(row), dict(acl_incoming=3, acl_written=3, acl_ack=2,
                                         completed_incoming=3, completed_written=2,
                                         completed_ack=2, pending="acl", depth=1))
        retry = row.replace("completed_written=2", "completed_written=4")
        self.assertEqual(view(retry)["completed_written"], 4)
        self.assertEqual(view(retry)["completed_ack"], 2)
        for invalid in ("", row[:-1], row.replace("pending=acl", "pending=unknown"),
                        row.replace("acl_ack=2", "acl_ack=4"),
                        row.replace("completed_written=2", "completed_written=1"),
                        row.replace("depth=1", "depth=33"), row.replace("3 ", f"{2**64} ")):
            self.assertIsNone(view(invalid))

    def test_per_link_totals_are_bounded_and_ignore_unrelated_text(self):
        row = ("GR86_ACL_EPOCH end=disconnect seen=4 accepted=3 out_of_order=1 unreliable=0 "
               "malformed=0 early=0 invalid_frames=0 forwarded=3 acl_incoming=3 acl_written=4 "
               "acl_ack=3 completed_incoming=2 completed_written=2 completed_ack=2 "
               "outstanding=1 pending=none depth=0 resets=0\n")
        result = sample(peer=row * 2)["bluetooth"]
        self.assertEqual([epoch["outstanding"] for epoch in result["acl_epochs"]], [1, 1])
        self.assertIsNone(result["acl_flow"])
        self.assertEqual(sample(row), sample())
        for altered in (row.replace("seen=4", "seen=2"), row.replace("forwarded=3", "forwarded=5"),
                        row.replace("outstanding=1", "outstanding=3"), row[:-1],
                        row.replace("resets=0", "resets=1"), row.replace("none", "private"),
                        row.replace("acl_ack=3", f"acl_ack={2**64}"), row[:-1] + " extra\n"):
            self.assertEqual(sample(peer=altered), sample())
        limited = sample(peer=row * 40)["bluetooth"]
        self.assertEqual(len(limited["acl_epochs"]), 32)
        self.assertTrue(limited["additional_epochs"])

    def test_loopback_result_never_implies_real_session(self):
        self.assertIsNone(report._paired_check(dict(scope="phone")))
        result = report._paired_check(dict(scope="loopback", ready=1, http=200, options="ok",
                                           state="private", info="invalid", get=2, free_text="private"))
        self.assertEqual(result["http"], 200)
        self.assertEqual(result["options"], "ok")
        self.assertTrue(all(result[key] is None for key in ("state", "info", "ready", "get")))
        self.assertNotIn("private", str(result))

    def test_registration_lists_are_independent_and_can_be_unknown(self):
        record = "GR86_TEL_REG t=91 status=ok list1=1 list4=1 cma=a8 btmc=finish\n"
        def view(line):
            return sample(line)["telephone_registration"]
        self.assertEqual(view(record), dict(t=91, status="ok", list1=1, list4=1,
                                            cma="a8", btmc="finish"))
        self.assertEqual(view(record + "GR86_TEL_REG t=121 status=unknown\n"),
                         dict(t=121, status="unknown", list1=None, list4=None, cma=None, btmc=None))
        for invalid in (record.replace("=ok", "=unknown"), record.replace("a8", "extra"),
                        record.replace("list4=1", "list4=6"), record[:-1],
                        record.rstrip()+" extra=1\n", "GR86_TEL_REG t=15 status=ok\n"):
            self.assertFalse(any(v is not None for v in view(invalid).values()))

    def test_virtual_comparison_remains_separate_from_authentication(self):
        events = report._bench_events(BytesIO(
            b"GR86_BENCH comparison_requested=1\nGR86_BENCH comparison_declined=1\r\n"
            b"GR86_BENCH authenticated=1 extra\nGR86_BENCH any_text=1\n"
            b"GR86_BENCH hfp_registered=1\nGR86_BENCH encrypted=1"))
        self.assertEqual({k for k, v in events.items() if v is not None},
                         {"comparison_requested", "comparison_declined", "hfp_registered"})
        self.assertIsNone(events["authenticated"])
        self.assertIsNone(events["hfp_slc"])
        self.assertIsNone(events["comparison_accepted"])
        self.assertNotIn("any_text", events)

    def test_virtual_media_witness_missing_or_malformed_is_unknown(self):
        data = sample(counts={"media_rtsp_in_syn": 1, "media_event_out_rst": 0,
                              "media_screen_in_payload_bytes": 1 << 34,
                              "media_screen_in_synack": True, "media_any_value": 1})
        counts = data["media_frames"]
        self.assertEqual(counts["rtsp_in_syn"], 1)
        self.assertEqual(counts["event_out_rst"], 0)
        self.assertEqual(counts["screen_in_payload_bytes"], 1 << 34)
        self.assertIsNone(counts["screen_in_synack"])
        self.assertIsNone(counts["screen_out_payload_bytes"])
        self.assertIsNone(data["guest_media_established"]["tcp6030_v4"])

    def test_confirmation_is_not_approval_or_authentication(self):
        view = sample(peer="GR86_PROMPT request=1\nGR86_PROMPT confirmation_requested=1\n"
                           "GR86_PROMPT declined=1 extra\nGR86_PROMPT approved=1\n")
        self.assertTrue(view["isolated_prompt"]["confirmation_requested"])
        self.assertIsNone(view["isolated_prompt"]["declined"])
        self.assertNotIn("approved", view["isolated_prompt"])
        self.assertIsNone(view["isolated_sdp"]["channel_requested"])

    def test_profile_observations_distinguish_selected_and_started(self):
        record = ("GR86_TEL_PROFILE t=51 gpio449=? status=ok detected=1 available=1 "
                  "selection=1 module=2 tel=111 av=1 component=1 enabled=1 active=101 "
                  "internal=000 boot=010 requested=001 started=100\n")
        result = sample(record)["telephone_profile"]
        self.assertIsNone(result["gpio449"])
        self.assertEqual(result["active"], dict(hfp=True, spp=False, iap=True))
        self.assertTrue(result["requested"]["iap"])
        self.assertFalse(result["started"]["iap"])
        self.assertEqual(result["module"], 2)
        for bad in ("started=102", "started=100 arbitrary", "started=10"):
            self.assertEqual(sample(record.replace("started=100", bad)), sample())
        for reason in ("changing", "unavailable", "layout"):
            missing = f"GR86_TEL_PROFILE t=61 gpio449=0 status={reason}\n"
            view = sample(record + missing)["telephone_profile"]
            self.assertIsNone(view["started"])
            self.assertEqual(view["status"], reason)
            self.assertEqual(view["gpio449"], 0)

    def test_private_spp_and_apple_candidates_are_independent(self):
        sample_one = sample(peer="GR86_EIR denso_spp=1\nGR86_EIR transport_client=0 "
                                 "discovery_client=0 vehicle_alternate=0\n")
        inquiry = sample_one["isolated_inquiry"]
        self.assertTrue(inquiry["denso_spp_listed"])
        self.assertIsNone(inquiry["iap2_listed"])
        self.assertIsNone(inquiry["carplay_listed"])
        self.assertIsNone(sample_one["isolated_sdp"]["iap2_count"])
        self.assertIs(inquiry["transport_client_listed"], False)
        for bad in ("denso_spp=2", "denso_spp=1 extra", "transport_client=0 discovery_client=0"):
            self.assertEqual(sample(peer=f"GR86_EIR {bad}\n"), sample())

    def test_bluetooth_peer_samples_and_final_counts(self):
        peer = ("GR86_BCSP connected=1\r\n"
                "GR86_BCSP rx=1 kind=sync length=4 crc=1 ready=0\n"
                "GR86_BCSP rx=4 kind=config_response length=4 crc=1 ready=1\n"
                "GR86_BCSP rx=5 kind=hci_reset length=3 crc=1 ready=1\n"
                "GR86_HCI event=1 opcode=0c03 status=0\n"
                "GR86_BCSP rx=7 kind=hci_reset length=3 crc=0 ready=1\n"
                "GR86_HCI event=2 additional=1\n"
                "GR86_HCI event=3 opcode=1002 status=12\n"
                "GR86_HCI event=4 opcode=1003 status=9\n"
                "GR86_BCSP rx=34 kind=sync length=4 crc=0 ready=0\n"
                "GR86_BCSP_END bytes=523 frames=34 invalid=2 sent=17\n"
                "GR86_HCI_END commands=9 events=12\n"
                "GR86_BCSP io_error=1\n")
        self.assertEqual(sample(peer=peer)["bluetooth"], dict(
            transport_connected=True, ready_seen=True, first_hci_reset_rx=5,
            credit_status_zero_seen=None, credit_write_seen=None, credit_match_seen=None,
            credit_lost_seen=None, reset_write_seen=None, reset_match_seen=None, reset_lost_seen=None,
            revision_read_seen=None, revision_write_seen=None, revision_match_seen=None,
            revision_lost_seen=None, build_read_seen=None, build_write_seen=None,
            build_match_seen=None, build_lost_seen=None,
            chip_read_seen=None, chip_write_seen=None, chip_match_seen=None, chip_lost_seen=None,
            host_read_seen=None, host_write_seen=None, host_match_seen=None, host_lost_seen=None,
            dsp_write_seen=None, dsp_match_seen=None, dsp_lost_seen=None,
            hq_write_seen=None, hq_match_seen=None, hq_lost_seen=None,
            dsp_on_seen=None, dsp_off_seen=None, hq_ack_seen=None,
            source_open_seen=None, sink_open_seen=None, dsp_config_samples=None,
            dsp_rejection_seen=None, unmatched_vendor_seen=None,
            reset_status_zero_seen=True, first_nonzero_opcode="1002", first_nonzero_status=12,
            frames=34, invalid_frames=2, commands=9, events=12, bcsp_end_seen=True, hci_end_seen=True,
            acl_to_host=None, acl_to_controller=None, acl_flow=None,
            io_error_seen=True))
        self.assertEqual(sample(peer), sample())  # never source peer evidence from guest serial
        self.assertEqual(sample(peer=phone(10, 1)), sample())

    def test_credit_and_reset_delivery_are_independent_sampled_evidence(self):
        peer = ("GR86_HCI event=1 opcode=0000 status=0\n"
                "GR86_BCSP_WRITE kind=credit seq=0\r\n"
                "GR86_BCSP_MATCH kind=credit seq=0\n"
                "GR86_BCSP_WRITE kind=reset seq=7\n"
                "GR86_BCSP rx=8 kind=ack length=0 crc=1 ready=1\n"
                "GR86_BCSP_LOST kind=reset seq=7\n"
                "GR86_HCI_END commands=1 events=2\n")
        b = sample(peer=peer)["bluetooth"]
        self.assertEqual((b["commands"], b["events"]), (1, 2))
        for key in ("credit_status_zero_seen", "credit_write_seen", "credit_match_seen",
                    "reset_write_seen", "reset_lost_seen"):
            self.assertIs(b[key], True)
        for key in ("credit_lost_seen", "reset_match_seen", "reset_status_zero_seen",
                    "first_hci_reset_rx", "first_nonzero_status"):
            self.assertIsNone(b[key])
        # Later sessions can reuse the same sequence number.
        b = sample(peer=peer + "GR86_BCSP_MATCH kind=reset seq=7\n")["bluetooth"]
        self.assertIs(b["reset_match_seen"], True)
        self.assertIs(b["reset_lost_seen"], True)

    def test_delivery_accepts_only_exact_peer_markers(self):
        for kind in ("credit", "reset"):
            for stage in ("WRITE", "MATCH", "LOST"):
                line = f"GR86_BCSP_{stage} kind={kind} seq=3\n"
                expected = sample()
                expected["bluetooth"][f"{kind}_{stage.lower()}_seen"] = True
                self.assertEqual(sample(peer=line), expected)
                self.assertEqual(sample(line), sample())
        for bad in ("GR86_BCSP_MATCH kind=event seq=3\n", "GR86_BCSP_ACK kind=reset seq=1\n",
                    "GR86_BCSP_MATCH kind=credit seq=8\n", "GR86_BCSP_LOST kind=other seq=3\n",
                    "GR86_BCSP_WRITE kind=reset seq=01\n", "GR86_BCSP_LOST kind=reset seq=1",
                    "GR86_BCSP_MATCH kind=credit seq=0 extra=1\n"):
            self.assertEqual(sample(peer=bad), sample())

    def test_management_delivery_is_independent_of_request(self):
        peer = ("GR86_BCCMD read=revision reliable=1\n"
                "GR86_BCCMD read=host reliable=1\n"
                "GR86_BCSP_MATCH kind=host seq=7\n"
                "GR86_BCSP_WRITE kind=revision seq=1\n"
                "GR86_BCSP_MATCH kind=revision seq=1\n"
                "GR86_BCCMD read=build reliable=0\n"
                "GR86_BCSP_LOST kind=build seq=2\n")
        bt = sample(peer=peer)["bluetooth"]
        for field in ("revision_read", "revision_write", "revision_match", "build_lost", "host_read", "host_match"):
            self.assertIs(bt[field + "_seen"], True)
        for field in ("revision_lost", "build_read", "build_match", "credit_match"):
            self.assertIsNone(bt[field + "_seen"])
        for bad in ("GR86_BCCMD read=other reliable=1\n", "GR86_BCCMD read=build reliable=1 extra\n"):
            self.assertEqual(sample(peer=bad), sample())

    def test_dsp_power_ack_is_independent_from_transport_receipt(self):
        peer = ("GR86_DSP power=1 changed=1\n"
                "GR86_BCSP_MATCH kind=hq seq=5\n"
                "GR86_DSP hq_ack=0\n")
        bt = sample(peer=peer)["bluetooth"]
        self.assertIs(bt["dsp_on_seen"], True)
        self.assertIs(bt["hq_match_seen"], True)
        self.assertIsNone(bt["hq_ack_seen"])
        self.assertIsNone(bt["dsp_off_seen"])
        self.assertIs(sample(peer="GR86_DSP hq_ack=1\n")["bluetooth"]["hq_ack_seen"], True)

    def test_dsp_control_activity_does_not_count_as_media(self):
        peer = ("GR86_DSP endpoint=source ok=1\n"
                "GR86_DSP endpoint=sink ok=1\n"
                "GR86_DSP endpoint=configure ok=1\n"
                "GR86_DSP endpoint=configure ok=0\n"
                "GR86_DSP endpoint=configure ok=1\n")
        bt = sample(peer=peer)["bluetooth"]
        self.assertIs(bt["source_open_seen"], True)
        self.assertIs(bt["sink_open_seen"], True)
        self.assertIs(bt["dsp_rejection_seen"], True)
        self.assertIsNone(bt["unmatched_vendor_seen"])
        self.assertEqual(bt["dsp_config_samples"], 2)

    def test_bluetooth_events_do_not_imply_connection_or_delivery(self):
        event = "GR86_HCI event=1 opcode=0c03 status=1\n"
        result = sample(peer=event)["bluetooth"]
        self.assertIs(result["reset_status_zero_seen"], False)
        self.assertIsNone(result["first_hci_reset_rx"])
        self.assertIsNone(result["transport_connected"])
        self.assertIsNone(result["ready_seen"])
        self.assertIsNone(result["events"])
        later = sample(peer=event + "GR86_HCI event=64 opcode=0c03 status=0\n")["bluetooth"]
        self.assertIs(later["reset_status_zero_seen"], True)
        self.assertEqual((later["first_nonzero_opcode"], later["first_nonzero_status"]), ("0c03", 1))
        transport = sample(peer="GR86_BCSP connected=1\nGR86_BCSP invalid_frame=1\n"
                                "GR86_BCSP rx=1 kind=sync length=4 crc=0 ready=0\n")["bluetooth"]
        self.assertIs(transport["transport_connected"], True)
        self.assertIs(transport["ready_seen"], False)
        for key in ("invalid_frames", "bcsp_end_seen", "hci_end_seen", "reset_status_zero_seen"):
            self.assertIsNone(transport[key])

    def test_private_discovery_is_separate_from_hardware_and_media(self):
        peer = ("GR86_DISCOVERY inquiry_scan=1 page_scan=1\n"
                "GR86_DISCOVERY inquiry_started=1\nGR86_DISCOVERY target_seen=1\n"
                "GR86_DISCOVERY name_reply=1 stock_name=1\n"
                "GR86_DISCOVERY request_at_guest=1\nGR86_DISCOVERY guest_complete=1\n"
                "GR86_DISCOVERY peer_complete=1\nGR86_DISCOVERY echo_reply=1\n"
                "GR86_DISCOVERY disconnected=1\nGR86_DISCOVERY inquiry_scan=0 page_scan=0\r\n"
                "GR86_ACL_END to_host=1 to_controller=1\n")
        result = sample(peer=peer)
        d = result["isolated_discovery"]
        self.assertEqual((d["both_on_samples"], d["both_off_samples"]), (1, 1))
        self.assertEqual((d["last_inquiry_scan"], d["last_page_scan"]), (0, 0))
        for flag in ("target_seen", "stock_name_match", "echo_reply", "guest_complete",
                     "peer_complete", "disconnected", "inquiry_started", "request_at_guest"):
            self.assertIs(d[flag], True)
        self.assertIsNone(d["peer_error_status"])
        self.assertEqual(result["bluetooth"]["acl_to_controller"], 1)
        self.assertEqual(result["bluetooth"]["acl_to_host"], 1)
        self.assertEqual(result["ivi_5633"], sample()["ivi_5633"])
        self.assertEqual(sample(peer), sample())

    def test_sdp_presence_requires_a_complete_matching_reply(self):
        peer = ("GR86_SDP channel_requested=1\nGR86_SDP channel_opened=1\n"
                "GR86_SDP service=hfp count=1\nGR86_SDP service=iap2 count=0\n"
                "GR86_SDP service=carplay refusal=3\n")
        sdp = sample(peer=peer)["isolated_sdp"]
        self.assertIs(sdp["channel_opened"], True)
        self.assertEqual((sdp["hfp_count"], sdp["iap2_count"], sdp["carplay_count"]), (1, 0, None))
        self.assertEqual((sdp["error_service"], sdp["refusal"]), ("carplay", 3))
        for text in ("channel_requested=0", "service=invalid count=1", "service=carplay count=5",
                     "service=iap2 invalid=Other", "channel_error=Other", "service=hfp count=0 extra"):
            self.assertEqual(sample(peer="GR86_SDP " + text + "\n"), sample())
        err = sample(peer="GR86_SDP channel_error=SecurityRequired\n")
        self.assertEqual(err["isolated_sdp"]["channel_error"], "SecurityRequired")

    def test_extended_inquiry_is_not_a_service_search(self):
        s = sample(peer="GR86_EIR short=4 complete=1 hfp=1\n"
                        "GR86_EIR long=1 complete=0 iap2=1 carplay=0\n")
        self.assertIs(s["isolated_inquiry"]["hfp_listed"], True)
        self.assertIs(s["isolated_inquiry"]["iap2_listed"], True)
        self.assertIs(s["isolated_inquiry"]["carplay_listed"], False)
        self.assertIs(s["isolated_inquiry"]["long_complete"], False)
        self.assertIsNone(s["isolated_inquiry"]["standard_listed"])
        items = ("111e", "111e", "1200", "ffff", "1139", "dead", "1101 private")
        view = sample(peer="".join(f"GR86_EIR standard={v}\n" for v in items))
        self.assertEqual(view["isolated_inquiry"]["standard_listed"], ["111e", "1200"])
        self.assertEqual(s["isolated_sdp"], sample()["isolated_sdp"])
        for bad in ("short=0 complete=1 hfp=1", "long=1 complete=1 iap2=1 carplay=1",
                    "short=120 complete=0 hfp=0", "long=15 complete=1 iap2=0 carplay=1"):
            self.assertEqual(sample(peer="GR86_EIR " + bad + "\n"), sample())

    def test_pending_sdp_does_not_establish_rejection_or_success(self):
        p = "GR86_SDP pending=1\nGR86_SDP pending=2\n"
        pending = sample(peer=p)["isolated_sdp"]
        self.assertEqual(pending["last_pending_status"], 2)
        for field in ("channel_error", "channel_opened", "hfp_count", "iap2_count", "carplay_count"):
            self.assertIsNone(pending[field])
        resolved = sample(peer=p + "GR86_SDP channel_opened=1\n")["isolated_sdp"]
        self.assertEqual(resolved["last_pending_status"], 2)
        self.assertIs(resolved["channel_opened"], True)
        self.assertEqual(sample(peer="GR86_SDP pending=3\n"), sample())

    def test_unknown_scan_is_distinct_from_zero(self):
        d = sample(peer="GR86_DISCOVERY inquiry_scan=0 page_scan=1\n"
                        "GR86_DISCOVERY name_reply=1 stock_name=0\n"
                        "GR86_DISCOVERY status=12\n")["isolated_discovery"]
        self.assertEqual((d["last_inquiry_scan"], d["last_page_scan"]), (0, 1))
        self.assertIs(d["stock_name_match"], False)
        self.assertEqual(d["peer_error_status"], 12)
        for field in ("both_on_samples", "both_off_samples", "guest_complete", "echo_reply"):
            self.assertIsNone(d[field])
        for bad in ("GR86_DISCOVERY target_seen=1 extra\n", "GR86_DISCOVERY unknown=1\n",
                    "GR86_DISCOVERY status=256\n", "GR86_DISCOVERY status=0\n",
                    "GR86_DISCOVERY echo_reply=1", "GR86_DISCOVERY inquiry_scan=3 page_scan=0\n",
                    "GR86_ACL_END to_host=18446744073709551616 to_controller=0\n"):
            self.assertEqual(sample(peer=bad), sample())

    def test_bluetooth_end_records_are_independent(self):
        bcsp = "GR86_BCSP_END bytes=0 frames=0 invalid=0 sent=0\n"
        hci = "GR86_HCI_END commands=0 events=0\n"
        a = sample(peer=bcsp + hci.rstrip())["bluetooth"]
        self.assertEqual(a["invalid_frames"], 0)
        self.assertIs(a["bcsp_end_seen"], True)
        self.assertIsNone(a["commands"])
        self.assertIsNone(a["hci_end_seen"])
        b = sample(peer=hci)["bluetooth"]
        self.assertIsNone(b["bcsp_end_seen"])
        self.assertIs(b["hci_end_seen"], True)
        self.assertEqual((b["commands"], b["events"]), (0, 0))

    def test_bluetooth_only_complete_allowlisted_samples(self):
        reset = "GR86_BCSP rx=1 kind=hci_reset length=3 crc=0 ready=1\n"
        event = "GR86_HCI event=1 opcode=0c03 status=0\n"
        for bad in ("x" * 1024 + reset, "GR86_BCSP connected=1 other=1\n",
                    reset.replace("rx=1", "rx=0"), reset.replace("length=3", "length=2"),
                    reset.replace("hci_reset", "synthetic-extra"), reset.replace("ready=1", "ready=0"),
                    reset.replace("crc=0", "crc=2"), reset.rstrip(), event.rstrip(),
                    event.replace("event=1", "event=65"), event.replace("0c03", "0C03"),
                    event.replace("status=0", "status=256"), event.replace("0c03", "synthetic-extra"),
                    "GR86_BCSP_END bytes=1 frames=0 invalid=1\n",
                    "GR86_HCI_END commands=18446744073709551616 events=9\n",
                    "GR86_HCI_END commands=1 events=2 extra=1\n"):
            with self.subTest(bad=bad):
                self.assertEqual(sample(peer=bad), sample())
        # A command sample does not prove a controller event arrived.
        self.assertIsNone(sample(peer=reset)["bluetooth"]["reset_status_zero_seen"])

    def test_receiver_port_history_keeps_missing_and_zero_distinct(self):
        record = ("GR86_PROJECTION_PORTS t=9 tcp5001_v4=1 tcp5001_v6=0 tcp6030_v4=0 "
                  "tcp6030_v6=0 udp6020_v4=0 udp6020_v6=unknown\n")
        later = record.replace("t=9", "t=30").replace("tcp5001_v4=1", "tcp5001_v4=0")
        later = later.replace("tcp6030_v4=0", "tcp6030_v4=1")
        s = sample(record + later + record.replace("t=9", "t=99 extra=1"))["guest_port_samples"]
        self.assertEqual((s["last_s"], s["first_tcp5001_v4_s"], s["tcp5001_v4"]), (30, 9, 0))
        self.assertEqual((s["first_tcp6030_v4_s"], s["tcp6030_v4"]), (30, 1))
        self.assertEqual(s["udp6020_v4"], 0)
        self.assertIsNone(s["udp6020_v6"])
        self.assertIsNone(s["first_udp6020_v4_s"])

    def test_established_samples_are_independent_of_listeners_and_control(self):
        listening = (phone(9, 1) + "GR86_PROJECTION_PORTS t=9 tcp5001_v4=1 tcp5001_v6=0 "
                     "tcp6030_v4=1 tcp6030_v6=0 udp6020_v4=1 udp6020_v6=0\n")
        baseline = sample(listening)
        self.assertTrue(all(v is None for v in baseline["guest_media_established"].values()))
        early = ("GR86_MEDIA_ESTABLISHED t=15 tcp7000_v4=2 tcp7000_v6=unknown tcp5001_v4=0 "
                 "tcp5001_v6=unknown tcp6030_v4=1 tcp6030_v6=unknown\r\n")
        late = ("GR86_MEDIA_ESTABLISHED t=30 tcp7000_v4=0 tcp7000_v6=0 tcp5001_v4=unknown "
                "tcp5001_v6=1 tcp6030_v4=unknown tcp6030_v6=0\n")
        view = sample(early + listening + late)
        self.assertEqual(view["guest_control"], baseline["guest_control"])
        self.assertEqual(view["guest_port_samples"], baseline["guest_port_samples"])
        self.assertEqual(view["guest_media_established"], dict(
            last_s=30, tcp7000_v4=0, tcp7000_v6=0, tcp5001_v4=None, tcp5001_v6=1,
            tcp6030_v4=None, tcp6030_v6=0, first_tcp7000_v4_s=15, first_tcp7000_v6_s=None,
            first_tcp5001_v4_s=None, first_tcp5001_v6_s=30,
            first_tcp6030_v4_s=15, first_tcp6030_v6_s=None))

    def test_established_rejects_truncated_or_unexpected_fields(self):
        row = ("GR86_MEDIA_ESTABLISHED t=0 tcp7000_v4=2 tcp7000_v6=0 tcp5001_v4=0 "
               "tcp5001_v6=0 tcp6030_v4=0 tcp6030_v6=unknown")
        valid = sample(row + "\n")["guest_media_established"]
        self.assertEqual((valid["tcp7000_v4"], valid["first_tcp7000_v4_s"]), (2, 0))
        for bad in (row, row + " extra=1\n", "prefix " + row + "\n", row[:-1] + "\n",
                    row.replace("tcp5001_v6", "tcp5001_v4") + "\n",
                    row.replace("t=0", "t=unknown") + "\n",
                    row.replace("tcp7000_v4=2", "tcp7000_v4=12345678901") + "\n",
                    row.replace("unknown", "-1") + "\n"):
            self.assertEqual(sample(bad), sample())

    def test_missing_vs_zero(self):
        self.assertTrue(all(x is None for section in sample().values() for x in section.values()))
        r = sample(phone(0, 0), check={"questions": 0}, counts={"accepted": 9})
        self.assertEqual(r["guest_control"], dict(first_v4_listener_s=0, first_accepted_s=None,
                                                  last_s=0, last_accepted=0))
        self.assertEqual(r["loopback_controller"]["questions"], 0)
        self.assertIsNone(r["loopback_controller"]["listener_uptime_s"])

    def test_controller_and_guest_evidence_are_separate(self):
        r = sample(phone(9, 0) + phone(30, 1) + phone(60, 0),
                   check=dict(listener_uptime_s=9, questions=4, answers=1, http="get_answered",
                              options="ok", info="ok", info_status=200, info_cseq="match",
                              info_audio_formats=0), counts=dict(controller_questions=6, accepted=4))
        self.assertEqual(r["guest_control"]["first_accepted_s"], 30)
        self.assertEqual(r["guest_control"]["last_accepted"], 0)
        self.assertEqual(r["loopback_controller"],
                         dict(listener_uptime_s=9, questions=4, answers=1, http="get_answered",
                              options="ok", info="ok", info_status=200, info_cseq="match",
                              info_audio_formats=0, link_questions=6, mirrored_discovery_answers=None,
                              receiver_advertisements=4, publisher_schema_matches=None,
                              info_audio_latencies=None, info_displays=None, info_width=None, info_height=None))

    def test_host_mirror_is_not_guest_receipt(self):
        check = dict(udp_check="reply_mirrored", options="timeout_unknown", info="stopped_unknown")
        for actual in (None, "timeout_unknown", "received"):
            lines = "GR86_UDP_CHECK t=30 virtual_replies=2\n"
            if actual:
                lines += f"GR86_CONNECTED_UDP scope=isolated result={actual}\n"
            r = sample(lines, check=check, counts=dict(fixture_replies=1))
            self.assertEqual(r["loopback_controller"]["mirrored_discovery_answers"], 1)
            self.assertEqual(r["udp"], dict(host_check="reply_mirrored", protocol=None,
                                             relay_requests=None, relay_accepted=None,
                                             unmirrored_at_close=None,
                                             host_writes=None, host_mirrors=None,
                                             guest_matched=None, guest_requested=None,
                                             guest_virtual_replies=2, guest_result=actual))
            self.assertEqual(r["loopback_controller"]["options"], "timeout_unknown")
            self.assertEqual(r["loopback_controller"]["info"], "stopped_unknown")

    def test_partial_clock_session_retains_evidence(self):
        results = sample("GR86_CLOCK_SESSION matched=2 requested=3\n"
                         "GR86_CONNECTED_UDP scope=isolated result=timeout_unknown\n",
                         check={"udp_writes": 3, "udp_mirrors": 3})["udp"]
        self.assertEqual((results["guest_matched"], results["guest_requested"]), (2, 3))
        self.assertEqual((results["host_writes"], results["host_mirrors"]), (3, 3))
        self.assertEqual(results["guest_result"], "timeout_unknown")

    def test_discovery_alone_cannot_count_as_timing_traffic(self):
        r = sample(counts=dict(fixture_replies=4, accepted=3, publishable=2))
        self.assertEqual(r["loopback_controller"]["mirrored_discovery_answers"], 4)
        self.assertTrue(all(v is None for v in r["udp"].values()))
        r = sample(check=dict(udp_check="timeout_unknown", udp_protocol="rtcp_v2"))
        self.assertEqual(r["udp"]["protocol"], "rtcp_v2")
        self.assertEqual(r["udp"]["host_check"], "timeout_unknown")

    def test_surface_lifetimes_stats_and_visibility(self):
        absent = surface(0, present=0, created=0, stats=0)
        for lines, expected in (
            (absent, (False, None, None)),
            (surface(1, 7, visible=1), (True, None, True)),
            (surface(1, 7, visible=0) + surface(2, 8), (True, True, False)),
            (surface(1, 7) + surface(2, 7), (True, False, None)),
            (surface(1, 7) + surface(2, 8, created=2), (True, None, None)),
            (surface(1, 3, draw=1) + absent, (True, True, None)),
            (surface(1, 9, draw=1, stats=0, visible=1), (True, None, True)),
            (surface(1, 9, draw=1, errors=1), (None, None, None)),
            (surface(1, 9, draw=1).replace("id=5633", "id=1"), (None, None, None)),
        ):
            with self.subTest(lines=lines):
                self.assertEqual(tuple(sample(lines)["ivi_5633"].values()), expected)

    def test_same_sample_usb_and_uart(self):
        lines = (USB + "GR86_TEL_OWNER t=30 role=ldattach present=1 device=0\n"
                 "GR86_TEL_OWNER t=30 role=proc_tel present=1 device=1\n"
                 "GR86_TEL_UART t=30 tx=0 rx=0\nGR86_SDIO t=30 functions=0 bound=0\n"
                 "GR86_TEL_SDIOEMB t=30 functions=unknown claimed=unknown\n")
        r = sample(lines)
        self.assertEqual(r["uart"], dict(last_s=30, held_by_ldattach=0, tx=0, rx=0))
        self.assertEqual(r["proc_tel"], dict(last_s=30, present=1, device=1))
        self.assertEqual(r["sdio"], dict(functions=0, bound=0, embedded_entries=None,
                                        embedded_common=None, embedded_functions=None, claimed=None))
        self.assertIs(r["usb"]["both_visible_distinct"], True)
        broken = USB.replace("sink=1", "sink=0") + USB.replace("source=1", "source=0")
        self.assertIs(sample(broken)["usb"]["both_visible_distinct"], False)
        self.assertIsNone(sample(USB.replace("sysok=1", "sysok=0"))["usb"]["source"])

    def test_tel_samples_have_independent_lifetimes(self):
        proc = "GR86_TEL_OWNER t=12 role=proc_tel present=1 device=0\n"
        proxy = "GR86_TEL_PROXY t=14 registered=1 children=5 has_enable=3 bound=2\r\n"
        uart = "GR86_TEL_OWNER t=25 role=ldattach present=1 device=1\n"
        first = sample(proc + proxy)
        self.assertEqual(first["uart"], sample()["uart"])
        self.assertEqual(first["proc_tel"], dict(last_s=12, present=1, device=0))
        self.assertEqual(first["tel_proxy"], dict(last_s=14, registered=1, children=5,
                                                  has_enable=3, bound=2))
        later = sample(proc + proxy + uart
                       + "GR86_TEL_OWNER t=30 role=proc_tel present=0 device=unknown\n"
                       + "GR86_TEL_PROXY t=31 registered=unknown children=0 has_enable=unknown bound=0\n")
        self.assertEqual(later["uart"], sample(uart)["uart"])
        self.assertEqual(later["proc_tel"], dict(last_s=30, present=0, device=None))
        self.assertEqual(later["tel_proxy"], dict(last_s=31, registered=None, children=0,
                                                  has_enable=None, bound=0))
        missing = sample("GR86_TEL_PROXY t=0 registered=0 children=unknown has_enable=0 bound=unknown\n")
        self.assertEqual(missing["tel_proxy"], dict(last_s=0, registered=0, children=None,
                                                    has_enable=0, bound=None))

    def test_tel_rejects_malformed_or_partial_records(self):
        proc = "GR86_TEL_OWNER t=20 role=proc_tel present=1 device=1\n"
        proxy = "GR86_TEL_PROXY t=30 registered=1 children=3 has_enable=2 bound=1\n"
        for bad in (proc.replace("proc_tel", "other"), "GR86_PROC_TEL t=20 present=1 device=1\n",
                    proc.replace("present=1", "present=2"), proc.replace("device=1", "device=2"),
                    proc.replace(" device=1", ""), proc.rstrip(), proxy.rstrip(),
                    proxy.replace("registered=1", "registered=2"), proxy.replace("t=30", "t=unknown"),
                    proxy.replace("children=3", "children=-1"), proxy.replace(" bound=1", ""),
                    proxy.replace("bound=1", "bound=1 extra=1"), proxy.replace("has_enable", "enabled"),
                    proxy.replace("has_enable=2 bound=1", "bound=1 has_enable=2")):
            with self.subTest(bad=bad):
                self.assertEqual(sample(bad), sample())
                self.assertEqual(sample(proc + proxy + bad), sample(proc + proxy))

    def test_vendor_bus_distinguishes_common_area(self):
        old = "GR86_TEL_SDIOEMB t=30 functions=2 claimed=2\n"
        current = "GR86_TEL_SDIO_BUS t=60 entries=2 common=1 functions=1 claimed=2\n"
        self.assertIsNone(sample(old)["sdio"]["embedded_functions"])
        self.assertEqual(sample(old)["sdio"]["embedded_entries"], 2)
        self.assertEqual(sample(old.replace("functions=2", "functions=0"))["sdio"]["embedded_functions"], 0)
        result = sample(old + current)["sdio"]
        self.assertEqual((result["embedded_entries"], result["embedded_common"],
                          result["embedded_functions"], result["claimed"]), (2, 1, 1, 2))

    def test_clean_process_exit_needs_evidence(self):
        ok = dict(exit_code=0, result=0, fallback="none", shutdown_reason="host-qmp-quit",
                  quit_reply="ok", writer_done=True, reader_drained=True, observation_error=False)
        for changes, expected in (({}, True), ({"fallback": "terminate"}, False), ({"result": 1}, False),
                                  ({"exit_code": None, "result": 1}, None),
                                  ({"quit_reply": "timeout_unknown"}, None), ({"reader_drained": False}, None)):
            result = sample(shutdown={**ok, **changes})["linux_shutdown"]
            self.assertIs(result["clean_qemu_exit"], expected)

    def test_only_complete_fixed_records_and_allowed_fields(self):
        lines = ("synthetic-extra\n" + "x" * 1024 + phone(1, 1)
                 + "GR86_CONNECTED_UDP scope=other result=received\n"
                 + USB.replace("distinct=1", "distinct=1 synthetic-extra") + phone(9, 1).rstrip())
        r = sample(lines, check={"http": "synthetic-extra", "questions": True, "info": ["ok"]},
                   counts={"fixture_replies": -1, "synthetic-extra": 1},
                   shutdown={"exit_code": False, "shutdown_reason": "synthetic-extra"})
        self.assertEqual(r, sample())
        self.assertNotIn("synthetic-extra", json.dumps(r))

    def test_cli_limits_paths_and_output(self):
        for args in ([], ["12345678", "more"], ["../abcde"], ["UPPER_01"], ["a" * 9], ["a" * 7]):
            with patch.object(report, "report") as read, redirect_stderr(StringIO()):
                self.assertEqual(report.main(args), 2)
                read.assert_not_called()
        folder = report._ROOT / "tmp/qnx-linux-vmvga-runs/qnx-linux-vmvga.test_001"
        files = {"controller-check.json": b'{"questions":1,"unused":"extra"}',
                 "projection-counts.json": b"{", "linux-serial.log": phone(3, 0).encode()}

        def local(path, *, directory=False):
            if directory:
                self.assertTrue(path == folder or path in folder.parents)
            else:
                self.assertEqual(path.parent, folder)
                self.assertIn(path.name, [*files, "linux-qemu-shutdown.json", "uart-peer.log",
                                          "bench-host.log", "receiver-check.json", "phone-port-check.json",
                                          "phone-link-check.json", "paired-progress.json"])
                if path.name not in files:
                    raise FileNotFoundError
            return path

        out = StringIO()
        with patch.object(report, "_local", local), patch.object(Path, "open", autospec=True,
                side_effect=lambda p, mode: BytesIO(files[p.name])), redirect_stdout(out):
            self.assertEqual(report.main(["test_001"]), 0)
        self.assertEqual(json.loads(out.getvalue()), sample(phone(3, 0), check={"questions": 1}))
        files["uart-peer.log"] = b"GR86_BCSP connected=1\n"
        with patch.object(report, "_local", local), patch.object(Path, "open", autospec=True,
                side_effect=lambda p, mode: BytesIO(files[p.name])):
            self.assertIs(report.report("test_001")["bluetooth"]["transport_connected"], True)

    def test_refuse_indirection(self):
        for mode, links in ((stat.S_IFLNK, 1), (stat.S_IFREG, 2), (stat.S_IFBLK, 1)):
            with patch.object(Path, "lstat", return_value=SimpleNamespace(st_mode=mode, st_nlink=links)):
                with self.assertRaises(ValueError):
                    report._local(Path("synthetic"))


if __name__ == "__main__":
    unittest.main()
