#!/bin/sh
set -eu
export WAYLAND_DISPLAY=gr86-stock
socket="$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY"
chgrp ivilinux "$XDG_RUNTIME_DIR" "$socket"
chmod 0750 "$XDG_RUNTIME_DIR"
chmod 0770 "$socket"
mkdir -p /run/gr86-air
chown ivilinux:ivilinux /run/gr86-air
chmod 0700 /run/gr86-air
ln -sf "$socket" /run/gr86-air/wayland-0
# The factory STC daemon binds this platform-local address.
ifconfig lo:0 172.16.21.2 netmask 255.255.255.255 up
systemctl restart stc.service
systemctl start --no-block soundsetting.service audioapp.service
systemctl start system_setting_service.service
touch /run/gr86-air/ready
systemctl start adobeair.service
echo GR86_FACTORY_SURFACE_ROUTED
