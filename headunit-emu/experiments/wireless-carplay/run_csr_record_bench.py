"""Verify the CSR SD registration chain consumes the FEAT-001 record bytes (Unicorn, host-side)."""
import argparse
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
LIBWCM = REPO / "local-files/local-data/wireless-plan-extract/rootfs-extras/usr/lib64/libwcm.so"
sys.path.insert(0, str(HERE))
from verify_csr_record import verify_registration_chain


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", type=Path, help="preserve the bench log at this path")
    args = parser.parse_args()
    if not LIBWCM.is_file():
        raise FileNotFoundError("This bench requires the FEAT-001 libwcm.so extract: " + str(LIBWCM))
    lines = verify_registration_chain(LIBWCM.read_bytes())
    lines += ["GR86_CSR_RECORD_VERIFIED", "CSR_RECORD_BENCH_EXIT=0"]
    for line in lines:
        print(line)
    if args.log:
        args.log.parent.mkdir(parents=True, exist_ok=True)
        args.log.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print("Bench log:", args.log)


if __name__ == "__main__":
    main()
