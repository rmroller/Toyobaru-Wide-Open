export PATH=/usr/sbin:/usr/bin:/sbin:/bin

verify() (
    set -eu
    mount -t proc proc /proc
    mount -t sysfs sysfs /sys
    mount -t tmpfs tmpfs /var/volatile
    mkdir -p /var/volatile/tmp /var/volatile/run /var/run
    modprobe xhci_pci
    modprobe cdc_ether
    ip link set lo up

    unshare -m -n -u sh -ec 'mount --make-rprivate / && mount -t tmpfs tmpfs /var/run &&
        hostname gr86-peer && touch peer-ready && exec sleep 220' &
    peer=$!
    for attempt in 1 2 3 4 5; do
        [ -f peer-ready ] && [ -d /sys/class/net/usb1/device ] && break
        sleep 1
    done
    [ -f peer-ready ]
    ln -s /sbin/ip.iproute2 ./ip
    # The receiver side deliberately starts on a name outside the mdnsd.conf
    # allowlist (allowed cplay* wlan*); verify_bonjour.py renames it to wlan0.
    ip link set usb0 name eth0
    ./ip link set dev usb1 netns "$peer"
    nsenter -t "$peer" -m -n -u -r ip link set usb1 name wlan0
    nsenter -t "$peer" -m -n -u -r ip link set lo up
    nsenter -t "$peer" -m -n -u -r ip addr add 10.0.0.5/24 dev wlan0
    nsenter -t "$peer" -m -n -u -r ip link set wlan0 up
    ip addr add 10.0.0.1/24 dev eth0
    ip link set eth0 up
    /usr/bin/mdnsd
    nsenter -t "$peer" -m -n -u -r /usr/bin/mdnsd
    python3 -u verify_bonjour.py "$peer"
)

verify
result=$?
echo BONJOUR_EXIT=$result
sync
poweroff -f
