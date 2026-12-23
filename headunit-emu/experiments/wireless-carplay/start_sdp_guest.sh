export PATH=/usr/sbin:/usr/bin:/sbin:/bin
set -e
mkdir -p /var/volatile/tmp /var/volatile/run /var/run /var/run/bench-bluez /var/lib/bluetooth
bus_address=unix:path=/var/run/bench-bluez/bus
dbus-daemon --session --address="$bus_address" --fork
DBUS_SYSTEM_BUS_ADDRESS="$bus_address" /usr/libexec/bluetooth/bluetoothd -n >/var/run/bench-bluez/log 2>&1 &
DBUS_SYSTEM_BUS_ADDRESS="$bus_address" python3 -u verify_sdp_record.py || { cat /var/run/bench-bluez/log; exit 1; }
