"""Attach Director's surface to the VM display using GENIVI Layer Management 1.13."""
import ctypes as C
import time


SURFACE, LAYER = 4097, 3
WIDTH, HEIGHT = 1600, 480
UINT, INT = C.c_uint, C.c_int
IDS = C.POINTER(UINT)


def checked(library, name, types, *args):
    call = getattr(library, name)
    call.argtypes, call.restype = types, INT
    result = call(*args)
    if result:
        raise RuntimeError("%s returned %d" % (name, result))


def ids(control, name):
    count, values = INT(), IDS()
    checked(control, name, [C.POINTER(INT), C.POINTER(IDS)], C.byref(count), C.byref(values))
    try:
        return values[:count.value] if count.value else []
    finally:
        free = C.CDLL(None).free
        free.argtypes, free.restype = [C.c_void_p], None
        free(values)


def route():
    control = C.CDLL("libilmControl.so", mode=C.RTLD_GLOBAL)
    common = C.CDLL("libilmCommon.so", mode=C.RTLD_GLOBAL)
    checked(common, "ilm_init", [])
    try:
        for _ in range(180):
            if SURFACE in ids(control, "ilm_getSurfaceIDs"):
                break
            time.sleep(1)
        else:
            raise RuntimeError("AIRPlayer surface 4097 unavailable")
        layer, surface = UINT(LAYER), UINT(SURFACE)
        if LAYER not in ids(control, "ilm_getLayerIDs"):
            checked(control, "ilm_layerCreateWithDimension", [IDS, UINT, UINT], C.byref(layer), WIDTH, HEIGHT)
            checked(control, "ilm_commitChanges", [])
        for kind, ident in (("layer", layer), ("surface", surface)):
            for region in ("Source", "Destination"):
                checked(control, "ilm_%sSet%sRectangle" % (kind, region), [UINT, INT, INT, INT, INT],
                        ident, 0, 0, WIDTH, HEIGHT)
            checked(control, "ilm_%sSetVisibility" % kind, [UINT, UINT], ident, 1)
        checked(control, "ilm_layerSetRenderOrder", [UINT, IDS, INT], layer, C.byref(surface), 1)
        checked(control, "ilm_displaySetRenderOrder", [UINT, IDS, UINT], 0, C.byref(layer), 1)
        checked(control, "ilm_commitChanges", [])
    finally:
        checked(common, "ilm_destroy", [])


if __name__ == "__main__":
    route()
    with open("/run/gr86-air/routed", "w") as marker:
        marker.write("4097\n")
