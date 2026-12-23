/* LD_PRELOAD iAP2 identification-layer shim for iPodPlayerCore.out (FEAT-001,
 * .agents/tasks/iap2-identification-shim/plan.md). One TU porting the 68RG
 * identification.c/registration.c/player.c interposition plus the fail-closed
 * readiness adapter: at a Bluetooth discovery, when the AP answerer readiness
 * markers are live, the stock registration is replaced by a stack view adding
 * the WirelessCarPlayTransport component (id 0x0300) and the
 * 0x5703/0x5702,0x4e0d,0x4e0e message lists. Every failure passes the stock
 * record through unchanged. No heap, no threads; nothing is retained past the
 * synchronous stock send. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <fcntl.h>
#include <signal.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/types.h>
#include <syslog.h>
#include <unistd.h>

/* A14 iAP2TransportInit selector, independent of player-internal enums. */
enum { CP_IAP2_BLUETOOTH=4 };

/* A14 interface library's in-memory accessory description, x86-64 only.
 * Preserve all existing components and ownership. The transport identifier
 * must be reserved by the accessory owner, unique among its transports.
 * This component describes capabilities, never identity or authentication. */
typedef struct {
    const void *values;
    uint16_t count;
} cp_id_field;

typedef struct {
    cp_id_field identifier, name, carplay, iap2;
} cp_wireless_component;

typedef struct {
    uint8_t preceding[0x118];
    cp_id_field wireless;
    uint8_t following[0x18];
} cp_accessory;

_Static_assert(sizeof(cp_id_field)==16 && offsetof(cp_id_field,count)==8 &&
               sizeof(cp_wireless_component)==64 && sizeof(cp_accessory)==0x140 &&
               offsetof(cp_accessory,wireless)==0x118, "unexpected A14 layout");

/* Only the prefix consumed by A14 iAP2ServiceDeviceDiscovered. The owner
 * must supply a valid, initialized Bluetooth registration and confirm AP
 * capability. The consumer must finish synchronously, including any sends.
 * A failed consumer may have sent some records. Never retry it in place. */
typedef struct {
    uint8_t device[0x110];
    const void *configuration;
    const cp_accessory *accessory;
} cp_registration;

_Static_assert(offsetof(cp_registration,accessory)==0x118 &&
               sizeof(cp_registration)==0x120, "unexpected A14 registration");

typedef bool (*cp_inspect_accessory)(const cp_accessory *view, void *user);
typedef bool (*cp_consume_registration)(const cp_registration *,void *);

typedef int (*cp_calc_length)(const cp_wireless_component *, uint16_t *);

static bool cp_with_wireless_transport(const cp_accessory *stock, uint16_t identifier,
    const char *name, cp_inspect_accessory consume, void *user)
{
    if (!stock || !identifier || !name || !consume || stock->wireless.values ||
        stock->wireless.count) return false;
    size_t n=strlen(name);
    if (!n || n>255) return false;
    cp_calc_length calc=(cp_calc_length)dlsym(RTLD_NEXT,
        "iAP2CalcLengthiAP2WirelessCarPlayTransportComponent");
    if (!calc) return false;
    const uint8_t present=1;
    cp_wireless_component item={{&identifier,1},{&name,1},{&present,1},{&present,1}};
    uint16_t size=0;
    /* Identifier and name, two presence flags, four TLV headers. */
    if (calc(&item,&size) || size!=n+19) return false;
    cp_accessory view;
    memcpy(&view,stock,sizeof view);
    view.wireless.values=&item;
    view.wireless.count=1;
    return consume(&view,user);
}

typedef struct {
    cp_registration view;
    cp_consume_registration consume;
    void *user;
} registration_context;

static bool forward_registration(const cp_accessory *view,void *user)
{
    registration_context *c=user;
    c->view.accessory=view;
    return c->consume(&c->view,c->user);
}

static bool bluetooth_view(const cp_registration *stock,bool service,
    uint16_t identifier,const char *name,cp_consume_registration consume,void *user)
{
    if (!stock || !stock->configuration || !stock->accessory || !consume) return false;
    uint32_t transport;
    memcpy(&transport,(const uint8_t *)stock->configuration+8,sizeof transport);
    if (transport!=CP_IAP2_BLUETOOTH) return false;
    const uint8_t *prefix=stock->accessory->preceding;
    cp_id_field legacy,bt,id;
    memcpy(&legacy,prefix+0x90,sizeof legacy);
    memcpy(&bt,prefix+0x108,sizeof bt);
    /* The live player supplies BOTH layouts. Only the service IPC sender
     * reads the modern field unconditionally. A direct generator may prefer
     * legacy, so preserve its original refusal. Never erase either field. */
    if (bt.count!=1 || !bt.values) return false;
    if ((legacy.values || legacy.count) &&
        !(service && legacy.values && legacy.count==1)) return false;
    memcpy(&id,(const uint8_t *)bt.values+0x10,sizeof id);
    if (id.count!=1 || !id.values) return false;
    uint16_t existing;
    memcpy(&existing,id.values,sizeof existing);
    if (existing==identifier) return false;
    registration_context c={.view=*stock,.consume=consume,.user=user};
    return cp_with_wireless_transport(stock->accessory,identifier,name,
                                      forward_registration,&c);
}

/* These two lengths count bytes, not entries. IDs enter the A14 generator
 * as native uint16_t values. It performs the network-order conversion.
 * Bound temporary storage and preserve adjacent fields (including current). */
enum { MAX_MESSAGE_IDS=256 };
static bool extend_messages(uint8_t *slot,uint16_t *scratch,
                            const uint16_t *extra,size_t n)
{
    const void *source;
    uint16_t bytes;
    memcpy(&source,slot,sizeof source);
    memcpy(&bytes,slot+8,sizeof bytes);
    if ((bytes&1) || (bytes && !source) || bytes>MAX_MESSAGE_IDS*2) return false;
    size_t count=bytes/2;
    if (bytes) memcpy(scratch,source,bytes);
    for (size_t i=0;i<n;i++) {
        size_t j=0;
        while (j<count && scratch[j]!=extra[i]) j++;
        if (j!=count) continue;
        if (count==MAX_MESSAGE_IDS) return false;
        scratch[count++]=extra[i];
    }
    bytes=(uint16_t)(count*2);
    memcpy(slot,&scratch,sizeof scratch);
    memcpy(slot+8,&bytes,sizeof bytes);
    return true;
}

static bool cp_with_setup_messages(const cp_accessory *stock,cp_inspect_accessory consume,void *user)
{
    if (!stock || !consume) return false;
    const uint16_t sent[]={0x5703},received[]={0x5702,0x4e0d,0x4e0e};
    uint16_t tx[MAX_MESSAGE_IDS],rx[MAX_MESSAGE_IDS];
    cp_accessory view;
    memcpy(&view,stock,sizeof view);
    if (!extend_messages(view.preceding+0x30,tx,sent,1) ||
        !extend_messages(view.preceding+0x40,rx,received,3)) return false;
    return consume(&view,user);
}

static bool add_setup_lists(const cp_registration *view,void *user)
{
    registration_context *c=user;
    c->view=*view;
    return cp_with_setup_messages(view->accessory,forward_registration,c);
}

static bool cp_with_wireless_setup(const cp_registration *stock,uint16_t identifier,
                            const char *name,cp_consume_registration consume,void *user)
{
    if (!consume) return false;
    registration_context c={.consume=consume,.user=user};
    return bluetooth_view(stock,true,identifier,name,add_setup_lists,&c);
}

/* registration.c single-send discipline. */
typedef struct {
    uint16_t identifier;
    const char *name;
    bool ap_supported;
    bool callbacks_installed;
    bool wifi_reply_supported;
} cp_registration_options;

typedef enum {
    CP_REGISTRATION_UNSENT,
    CP_REGISTRATION_STOCK,
    CP_REGISTRATION_EXTENDED
} cp_registration_path;

typedef int (*cp_registration_sender)(const int *,const cp_registration *);

typedef struct {
    const int *context;
    cp_registration_path path;
    int result;
    cp_registration_sender send;
} submission;

static bool submit_extended(const cp_registration *view,void *user)
{
    submission *s=user;
    if (s->path!=CP_REGISTRATION_UNSENT) return false;
    /* Record the attempt before entering the factory multi-record sender.
     * Even a failure may have written the first part of the registration. */
    s->path=CP_REGISTRATION_EXTENDED;
    s->result=s->send(s->context,view);
    return s->result==0;
}

static int cp_register_via(const int *context,const cp_registration *stock,
                    const cp_registration_options *options,cp_registration_path *path,
                    cp_registration_sender send)
{
    if (path) *path=CP_REGISTRATION_UNSENT;
    if (!send || !context || !stock || !stock->configuration || !stock->accessory) return -1;
    submission s={context,CP_REGISTRATION_UNSENT,-1,send};
    if (options && options->ap_supported && options->callbacks_installed &&
        options->wifi_reply_supported)
        cp_with_wireless_setup(stock,options->identifier,options->name,submit_extended,&s);
    if (s.path==CP_REGISTRATION_UNSENT) {
        s.path=CP_REGISTRATION_STOCK;
        s.result=send(context,stock);
    }
    if (path) *path=s.path;
    return s.result;
}

/* Work Item 3 readiness adapter: fail-closed probes of the AP profile and
 * the answerer liveness marker, evaluated synchronously at each discovery. */
#define AP_PROFILE_PATH "/dev/shm/gr86-install/ap-profile.json"
#define ANSWERER_READY_PATH "/dev/shm/gr86-ap-answerer.ready"

typedef struct {
    bool ap_start_available;
    bool callbacks_installed;
    bool wifi_reply_available;
    uint16_t wireless_id;
} gr86_registration_readiness;

static uint64_t fnv1a64(const uint8_t *bytes, size_t n) {
    uint64_t hash=1469598103934665603ULL;
    while (n--) hash=(hash ^ *bytes++) * 1099511628211ULL;
    return hash;
}

/* Same minimal extraction rules as gr86_ap_answerer.c load_profile. */
static int json_string(const char *text, const char *key, char *out, size_t capacity) {
    char pattern[40];
    snprintf(pattern, sizeof pattern, "\"%s\"", key);
    const char *at = strstr(text, pattern);
    if (!at || !(at = strchr(at + strlen(pattern), ':')) || !(at = strchr(at, '"')))
        return -1;
    const char *end = strchr(++at, '"');
    if (!end || (size_t)(end - at) >= capacity || memchr(at, '\\', end - at))
        return -1;
    memcpy(out, at, end - at);
    out[end - at] = 0;
    return 0;
}

static bool gr86_read_registration_readiness(gr86_registration_readiness *out)
{
    char text[512];
    int fd=open(AP_PROFILE_PATH,O_RDONLY);
    if (fd<0) return false;
    ssize_t length=read(fd,text,sizeof text-1);
    close(fd);
    if (length<=0) return false;
    text[length]=0;
    char ssid[33],passphrase[64];
    if (json_string(text,"ssid",ssid,sizeof ssid) ||
        json_string(text,"passphrase",passphrase,sizeof passphrase)) return false;
    const char *at=strstr(text,"\"channel\"");
    if (!at || !(at=strchr(at,':'))) return false;
    ++at;
    while (*at==' ' || *at=='\t') ++at;
    char *end;
    unsigned long channel=strtoul(at,&end,10);
    if (end==at || !channel) return false;
    if (!strlen(ssid) || strlen(passphrase)<8) return false;
    for (size_t i=0;i<strlen(passphrase);i++)
        if (passphrase[i]<32 || passphrase[i]>126) return false;
    uint64_t fnv=fnv1a64((const uint8_t *)text,(size_t)length);
    char marker[64];
    fd=open(ANSWERER_READY_PATH,O_RDONLY);
    if (fd<0) return false;
    length=read(fd,marker,sizeof marker-1);
    close(fd);
    if (length<=0) return false;
    marker[length]=0;
    unsigned long version,pid,generation;
    unsigned long long token;
    if (sscanf(marker,"%lu %lu %lu %llu",&version,&pid,&generation,&token)!=4 ||
        version!=1 || !generation || kill((pid_t)pid,0) || token!=(unsigned long long)fnv)
        return false;
    out->ap_start_available=true;
    out->callbacks_installed=true;
    out->wifi_reply_available=true;
    out->wireless_id=0x0300;
    return true;
}

static bool gr86_owner_registration(const cp_registration *record,
                                    cp_registration_options *offer)
{
    if (!record || !record->configuration || !record->accessory || !offer)
        return false;

    gr86_registration_readiness ready={0};
    if (!gr86_read_registration_readiness(&ready) ||
        !ready.ap_start_available || !ready.callbacks_installed ||
        !ready.wifi_reply_available || !ready.wireless_id)
        return false;

    uint32_t transport=0;
    memcpy(&transport,(const uint8_t *)record->configuration+8,sizeof transport);
    if (transport!=CP_IAP2_BLUETOOTH) return false;

    /* The A14 player has both legacy and modern Bluetooth entries. The
     * service IPC sender reads the modern entry at +0x108. The builder
     * checks its full layout before sending. Reject the visible collision
     * and an already-present wireless component here as well. */
    const cp_accessory *a=record->accessory;
    if (a->wireless.values || a->wireless.count) return false;
    cp_id_field bt,id;
    memcpy(&bt,a->preceding+0x108,sizeof bt);
    if (bt.count!=1 || !bt.values) return false;
    memcpy(&id,(const uint8_t *)bt.values+0x10,sizeof id);
    if (id.count!=1 || !id.values) return false;
    uint16_t existing=0;
    memcpy(&existing,id.values,sizeof existing);
    if (existing==ready.wireless_id) return false;

    /* Same accessory capability may be declared to multiple phones. Actual
     * 5702 subscription/5703 reply will bind to one selected local ID. */
    *offer=(cp_registration_options){
        .identifier=ready.wireless_id,
        .name="Wireless CarPlay Transport",
        .ap_supported=true,
        .callbacks_installed=true,
        .wifi_reply_supported=true
    };
    return true;
}

/* Initial identification precedes the phone's AA05 authentication result.
 * The readiness adapter authorizes a Bluetooth registration only when AP
 * start-on-demand, callbacks, and Wi-Fi reply are available. The later 5703
 * credential sender must require real AA05 and a current AP. The strings and
 * ID must remain valid through the synchronous stock send. Never infer
 * authorization from the record or from LD_PRELOAD alone. */
__attribute__((visibility("default")))
int iAP2ServiceDeviceDiscovered(const int *context, const cp_registration *record)
{
    cp_registration_sender original=(cp_registration_sender)dlsym(RTLD_NEXT,
                                             "iAP2ServiceDeviceDiscovered");
    if (!original || original==iAP2ServiceDeviceDiscovered) return -1;

    cp_registration_options offer={0};
    if (!gr86_owner_registration(record,&offer))
        return original(context,record);

    /* cp_register_via falls back to the original record if construction
     * fails before a send. Its path prevents a second send after a partial
     * extended submission, even when the original sender returns an error. */
    cp_registration_path path;
    return cp_register_via(context,record,&offer,&path,original);
}

__attribute__((constructor)) static void gr86_cp_ident_shim_init(void) {
    char comm[64] = "?";
    FILE *f = fopen("/proc/self/comm", "r");
    if (f) {
        if (fgets(comm, sizeof comm, f))
            comm[strcspn(comm, "\n")] = 0;
        fclose(f);
    }
    openlog("gr86-cp-ident-shim", LOG_PID, LOG_USER);
    syslog(LOG_INFO, "GR86_CP_IDENT_CONSTRUCTOR comm=%s pid=%d", comm, getpid());
    closelog();
    /* The stock image has no journalctl (DLT-bridged journal), so also append
       the marker to a tmpfs file the bench can grep. */
    FILE *log = fopen("/dev/shm/gr86_cp_ident_shim.log", "a");
    if (log) {
        fprintf(log, "GR86_CP_IDENT_CONSTRUCTOR comm=%s pid=%d\n", comm, getpid());
        fclose(log);
    }
    fprintf(stderr, "GR86_CP_IDENT_CONSTRUCTOR comm=%s pid=%d\n", comm, getpid());
}
