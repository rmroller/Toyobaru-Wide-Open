/*
 * test_wfd_v42.c
 *
 * Host ABI & regression test suite for qnx_dual_wfd_screen_proxy_v42.c.
 */

#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif

#include <assert.h>
#include <dlfcn.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

typedef uint8_t WFDuint8;
typedef int32_t WFDint;
typedef float WFDfloat;
typedef uint32_t WFDbitfield;
typedef uint32_t WFDHandle;
typedef uint64_t WFDtime;
typedef void *WFDEGLDisplay;
typedef void *WFDEGLSync;
typedef void *WFDEGLImage;
typedef WFDHandle WFDNativeStreamType;
typedef WFDHandle WFDDevice;
typedef WFDHandle WFDPort;
typedef WFDHandle WFDPortMode;
typedef WFDHandle WFDPipeline;
typedef WFDHandle WFDSource;
typedef WFDHandle WFDMask;
typedef uint32_t WFDErrorCode;
typedef uint32_t WFDCommitType;
typedef uint32_t WFDPortConfigAttrib;
typedef uint32_t WFDPipelineConfigAttrib;
typedef uint32_t WFDTransition;

typedef struct {
    WFDint offsetX;
    WFDint offsetY;
    WFDint width;
    WFDint height;
} WFDRect;

enum {
    SDK_IMAGE_SIZE = 0x68,
    WFD_INVALID_HANDLE = 0,
    WFD_ERROR_NONE = 0x0000,
    WFD_ERROR_OUT_OF_MEMORY = 0x7510,
    WFD_ERROR_ILLEGAL_ARGUMENT = 0x7511,
    WFD_ERROR_BAD_DEVICE = 0x7516,
    WFD_ERROR_BAD_HANDLE = 0x7517,
    WFD_COMMIT_ENTIRE_DEVICE = 0x7550,
    WFD_COMMIT_ENTIRE_PORT = 0x7551,
    WFD_COMMIT_PIPELINE = 0x7552,
    WFD_PORT_ID = 0x7620,
    WFD_PORT_PIPELINE_ID_COUNT = 0x7632,
    WFD_PORT_BINDABLE_PIPELINE_IDS = 0x7633,
    WFD_PIPELINE_ID = 0x7720,
    WFD_PIPELINE_PORTID = 0x7721
};

typedef struct {
    int create_images_calls;
    int create_images_split_rejected;
    int create_images_last_count;
    int destroy_images_calls;
    int destroy_images_total_elements;
    int create_source_calls;
    int create_source_accepted;
    int create_source_rejected_usage;
    int create_source_rejected_identity;
    uint32_t last_source_flags;
    uint32_t last_source_usage;
    int destroy_source_calls;
    int bind_source_calls;
    int mask_calls;
    int vsync_calls;
    int commit_calls;
    int port_destroyed;
    int device_destroyed;
} mock_stats_t;

typedef struct {
    int (*wfdEnumerateDevices)(WFDint *, WFDint, const WFDint *);
    WFDDevice (*wfdCreateDevice)(WFDint, const WFDint *);
    WFDErrorCode (*wfdDestroyDevice)(WFDDevice);
    WFDErrorCode (*wfdGetError)(WFDDevice);
    WFDint (*wfdEnumeratePorts)(WFDDevice, WFDint *, WFDint, const WFDint *);
    WFDPort (*wfdCreatePort)(WFDDevice, WFDint, const WFDint *);
    void (*wfdDestroyPort)(WFDDevice, WFDPort);
    WFDint (*wfdGetPortModes)(WFDDevice, WFDPort, WFDPortMode *, WFDint);
    void (*wfdSetPortMode)(WFDDevice, WFDPort, WFDPortMode);
    WFDPortMode (*wfdGetCurrentPortMode)(WFDDevice, WFDPort);
    WFDint (*wfdGetPortAttribi)(WFDDevice, WFDPort, WFDPortConfigAttrib);
    void (*wfdGetPortAttribiv)(WFDDevice, WFDPort, WFDPortConfigAttrib, WFDint, WFDint *);
    WFDint (*wfdEnumeratePipelines)(WFDDevice, WFDint *, WFDint, const WFDint *);
    WFDPipeline (*wfdCreatePipeline)(WFDDevice, WFDint, const WFDint *);
    void (*wfdDestroyPipeline)(WFDDevice, WFDPipeline);
    WFDint (*wfdGetPipelineAttribi)(WFDDevice, WFDPipeline, WFDPipelineConfigAttrib);
    void (*wfdGetPipelineAttribiv)(WFDDevice, WFDPipeline, WFDPipelineConfigAttrib, WFDint, WFDint *);
    void (*wfdBindPipelineToPort)(WFDDevice, WFDPort, WFDPipeline);
    WFDErrorCode (*wfdCreateWFDEGLImagesQNX)(WFDDevice, WFDint, WFDint, WFDint, WFDint, WFDint, WFDEGLImage *);
    WFDErrorCode (*wfdDestroyWFDEGLImagesQNX)(WFDDevice, WFDint, WFDEGLImage *);
    WFDSource (*wfdCreateSourceFromImage)(WFDDevice, WFDPipeline, WFDEGLImage, const WFDint *);
    void (*wfdDestroySource)(WFDDevice, WFDSource);
    void (*wfdBindSourceToPipeline)(WFDDevice, WFDPipeline, WFDSource, WFDTransition, const WFDRect *);
    WFDMask (*wfdCreateMaskFromImage)(WFDDevice, WFDPipeline, WFDEGLImage, const WFDint *);
    WFDMask (*wfdCreateMaskFromStream)(WFDDevice, WFDPipeline, WFDNativeStreamType, const WFDint *);
    void (*wfdDestroyMask)(WFDDevice, WFDMask);
    void (*wfdBindMaskToPipeline)(WFDDevice, WFDPipeline, WFDMask, WFDTransition);
    WFDErrorCode (*wfdWaitForVSyncQNX)(WFDDevice, WFDPort);
    void (*wfdDeviceCommit)(WFDDevice, WFDCommitType, WFDHandle);
} wfd_api_t;

typedef struct {
    void (*reset_control)(int fail_seq, int null_seq, int reg190);
    void (*get_stats)(mock_stats_t *out);
    uint64_t (*get_svga_identity)(void);
    int (*get_live_images)(void);
} mock_ctrl_t;

static void *must_sym(void *lib, const char *name)
{
    void *s = dlsym(lib, name);
    if (!s) {
        fprintf(stderr, "Missing symbol %s: %s\n", name, dlerror());
        exit(1);
    }
    return s;
}

#define LOAD_SYM(lib, obj, field) \
    do {                          \
        void *s__ = must_sym((lib), #field); \
        memcpy(&(obj).field, &s__, sizeof((obj).field)); \
    } while (0)

static wfd_api_t g_wfd;
static mock_ctrl_t g_cid_ctrl;
static mock_ctrl_t g_meter_ctrl;

static void load_all(const char *proxy_so, const char *cid_so, const char *meter_so)
{
    void *h_cid = dlopen(cid_so, RTLD_LOCAL | RTLD_NOW);
    void *h_meter = dlopen(meter_so, RTLD_LOCAL | RTLD_NOW);
    void *h_proxy = dlopen(proxy_so, RTLD_LOCAL | RTLD_NOW);
    if (!h_cid || !h_meter || !h_proxy) {
        fprintf(stderr, "dlopen failed: %s\n", dlerror());
        exit(1);
    }

    LOAD_SYM(h_proxy, g_wfd, wfdEnumerateDevices);
    LOAD_SYM(h_proxy, g_wfd, wfdCreateDevice);
    LOAD_SYM(h_proxy, g_wfd, wfdDestroyDevice);
    LOAD_SYM(h_proxy, g_wfd, wfdGetError);
    LOAD_SYM(h_proxy, g_wfd, wfdEnumeratePorts);
    LOAD_SYM(h_proxy, g_wfd, wfdCreatePort);
    LOAD_SYM(h_proxy, g_wfd, wfdDestroyPort);
    LOAD_SYM(h_proxy, g_wfd, wfdGetPortModes);
    LOAD_SYM(h_proxy, g_wfd, wfdSetPortMode);
    LOAD_SYM(h_proxy, g_wfd, wfdGetCurrentPortMode);
    LOAD_SYM(h_proxy, g_wfd, wfdGetPortAttribi);
    LOAD_SYM(h_proxy, g_wfd, wfdGetPortAttribiv);
    LOAD_SYM(h_proxy, g_wfd, wfdEnumeratePipelines);
    LOAD_SYM(h_proxy, g_wfd, wfdCreatePipeline);
    LOAD_SYM(h_proxy, g_wfd, wfdDestroyPipeline);
    LOAD_SYM(h_proxy, g_wfd, wfdGetPipelineAttribi);
    LOAD_SYM(h_proxy, g_wfd, wfdGetPipelineAttribiv);
    LOAD_SYM(h_proxy, g_wfd, wfdBindPipelineToPort);
    LOAD_SYM(h_proxy, g_wfd, wfdCreateWFDEGLImagesQNX);
    LOAD_SYM(h_proxy, g_wfd, wfdDestroyWFDEGLImagesQNX);
    LOAD_SYM(h_proxy, g_wfd, wfdCreateSourceFromImage);
    LOAD_SYM(h_proxy, g_wfd, wfdDestroySource);
    LOAD_SYM(h_proxy, g_wfd, wfdBindSourceToPipeline);
    LOAD_SYM(h_proxy, g_wfd, wfdCreateMaskFromImage);
    LOAD_SYM(h_proxy, g_wfd, wfdCreateMaskFromStream);
    LOAD_SYM(h_proxy, g_wfd, wfdDestroyMask);
    LOAD_SYM(h_proxy, g_wfd, wfdBindMaskToPipeline);
    LOAD_SYM(h_proxy, g_wfd, wfdWaitForVSyncQNX);
    LOAD_SYM(h_proxy, g_wfd, wfdDeviceCommit);

    {
        void *r0 = must_sym(h_cid, "mock_reset_control");
        void *g0 = must_sym(h_cid, "mock_get_stats");
        void *i0 = must_sym(h_cid, "mock_get_svga_identity");
        void *l0 = must_sym(h_cid, "mock_get_live_images");
        memcpy(&g_cid_ctrl.reset_control, &r0, sizeof(r0));
        memcpy(&g_cid_ctrl.get_stats, &g0, sizeof(g0));
        memcpy(&g_cid_ctrl.get_svga_identity, &i0, sizeof(i0));
        memcpy(&g_cid_ctrl.get_live_images, &l0, sizeof(l0));

        void *r1 = must_sym(h_meter, "mock_reset_control");
        void *g1 = must_sym(h_meter, "mock_get_stats");
        void *i1 = must_sym(h_meter, "mock_get_svga_identity");
        void *l1 = must_sym(h_meter, "mock_get_live_images");
        memcpy(&g_meter_ctrl.reset_control, &r1, sizeof(r1));
        memcpy(&g_meter_ctrl.get_stats, &g1, sizeof(g1));
        memcpy(&g_meter_ctrl.get_svga_identity, &i1, sizeof(i1));
        memcpy(&g_meter_ctrl.get_live_images, &l1, sizeof(l1));
    }
}

static void check_true(int cond, const char *msg)
{
    if (!cond) {
        fprintf(stderr, "FAIL: %s\n", msg);
        exit(1);
    }
}

static uint64_t read_u64(const void *p, size_t off)
{
    uint64_t v = 0;
    memcpy(&v, (const uint8_t *)p + off, sizeof(v));
    return v;
}

static void write_u32(void *p, size_t off, uint32_t v)
{
    memcpy((uint8_t *)p + off, &v, sizeof(v));
}

static void write_i32(void *p, size_t off, int32_t v)
{
    memcpy((uint8_t *)p + off, &v, sizeof(v));
}

static void write_u64(void *p, size_t off, uint64_t v)
{
    memcpy((uint8_t *)p + off, &v, sizeof(v));
}

static void test_enumeration_and_attribs(void)
{
    WFDint dev_ids[2] = {0, 0};
    WFDint ports[4] = {0, 0, 0, 0};
    WFDint pipes[8] = {0};
    WFDint bindable[3] = {0, 0, 0};
    WFDint val = 0;
    WFDDevice dev;
    WFDPort p_cid, p_meter;
    WFDPortMode m_cid, m_meter;
    WFDPipeline pipe_cid0, pipe_cid1, pipe_meter0, pipe_meter1;
    mock_stats_t ms = {0};

    g_cid_ctrl.reset_control(0, 0, 0);
    g_meter_ctrl.reset_control(0, 0, 0);

    check_true(g_wfd.wfdEnumerateDevices(dev_ids, 2, NULL) == 1 && dev_ids[0] == 1,
               "enumerate devices returns 1");
    dev = g_wfd.wfdCreateDevice(1, NULL);
    check_true(dev == 1, "wfdCreateDevice returns public device 1");

    check_true(g_wfd.wfdEnumeratePorts(dev, NULL, 0, NULL) == 2, "2 ports available");
    check_true(g_wfd.wfdEnumeratePorts(dev, ports, 2, NULL) == 2 && ports[0] == 1 && ports[1] == 2,
               "ports are {1, 2}");

    check_true(g_wfd.wfdEnumeratePipelines(dev, NULL, 0, NULL) == 6, "6 pipelines available");
    check_true(g_wfd.wfdEnumeratePipelines(dev, pipes, 6, NULL) == 6 &&
                   pipes[0] == 11 && pipes[1] == 12 && pipes[2] == 13 &&
                   pipes[3] == 2 && pipes[4] == 3 && pipes[5] == 4,
               "pipelines are {11,12,13,2,3,4}");

    p_cid = g_wfd.wfdCreatePort(dev, 1, NULL);
    p_meter = g_wfd.wfdCreatePort(dev, 2, NULL);
    check_true(p_cid != 0 && p_meter == 0x47525002u && p_cid != p_meter,
               "distinct CID and Meter port handles");

    check_true(g_wfd.wfdGetPortAttribi(dev, p_cid, WFD_PORT_ID) == 1, "CID port ID 1");
    check_true(g_wfd.wfdGetPortAttribi(dev, p_meter, WFD_PORT_ID) == 2, "Meter port ID 2");
    g_wfd.wfdGetPortAttribiv(dev, p_meter, WFD_PORT_ID, 1, &val);
    check_true(val == 2, "Meter wfdGetPortAttribiv WFD_PORT_ID == 2");

    g_wfd.wfdGetPortAttribiv(dev, p_cid, WFD_PORT_BINDABLE_PIPELINE_IDS, 3, bindable);
    check_true(bindable[0] == 11 && bindable[1] == 12 && bindable[2] == 13,
               "CID bindable pipelines {11,12,13}");
    g_wfd.wfdGetPortAttribiv(dev, p_meter, WFD_PORT_BINDABLE_PIPELINE_IDS, 3, bindable);
    check_true(bindable[0] == 2 && bindable[1] == 3 && bindable[2] == 4,
               "Meter bindable pipelines {2,3,4}");

    check_true(g_wfd.wfdGetPortModes(dev, p_cid, &m_cid, 1) == 1 && m_cid != 0, "CID port mode");
    check_true(g_wfd.wfdGetPortModes(dev, p_meter, &m_meter, 1) == 1 && m_meter == 0x47524d02u,
               "Meter public port mode 0x47524d02");
    g_wfd.wfdSetPortMode(dev, p_cid, m_cid);
    g_wfd.wfdSetPortMode(dev, p_meter, m_meter);
    check_true(g_wfd.wfdGetCurrentPortMode(dev, p_meter) == 0x47524d02u,
               "wfdGetCurrentPortMode translates meter mode");

    pipe_cid0 = g_wfd.wfdCreatePipeline(dev, 11, NULL);
    pipe_cid1 = g_wfd.wfdCreatePipeline(dev, 12, NULL);
    pipe_meter0 = g_wfd.wfdCreatePipeline(dev, 2, NULL);
    pipe_meter1 = g_wfd.wfdCreatePipeline(dev, 3, NULL);
    check_true(pipe_cid0 != 0 && pipe_cid1 != 0, "CID pipelines created");
    check_true(pipe_meter0 == 0x47526020u && pipe_meter1 == 0x47526021u,
               "Meter public pipeline handles");

    check_true(g_wfd.wfdGetPipelineAttribi(dev, pipe_cid0, WFD_PIPELINE_ID) == 11,
               "CID pipeline 0 ID == 11");
    check_true(g_wfd.wfdGetPipelineAttribi(dev, pipe_meter0, WFD_PIPELINE_ID) == 2,
               "Meter pipeline 0 ID == 2");
    check_true(g_wfd.wfdGetPipelineAttribi(dev, pipe_meter0, WFD_PIPELINE_PORTID) == 2,
               "Meter pipeline 0 PORTID == 2");
    g_wfd.wfdGetPipelineAttribiv(dev, pipe_meter1, WFD_PIPELINE_ID, 1, &val);
    check_true(val == 3, "Meter wfdGetPipelineAttribiv ID == 3");

    g_wfd.wfdBindPipelineToPort(dev, p_cid, pipe_cid0);
    g_wfd.wfdBindPipelineToPort(dev, p_meter, pipe_meter0);

    check_true(g_wfd.wfdCreateMaskFromImage(dev, pipe_cid0, NULL, NULL) == 0,
               "MaskFromImage forwarded");
    check_true(g_wfd.wfdCreateMaskFromStream(dev, pipe_meter0, 0, NULL) == 0,
               "MaskFromStream forwarded");
    g_wfd.wfdDestroyMask(dev, 0);
    check_true(g_wfd.wfdGetError(dev) == WFD_ERROR_BAD_HANDLE,
               "DestroyMask(0) sets WFD_ERROR_BAD_HANDLE");
    g_wfd.wfdBindMaskToPipeline(dev, pipe_meter0, 0, 0);
    g_meter_ctrl.get_stats(&ms);
    check_true(ms.mask_calls == 2, "Meter mask calls forwarded (MaskFromStream + BindMask unbind)");

    check_true(g_wfd.wfdDestroyDevice(dev) == WFD_ERROR_NONE, "wfdDestroyDevice succeeds");
    g_meter_ctrl.get_stats(&ms);
    check_true(ms.device_destroyed == 1, "Meter backend device destroyed");
    printf("[PASS] test_enumeration_and_attribs\n");
}

static void test_split_rollback_and_null_guard(void)
{
    WFDDevice dev;
    WFDPort p_cid;
    WFDEGLImage imgs[3];
    mock_stats_t cs = {0};
    WFDErrorCode err;

    /* Partial failure on image #2 (index 1) */
    g_cid_ctrl.reset_control(2, 0, 0);
    g_meter_ctrl.reset_control(0, 0, 0);
    dev = g_wfd.wfdCreateDevice(1, NULL);
    p_cid = g_wfd.wfdCreatePort(dev, 1, NULL);
    (void)p_cid;

    imgs[0] = imgs[1] = imgs[2] = (void *)0xdeadbeefULL;
    err = g_wfd.wfdCreateWFDEGLImagesQNX(dev, 1600, 480, 9, 0x21, 3, imgs);
    check_true(err == WFD_ERROR_OUT_OF_MEMORY, "rollback on alloc error #2 returns 0x7510");
    check_true(imgs[0] == NULL && imgs[1] == NULL && imgs[2] == NULL,
               "rolled-back imgs zeroed");
    g_cid_ctrl.get_stats(&cs);
    check_true(cs.create_images_calls == 2 && cs.create_images_split_rejected == 0,
               "stopped at call #2 with count=1 calls");
    check_true(cs.destroy_images_calls == 1 && cs.destroy_images_total_elements == 1,
               "element-wise destroyed 1 prior allocated image");
    check_true(g_cid_ctrl.get_live_images() == 0, "zero leaked images after error rollback");

    /* Partial failure where SDK returns WFD_ERROR_NONE + NULL on #3 */
    g_cid_ctrl.reset_control(0, 3, 0);
    imgs[0] = imgs[1] = imgs[2] = (void *)0xdeadbeefULL;
    err = g_wfd.wfdCreateWFDEGLImagesQNX(dev, 1600, 480, 9, 0x21, 3, imgs);
    check_true(err == WFD_ERROR_OUT_OF_MEMORY, "rollback on NULL slot #3 returns 0x7510");
    check_true(imgs[0] == NULL && imgs[1] == NULL && imgs[2] == NULL,
               "rolled-back NULL-slot imgs zeroed");
    g_cid_ctrl.get_stats(&cs);
    check_true(cs.destroy_images_calls == 2 && cs.destroy_images_total_elements == 2,
               "element-wise destroyed 2 prior images, skipped NULL #3");
    check_true(g_cid_ctrl.get_live_images() == 0, "zero leaked images after NULL rollback");

    /* Destroy edge cases matching SDK 0x6e30 */
    check_true(g_wfd.wfdDestroyWFDEGLImagesQNX(dev, 0, imgs) == WFD_ERROR_NONE,
               "destroy count=0 nonnull returns WFD_ERROR_NONE");
    check_true(g_wfd.wfdDestroyWFDEGLImagesQNX(dev, 1, NULL) == WFD_ERROR_ILLEGAL_ARGUMENT,
               "destroy NULL images returns 0x7511");

    g_wfd.wfdDestroyDevice(dev);
    printf("[PASS] test_split_rollback_and_null_guard\n");
}

static void test_derived_shadow_and_usage4_contract(void)
{
    WFDDevice dev;
    WFDPort p_cid, p_meter;
    WFDPipeline pipe_cid0, pipe_cid1, pipe_meter0, pipe_meter1;
    WFDEGLImage cid_imgs[3] = {NULL, NULL, NULL};
    WFDEGLImage meter_imgs[3] = {NULL, NULL, NULL};
    WFDEGLImage cid_sw[1] = {NULL};
    WFDEGLImage meter_sw[1] = {NULL};
    WFDEGLImage cid_extra_primary[1] = {NULL};
    uint8_t derived_cid[SDK_IMAGE_SIZE];
    uint8_t derived_meter[SDK_IMAGE_SIZE];
    uint8_t derived_sw[SDK_IMAGE_SIZE];
    uint8_t rotated_primary[SDK_IMAGE_SIZE];
    WFDSource s_cid, s_meter, s_extra, s_rot, s_sw_cid, s_sw_meter, s_slot1;
    mock_stats_t cs = {0}, ms = {0};

    g_cid_ctrl.reset_control(0, 0, 0);
    g_meter_ctrl.reset_control(0, 0, 0);
    dev = g_wfd.wfdCreateDevice(1, NULL);

    /* Initialize CID display (1600x480) */
    p_cid = g_wfd.wfdCreatePort(dev, 1, NULL);
    pipe_cid0 = g_wfd.wfdCreatePipeline(dev, 11, NULL);
    pipe_cid1 = g_wfd.wfdCreatePipeline(dev, 12, NULL);
    check_true(g_wfd.wfdCreateWFDEGLImagesQNX(dev, 1600, 480, 9, 0x21, 3, cid_imgs) == WFD_ERROR_NONE,
               "CID 3x 1600x480 fmt=9 usage=0x21 allocated");
    check_true(read_u64(cid_imgs[0], 0x28) == g_cid_ctrl.get_svga_identity(),
               "CID img[0] captured SVGA identity");
    check_true(read_u64(cid_imgs[1], 0x28) != g_cid_ctrl.get_svga_identity(),
               "CID img[1] received shm vaddr (simulated +0x190 == 1)");

    /* Initialize METER display (480x272) */
    p_meter = g_wfd.wfdCreatePort(dev, 2, NULL);
    pipe_meter0 = g_wfd.wfdCreatePipeline(dev, 2, NULL);
    pipe_meter1 = g_wfd.wfdCreatePipeline(dev, 3, NULL);
    check_true(g_wfd.wfdCreateWFDEGLImagesQNX(dev, 480, 272, 9, 0x21, 3, meter_imgs) == WFD_ERROR_NONE,
               "METER 3x 480x272 fmt=9 usage=0x21 allocated");

    /* Derived +0x10=0x242 from CID image[1] must be accepted via shadow on slot 0 */
    memcpy(derived_cid, cid_imgs[1], SDK_IMAGE_SIZE);
    write_u32(derived_cid, 0x10, 0x242u);
    s_cid = g_wfd.wfdCreateSourceFromImage(dev, pipe_cid0, derived_cid, NULL);
    check_true(s_cid != 0, "derived +0x10=0x242 CID primary accepted");
    g_cid_ctrl.get_stats(&cs);
    check_true(cs.create_source_accepted == 1 && cs.last_source_flags == 0x242u,
               "SDK accepted CID shadow preserving +0x10=0x242");

    /* Derived +0x10=0x242 from METER image[2] must return public source >= 0x47527001 */
    memcpy(derived_meter, meter_imgs[2], SDK_IMAGE_SIZE);
    write_u32(derived_meter, 0x10, 0x242u);
    s_meter = g_wfd.wfdCreateSourceFromImage(dev, pipe_meter0, derived_meter, NULL);
    check_true((s_meter & 0xfffff000u) == 0x47527000u,
               "derived +0x10=0x242 METER primary returns public handle");
    g_meter_ctrl.get_stats(&ms);
    check_true(ms.create_source_accepted == 1 && ms.last_source_flags == 0x242u,
               "SDK accepted METER shadow preserving +0x10=0x242");

    /* Subsequent count=1 usage=0x21 alloc with reg190=1 MUST NOT overwrite svga_identity */
    g_cid_ctrl.reset_control(0, 0, 1);
    check_true(g_wfd.wfdCreateWFDEGLImagesQNX(dev, 1600, 480, 9, 0x21, 1, cid_extra_primary) == WFD_ERROR_NONE,
               "later count=1 primary alloc succeeds");
    check_true(read_u64(cid_extra_primary[0], 0x28) != g_cid_ctrl.get_svga_identity(),
               "later count=1 primary has shm vaddr");
    s_extra = g_wfd.wfdCreateSourceFromImage(dev, pipe_cid0, cid_extra_primary[0], NULL);
    check_true(s_extra != 0, "later count=1 primary still shadows with preserved svga_identity");

    /* Rotated geometry (480x1600 usage=0x21) still accepted as primary */
    memcpy(rotated_primary, cid_imgs[1], SDK_IMAGE_SIZE);
    write_i32(rotated_primary, 0x00, 480);
    write_i32(rotated_primary, 0x04, 1600);
    write_u32(rotated_primary, 0x10, 0x242u);
    s_rot = g_wfd.wfdCreateSourceFromImage(dev, pipe_cid0, rotated_primary, NULL);
    check_true(s_rot != 0, "rotated 480x1600 usage=0x21 primary accepted");

    /* CRITICAL REGRESSION GUARD: usage=0x4 software client windows MUST NOT be shadowed */
    g_meter_ctrl.reset_control(0, 0, 0);
    check_true(g_wfd.wfdCreateWFDEGLImagesQNX(dev, 480, 272, 9, 0x4, 1, meter_sw) == WFD_ERROR_NONE,
               "METER usage=0x4 480x272 SW window image allocated");
    check_true(g_wfd.wfdCreateWFDEGLImagesQNX(dev, 1600, 480, 9, 0x4, 1, cid_sw) == WFD_ERROR_NONE,
               "CID usage=0x4 1600x480 SW window image allocated even when last_backend==METER");

    memcpy(derived_sw, meter_sw[0], SDK_IMAGE_SIZE);
    write_u32(derived_sw, 0x10, 0x242u);
    write_u64(derived_sw, 0x28, 0x9999deadbeefULL);
    s_sw_meter = g_wfd.wfdCreateSourceFromImage(dev, pipe_meter0, derived_sw, NULL);
    check_true(s_sw_meter == 0, "METER usage=0x4 480x272 MUST NOT shadow -> returns 0");
    g_meter_ctrl.get_stats(&ms);
    check_true(ms.create_source_accepted == 0 && ms.create_source_rejected_usage == 1,
               "METER SDK received untouched usage=0x4 and rejected cleanly");

    s_sw_cid = g_wfd.wfdCreateSourceFromImage(dev, pipe_cid0, cid_sw[0], NULL);
    check_true(s_sw_cid == 0, "CID usage=0x4 1600x480 MUST NOT shadow -> returns 0");

    /* Secondary pipelines (slot=1) must NOT create shadow sources */
    s_slot1 = g_wfd.wfdCreateSourceFromImage(dev, pipe_cid1, derived_cid, NULL);
    check_true(s_slot1 == 0, "CID slot=1 does not shadow");
    s_slot1 = g_wfd.wfdCreateSourceFromImage(dev, pipe_meter1, derived_meter, NULL);
    check_true(s_slot1 == 0, "METER slot=1 does not shadow");

    /* Bind & commit paths */
    g_wfd.wfdBindSourceToPipeline(dev, pipe_cid0, s_cid, 0, NULL);
    g_wfd.wfdBindSourceToPipeline(dev, pipe_meter0, s_meter, 0, NULL);
    g_wfd.wfdBindSourceToPipeline(dev, pipe_meter0, 0, 0, NULL); /* unbind 0 */
    g_wfd.wfdDeviceCommit(dev, WFD_COMMIT_ENTIRE_DEVICE, dev);
    g_wfd.wfdWaitForVSyncQNX(dev, p_cid);
    g_wfd.wfdWaitForVSyncQNX(dev, p_meter);

    /* Destroy & cleanup */
    g_wfd.wfdDestroySource(dev, s_cid);
    g_wfd.wfdDestroySource(dev, s_extra);
    g_wfd.wfdDestroySource(dev, s_rot);
    g_wfd.wfdDestroySource(dev, s_meter);

    check_true(g_wfd.wfdDestroyWFDEGLImagesQNX(dev, 3, cid_imgs) == WFD_ERROR_NONE,
               "destroy 3 CID primary images");
    check_true(g_wfd.wfdDestroyWFDEGLImagesQNX(dev, 1, cid_extra_primary) == WFD_ERROR_NONE,
               "destroy 1 CID extra primary image");
    check_true(g_wfd.wfdDestroyWFDEGLImagesQNX(dev, 1, cid_sw) == WFD_ERROR_NONE,
               "destroy 1 CID SW image");
    check_true(g_wfd.wfdDestroyWFDEGLImagesQNX(dev, 3, meter_imgs) == WFD_ERROR_NONE,
               "destroy 3 METER primary images");
    check_true(g_wfd.wfdDestroyWFDEGLImagesQNX(dev, 1, meter_sw) == WFD_ERROR_NONE,
               "destroy 1 METER SW image");

    check_true(g_cid_ctrl.get_live_images() == 0 && g_meter_ctrl.get_live_images() == 0,
               "all live images destroyed cleanly");

    /* wfdDestroyPort must clear geometry */
    g_wfd.wfdDestroyPort(dev, p_cid);
    g_wfd.wfdDestroyPort(dev, p_meter);
    g_wfd.wfdDestroyDevice(dev);
    printf("[PASS] test_derived_shadow_and_usage4_contract\n");
}

typedef struct {
    WFDDevice dev;
    WFDPipeline pipe;
    int width;
    int height;
    int iters;
} thread_arg_t;

static void *worker_thread(void *arg)
{
    thread_arg_t *t = (thread_arg_t *)arg;
    int k;
    for (k = 0; k < t->iters; k++) {
        WFDEGLImage imgs[3] = {NULL, NULL, NULL};
        WFDEGLImage sw[1] = {NULL};
        uint8_t derived[SDK_IMAGE_SIZE];
        WFDSource s;

        if (g_wfd.wfdCreateWFDEGLImagesQNX(t->dev, t->width, t->height, 9, 0x21, 3, imgs) != WFD_ERROR_NONE) {
            fprintf(stderr, "thread primary alloc failed\n");
            exit(1);
        }
        memcpy(derived, imgs[1], SDK_IMAGE_SIZE);
        write_u32(derived, 0x10, 0x242u);
        s = g_wfd.wfdCreateSourceFromImage(t->dev, t->pipe, derived, NULL);
        if (s == 0) {
            fprintf(stderr, "thread derived primary source failed (%dx%d)\n", t->width, t->height);
            exit(1);
        }
        g_wfd.wfdDestroySource(t->dev, s);

        if (g_wfd.wfdCreateWFDEGLImagesQNX(t->dev, t->width, t->height, 9, 0x4, 1, sw) != WFD_ERROR_NONE) {
            fprintf(stderr, "thread sw alloc failed\n");
            exit(1);
        }
        if (g_wfd.wfdCreateSourceFromImage(t->dev, t->pipe, sw[0], NULL) != 0) {
            fprintf(stderr, "thread sw usage=0x4 unexpectedly accepted!\n");
            exit(1);
        }

        if (g_wfd.wfdDestroyWFDEGLImagesQNX(t->dev, 3, imgs) != WFD_ERROR_NONE ||
            g_wfd.wfdDestroyWFDEGLImagesQNX(t->dev, 1, sw) != WFD_ERROR_NONE) {
            fprintf(stderr, "thread destroy failed\n");
            exit(1);
        }
    }
    return NULL;
}

static void test_concurrency(void)
{
    WFDDevice dev;
    WFDPort p_cid, p_meter;
    WFDPipeline pipe_cid0, pipe_meter0;
    WFDEGLImage warm_cid[1] = {NULL}, warm_meter[1] = {NULL};
    pthread_t th[4];
    thread_arg_t args[4];
    int i;

    g_cid_ctrl.reset_control(0, 0, 0);
    g_meter_ctrl.reset_control(0, 0, 0);
    dev = g_wfd.wfdCreateDevice(1, NULL);
    p_cid = g_wfd.wfdCreatePort(dev, 1, NULL);
    pipe_cid0 = g_wfd.wfdCreatePipeline(dev, 11, NULL);
    check_true(g_wfd.wfdCreateWFDEGLImagesQNX(dev, 1600, 480, 9, 0x21, 1, warm_cid) == WFD_ERROR_NONE,
               "warm CID geometry");
    p_meter = g_wfd.wfdCreatePort(dev, 2, NULL);
    pipe_meter0 = g_wfd.wfdCreatePipeline(dev, 2, NULL);
    check_true(g_wfd.wfdCreateWFDEGLImagesQNX(dev, 480, 272, 9, 0x21, 1, warm_meter) == WFD_ERROR_NONE,
               "warm METER geometry");
    check_true(g_wfd.wfdDestroyWFDEGLImagesQNX(dev, 1, warm_cid) == WFD_ERROR_NONE, "free warm cid");
    check_true(g_wfd.wfdDestroyWFDEGLImagesQNX(dev, 1, warm_meter) == WFD_ERROR_NONE, "free warm meter");
    (void)p_cid;
    (void)p_meter;

    for (i = 0; i < 4; i++) {
        int is_cid = (i % 2 == 0);
        args[i].dev = dev;
        args[i].pipe = is_cid ? pipe_cid0 : pipe_meter0;
        args[i].width = is_cid ? 1600 : 480;
        args[i].height = is_cid ? 480 : 272;
        args[i].iters = 40;
        check_true(pthread_create(&th[i], NULL, worker_thread, &args[i]) == 0, "spawn worker");
    }
    for (i = 0; i < 4; i++) {
        pthread_join(th[i], NULL);
    }

    check_true(g_cid_ctrl.get_live_images() == 0 && g_meter_ctrl.get_live_images() == 0,
               "concurrency left zero leaked images");
    g_wfd.wfdDestroyDevice(dev);
    printf("[PASS] test_concurrency (4 threads x 40 cycles)\n");
}

int main(int argc, char **argv)
{
    if (argc != 4) {
        fprintf(stderr, "Usage: %s <libproxy_v42.so> <libmock_cid.so> <libmock_meter.so>\n", argv[0]);
        return 2;
    }

    setenv("GR86_DUAL_WFD_CID_LIB", argv[2], 1);
    setenv("GR86_DUAL_WFD_METER_LIB", argv[3], 1);
    load_all(argv[1], argv[2], argv[3]);

    test_enumeration_and_attribs();
    test_split_rollback_and_null_guard();
    test_derived_shadow_and_usage4_contract();
    test_concurrency();
    printf("ALL 4 WFD_V42 TEST SUITES PASSED\n");
    return 0;
}
