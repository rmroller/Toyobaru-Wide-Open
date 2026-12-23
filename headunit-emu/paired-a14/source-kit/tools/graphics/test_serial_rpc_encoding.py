"""Guest-free one-line transfer framing check for the QNX serial RPC."""

import base64
import re

from probe_qnx_vmvga_emmc_es1370_serialrpc import base64_echo_commands, posix_cksum


for data in (b"abc\n", bytes(range(256)) * 60 + b"\n"):
    path = "/dev/shmem/platform/gr86_hot_test.b64"
    commands = base64_echo_commands(data, path)
    assert commands and all("\n" not in command and len(command) <= 1800 for command in commands)
    lines = []
    for command in commands:
        for part in command.split("; "):
            match = re.fullmatch(r"echo '([^']*)' (>|>>) " + re.escape(path), part)
            assert match, part
            lines.append(match.group(1))
    assert lines[0] == "begin-base64 600 gr86_hot_payload"
    assert lines[-1] == "===="
    assert base64.b64decode("".join(lines[1:-1]), validate=True) == data
assert posix_cksum(b"abc\n") == 1112837078
print("GR86_SERIAL_RPC_ENCODING_OK")
