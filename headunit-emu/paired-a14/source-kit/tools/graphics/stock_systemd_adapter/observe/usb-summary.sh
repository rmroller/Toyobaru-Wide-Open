#!/bin/sh
# Sourced by the isolated guest's state snapshot. Leave caller state alone.
# Only fixed-name metadata tests on the two FAT fixtures, no file reads.
(
    set +f
    export LC_ALL=C
    case "${uptime_seconds-}" in ''|*[!0-9]*|????????????*) exit 0 ;; esac
    sysok=1 mountsok=1 interfaces=0 disks=0 partitions=0
    mounted=0 readonly=0 visible=0 source=0 sink=0 distinct=0
    only_source=0 only_sink=0
    for dir in /sys/bus/usb/devices /sys/class/block; do
        if ! test -r "$dir" || ! test -x "$dir"; then sysok=0; fi
    done
    if ! test -r /proc/1/mountinfo || ! test -r /proc/self/mountinfo; then
        mountsok=0
    fi
    for class in /sys/bus/usb/devices/*:*/bInterfaceClass; do
        test -f "$class" || continue
        if IFS= read -r value < "$class"; then
            if test "$value" = 08; then interfaces=$((interfaces+1)); fi
        else
            sysok=0
        fi
    done
    for disk in /sys/class/block/sd[a-z]; do
        test -d "$disk" || continue
        base=${disk##*/}
        target=$(/usr/bin/readlink -f "$disk") || { sysok=0; continue; }
        case "$target" in
            /sys/devices/*/usb[0-9]*/*/host[0-9]*/target*/*/block/"$base") ;;
            *) continue ;;
        esac
        disks=$((disks+1))
        part=${base}1
        test -d "$disk/$part" || continue
        partitions=$((partitions+1))
        IFS= read -r dev < "$disk/$part/dev" || { sysok=0; continue; }
        case "$dev" in ''|*[!0-9:]*) sysok=0; continue ;; esac

        # A directory created before mount, a stale /tmp/usb_path entry or
        # a bind mount of a subdirectory is insufficient. Match the actual
        # partition's major:minor and the stock udev path in PID 1. Check
        # the observer's own namespace too before testing either marker.
        row=$(/usr/bin/awk -v dev="$dev" -v part="$part" '
          $3 == dev && $4 == "/" && $5 ~ ("^/media/usb-" part "-[0-9]+-[0-9]+-1$") {
              for (i=7; i<=NF && $i!="-"; i++) {}
              if (i+3>NF || $(i+1)!="vfat" || $(i+2)!=("/dev/" part)) next
              if (FILENAME==ARGV[1]) {
                  if (path=="") path=$5
                  if ($5==path) ro=($6 ~ /(^|,)ro(,|$)/)
              } else if ($5==path) seen=1
          }
          END { if (path!="") print path,ro+0,seen+0 }
        ' /proc/1/mountinfo /proc/self/mountinfo) || { mountsok=0; continue; }
        test -n "$row" || continue
        point=${row%% *}
        flags=${row#* }
        mounted=$((mounted+1))
        if test "${flags% *}" = 1; then readonly=$((readonly+1)); fi
        test "${flags#* }" = 1 || continue
        test -d "$point" && ! test -L "$point" || continue
        visible=$((visible+1))
        a=0 b=0
        if ! test -L "$point/SOURCE.TXT" && test -f "$point/SOURCE.TXT" &&
           test -r "$point/SOURCE.TXT"; then a=1; source=1; fi
        if ! test -L "$point/SINK.TXT" && test -f "$point/SINK.TXT" &&
           test -r "$point/SINK.TXT"; then b=1; sink=1; fi
        if test "$a$b" = 10; then only_source=1; fi
        if test "$a$b" = 01; then only_sink=1; fi
    done
    if test "$only_source$only_sink" = 11; then distinct=1; fi
    printf 'GR86_USB_SUMMARY uptime=%s sysok=%d mountsok=%d interfaces=%d disks=%d partitions=%d mounted=%d readonly=%d visible=%d source=%d sink=%d distinct=%d\n' \
        "$uptime_seconds" "$sysok" "$mountsok" "$interfaces" "$disks" \
        "$partitions" "$mounted" "$readonly" "$visible" "$source" "$sink" "$distinct" \
        >> "${out:-/dev/ttyS0}"
) > /dev/null 2>&1 || :
