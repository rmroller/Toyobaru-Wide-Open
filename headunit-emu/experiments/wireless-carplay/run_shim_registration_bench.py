"""Build the functional wiap shim and Unicorn-verify its registration post (host-side)."""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE))
from verify_shim_registration import ShimBench


def build_shim(zig, output):
    subprocess.run([str(zig), "cc", "-target", "x86_64-linux-gnu.2.17", "-O2",
                    "-fPIC", "-shared", "-fno-stack-protector",
                    "-Wall", "-Wextra", "-Werror", "-Wl,-z,defs",
                    str(HERE / "gr86_wiap_shim_functional.c"), "-ldl",
                    "-o", str(output)], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zig", type=Path, default=REPO / "local-files/local-data/tools/cross/ziglang/zig.exe")
    parser.add_argument("--log", type=Path, help="preserve the bench log at this path")
    parser.add_argument("--output", type=Path, help="preserve the built shim at this path")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="shim-registration-") as tmp:
        shim = Path(tmp) / "gr86_wiap_shim.so"
        build_shim(args.zig, shim)
        lines = ShimBench(shim).run()
        built = shim.read_bytes()
    lines += ["GR86_WIAP_REGISTRATION_VERIFIED", "SHIM_REGISTRATION_BENCH_EXIT=0"]
    for line in lines:
        print(line)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(built)
        print("Saved", args.output)
    if args.log:
        args.log.parent.mkdir(parents=True, exist_ok=True)
        args.log.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print("Bench log:", args.log)


if __name__ == "__main__":
    main()
