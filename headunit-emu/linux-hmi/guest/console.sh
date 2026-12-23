#!/bin/sh
export PATH=/usr/sbin:/usr/bin:/sbin:/bin

if grep -qw 'gr86.inventory=1' /proc/cmdline; then
    /opt/gr86-bench/display.sh serve >/run/gr86-display-start.log 2>&1 &
    /bin/sh /opt/gr86-bench/inventory.sh && echo GR86_INVENTORY_OK
    sync
    /sbin/poweroff -f
fi

if ! grep -qw 'gr86.verify=1' /proc/cmdline; then
    /opt/gr86-bench/display.sh serve &
    export XDG_RUNTIME_DIR=/opt/gr86-display/run/gr86-wayland WAYLAND_DISPLAY=gr86-stock
    echo "GR86 firmware bench console on ttyS0"
    exec /bin/sh -i
fi

check_boot() {
    for attempt in $(seq 1 120); do
        if systemctl is-active --quiet multi-user.target && systemctl is-active --quiet service_manager.service; then
            break
        fi
        sleep 1
    done
    echo "kernel=$(uname -r) init=$(cat /proc/1/comm)"
    for unit in multi-user.target service_bus_load.service service_manager.service; do
        echo "$unit=$(systemctl is-active "$unit")"
    done
    [ "$(cat /proc/1/comm)" = systemd ] && [ -c /dev/service_bus ] &&
        systemctl is-active --quiet service_bus_load.service &&
        systemctl is-active --quiet multi-user.target && systemctl is-active --quiet service_manager.service
}

if check_boot && /opt/gr86-bench/display.sh verify; then
    echo GR86_CAPTURE_OK
else
    echo GR86_VERIFY_FAILED
fi
sync
/sbin/poweroff -f
