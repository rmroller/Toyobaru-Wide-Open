#!/bin/sh
set -eu
# Only the optional CDC Ethernet link uses the USB controller at PCI slot 0d.
modprobe cdc_ether
for attempt in $(seq 1 50); do
    set -- /sys/bus/pci/devices/0000:00:0d.0/usb*/*/*/net/*
    [ ! -d "$1" ] || break
    sleep .1
done
test -d "$1"
interface=${1##*/}
ip link set "$interface" up
ip address replace 10.0.0.1/24 dev "$interface"
touch /run/gr86-radio.leases
exec /usr/sbin/dhcpd -4 -f -cf /etc/hostapd/dhcpd-hostapd.conf \
    -lf /run/gr86-radio.leases -pf /run/gr86-radio.pid "$interface"
