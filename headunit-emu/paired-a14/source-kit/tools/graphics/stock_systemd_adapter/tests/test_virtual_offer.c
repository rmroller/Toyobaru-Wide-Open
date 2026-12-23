/* No guest or actual command lines. The ordinary production module is
 * disabled, even for the private query, because it never links this file. */
#define _GNU_SOURCE
#include <assert.h>
#include "../observe/virtual-offer.c"

static bool query(const char *s)
{
    char copy[512];
    assert(strlen(s)<sizeof copy);
    return private_query(strcpy(copy,s));
}

int main(void)
{
    assert(query("ro gr86.bench_compare=1 gr86.virtual_capabilities=1\n"));
    assert(query("gr86.virtual_capabilities=1\tgr86.bench_compare=1 ro\n"));
    assert(!query("gr86.bench_compare=1\n"));
    assert(!query("gr86.virtual_capabilities=1\n"));
    assert(!query("gr86.bench_compare=1 gr86.virtual_capabilities=1x\n"));
    assert(!query("gr86.bench_compare=1 gr86.virtual_capabilities=0 gr86.virtual_capabilities=1\n"));
    assert(!query("gr86.bench_compare=1 gr86.virtual_capabilities=1 gr86.bench_compare=1\n"));
    assert(!query("gr86.controller_fixture=1 gr86.virtual_capabilities=1 gr86.bench_compare=1\n"));
    gr86_registration_readiness ready={0};
    assert(!gr86_read_registration_readiness(&ready));
    assert(!ready.ap_start_available && !ready.callbacks_installed && !ready.wifi_reply_available);
    return 0;
}
