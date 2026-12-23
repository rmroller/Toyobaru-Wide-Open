export PATH=/usr/sbin:/usr/bin:/sbin:/bin

verify() (
    set -eu
    if [ "$#" = 0 ]; then
        mount -t proc proc /proc
        mount -t sysfs sysfs /sys
        mount -t tmpfs tmpfs /var/volatile
    fi
    mkdir -p /var/volatile/tmp /var/volatile/run /var/run
    python3 -u verify_identification.py
    if [ "${1:-}" != "--radio" ]; then
        modprobe xhci_pci
        modprobe cdc_ether
    fi
    ip link set lo up

    unshare -m -n -u sh -ec 'mount --make-rprivate / && mount -t tmpfs tmpfs /var/run &&
        hostname gr86-peer && touch peer-ready && exec sleep 220' &
    peer=$!
    for attempt in 1 2 3 4 5; do
        [ -f peer-ready ] && { [ "${1:-}" = "--radio" ] || [ -d /sys/class/net/usb1/device ]; } && break
        sleep 1
    done
    [ -f peer-ready ]
    ln -s /sbin/ip.iproute2 ./ip
    if [ "${1:-}" = "--radio" ]; then
        mkdir -m 700 /var/run/bench-bluez
        mkdir -p /var/lib/bluetooth
        bus_address=unix:path=/var/run/bench-bluez/bus
        dbus-daemon --session --address="$bus_address" --fork
        DBUS_SYSTEM_BUS_ADDRESS="$bus_address" /usr/libexec/bluetooth/bluetoothd -n >/var/run/bench-bluez/log 2>&1 &
        DBUS_SYSTEM_BUS_ADDRESS="$bus_address" python3 -u pair_radio.py || { cat /var/run/bench-bluez/log; return 1; }
        iw phy phy1 set netns "$peer"
        nsenter -t "$peer" -m -n -u -r ip link set wlan1 name wlan0
        python3 -u verify_handoff.py start-ap
    else
        ip link set usb0 name wlan0
        ./ip link set dev usb1 netns "$peer"
        nsenter -t "$peer" -m -n -u -r ip link set usb1 name wlan0
    fi
    nsenter -t "$peer" -m -n -u -r ip link set lo up
    nsenter -t "$peer" -m -n -u -r ip link set wlan0 down
    ip addr add 10.0.0.1/24 dev wlan0
    ip link set wlan0 up
    mkdir -p /var/ADIT/persistent/carplay
    touch /var/ADIT/persistent/carplay/dhcpd.leases
    /usr/sbin/dhcpd -cf /etc/hostapd/cplay-dhcpd.conf -lf /var/ADIT/persistent/carplay/dhcpd.leases -q wlan0
    /usr/bin/mdnsd
    case "${1:-}" in
        --mounted) set -- ./wifi_reply_send.so ;;
        --radio) set -- ./wifi_reply_send.so --radio ;;
    esac
    python3 -u verify_discovery.py "$peer" "$@"
)

verify "$@"
result=$?
if [ "$#" != 0 ]; then exit "$result"; fi
echo DISCOVERY_EXIT=$result
sync
poweroff -f
