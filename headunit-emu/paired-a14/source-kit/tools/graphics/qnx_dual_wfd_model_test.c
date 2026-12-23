#include "qnx_dual_wfd_model.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>

static void fill(uint32_t *pixels, size_t count, uint32_t rgba) {
    size_t i;
    for (i = 0; i < count; ++i) pixels[i] = rgba;
}
int main(void) {
    const size_t cid_n = 1600u * 480u, meter_n = 480u * 272u;
    WFDint ids[2], pipes[2];
    WFDDevice dev;
    WFDPort cid, meter;
    WFDPipeline cid_pipe, meter_pipe;
    WFDSource cid_source, meter_source;
    WFDPortMode cid_mode, meter_mode;
    uint32_t *cid_pixels = (uint32_t *)malloc(cid_n * sizeof(uint32_t));
    uint32_t *meter_pixels = (uint32_t *)malloc(meter_n * sizeof(uint32_t));
    uint32_t *readback = (uint32_t *)malloc(cid_n * sizeof(uint32_t));
    gr86_wfd_test_image cid_image = {
        GR86_WFD_IMAGE_MAGIC, 1600, 480, 1600, cid_pixels
    };
    gr86_wfd_test_image meter_image = {
        GR86_WFD_IMAGE_MAGIC, 480, 272, 480, meter_pixels
    };
    uint64_t cid_before, meter_before;
    assert(cid_pixels && meter_pixels && readback);
    fill(cid_pixels, cid_n, UINT32_C(0xff00ffff));
    fill(meter_pixels, meter_n, UINT32_C(0xffff0000));
    assert(wfdEnumerateDevices(ids, 2, NULL) == 1 && ids[0] == 1);
    dev = wfdCreateDevice(ids[0], NULL);
    assert(dev && wfdEnumeratePorts(dev, ids, 2, NULL) == 2);
    assert(ids[0] == 1 && ids[1] == 2);
    cid = wfdCreatePort(dev, ids[0], NULL);
    meter = wfdCreatePort(dev, ids[1], NULL);
    assert(cid && meter && cid != meter);
    assert(wfdGetPortModes(dev, cid, &cid_mode, 1) == 1);
    assert(wfdGetPortModes(dev, meter, &meter_mode, 1) == 1);
    assert(wfdGetPortModeAttribi(dev, cid, cid_mode, WFD_PORT_MODE_WIDTH) == 1600);
    assert(wfdGetPortModeAttribi(dev, meter, meter_mode, WFD_PORT_MODE_HEIGHT) == 272);
    assert(wfdEnumeratePipelines(dev, pipes, 2, NULL) == 2);
    assert(pipes[0] == 11 && pipes[1] == 2);
    cid_pipe = wfdCreatePipeline(dev, pipes[0], NULL);
    meter_pipe = wfdCreatePipeline(dev, pipes[1], NULL);
    assert(cid_pipe && meter_pipe);
    wfdBindPipelineToPort(dev, cid, cid_pipe);
    wfdBindPipelineToPort(dev, meter, meter_pipe);
    cid_source = wfdCreateSourceFromImage(dev, cid_pipe,
                                          (WFDEGLImage)&cid_image, NULL);
    meter_source = wfdCreateSourceFromImage(dev, meter_pipe,
                                            (WFDEGLImage)&meter_image, NULL);
    assert(cid_source && meter_source);
    wfdBindSourceToPipeline(dev, cid_pipe, cid_source,
                            WFD_TRANSITION_IMMEDIATE, NULL);
    wfdBindSourceToPipeline(dev, meter_pipe, meter_source,
                            WFD_TRANSITION_IMMEDIATE, NULL);
    wfdDeviceCommit(dev, WFD_COMMIT_ENTIRE_DEVICE, 0);
    assert(wfdGetError(dev) == WFD_ERROR_NONE);
    assert(gr86_wfd_front_generation(1) == 1);
    assert(gr86_wfd_front_generation(2) == 1);
    assert(gr86_wfd_copy_front(1, readback, (uint32_t)cid_n) == (int)cid_n);
    assert(readback[0] == UINT32_C(0xff00ffff));
    assert(readback[cid_n - 1] == UINT32_C(0xff00ffff));
    assert(gr86_wfd_copy_front(2, readback, (uint32_t)cid_n) == (int)meter_n);
    assert(readback[0] == UINT32_C(0xffff0000));
    assert(readback[meter_n - 1] == UINT32_C(0xffff0000));
    cid_before = gr86_wfd_front_hash(1);
    meter_before = gr86_wfd_front_hash(2);
    fill(meter_pixels, meter_n, UINT32_C(0xff00ff00));
    assert(gr86_wfd_front_hash(2) == meter_before);
    wfdDeviceCommit(dev, WFD_COMMIT_ENTIRE_PORT, meter);
    assert(wfdGetError(dev) == WFD_ERROR_NONE);
    assert(gr86_wfd_front_hash(1) == cid_before);
    assert(gr86_wfd_front_hash(2) != meter_before);
    assert(gr86_wfd_front_generation(1) == 1);
    assert(gr86_wfd_front_generation(2) == 2);
    fill(cid_pixels, cid_n, UINT32_C(0xff0000ff));
    assert(gr86_wfd_front_hash(1) == cid_before);
    meter_before = gr86_wfd_front_hash(2);
    wfdDeviceCommit(dev, WFD_COMMIT_PIPELINE, cid_pipe);
    assert(wfdGetError(dev) == WFD_ERROR_NONE);
    assert(gr86_wfd_front_hash(1) != cid_before);
    assert(gr86_wfd_front_hash(2) == meter_before);
    assert(gr86_wfd_front_generation(1) == 2);
    assert(gr86_wfd_front_generation(2) == 2);
    printf("dual WFD model: ports 1/2, independent pixel commits passed\n");
    assert(wfdDestroyDevice(dev) == WFD_ERROR_NONE);
    free(cid_pixels); free(meter_pixels); free(readback);
    return 0;
}
