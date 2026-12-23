#!/bin/sh
# Offline native Linux/WSL fixture. Run each event queue in its own process.
set -eu
umask 077
ulimit -c 0
root=$(CDPATH= cd -- "$(dirname -- "$0")/../../../.." && pwd -P)
cd "$root"
test -d tmp && test ! -L tmp || exit 1
TMPDIR=$(mktemp -d "$root/tmp/iap-detection-test.XXXXXXXX")
export TMPDIR TMP="$TMPDIR" TEMP="$TMPDIR"
trap 'rm -f -- "$TMPDIR/test_iap_detection"; rmdir -- "$TMPDIR"' EXIT
session=patches/carplay-session
cc -std=c11 -O2 -Wall -Wextra -Werror -I"$session" \
    tools/graphics/stock_systemd_adapter/tests/test_iap_detection.c \
    "$session/telephone.c" "$session/peer.c" -o "$TMPDIR/test_iap_detection"
for scenario in forward no-listener unavailable observer-lost; do
    "$TMPDIR/test_iap_detection" "$scenario"
    printf 'iap detection %s ok\n' "$scenario"
done
