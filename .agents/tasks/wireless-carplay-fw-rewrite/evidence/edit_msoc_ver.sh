#!/bin/bash
set -euo pipefail
IMG="/mnt/d/Downloads/Kiro WorkSpaces/Toyobaru-Wide-Open/.agents/tasks/wireless-carplay-fw-rewrite/package/Linux_rfs.img"
MNT="/tmp/gr86_rfs_mnt"
sudo mkdir -p "$MNT"
sudo mount -o loop "$IMG" "$MNT"
VERFILE="$MNT/usr/etc/version/linux/msoc_ver"
echo "--- before ---"
sudo cat "$VERFILE"; echo
printf 'TG1CMM180-980' | sudo tee "$VERFILE" > /dev/null
echo "--- after ---"
sudo cat "$VERFILE"; echo
sudo stat -c %s "$VERFILE"
sync
sudo umount "$MNT"
sudo rmdir "$MNT"
echo "--- e2fsck ---"
sudo e2fsck -fn "$IMG"
