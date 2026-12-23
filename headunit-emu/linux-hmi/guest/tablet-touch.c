/* Convert the QEMU tablet's left button into one Wayland touchscreen contact.
 * This module runs in the Alpine Weston 11 X11 compositor. */
#include <libweston/libweston.h>
#include <linux/input-event-codes.h>

/* Weston 11 exports these backend interfaces but omits them from its dev package. */
extern int weston_seat_init_touch(struct weston_seat *);
extern void weston_seat_release_touch(struct weston_seat *);
extern struct weston_touch_device *weston_touch_create_touch_device(
    struct weston_touch *, const char *, void *, const struct weston_touch_device_ops *);
extern void weston_touch_device_destroy(struct weston_touch_device *);
extern void notify_touch_normalized(struct weston_touch_device *, const struct timespec *,
    int, double, double, const struct weston_point2d_device_normalized *, int);
extern void notify_touch_frame(struct weston_touch_device *);

static struct weston_seat *seat;
static struct weston_touch_device *device;
static struct weston_pointer_grab_interface grab;
static const struct weston_pointer_grab_interface *previous;
static struct wl_listener destroy;
static bool touching;

static void contact(struct weston_pointer *pointer, const struct timespec *time, int event)
{
    notify_touch_normalized(device, time, 0, wl_fixed_to_double(pointer->x),
                            wl_fixed_to_double(pointer->y), NULL, event);
    notify_touch_frame(device);
}

static void motion(struct weston_pointer_grab *pointer_grab, const struct timespec *time,
                   struct weston_pointer_motion_event *event)
{
    previous->motion(pointer_grab, time, event);
    if (touching)
        contact(pointer_grab->pointer, time, WL_TOUCH_MOTION);
}

static void button(struct weston_pointer_grab *pointer_grab, const struct timespec *time,
                   uint32_t code, uint32_t state)
{
    if (code != BTN_LEFT) {
        previous->button(pointer_grab, time, code, state);
        return;
    }
    bool pressed = state == WL_POINTER_BUTTON_STATE_PRESSED;
    if (pressed != touching) {
        touching = pressed;
        contact(pointer_grab->pointer, time, pressed ? WL_TOUCH_DOWN : WL_TOUCH_UP);
    }
}

static void stop(struct wl_listener *listener, void *compositor)
{
    weston_compositor_set_default_pointer_grab(compositor, previous);
    weston_touch_device_destroy(device);
    weston_seat_release_touch(seat);
    wl_list_remove(&listener->link);
}

WL_EXPORT int wet_module_init(struct weston_compositor *compositor, int *argc, char *argv[])
{
    /* The bench runs one X11 output and one X11 seat. */
    if (wl_list_length(&compositor->seat_list) != 1)
        return -1;
    seat = wl_container_of(compositor->seat_list.next, seat, link);
    struct weston_pointer *pointer = weston_seat_get_pointer(seat);
    if (!pointer || weston_seat_init_touch(seat) < 0)
        return -1;
    device = weston_touch_create_touch_device(seat->touch_state, "gr86-tablet", NULL, NULL);
    if (!device) {
        weston_seat_release_touch(seat);
        return -1;
    }
    previous = pointer->default_grab.interface;
    grab = *previous;
    grab.motion = motion;
    grab.button = button;
    weston_compositor_set_default_pointer_grab(compositor, &grab);
    weston_compositor_add_destroy_listener_once(compositor, &destroy, stop);
    return 0;
}
