#!/bin/sh
# One-shot bench check: prove the LD_PRELOAD shim constructor fires inside
# proc_tel under the stock tel.service drop-in, record getcap /usr/bin/proc_tel
# (the AT_SECURE answer) and the tel stack state. If the drop-in is masked,
# prove the start_tel_service.sh wrapper variant and record the divergence.
# Evidence goes to the serial console for the runner to assert.
export PATH=/bin:/usr/bin:/sbin:/usr/sbin
say() { echo "$*" > /dev/console; }
fail() { say "shim bench FAIL: $*"; say "SHIM_BENCH_EXIT=1"; sync; poweroff -f; exit 1; }

GETCAP=$(getcap /usr/bin/proc_tel 2>&1 || echo "getcap unavailable")
say "shim bench getcap /usr/bin/proc_tel: $GETCAP"
say "shim bench tel.service at boot: $(systemctl is-active tel.service 2>&1)"

wait_proctel() {
    i=0
    while [ $i -lt 30 ]; do
        pidof proc_tel > /dev/null 2>&1 && return 0
        i=$((i + 1))
        sleep 2
    done
    return 1
}

shim_marker() {
    # The stock image has no journalctl (DLT-bridged journal); the shim appends
    # its marker to a tmpfs file instead.
    grep "GR86_WIAP_SHIM_CONSTRUCTOR comm=proc_tel " /dev/shm/gr86_wiap_shim.log 2>/dev/null | tail -1
}

wait_shim() {
    i=0
    while [ $i -lt 30 ]; do
        M=$(shim_marker) && [ -n "$M" ] && { echo "$M"; return 0; }
        i=$((i + 1))
        sleep 2
    done
    return 1
}

if ! pidof proc_tel > /dev/null 2>&1; then
    say "shim bench tel.service inactive in the bench boot (no usr_systemctld mq trigger in the guest); starting it"
    systemctl start tel.service
fi
wait_proctel || fail "proc_tel not running under tel.service"
say "shim bench proc_tel alive at multi-user.target: pid $(pidof proc_tel)"

if M=$(wait_shim); then
    say "shim bench constructor fired inside proc_tel (drop-in LD_PRELOAD): $M"
    say "GR86_PROCTEL_SHIM_VERIFIED"
else
    say "shim bench LD_PRELOAD via drop-in not observed in proc_tel; getcap was: $GETCAP"
    say "shim bench divergence: drop-in masked (AT_SECURE) -> proving start_tel_service.sh wrapper variant"
    cat > /etc/systemd/system/tel.service.d/wiap.conf <<'EOF'
[Service]
ExecStart=
ExecStart=/usr/bin/gr86_wiap_wrapper.sh
EOF
    systemctl daemon-reload
    systemctl stop tel.service
    systemctl reset-failed tel.service
    systemctl start tel.service
    wait_proctel || fail "proc_tel not running after wrapper restart"
    if M=$(wait_shim); then
        say "shim bench constructor fired inside proc_tel (wrapper variant): $M"
        say "GR86_PROCTEL_SHIM_WRAPPER_VERIFIED"
    else
        fail "shim constructor not observed via drop-in or wrapper (getcap: $GETCAP)"
    fi
fi

say "shim bench tel stack: tel.service=$(systemctl is-active tel.service 2>&1) proc_tel pid $(pidof proc_tel 2>&1)"
say "SHIM_BENCH_EXIT=0"
sync
poweroff -f
