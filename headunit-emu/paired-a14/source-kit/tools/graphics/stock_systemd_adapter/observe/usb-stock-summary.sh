#!/bin/sh
# Append one metadata-only observation to the emulator state snapshot. Never
# open a media file for reading, enumerate a volume, or change driver state.
(
    set +f
    export LC_ALL=C
    case "${uptime_seconds-}" in ''|*[!0-9]*|????????????*) exit 0 ;; esac
    test -n "${out-}" || exit 0
    sys=/sys
    proc=/proc
    media=/media
    sysok=1 mountsok=1 interfaces=0 disks=0 partitions=0
    mounted=0 readonly=0 visible=0 tntfs=0 ntfs=0 fuseblk=0 vfat=0
    dirs=0 files=0 sizes=0 best=0 source=0 sink=0 distinct=0

    # A registered filesystem and a live module are separate observations.
    supported=$(/usr/bin/awk '$NF=="tntfs" {ok=1} END {print ok+0}' \
        "$proc/filesystems") || supported=unknown
    loaded=$(/usr/bin/awk '$1=="tntfs" && $5=="Live" {ok=1} END {print ok+0}' \
        "$proc/modules") || loaded=unknown

    for dir in "$sys/bus/usb/devices" "$sys/class/block"; do
        if ! test -r "$dir" || ! test -x "$dir"; then sysok=0; fi
    done
    if ! test -r "$proc/1/mountinfo" || ! test -r "$proc/self/mountinfo"; then
        mountsok=0
    fi
    for class in "$sys"/bus/usb/devices/*:*/bInterfaceClass; do
        test -f "$class" || continue
        if IFS= read -r value < "$class"; then
            if test "$value" = 08; then interfaces=$((interfaces+1)); fi
        else
            sysok=0
        fi
    done

    # The stock udev rule uses a synthetic first-partition name for a
    # filesystem directly on sdX. In that case the mount source is still sdX.
    stock_mount() {
        /usr/bin/awk -v dev="$dev" -v part="$part" -v label="$label" -v n="$number" '
          BEGIN {pattern="^/media/usb-" label "-[0-9]+-[0-9]+-" n "$"}
          {
              side=(FILENAME==ARGV[1] ? 1 : 2)
              if (NF<10 || $3 !~ /^[0-9]+:[0-9]+$/) exit 1
              rows[side]++
              if (split($5, pieces, "/")>3 && pieces[2]=="media") {
                  path="/media/" pieces[3]
                  if (path ~ pattern) nested[path]=1
              }
              if ($5 !~ pattern) next
              if (++seen[side]>1) exit 1
              if ($3!=dev || $4!="/") next
              for (i=7; i<=NF && $i!="-"; i++) {}
              if (i+3>NF || $(i+2)!=("/dev/" part)) next
              if ($(i+1) !~ /^(tntfs|ntfs|ntfs3|fuseblk|vfat)$/) next
              fs[side]=$(i+1)
              point[side]=$5
              ro[side]=($6 ~ /(^|,)ro(,|$)/ && $6 !~ /(^|,)rw(,|$)/)
          }
          END {
              if (!rows[1] || !rows[2]) exit 1
              if (point[1]!="") {
                  shared=(point[1]==point[2] && fs[1]==fs[2] && !nested[point[1]])
                  print fs[1],point[1],ro[1]+0,shared+0,(shared && ro[2])+0
              }
          }
        ' "$proc/1/mountinfo" "$proc/self/mountinfo"
    }

    stock_dir() {
        ! test -L "$point/$1" && test -d "$point/$1" && test -x "$point/$1" || return 1
        nd=$((nd+1))
    }
    stock_file() {
        ! test -L "$point/$1" && test -f "$point/$1" && test -r "$point/$1" || return 0
        nf=$((nf+1))
        # String comparison also works with 32-bit shell arithmetic.
        bytes=$(/bin/stat -c %s "$point/$1") || return 0
        if test "$bytes" = "$2"; then ns=$((ns+1)); fi
    }
    stock_tree() {
        # Only these six paths and sizes from analysis/graphics/a14-stock-usb-hashes.json.
        nd=0 nf=0 ns=0
        if stock_dir AUDIO && stock_dir AUDIO/02; then
            stock_file AUDIO/02/HASHLIST.DAT 32
            stock_file AUDIO/02/LOADING_ADP.KWI 186404
        fi
        if stock_dir MSOC; then
            for model in T41CMM TG1CMM TJ1CMM; do
                if stock_dir "MSOC/$model"; then
                    stock_file "MSOC/$model/ALLUPD-NAVI.pkg" 4339236930
                fi
            done
        fi
        stock_file REPRO_MNG.csv 5253
        # Keep the most complete single tree. Never pool files across mounts.
        score=$((ns*100+nf*10+nd))
        if test "$score" -gt "$best"; then best=$score dirs=$nd files=$nf sizes=$ns; fi
        if test "$ns" = 6; then disk_source=1; fi
    }
    stock_volume() {
        IFS= read -r dev < "$1/dev" || { sysok=0; return 0; }
        case "$dev" in
            *[!0-9:]*|:*|*:|*:*:*) sysok=0; return 0 ;;
            *:*) ;;
            *) sysok=0; return 0 ;;
        esac
        row=$(stock_mount) || { mountsok=0; return 0; }
        test -n "$row" || return 0
        # Only the fixed filesystem names, validated stock path and bits
        # from stock_mount can reach this split.
        set -- $row
        mounted=$((mounted+1))
        case "$1" in
            tntfs) tntfs=$((tntfs+1)) ;;
            ntfs|ntfs3) ntfs=$((ntfs+1)) ;;
            fuseblk) fuseblk=$((fuseblk+1)) ;;
            vfat) vfat=$((vfat+1)) ;;
        esac
        if test "$3" = 1; then readonly=$((readonly+1)); fi
        test "$4" = 1 || return 0
        point=$media/${2##*/}
        ! test -L "$media" && ! test -L "$point" && test -d "$point" || return 0
        visible=$((visible+1))
        # Check metadata only on read-only mounts in both namespaces.
        test "$3$5" = 11 || return 0
        if test "$1" = vfat; then
            if ! test -L "$point/SINK.TXT" && test -f "$point/SINK.TXT" &&
               test -r "$point/SINK.TXT"; then disk_sink=1; fi
        else
            stock_tree
        fi
    }

    for disk in "$sys"/class/block/sd[a-z]; do
        test -d "$disk" || continue
        base=${disk##*/}
        target=$(/usr/bin/readlink -f "$disk") || { sysok=0; continue; }
        case "$target" in
            "$sys"/devices/*/usb[0-9]*/*:*/host[0-9]*/target*/*/block/"$base") ;;
            *) continue ;;
        esac
        interface=${target%/host[0-9]*}
        IFS= read -r value < "$interface/bInterfaceClass" || { sysok=0; continue; }
        test "$value" = 08 || continue
        disks=$((disks+1))
        disk_source=0 disk_sink=0 partitioned=0
        for node in "$disk"/"$base"[0-9]*; do
            test -d "$node" || continue
            part=${node##*/}
            number=${part#"$base"}
            case "$number" in 0*|*[!0-9]*) continue ;; esac
            partitioned=1
            partitions=$((partitions+1))
            label=$part
            stock_volume "$node"
        done
        if test "$partitioned" = 0; then
            part=$base label=${base}1 number=1
            stock_volume "$disk"
        fi
        # Compare only with previous disks, never two partitions of this one.
        if test "$disk_source$sink" = 11 || test "$disk_sink$source" = 11; then distinct=1; fi
        if test "$disk_source" = 1; then source=1; fi
        if test "$disk_sink" = 1; then sink=1; fi
    done
    if test "$sysok$mountsok" != 11; then distinct=0; fi
    printf 'GR86_USB_STOCK uptime=%s sysok=%d mountsok=%d interfaces=%d disks=%d partitions=%d mounted=%d readonly=%d visible=%d tntfs=%d ntfs=%d fuseblk=%d vfat=%d tntfs_supported=%s tntfs_loaded=%s dirs=%d files=%d sizes=%d source=%d sink=%d distinct=%d\n' \
        "$uptime_seconds" "$sysok" "$mountsok" "$interfaces" "$disks" "$partitions" \
        "$mounted" "$readonly" "$visible" "$tntfs" "$ntfs" "$fuseblk" "$vfat" \
        "$supported" "$loaded" "$dirs" "$files" "$sizes" "$source" "$sink" "$distinct" >> "$out"
) > /dev/null 2>&1 || :
