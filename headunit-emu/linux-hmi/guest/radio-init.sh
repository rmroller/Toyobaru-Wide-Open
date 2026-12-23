#!/bin/busybox sh
# Runs in the disposable radio companion, with no host uplink.
set -eu
export PATH=/sbin:/bin
/bin/busybox --install -s /bin
mount -t devtmpfs devtmpfs /dev
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t tmpfs tmpfs /run
mount -t tmpfs tmpfs /tmp
umask 077
while read -r module; do
    if [ "$module" = mac80211_hwsim ]; then insmod "/modules/$module.ko" radios=2
    else insmod "/modules/$module.ko"; fi
done < /etc/modules

# Put the simulated phone's station in its own network stack.
/sbin/ip netns add phone
iw phy phy1 set netns name phone
/sbin/ip netns exec phone /sbin/ip link set lo up
/sbin/ip link add br0 type bridge
/sbin/ip link set eth0 master br0
/sbin/ip link set eth0 up
/sbin/ip link set br0 up
psk=$(od -An -N32 -tx1 /dev/urandom | tr -d ' \n')
cat >/run/ap.conf <<EOF
interface=wlan0
bridge=br0
driver=nl80211
ssid=GR86-Bench
hw_mode=g
channel=6
ieee80211n=1
wmm_enabled=1
wpa=2
wpa_key_mgmt=WPA-PSK
rsn_pairwise=CCMP
wpa_psk=$psk
EOF
hostapd -B /run/ap.conf
cat >/run/phone.conf <<EOF
network={
    ssid="GR86-Bench"
    scan_freq=2437
    key_mgmt=WPA-PSK
    psk=$psk
}
EOF
station=$(/sbin/ip netns exec phone iw dev | awk '/Interface / {print $2; exit}')
/sbin/ip netns exec phone wpa_supplicant -B -D nl80211 -i "$station" -c /run/phone.conf

# One local controller represents the phone. A dual-mode H4 controller is
# exported over COM2 for the firmware guest; neither uses a physical radio.
btvirt -l1 -s &
for attempt in $(seq 1 50); do
    [ ! -S /tmp/bt-server-bredrle ] || [ ! -d /sys/class/bluetooth/hci0 ] || break
    sleep .1
done
if [ ! -d /sys/class/bluetooth/hci0 ]; then
    echo "BlueZ did not create the simulated phone controller" >&2
    ls -l /dev/vhci /tmp/bt-server* /sys/class/bluetooth >&2
    exit 1
fi
hciconfig hci0 up
hciconfig hci0 name 'GR86 Bench Phone'
hciconfig hci0 class 0x5a020c
hciconfig hci0 piscan
# The stock guest sees a UART. The companion receives the raw H4 stream.
transport=
for port in /sys/class/virtio-ports/*; do
    [ "$(cat "$port/name")" = gr86-hci ] && transport="/dev/${port##*/}"
done
[ -c "$transport" ] || { echo "Missing H4 transport" >&2; exit 1; }
while :; do
    socat OPEN:"$transport" UNIX-CONNECT:/tmp/bt-server-bredrle || :
    sleep 1
done &
for attempt in $(seq 1 100); do
    /sbin/ip netns exec phone iw dev "$station" link > /run/station-link
    grep -q 'SSID: GR86-Bench' /run/station-link && break
    sleep .1
done
grep -q 'SSID: GR86-Bench' /run/station-link || { echo "Wi-Fi station did not associate" >&2; exit 1; }
grep -E 'SSID:|freq:' /run/station-link
echo GR86_RADIOS_READY

cat >/run/lease <<'EOF'
#!/bin/sh
case "$1" in
    bound|renew)
        /sbin/ip address replace "$ip/24" dev "$interface"
        echo "GR86_WIFI_LEASE $ip"
        ;;
esac
EOF
chmod 700 /run/lease
/sbin/ip netns exec phone udhcpc -i "$station" -s /run/lease -f >/dev/console 2>&1 &
wait
