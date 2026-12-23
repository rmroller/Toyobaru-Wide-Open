#!/bin/busybox sh
# A temporary initramfs supplies two simulated Bluetooth controllers to the stock userspace.
export PATH=/bin:/sbin
/bin/busybox --install -s /bin
verify() (
    set -eu
    mount -t devtmpfs devtmpfs /dev
    mount -t proc proc /proc
    mount -t sysfs sysfs /sys
    while read -r module; do
        if [ "$module" = mac80211_hwsim ]; then insmod "/modules/$module.ko" radios=2
        else insmod "/modules/$module.ko"; fi
    done </etc/modules
    for module in crc32c_generic mbcache jbd2 ext4 virtio_blk rfcomm; do insmod "/modules/$module.ko"; done
    btvirt -l2 >/tmp/bluetooth.log 2>&1 &
    for i in $(seq 1 50); do [ -d /sys/class/bluetooth/hci1 ] && break; sleep .1; done
    [ -d /sys/class/bluetooth/hci1 ]
    for i in $(seq 1 40); do [ -b /dev/vdb ] && break; sleep .1; done
    mkdir /stock
    mount -t ext4 /dev/vda /stock
    for dir in dev proc sys; do mount --bind "/$dir" "/stock/$dir"; done
    mount -t tmpfs tmpfs /stock/var/volatile
    mkdir -p /stock/opt/coagent-bench
    cd /stock/opt/coagent-bench
    tar xf /dev/vdb
    chroot /stock /bin/sh -c 'cd /opt/coagent-bench && exec sh start_coagent_guest.sh'
)
verify
echo COAGENT_BENCH_EXIT=$?
sync
poweroff -f
