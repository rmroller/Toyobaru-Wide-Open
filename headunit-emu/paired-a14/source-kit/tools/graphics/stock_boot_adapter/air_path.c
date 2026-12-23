/* Optional host-side TCG execution labels for the isolated A14 pair.
 * Match the instruction and its aligned 128-byte region in the current
 * executable page. For selected Screen and panel calls classify the return as
 * zero/nonzero only. No parameters, register contents or traffic are logged. */
#define _GNU_SOURCE
#include <qemu-plugin.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdatomic.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

QEMU_PLUGIN_EXPORT int qemu_plugin_version = QEMU_PLUGIN_VERSION;

struct site {
    const char *label;
    unsigned offset;
    unsigned char code[16]; /* local staged input only, centered at [7] */
    const char *digest;
    bool screen_result;
    atomic_uint hits;
    struct site *next;
};
static struct site sites[] = {
#include "air_sites.inc"
};
static struct site *buckets[128];
static int output = -1;
static uint64_t began;
static struct qemu_plugin_register *rax[4];
static bool found_rax[4];

static void init_cpu(unsigned cpu, void *data)
{
    (void)data;
    if (cpu >= G_N_ELEMENTS(rax)) return;
    GArray *regs = qemu_plugin_get_registers();
    for (guint i = 0; i < regs->len; ++i) {
        qemu_plugin_reg_descriptor r = g_array_index(regs, qemu_plugin_reg_descriptor, i);
        /* In QEMU 11.1 a writable register at gdb index zero (RAX)
         * has a valid null-valued handle. Track discovery separately. */
        if (r.name && (!strcmp(r.name, "rax") || !strcmp(r.name, "eax"))) {
            rax[cpu] = r.handle;
            found_rax[cpu] = true;
        }
    }
    g_array_free(regs, TRUE);
}

static const char *classify(unsigned cpu)
{
    const char *value = " rc=unknown";
    if (cpu >= G_N_ELEMENTS(rax) || !found_rax[cpu]) return value;
    GByteArray *bytes = g_byte_array_sized_new(8);
    if (qemu_plugin_read_register(rax[cpu], bytes) && bytes->len >= 4) {
        uint32_t low;
        memcpy(&low, bytes->data, sizeof(low));
        value = low ? " rc=nonzero" : " rc=zero";
    }
    g_byte_array_unref(bytes);
    return value;
}

static uint64_t ms(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
}

static void executed(unsigned cpu, void *data)
{
    struct site *site = data;
    unsigned n = atomic_fetch_add_explicit(&site->hits, 1, memory_order_relaxed) + 1;
    /* Bound output for polling loops and shared library sites. */
    if (n > 24 && (n & (n - 1)) != 0) return;
    int saved = errno;
    char line[128];
    int k = snprintf(line, sizeof(line), "GR86_AIR_EXEC ms=%" PRIu64 " event=%s n=%u%s\n",
                     ms() - began, site->label, n, site->screen_result ? classify(cpu) : "");
    if (k > 0 && (size_t)k < sizeof(line)) {
        ssize_t written = write(output, line, k);
        (void)written;
    }
    errno = saved;
}

/* A TC block can end at a call. Use both sides of the selected instruction
 * within this block only. Short blocks with no reliable fingerprint are
 * left unobserved. An absent marker never proves an absent execution. */
static bool match(struct qemu_plugin_tb *tb, size_t count, size_t i,
                  uint64_t pc, const struct site *site)
{
    unsigned matched = 0;
    for (size_t j = i; j < count; ++j) {
        const struct qemu_plugin_insn *insn = qemu_plugin_tb_get_insn(tb, j);
        uint64_t delta = qemu_plugin_insn_vaddr(insn) - pc;
        if (delta != matched || delta >= 9) break;
        unsigned char data[16];
        size_t n = qemu_plugin_insn_data(insn, data, 9 - delta);
        if (!n || memcmp(data, site->code + 7 + delta, n)) return false;
        matched += n;
    }
    if (matched >= 8) return true;
    unsigned prior = 0;
    for (size_t j = i; j > 0 && prior < 7; --j) {
        const struct qemu_plugin_insn *insn = qemu_plugin_tb_get_insn(tb, j - 1);
        uint64_t delta = pc - qemu_plugin_insn_vaddr(insn);
        unsigned char data[16];
        size_t n = qemu_plugin_insn_data(insn, data, sizeof(data));
        if (!n || delta != prior + n) break;
        size_t use = n < 7 - prior ? n : 7 - prior;
        if (memcmp(data + n - use, site->code + 7 - prior - use, use)) return false;
        prior += use;
    }
    return matched + prior >= 4;
}

/* The first few bytes of unrelated functions can be identical at the same
 * page offset. Before arming any callback, check the complete aligned code
 * fingerprint. This never crosses the translated instruction's page. */
static bool verified_text(uint64_t pc, const struct site *site)
{
    GByteArray *text = g_byte_array_sized_new(128);
    bool ok = qemu_plugin_read_memory_vaddr(pc & ~UINT64_C(127), text, 128);
    if (ok && text->len == 128) {
        char *digest = g_compute_checksum_for_data(G_CHECKSUM_SHA256, text->data, text->len);
        ok = digest && !strcmp(digest, site->digest);
        g_free(digest);
    } else ok = false;
    g_byte_array_unref(text);
    return ok;
}

static void translation(struct qemu_plugin_tb *tb, void *unused)
{
    (void)unused;
    size_t count = qemu_plugin_tb_n_insns(tb);
    if (!count) return;
    uint64_t first = qemu_plugin_tb_vaddr(tb);
    uint64_t last = qemu_plugin_insn_vaddr(qemu_plugin_tb_get_insn(tb, count - 1));
    if (last < first || last - first > 8192 || first >> 63) return;
    for (uint64_t block = first >> 5; block <= last >> 5; ++block) {
        for (struct site *s = buckets[block & 127]; s; s = s->next) {
            uint64_t pc = (block << 5) | (s->offset & 31);
            if (pc < first || pc > last) continue;
            for (size_t i = 0; i < count; ++i) {
                struct qemu_plugin_insn *insn = qemu_plugin_tb_get_insn(tb, i);
                uint64_t addr = qemu_plugin_insn_vaddr(insn);
                if (addr > pc) break;
                if (addr != pc) continue;
                if (match(tb, count, i, pc, s) && verified_text(pc, s))
                    qemu_plugin_register_vcpu_insn_exec_cb(insn, executed, s->screen_result ?
                                                           QEMU_PLUGIN_CB_R_REGS : QEMU_PLUGIN_CB_NO_REGS, s);
                break;
            }
        }
    }
}

QEMU_PLUGIN_EXPORT int qemu_plugin_install(qemu_plugin_id_t id, const qemu_info_t *info,
                                           int argc, char **argv)
{
    const char *prefix = "log=/opt/out/qnx-linux-vmvga.";
    if (!info->system_emulation || strcmp(info->target_name, "x86_64") ||
        argc != 1 || strncmp(argv[0], prefix, strlen(prefix)) ||
        strstr(argv[0], "..") || !g_str_has_suffix(argv[0], "/qnx-air-path.log"))
        return -1;
    output = open(argv[0] + 4, O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (output < 0) return -1;
    began = ms();
    for (size_t i = 0; i < G_N_ELEMENTS(sites); ++i) {
        unsigned b = sites[i].offset >> 5;
        sites[i].next = buckets[b];
        buckets[b] = &sites[i];
    }
    dprintf(output, "GR86_AIR_EXEC observer=ready sites=%zu\n", G_N_ELEMENTS(sites));
    qemu_plugin_register_vcpu_init_cb(id, init_cpu, NULL);
    qemu_plugin_register_vcpu_tb_trans_cb(id, translation, NULL);
    return 0;
}
