#!/bin/sh
set -eu
mode=${1:?expected serve or verify}
case "$mode" in
    verify) [ "$(cat /sys/block/vdb/serial)" = gr86-bench-capture ] || exit 1 ;;
    serve) ;;
    *) exit 2 ;;
esac
display=/opt/gr86-display
runtime="$display/run/gr86-wayland"
export WAYLAND_DISPLAY=gr86-test
export XDG_RUNTIME_DIR="$runtime"
mkdir -p "$display/run"
mount -t tmpfs -o size=32m tmpfs "$display/run"
mount -t tmpfs -o size=16m,mode=1777 tmpfs "$display/tmp"
mkdir -p "$runtime" "$display/run/capture"
chmod 700 "$runtime"
mount --bind /dev "$display/dev"

# Alpine's musl loader and libraries stay in the auxiliary root.
inside() (
    exec "$display/lib/ld-musl-x86_64.so.1" "$display/bin/busybox" chroot "$display" \
        /usr/bin/env DISPLAY=:84 XDG_RUNTIME_DIR=/run/gr86-wayland WAYLAND_DISPLAY="$WAYLAND_DISPLAY" "$@"
)
wait_socket() {
    for attempt in $(seq 1 30); do
        [ ! -S "$1" ] || return 0
        kill -0 "$2" || break
        sleep 1
    done
    echo "Display socket unavailable: $1" >&2
    return 1
}
set --
compositor_width=800
if grep -qw 'gr86.factory=1' /proc/cmdline; then compositor_width=1600; fi
screen_width=$compositor_width
visible_width=$screen_width
if grep -qw 'gr86.window=1' /proc/cmdline; then
    mkdir -p "$display/run/framebuffer"
    set -- -fbdir /run/framebuffer
    if [ "$compositor_width" -eq 1600 ]; then
        panel_x=800
        if grep -qw 'gr86.full_surface=1' /proc/cmdline; then panel_x=$compositor_width; fi
        visible_width=$((panel_x + 240))
        if [ "$visible_width" -gt "$screen_width" ]; then screen_width=$visible_width; fi
    fi
fi
inside /usr/bin/Xvfb :84 -screen 0 "${screen_width}x480x24" -nolisten tcp "$@" &
xserver=$!
wait_socket "$display/tmp/.X11-unix/X84" "$xserver"
if [ "$#" -gt 0 ]; then
    /usr/bin/python3 /opt/gr86-bench/scanout.py "$display/run/framebuffer/Xvfb_screen0" "$screen_width" "$visible_width" &
    scanout=$!
fi
set --
if [ "$mode" = verify ]; then set -- --no-input --debug; fi
if [ "$mode" = serve ] && grep -qw 'gr86.factory=1' /proc/cmdline && grep -qw 'gr86.window=1' /proc/cmdline; then
    set -- --modules=tablet-touch.so
fi
inside /usr/bin/weston --backend=x11-backend.so --use-pixman --width="$compositor_width" --height=480 \
    --shell=fullscreen-shell.so --no-config --idle-time=0 "$@" --socket="$WAYLAND_DISPLAY" \
    --log=/run/capture/weston.log &
compositor=$!
client=
cleanup() {
    if [ -n "${tablet:-}" ]; then kill "$tablet" 2>/dev/null || true; fi
    if [ -n "${scanout:-}" ]; then kill "$scanout" 2>/dev/null || true; fi
    if [ -n "$client" ]; then kill "$client" 2>/dev/null || true; fi
    if [ -n "${nested:-}" ]; then kill "$nested" 2>/dev/null || true; fi
    kill "$compositor" 2>/dev/null || true
    kill "$xserver" 2>/dev/null || true
}
trap cleanup EXIT
if ! wait_socket "$runtime/$WAYLAND_DISPLAY" "$compositor"; then
    cat "$display/run/capture/weston.log"
    exit 1
fi

capture() {
    inside /bin/sh -ec 'cd /run/capture && weston-screenshooter && mv wayland-screenshot-*.png "$1"' sh "$1"
}
check_client() {
    capture baseline.png
    WAYLAND_DEBUG=1 /usr/bin/weston-simple-shm 2>"$display/run/capture/client.log" &
    client=$!
    for attempt in $(seq 1 15); do
        grep -q 'wl_buffer@.*\.release' "$display/run/capture/client.log" && break
        kill -0 "$client" || { cat "$display/run/capture/client.log"; return 1; }
        sleep 1
    done
    grep -q 'wl_buffer@.*\.release' "$display/run/capture/client.log"
    capture weston-shm.png
    kill "$client"
    wait "$client" 2>/dev/null || true
    client=
}
if [ "$mode" = verify ]; then check_client; fi

asset=/usr/etc/mysubaru/localhtml/Test_Server_localhtml/LocalContents/images/localbg.png
set -- --use-pixman
if [ "$mode" = serve ] && grep -qw 'gr86.factory=1' /proc/cmdline; then
    cat > "$runtime/stock.ini" <<'EOF'
[core]
shell=ivi-shell.so
require-input=false
[ivi-shell]
ivi-module=ivi-controller.so
ivi-input-module=ivi-input-controller.so
ivi-client-name=/usr/bin/tiny-simple-shm
bkgnd-surface-id=9999
bkgnd-color=0xFF000000
[input-method]
path=
EOF
    export LD_LIBRARY_PATH=/opt/gr86-gl/lib:/usr/lib64
    export LIBGL_DRIVERS_PATH=/opt/gr86-gl/lib/dri
    # Parallelize Weston compositing. AIRPlayer needs its own softpipe context.
    export LIBGL_ALWAYS_SOFTWARE=1 GALLIUM_DRIVER=llvmpipe LP_NUM_THREADS=2
    if grep -qw 'gr86.window=1' /proc/cmdline; then
        /usr/bin/python3 /opt/gr86-bench/tablet.py "$panel_x" &
        tablet=$!
    fi
    set --
else
cat > "$runtime/stock.ini" <<EOF
[core]
shell=desktop-shell.so
require-input=false
[shell]
background-image=$asset
background-type=scale
panel-position=none
locking=false
[input-method]
path=
EOF
fi
DISABLE_WESTON_LOG=0 /usr/bin/weston --backend=wayland-backend.so "$@" --fullscreen --width="$compositor_width" --height=480 \
    --idle-time=0 --socket=gr86-stock --config="$runtime/stock.ini" \
    --log="$display/run/capture/stock-weston.log" &
nested=$!
wait_socket "$runtime/gr86-stock" "$nested"
if [ "$mode" = serve ]; then
    echo "Firmware Weston is ready on gr86-stock"
    if grep -qw 'gr86.factory=1' /proc/cmdline; then
        /bin/sh /opt/gr86-bench/factory-air.sh > "$display/run/capture/factory-air.log" 2>&1 || true
        cat "$display/run/capture/factory-air.log"
    fi
    wait "$nested"
    exit
fi
cd "$display/run/capture"
# The stock desktop shell fades in. Wait for a stable, nonblank capture.
for attempt in $(seq 1 15); do
    capture stock-background.png
    if ! cmp -s stock-background.png baseline.png && cmp -s stock-background.png previous.png; then break; fi
    cp stock-background.png previous.png
    sleep 1
done
cp "$asset" reference.png
tar cf /dev/vdb baseline.png weston-shm.png weston.log client.log stock-background.png reference.png stock-weston.log
echo "Wayland client and stock compositor frames captured"
