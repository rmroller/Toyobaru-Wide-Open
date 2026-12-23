#!/bin/sh
# One-shot bench check (shim_bench_check.sh pattern): is stock carplayd alive
# and listening on :7000 after a full stock systemd boot with the FEAT-001 MFi
# shim (LD_PRELOAD drop-in) and the one-line wireless cfg delta? Captures the
# risk2 CFRunLoopAddSource NULL-runloop fault signature if it faults. Either
# outcome is a recorded marker; FACTORY_BENCH_EXIT=0 regardless.
export PATH=/bin:/usr/bin:/sbin:/usr/sbin
say() { echo "$*" > /dev/console; }

say "carplayd factory bench unit states: carplay.service=$(systemctl is-active carplay.service 2>&1) weston.service=$(systemctl is-active weston.service 2>&1) dlt.service=$(systemctl is-active dlt.service 2>&1)"
say "carplayd factory bench cfg delta: $(grep '^extended-features-1' /etc/pfcfg/carplay.cfg)"

if ! pidof carplayd > /dev/null 2>&1; then
    say "carplayd factory bench carplay.service inactive in the bench boot; starting it"
    systemctl start carplay.service > /dev/null 2>&1
fi
if ! pidof carplayd > /dev/null 2>&1; then
    # Production ordering is After=weston.service; the factory bench runtime
    # brings up its own Weston (unit masked, socket gr86-stock under the
    # display runtime dir), so wait for that socket, then launch with the
    # stock unit's environment pointed at it.
    say "carplayd factory bench carplay.service did not yield a carplayd process (stock Requires= chain unsatisfied in the bench boot); probing /bin/carplayd directly with the stock unit environment plus the drop-in"
    WL_DIR=""
    i=0
    while [ $i -lt 30 ] && [ -z "$WL_DIR" ]; do
        for d in /run/gr86-wayland /opt/gr86-display/run/gr86-wayland; do
            [ -S "$d/gr86-stock" ] && WL_DIR="$d" && break
        done
        [ -z "$WL_DIR" ] && { i=$((i + 1)); sleep 2; }
    done
    [ -n "$WL_DIR" ] && say "carplayd factory bench compositor up ($WL_DIR/gr86-stock)" || say "carplayd factory bench no wayland socket after 60s"
    mkdir -p /data/tel/gstreamer-1.0
    XDG_RUNTIME_DIR="${WL_DIR:-/tmp}" WAYLAND_DISPLAY=gr86-stock \
        LD_LIBRARY_PATH=/usr/lib/gstreamer-1.0 GST_DEBUG='*:1' \
        GST_REGISTRY_1_0=/data/tel/gstreamer-1.0/registry.x86_64.bin \
        LD_PRELOAD=/usr/lib64/gr86_mfi_shim.so GR86_MFI_FIXTURE_DIR=/opt/gr86-mfi-fixture \
        /bin/carplayd > /dev/console 2>&1 &
fi

LISTENER=""
FAULT=""
i=0
while [ $i -lt 60 ]; do
    L=$(ss -tlnp 2>/dev/null | grep ':7000 ' | grep 'carplayd') && [ -n "$L" ] && { LISTENER="$L"; break; }
    F=$(dmesg 2>/dev/null | grep 'segfault' | grep 'carplayd' | tail -1) && [ -n "$F" ] && { FAULT="$F"; break; }
    if ! pidof carplayd > /dev/null 2>&1 && [ $i -gt 5 ]; then
        FAULT="carplayd not running and never listened (service state: $(systemctl is-active carplay.service 2>&1), $(systemctl is-failed carplay.service 2>&1))"
        break
    fi
    i=$((i + 1))
    sleep 2
done

M=$(grep 'GR86_MFI_SHIM CONSTRUCTOR comm=carplayd' /dev/shm/gr86_mfi_shim.log 2>/dev/null | tail -1)
if [ -n "$M" ]; then
    say "carplayd factory bench shim constructor fired inside carplayd: $M"
else
    say "carplayd factory bench shim constructor NOT observed inside carplayd"
fi

if [ -n "$LISTENER" ]; then
    say "carplayd factory bench carplayd alive, pid $(pidof carplayd); listener: $LISTENER"
    say "GR86_CARPLAYD_FACTORY_ALIVE"
else
    say "carplayd factory bench carplayd not listening on :7000; fault signature: ${FAULT:-none observed (120s timeout)}"
    pidof carplayd > /dev/null 2>&1 && say "carplayd factory bench carplayd still running at timeout: pid $(pidof carplayd)"
    say "GR86_CARPLAYD_FACTORY_FAULT"
fi
say "FACTORY_BENCH_EXIT=0"
sync
poweroff -f
