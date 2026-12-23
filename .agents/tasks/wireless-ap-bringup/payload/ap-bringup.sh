#!/bin/sh
# GR86 wireless CarPlay: CSR UniFi SoftAP bring-up on the production driver.
# Usage: ap-bringup.sh <ap-cfg-file> | stop
# Written procedure for on-target use over root SSH; never run in the bench.
# risk5: the iwpriv sap path runs on the already-loaded production driver and
# needs no module reload, chip reset or factory-test script steps.
set -eu

if [ "${1:-}" = stop ]; then
    iwpriv wlan0 sapstop 2>/dev/null || iwpriv eth_wifi sapstop
    ip addr flush dev wlan0 2>/dev/null || ip addr flush dev eth_wifi 2>/dev/null || :
    # Restore the eth_wifi name the start path's iwpriv sap* commands need, so
    # systemctl restart cplay-ap works after a stop; rename requires the link
    # down. Skipped when eth_wifi exists (distinct AP interface case).
    if [ -d /sys/class/net/wlan0 ] && [ ! -d /sys/class/net/eth_wifi ]; then
        ip link set wlan0 down
        ip link set wlan0 name eth_wifi
    fi
    exit 0
fi

CFG="${1:?usage: ap-bringup.sh <ap-cfg-file>|stop}"
iwpriv eth_wifi sapconfig "$(cat "$CFG")"
iwpriv eth_wifi sapstart
# risk4: rename before mdnsd can register the interface; this mdnsd build does
# not re-run its allowlist on rename, so the wlan* name must come first.
ip link set eth_wifi down
ip link set eth_wifi name wlan0
ip link set wlan0 up
