grep -E '^(N|H)' /proc/bus/input/devices
echo ---who-serves
for b in radio_ps solidmv_ps audioapp_ps ipod_ps btaudio_ps; do p=$(pidof $b); echo "$b $p $(readlink /proc/$p/exe)"; done
which objdump nm readelf scp sftp-server 2>&1 | head
ls /usr/libexec/sftp-server /usr/lib/openssh/sftp-server 2>&1
python3 -c 'import sys,ctypes;print(sys.version)'
