#!/bin/busybox sh
# Session bench init (start_pair_bench.sh pattern): two hwsim radios plus the
# netfilter modules the stock module set lacks, then the stock v14 userspace
# verifiers chained in one chroot (run_bench.py start.sh chaining pattern):
# pairing + RTSP session, then the iAP2-over-CarPlay and media/touch probes.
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
    mkdir -p /stock/opt/session-bench
    cd /stock/opt/session-bench
    tar xf /dev/vdb
    # verify_pair_session hardcodes /opt/pair-bench for the peer and fixture.
    ln -s /opt/session-bench /stock/opt/pair-bench
    chroot /stock /bin/sh -c 'export PATH=/usr/sbin:/usr/bin:/sbin:/bin GR86_MFI_FIXTURE_DIR=/opt/session-bench/mfi-fixture; cd /opt/session-bench && python3 -u verify_wireless_session.py && python3 -u verify_iap2_carplay_plugin.py && python3 -u verify_media_paths.py'
)
verify
echo SESSION_BENCH_EXIT=$?
sync
poweroff -f
