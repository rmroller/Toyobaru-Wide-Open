#!/bin/sh
set -eu
root=/run/gr86-inventory
mkdir -p "$root"
cd "$root"
export XDG_RUNTIME_DIR=/opt/gr86-display/run/gr86-wayland WAYLAND_DISPLAY=gr86-stock
for attempt in $(seq 1 160); do
    grep -q GR86_FACTORY_SURFACE_ROUTED /run/gr86-display-start.log && break
    sleep 1
done
# Include late platform timeouts in the service snapshot.
while [ "$(cut -d. -f1 /proc/uptime)" -lt 90 ]; do sleep 2; done
systemctl list-unit-files --type=service --no-pager --no-legend > unit-files.txt
systemctl list-units --type=service --all --no-pager --no-legend > units.txt
find /usr/etc/hmi_contents -iname '*.swf' | sort > hmi-swfs.txt
cat /proc/mounts > mounts.txt
cat /proc/asound/cards > sound-cards.txt
cp /run/gr86-display-start.log display.txt
if [ -S "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY" ]; then
    LayerManagerControl get screens > screens.txt
    LayerManagerControl get surfaces > surfaces.txt
    if grep -Eq '4097|0x1001' surfaces.txt; then
        LayerManagerControl get surface 4097 > air-surface.txt
        echo "Factory home grid pending" > home-screen.txt
        for attempt in $(seq 1 60); do
            LayerManagerControl dump surface 4097 to "$root/air-surface.bmp"
            if /usr/bin/python3 /opt/gr86-bench/home-frame.py "$root/air-surface.bmp"; then
                echo "Factory home grid captured" > home-screen.txt
                break
            fi
            sleep 2
        done
    fi
fi
tar czf /run/gr86-inventory.tgz ./*
sha256sum /run/gr86-inventory.tgz
# The host assigns a dedicated file backend to the second emulated 16550.
stty -F /dev/ttyS1 raw 115200
cat /run/gr86-inventory.tgz >/dev/ttyS1
