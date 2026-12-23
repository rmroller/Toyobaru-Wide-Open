#!/bin/sh
set -eu
export PATH=/usr/sbin:/usr/bin:/sbin:/bin

mkdir -p /opt/gr86-display
tar xzf display.tar.gz -C /opt/gr86-display
mkdir -p /opt/gr86-display/dev /opt/gr86-display/tmp
chmod 1777 /opt/gr86-display/tmp
rm display.tar.gz
chmod 755 console.sh display.sh
cp gr86-bench.service /etc/systemd/system/
mkdir -p /etc/systemd/system/multi-user.target.wants
ln -s ../gr86-bench.service /etc/systemd/system/multi-user.target.wants/gr86-bench.service
# The bench supplies neither the data partitions nor the production GPU.
for pair in data:vdd pdm:vde log:vdf sdc:vdg; do
    overrides="/etc/systemd/system/mount-${pair%:*}.service.d"
    mkdir -p "$overrides"
    printf '[Unit]\nConditionPathExists=/dev/%s\n' "${pair#*:}" > "$overrides/bench.conf"
done
for unit in adobeair.service weston.service serial-getty@ttyS0.service; do
    ln -sf /dev/null "/etc/systemd/system/$unit"
done
# Retain the early device setup and permissions for devices that QEMU provides.
sed '/^\/sys\/devices\/.*\/drm\//d' /etc/kmodule_loader_cfg/early-devices-setup.conf > early-devices.conf
overrides=/etc/systemd/system/early-devices-setup.service.d
mkdir -p "$overrides"
printf '[Service]\nExecStart=\nExecStart=/bin/kmodule_loader -c /opt/gr86-bench/early-devices.conf\n' > "$overrides/bench.conf"
sync
echo GR86_BUILD_OK
/sbin/reboot -f
