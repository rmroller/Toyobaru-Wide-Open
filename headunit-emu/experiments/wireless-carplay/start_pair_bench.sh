#!/bin/busybox sh
# Pair bench init (start_ap_chain.sh pattern): two hwsim radios plus the
# netfilter modules the stock module set lacks, then the stock v14 userspace
# pairing verifier in a chroot with the MFi fixture path in the environment.
export PATH=/bin:/sbin
/bin/busybox --install -s /bin
verify() (
    set -eu
    mount -t devtmpfs devtmpfs /dev
    mount -t proc proc /proc
    mount -t sysfs sysfs /sys
    mkdir -p /dev/shm
    while read -r module; do
        if [ "$module" = mac80211_hwsim ]; then insmod "/modules/$module.ko" radios=2
        else insmod "/modules/$module.ko"; fi
    done </etc/modules
    # Dependency order (depends= modinfo): nf_conntrack needs libcrc32c and
    # both nf_defrag modules; the xt_* matches need x_tables (and nf_conntrack).
    for module in crc32c_generic mbcache jbd2 ext4 virtio_blk rfcomm \
                  x_tables libcrc32c nf_defrag_ipv4 nf_defrag_ipv6 nf_conntrack \
                  xt_conntrack xt_tcpudp xt_multiport ip_tables iptable_filter; do
        insmod "/modules/$module.ko"
    done
    for i in $(seq 1 40); do [ -b /dev/vdb ] && break; sleep .1; done
    [ -b /dev/vdb ]
    mkdir /stock
    mount -t ext4 /dev/vda /stock
    for dir in dev proc sys; do mount --bind "/$dir" "/stock/$dir"; done
    mount -t tmpfs tmpfs /stock/var/volatile
    mkdir -p /stock/opt/pair-bench
    cd /stock/opt/pair-bench
    tar xf /dev/vdb
    chroot /stock /bin/sh -c 'export PATH=/usr/sbin:/usr/bin:/sbin:/bin GR86_MFI_FIXTURE_DIR=/opt/pair-bench/mfi-fixture; cd /opt/pair-bench && exec python3 -u verify_pair_session.py'
)
verify
echo PAIR_BENCH_EXIT=$?
sync
poweroff -f
