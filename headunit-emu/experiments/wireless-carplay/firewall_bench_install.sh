#!/bin/sh
# Pre-boot install (init=/bin/sh step): ship the FEAT-001 firewall pair and
# the bench unit into the snapshot overlay and enable both for the real boot.
# Unit-enable pattern from emulation/linux-hmi/guest/factory-install.sh.
set -eu
export PATH=/bin:/usr/bin:/sbin:/usr/sbin
mount -t proc proc /proc
mount -t sysfs sysfs /sys
cp gr86-cplay-firewall.sh /usr/bin/gr86-cplay-firewall.sh
chmod 755 /usr/bin/gr86-cplay-firewall.sh
cp firewall_bench_check.sh /usr/bin/firewall_bench_check.sh
chmod 755 /usr/bin/firewall_bench_check.sh
cp gr86-cplay-firewall.service /etc/systemd/system/gr86-cplay-firewall.service
cp gr86-cplay-firewall-bench.service /etc/systemd/system/gr86-cplay-firewall-bench.service
ln -sf ../gr86-cplay-firewall.service /etc/systemd/system/multi-user.target.wants/gr86-cplay-firewall.service
ln -sf ../gr86-cplay-firewall-bench.service /etc/systemd/system/multi-user.target.wants/gr86-cplay-firewall-bench.service
sync
echo GR86_FIREWALL_BENCH_INSTALLED
