#!/bin/sh
# Pre-boot install (init=/bin/sh step): ship the FEAT-002 wiap shim, the
# tel.service.d drop-in (Environment=LD_PRELOAD), the wrapper fallback and the
# bench unit into the snapshot overlay; enable the bench unit for the real boot.
# Unit-enable pattern from emulation/linux-hmi/guest/factory-install.sh.
set -eu
export PATH=/bin:/usr/bin:/sbin:/usr/sbin
mount -t proc proc /proc
mount -t sysfs sysfs /sys
cp gr86_wiap_shim.so /usr/lib64/gr86_wiap_shim.so
chmod 755 /usr/lib64/gr86_wiap_shim.so
cp shim_bench_check.sh /usr/bin/shim_bench_check.sh
chmod 755 /usr/bin/shim_bench_check.sh
cat > /usr/bin/gr86_wiap_wrapper.sh <<'EOF'
#!/bin/sh
# Fallback-1 vehicle (step-8-architecture.md): export LD_PRELOAD from the
# start_tel_service.sh wrapper when the systemd drop-in is masked.
export LD_PRELOAD=/usr/lib64/gr86_wiap_shim.so
exec /usr/bin/start_tel_service.sh "$@"
EOF
chmod 755 /usr/bin/gr86_wiap_wrapper.sh
mkdir -p /etc/systemd/system/tel.service.d
cat > /etc/systemd/system/tel.service.d/wiap.conf <<'EOF'
[Service]
Environment=LD_PRELOAD=/usr/lib64/gr86_wiap_shim.so
EOF
cat > /etc/systemd/system/gr86-proctel-shim-bench.service <<'EOF'
[Unit]
Description=GR86 bench: verify the proc_tel LD_PRELOAD shim vehicle
After=tel.service

[Service]
Type=oneshot
ExecStart=/usr/bin/shim_bench_check.sh

[Install]
WantedBy=multi-user.target
EOF
ln -sf ../gr86-proctel-shim-bench.service /etc/systemd/system/multi-user.target.wants/gr86-proctel-shim-bench.service
sync
echo GR86_SHIM_BENCH_INSTALLED
