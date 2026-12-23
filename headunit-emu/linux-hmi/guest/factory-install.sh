#!/bin/sh
set -eu
export PATH=/bin:/usr/bin:/sbin:/usr/sbin
mount -t proc proc /proc
mount -t sysfs sysfs /sys
cp /opt/gr86-bench/gr86-bench.service /etc/systemd/system/gr86-bench.service
cat > /etc/systemd/system/gr86-radio-link.service <<'UNIT'
[Unit]
Description=GR86 private simulated access point link
ConditionKernelCommandLine=gr86.radios=1
[Service]
Type=simple
ExecStart=/bin/sh /opt/gr86-bench/radio-link.sh
UNIT
ln -sf ../gr86-radio-link.service /etc/systemd/system/multi-user.target.wants/gr86-radio-link.service
if grep -qw 'gr86.newvolumes=1' /proc/cmdline; then
    for entry in vdd:appdata vde:pdm vdf:log; do
        dev=${entry%:*}
        name=${entry#*:}
        test "$(cat /sys/block/$dev/serial)" = "gr86-$name"
        mkfs.ext4 -q -L "$name" "/dev/$dev"
    done
fi
unit=/etc/systemd/system/adobeair.service
cat > /etc/systemd/system/gr86-hmi.service <<'UNIT'
[Unit]
Description=GR86 VM HMI platform services
ConditionPathExists=/run/gr86-air/ready
Requires=service_manager.service
After=service_manager.service system_setting_service.service
PartOf=adobeair.service
[Service]
Type=notify
User=ivilinux
Group=ivilinux
SupplementaryGroups=scripting
Environment=XDG_RUNTIME_DIR=/run/gr86-air
Environment=WAYLAND_DISPLAY=wayland-0
ExecStartPre=/bin/sh -ec 'sha256sum -c /opt/gr86-bench/hmi-libraries.sha256'
ExecStart=/usr/bin/python3 /opt/gr86-bench/firmware-hmi.py
UNIT
if [ "$(readlink "$unit" || true)" = /dev/null ]; then rm "$unit"; fi
mkdir -p "$unit.d"
cat > "$unit.d/gr86-factory.conf" <<'UNIT'
[Unit]
ConditionPathExists=/run/gr86-air/ready
Requires=gr86-hmi.service
After=gr86-hmi.service
[Service]
SupplementaryGroups=scripting
TimeoutStartSec=210
ExecStartPre=/bin/rm -f /run/gr86-air/routed
ExecStartPost=/usr/bin/python3 /opt/gr86-bench/ivi-display.py
Environment=XDG_RUNTIME_DIR=/run/gr86-air
Environment=WAYLAND_DISPLAY=wayland-0
Environment=LD_LIBRARY_PATH=/opt/gr86-gl/lib:/usr/lib64:/usr/etc/adobeair/lib
Environment=LIBGL_DRIVERS_PATH=/opt/gr86-gl/lib/dri
Environment=LIBGL_ALWAYS_SOFTWARE=1
Environment=GALLIUM_DRIVER=softpipe
UNIT
sync
echo GR86_FACTORY_INSTALLED
/sbin/reboot -f
