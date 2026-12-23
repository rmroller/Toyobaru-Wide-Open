"""One small progress snapshot per operator-approved run, without device data."""
from __future__ import annotations

import json
from pathlib import Path
import re
import tempfile
import time


STEPS = frozenset("""
    boot connecting_endpoints waiting_receiver waiting_virtual_channel virtual_channel
    development_service phone_link phone_exchange phone_accepted
    SERIAL_DETECTION GUEST_SYN PHONE_SYN_REPLY GUEST_LINK_ACK PHONE_FIRST_REQUEST
    GUEST_CERTIFICATE PHONE_CERT_ACK PHONE_AA02 GUEST_AA03 PHONE_AA05
    ap_start ap_pending channel ap_ready published waiting_5702 guest_5703
    controller_browse controller_selected controller_returned controller_unconfirmed
    ap_stopped ap_cleanup_unknown closing_channel checking_service checking_receiver
    receiver_retired retry_available cleanup_unknown worker_done
""".split())


class Progress:
    """Owned exclusively by the session thread. Hold no records from an old link."""
    def __init__(self, run, started):
        self.started = started
        self.data = {}
        self.path = None
        run = Path(run)
        if (re.fullmatch(r"qnx-linux-vmvga\.[a-z0-9_]{8}", run.name)
                and run.parent.name == "qnx-linux-vmvga-runs"):
            self.path = run / "paired-progress.json"

    def record(self, step, attempt, result=None):
        if (self.path is None or type(step) is not str or step not in STEPS
                or type(attempt) is not int or not 0 <= attempt <= 65535
                or result not in (None, "unconfirmed", "timeout_unknown")):
            return
        elapsed = int((time.monotonic() - self.started)*1000)
        if self.data.get("attempt") != attempt:
            self.data = dict(attempt=attempt, first_stop=None, result=None, observations_ms={})
        self.data.update(last=step, elapsed_ms=elapsed)
        if result is not None:
            if self.data["first_stop"] is None:
                self.data.update(first_stop=step, result=result)
        else:
            self.data["observations_ms"].setdefault(step, elapsed)
        # An observer holding a file open on Windows must never break a run.
        temp = None
        try:
            with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False,
                                             mode="w", encoding="ascii") as out:
                temp = Path(out.name)
                json.dump(self.data, out, separators=(",", ":"))
            temp.replace(self.path)
        except OSError:
            if temp is not None:
                try:
                    temp.unlink(missing_ok=True)
                except OSError:
                    pass
