#!/bin/sh
# Pre-boot install (init=/bin/sh step, shim_bench_install.sh pattern): ship the
# FEAT-001 MFi shim + fixture, the carplay.service.d LD_PRELOAD drop-in and the
# wireless-ap-bringup payload/carplay-cfg-wireless.diff one-line delta into the
# snapshot overlay; enable the bench unit for the real boot.
set -eu
export PATH=/bin:/usr/bin:/sbin:/usr/sbin
mount -t proc proc /proc
mount -t sysfs sysfs /sys
cp gr86_mfi_shim.so /usr/lib64/gr86_mfi_shim.so
chmod 755 /usr/lib64/gr86_mfi_shim.so
mkdir -p /opt/gr86-mfi-fixture
cp mfi-fixture/* /opt/gr86-mfi-fixture/
cp carplayd_factory_check.sh /usr/bin/carplayd_factory_check.sh
chmod 755 /usr/bin/carplayd_factory_check.sh
mkdir -p /etc/systemd/system/carplay.service.d
cat > /etc/systemd/system/carplay.service.d/gr86-mfi.conf <<'EOF'
[Service]
Environment=LD_PRELOAD=/usr/lib64/gr86_mfi_shim.so
Environment=GR86_MFI_FIXTURE_DIR=/opt/gr86-mfi-fixture
EOF
# The risk2/wireless-ap-bringup one-line delta on etc/pfcfg/carplay.cfg
# (busybox patch has no -d; sed fallback reproduces the same line).
patch -p0 /etc/pfcfg/carplay.cfg < carplay-cfg-wireless.diff > /dev/null 2>&1 || \
    sed -i 's|^#extended-features-1  *vocoderInfo.*|extended-features-1                      vocoderInfo|' /etc/pfcfg/carplay.cfg
grep -q '^extended-features-1  *vocoderInfo' /etc/pfcfg/carplay.cfg
cat > /etc/systemd/system/gr86-carplayd-factory-bench.service <<'EOF'
[Unit]
Description=GR86 bench: carplayd liveness under the stock systemd boot
After=carplay.service

[Service]
Type=oneshot
ExecStart=/usr/bin/carplayd_factory_check.sh

[Install]
WantedBy=multi-user.target
EOF
ln -sf ../gr86-carplayd-factory-bench.service /etc/systemd/system/multi-user.target.wants/gr86-carplayd-factory-bench.service
sync
echo GR86_CARPLAYD_FACTORY_INSTALLED
