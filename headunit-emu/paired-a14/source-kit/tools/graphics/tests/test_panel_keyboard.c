/* Offline fixture. No evdev access, display, guest, sockets or IPC.
 * From the repository root with TMPDIR inside the scratch directory:
 * gcc -std=c11 -Wall -Wextra -Werror -O2 tools/graphics/tests/test_panel_keyboard.c \
 *   -lwayland-server -l:libxkbcommon.so.0 -o "$TMPDIR/test_panel_keyboard"
 * "$TMPDIR/test_panel_keyboard"
 */
#define _GNU_SOURCE
#define GR86_WITH_PANEL_KEYBOARD 1
#include <assert.h>
#include <dirent.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>
static DIR *test_opendir(const char *);
static struct dirent *test_readdir(DIR *);
static int test_closedir(DIR *);
static int test_open(const char *,int);
static int test_close(int);
static ssize_t test_read(int,void *,size_t);
static int test_ioctl(int,unsigned long,void *);
static int test_printf(int,const char *,...);
#define opendir test_opendir
#define readdir test_readdir
#define closedir test_closedir
#define open test_open
#define close test_close
#define read test_read
#define ioctl test_ioctl
#define dprintf test_printf
#include "../panel_keyboard.c"
#undef opendir
#undef readdir
#undef closedir
#undef open
#undef close
#undef read
#undef ioctl
#undef dprintf

/* Use the host XKB runtime directly. No default include paths or user layout. */
struct xkb_context;
struct xkb_keymap;
extern struct xkb_context *xkb_context_new(int);
extern void xkb_context_unref(struct xkb_context *);
extern struct xkb_keymap *xkb_keymap_new_from_string(struct xkb_context *,const char *,int,int);
extern void xkb_keymap_unref(struct xkb_keymap *);
extern int xkb_keymap_key_get_syms_by_level(struct xkb_keymap *,uint32_t,uint32_t,uint32_t,
                                            const uint32_t **);

static void verify_map(int fd,uint32_t size)
{
    assert(fd==map_fd && size==sizeof keymap);
    assert(fcntl(fd,F_GET_SEALS)&F_SEAL_WRITE);
    assert((fcntl(fd,F_GETFL)&O_ACCMODE)==O_RDONLY);
    const char *text=mmap(NULL,size,PROT_READ,MAP_SHARED,fd,0);
    assert(text!=MAP_FAILED && !text[size-1]);
    struct xkb_context *ctx=xkb_context_new(3);
    assert(ctx);
    struct xkb_keymap *map=xkb_keymap_new_from_string(ctx,text,1,0);
    assert(map);
    for (uint32_t k=8;k<256;k++) {
        const uint32_t *syms=NULL;
        int n=xkb_keymap_key_get_syms_by_level(map,k,0,0,&syms);
        if (k==KEY_F1+8) assert(n==1 && syms[0]==0xffbe); /* XKB_KEY_F1 */
        else assert(n==0);
    }
    xkb_keymap_unref(map);
    xkb_context_unref(ctx);
    assert(munmap((void *)text,size)==0);
}

enum { NAME_OTHER=701, NAME_PANEL, EVENT };
static int dir_root,dir_input,available,denied,renamed,device_opens,device_closes;
static int reports,transient,open_markers,bind_markers,focus_markers,key_markers;
static struct input_event batch[16];
static DIR *test_opendir(const char *path)
{
    if (!strcmp(path,VIRTUAL_INPUT)) {
        dir_root=0;
        return (DIR *)(void *)&dir_root;
    }
    assert(!strcmp(path,VIRTUAL_INPUT "/input12"));
    dir_input=0;
    return (DIR *)(void *)&dir_input;
}
static struct dirent *test_readdir(DIR *d)
{
    static struct dirent entry;
    static const char *const roots[]={"..","input3bad","input1","input12"};
    static const char *const entries[]={"eventfoo","event5suffix","event34"};
    if (d==(DIR *)(void *)&dir_root) {
        if (dir_root>=(available ? 4 : 3)) return NULL;
        strcpy(entry.d_name,roots[dir_root++]);
    } else {
        if (dir_input>=3) return NULL;
        strcpy(entry.d_name,entries[dir_input++]);
    }
    return &entry;
}
static int test_closedir(DIR *d) { (void)d; return 0; }
static int writable_map=-1;
static int test_open(const char *path,int flags)
{
    if (sscanf(path,"/proc/self/fd/%d",&writable_map)==1) {
        assert(writable_map>=0 && (fcntl(writable_map,F_GET_SEALS)&F_SEAL_WRITE));
        assert(flags==(O_RDONLY|O_CLOEXEC));
        return open(path,flags);
    }
    assert((flags&O_ACCMODE)==O_RDONLY && (flags&O_NOFOLLOW) && (flags&O_CLOEXEC));
    if (!strcmp(path,VIRTUAL_INPUT "/input1/name")) return NAME_OTHER;
    if (!strcmp(path,VIRTUAL_INPUT "/input12/name")) return NAME_PANEL;
    assert(!strcmp(path,"/dev/input/event34") && (flags&O_NONBLOCK));
    device_opens++;
    if (denied) { errno=EACCES; return -1; }
    return EVENT;
}
static int test_close(int fd)
{
    if (fd==writable_map) { writable_map=-1; return close(fd); }
    if (fd==NAME_OTHER || fd==NAME_PANEL) return 0;
    if (fd==EVENT) { device_closes++; return 0; }
    assert(fd==map_fd);
    return close(fd);
}
static ssize_t test_read(int fd,void *out,size_t capacity)
{
    if (fd==NAME_OTHER || fd==NAME_PANEL) {
        const char *name=fd==NAME_OTHER ? PANEL_NAME "_extra\n" : PANEL_NAME "\n";
        assert(capacity>strlen(name));
        memcpy(out,name,strlen(name));
        return (ssize_t)strlen(name);
    }
    assert(fd==EVENT && !renamed && !denied);
    if (transient) { errno=transient; return -1; }
    size_t n=(size_t)reports*sizeof batch[0];
    assert(n<=capacity);
    memcpy(out,batch,n);
    reports=0;
    return (ssize_t)n;
}
static int test_ioctl(int fd,unsigned long request,void *out)
{
    assert(fd==EVENT && request==EVIOCGNAME(64));
    const char *name=renamed ? "other" : PANEL_NAME;
    strcpy(out,name);
    return (int)strlen(name)+1;
}
static int test_printf(int fd,const char *fmt,...)
{
    assert(fd==STDOUT_FILENO);
    char line[100];
    va_list ap;
    va_start(ap,fmt);
    int n=vsnprintf(line,sizeof line,fmt,ap);
    va_end(ap);
    assert(n>0 && (size_t)n<sizeof line);
    if (!strncmp(line,"GR86_PANEL_OPEN=",16)) open_markers++;
    else if (!strcmp(line,"GR86_PANEL_BIND=1\n")) bind_markers++;
    else if (!strcmp(line,"GR86_PANEL_UNBIND=1\n")) return n;
    else if (!strncmp(line,"GR86_PANEL_TARGET ",18) || !strncmp(line,"GR86_PANEL_DEVICE ",18)) {
        unsigned first,second;
        assert((sscanf(line,"GR86_PANEL_TARGET set=%u keyboards=%u",&first,&second)==2 ||
                sscanf(line,"GR86_PANEL_DEVICE down=%u focus=%u",&first,&second)==2) && first<=1);
    }
    else if (!strcmp(line,"GR86_PANEL_FOCUS=1\n") || !strcmp(line,"GR86_PANEL_FOCUS=0\n"))
        focus_markers++;
    else {
        unsigned ms,down;
        assert(sscanf(line,"GR86_PANEL_KEY ms=%u code=59 down=%u",&ms,&down)==2 && down<=1);
        key_markers++;
    }
    return n;
}

/* Mock Wayland resources, list hooks and event-loop sources. */
static int srv,loop,reader,timer,ticks,flushes;
#define PTR(type,name) ((struct type *)(void *)&(name))
struct wl_event_loop *wl_display_get_event_loop(struct wl_display *d)
{ assert(d==PTR(wl_display,srv)); return PTR(wl_event_loop,loop); }
struct wl_event_source *wl_event_loop_add_timer(struct wl_event_loop *l,
                                                wl_event_loop_timer_func_t callback,void *data)
{
    assert(l==PTR(wl_event_loop,loop) && callback==discover && !data);
    return PTR(wl_event_source,timer);
}
struct wl_event_source *wl_event_loop_add_fd(struct wl_event_loop *l,int fd,uint32_t mask,
                                             wl_event_loop_fd_func_t callback,void *data)
{
    assert(l==PTR(wl_event_loop,loop) && fd==EVENT && mask==WL_EVENT_READABLE);
    assert(callback==on_input && !data);
    return PTR(wl_event_source,reader);
}
int wl_event_source_remove(struct wl_event_source *s)
{ assert(s==input || s==discovery); return 0; }
int wl_event_source_timer_update(struct wl_event_source *s,int ms)
{ assert(s==discovery && ms==1000); ticks++; return 0; }
static uint32_t serial;
uint32_t wl_display_next_serial(struct wl_display *d)
{ assert(d==display); return ++serial; }
void wl_display_flush_clients(struct wl_display *d)
{ assert(d==display); flushes++; }
struct resource {
    struct wl_list link;
    int owner;
    wl_resource_destroy_func_t destroy;
};
static struct resource main_surface,other_surface,keyboard,foreign={.owner=1},replacement;
#define RES(name) PTR(wl_resource,name)
static int clients[2],maps,enters,modifiers,leaves,keys;
struct wl_client *wl_resource_get_client(struct wl_resource *r)
{ return PTR(wl_client,clients[((struct resource *)(void *)r)->owner]); }
struct wl_list *wl_resource_get_link(struct wl_resource *r)
{ return &((struct resource *)(void *)r)->link; }
struct wl_resource *wl_resource_from_link(struct wl_list *l)
{ return (struct wl_resource *)(void *)l; }
void wl_resource_set_implementation(struct wl_resource *r,const void *impl,void *data,
                                    wl_resource_destroy_func_t destroy)
{
    assert(impl==&keyboard_impl && !data);
    ((struct resource *)(void *)r)->destroy=destroy;
}
void wl_resource_destroy(struct wl_resource *r)
{ ((struct resource *)(void *)r)->destroy(r); }
void wl_resource_post_event(struct wl_resource *r,uint32_t op,...)
{
    va_list ap;
    va_start(ap,op);
    if (op==WL_KEYBOARD_KEYMAP) {
        assert(va_arg(ap,uint32_t)==WL_KEYBOARD_KEYMAP_FORMAT_XKB_V1);
        int fd=va_arg(ap,int);
        verify_map(fd,va_arg(ap,uint32_t));
        maps++;
    } else {
        assert(r==focused && r!=RES(foreign) && va_arg(ap,uint32_t)==serial);
        if (op==WL_KEYBOARD_ENTER || op==WL_KEYBOARD_LEAVE) {
            assert(va_arg(ap,struct wl_resource *)==target);
            if (op==WL_KEYBOARD_ENTER) {
                assert(va_arg(ap,struct wl_array *)->size==0);
                enters++;
            } else leaves++;
        } else if (op==WL_KEYBOARD_MODIFIERS) {
            for (int i=0;i<4;i++) assert(va_arg(ap,uint32_t)==0);
            modifiers++;
        } else {
            assert(op==WL_KEYBOARD_KEY);
            (void)va_arg(ap,uint32_t);
            assert(va_arg(ap,uint32_t)==59);
            assert(va_arg(ap,uint32_t)==(uint32_t)!pressed);
            keys++;
        }
    }
    va_end(ap);
}

static void queue(unsigned type,unsigned code,int value)
{
    assert(reports<16);
    batch[reports++]=(struct input_event){.type=type,.code=code,.value=value};
}
int main(void)
{
    struct wl_display *server=PTR(wl_display,srv);
    unsetenv("GR86_PANEL_KEYS");
    assert(!gr86_panel_start(server));
    setenv("GR86_PANEL_KEYS","01",1);
    assert(!gr86_panel_start(server) && !device_opens && map_fd==-1);
    setenv("GR86_PANEL_KEYS","1",1);
    assert(gr86_panel_start(server) && !device_opens && ticks==1 && previous_error==ENOENT);
    discover(NULL);
    assert(!device_opens && ticks==2 && open_markers==1);
    gr86_panel_focus(RES(main_surface));
    gr86_panel_bind(RES(foreign));
    assert(!focused && !gr86_panel_dispatch_f1(1));
    gr86_panel_bind(RES(keyboard));
    assert(maps==2 && focused==RES(keyboard) && enters==1 && modifiers==1);
    assert(gr86_panel_dispatch_f1(1) && !gr86_panel_dispatch_f1(1));
    assert(gr86_panel_dispatch_f1(0) && !gr86_panel_dispatch_f1(2));
    available=denied=1;
    discover(NULL);
    assert(!input && previous_error==EACCES);
    denied=0; renamed=1;
    discover(NULL);
    assert(!input && previous_error==ENODEV && device_closes==1);
    renamed=0;
    discover(NULL);
    assert(input && device_fd==EVENT && !previous_error && ticks==4 && open_markers==4);
    queue(EV_KEY,KEY_F2,1); queue(EV_KEY,KEY_HOME,1); queue(EV_REL,KEY_F1,1);
    queue(EV_KEY,KEY_F1,0); queue(EV_KEY,KEY_F1,1); queue(EV_KEY,KEY_F1,2);
    queue(EV_KEY,KEY_F1,1); queue(EV_SYN,SYN_REPORT,0);
    on_input(EVENT,WL_EVENT_READABLE,NULL);
    assert(pressed && keys==3 && flushes==3);
    transient=EAGAIN;
    on_input(EVENT,WL_EVENT_READABLE,NULL);
    transient=EINTR;
    on_input(EVENT,WL_EVENT_READABLE,NULL);
    transient=0;
    queue(EV_KEY,KEY_F1,0);
    on_input(EVENT,WL_EVENT_READABLE,NULL);
    assert(!pressed && keys==4 && input);
    gr86_panel_focus(RES(main_surface));
    assert(enters==1 && !leaves);
    assert(gr86_panel_dispatch_f1(1));
    gr86_panel_focus(RES(other_surface));
    assert(!pressed && !gr86_panel_dispatch_f1(0) && leaves==1 && enters==2);
    gr86_panel_focus(NULL);
    assert(!gr86_panel_dispatch_f1(1));
    gr86_panel_focus(RES(main_surface));
    queue(EV_KEY,KEY_F1,1); queue(EV_SYN,SYN_DROPPED,0); queue(EV_KEY,KEY_F1,1);
    queue(EV_SYN,SYN_REPORT,0); queue(EV_KEY,KEY_F1,0);
    on_input(EVENT,WL_EVENT_READABLE,NULL);
    assert(!pressed && keys==6 && enters==4 && leaves==3);
    assert(gr86_panel_dispatch_f1(1));
    on_input(EVENT,WL_EVENT_HANGUP,NULL);
    assert(!input && !pressed && ticks==5 && keys==7 && device_closes==2);
    discover(NULL);
    assert(input && !previous_error);
    keyboard_release(NULL,RES(keyboard));
    assert(!focused && !gr86_panel_dispatch_f1(1));
    gr86_panel_bind(RES(replacement));
    assert(focused==RES(replacement) && enters==modifiers && enters==6);
    keyboard_release(NULL,RES(replacement));
    keyboard_release(NULL,RES(foreign));
    gr86_panel_stop();
    assert(!gr86_panel_dispatch_f1(1) && !input && !discovery && map_fd==-1);
    assert(device_closes==3 && device_opens==4 && maps==3 && bind_markers==maps);
    assert(key_markers==keys && focus_markers==2*enters);
    puts("PASS panel opt-in, virtual name, late arrival, F1 XKB and edges, focus and reconnect");
    return 0;
}
