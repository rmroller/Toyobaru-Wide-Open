/* LD_PRELOAD tracer: logs every carplay.cfg key read through the plugin's
 * adit::carplay::IConfiguration (GetItem/GetNumber) and the exported
 * AirPlayGetConfigCString/AirPlayGetConfigItem wrappers, then forwards to the
 * real implementation in libcarplay-plugin.so. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct {                    /* libstdc++ C++11 std::string layout */
    char *ptr;
    unsigned long len;
    char local[16];
} std_string;

static void str_set(std_string *s, const char *data) {
    unsigned long len = strlen(data);
    s->len = len;
    if (len <= 15) {
        s->ptr = s->local;
    } else {
        s->ptr = malloc(len + 1);
    }
    memcpy(s->ptr, data, len + 1);
}

#define GETITEM "_ZNK4adit7carplay14IConfiguration7GetItemERKNSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEEES9_"
#define GETNUMBER "_ZNK4adit7carplay14IConfiguration9GetNumberERKNSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEEEl"
#define PLUGIN "/lib64/libcarplay-plugin.so"

static void *resolve(const char *name) {
    void *fn = dlsym(RTLD_NEXT, name);
    if (!fn) {                  /* provider may be dlopen'd outside global scope */
        void *handle = dlopen(PLUGIN, RTLD_NOW | RTLD_NOLOAD);
        if (handle)
            fn = dlsym(handle, name);
    }
    return fn;
}

typedef void (*getitem_fn)(std_string *, void *, const std_string *, const std_string *);
typedef long long (*getnumber_fn)(void *, const std_string *, long long);
typedef const char *(*getcstring_fn)(const char *, char *, unsigned long, int *);

__asm__(".globl " GETITEM "\n.set " GETITEM ", trace_getitem");
void trace_getitem(std_string *ret, void *self, const std_string *key, const std_string *def) {
    static getitem_fn real;
    if (!real)
        real = (getitem_fn)resolve(GETITEM);
    if (!real) {                /* no provider loaded: observe only, use default */
        str_set(ret, def->ptr);
        fprintf(stderr, "CFGTRACE GetItem %s (no provider, default \"%s\")\n", key->ptr, def->ptr);
        return;
    }
    real(ret, self, key, def);
    fprintf(stderr, "CFGTRACE GetItem %s = \"%s\" (default \"%s\")\n",
            key->ptr, ret->ptr ? ret->ptr : "", def->ptr);
}

__asm__(".globl " GETNUMBER "\n.set " GETNUMBER ", trace_getnumber");
long long trace_getnumber(void *self, const std_string *key, long long def) {
    static getnumber_fn real;
    if (!real)
        real = (getnumber_fn)resolve(GETNUMBER);
    if (!real) {                /* no provider loaded: observe only, use default */
        fprintf(stderr, "CFGTRACE GetNumber %s (no provider, default %lld)\n", key->ptr, def);
        return def;
    }
    long long value = real(self, key, def);
    fprintf(stderr, "CFGTRACE GetNumber %s = %lld (default %lld)\n", key->ptr, value, def);
    return value;
}

const char *AirPlayGetConfigCString(const char *key, char *out, unsigned long out_len, int *err) {
    static getcstring_fn real;
    if (!real)
        real = (getcstring_fn)resolve("AirPlayGetConfigCString");
    if (!real) {                /* no plugin loaded: observe the request only */
        if (out && out_len)
            out[0] = 0;
        if (err)
            *err = 0;
        fprintf(stderr, "CFGTRACE AirPlayGetConfigCString %s (no provider)\n", key);
        return out;
    }
    const char *result = real(key, out, out_len, err);
    fprintf(stderr, "CFGTRACE AirPlayGetConfigCString %s -> \"%s\"\n", key, out);
    return result;
}

