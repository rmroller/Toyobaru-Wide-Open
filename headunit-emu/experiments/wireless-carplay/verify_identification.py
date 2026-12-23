"""Decode the accessory information built by the factory wireless test library."""
import ctypes as C

BT_NAME = "Bluetooth Transport"
WIFI_NAME = "Wireless CarPlay Transport"
TEST_ADDRESS = bytes.fromhex("020000860001")


def message_list(info, offset):
    address = C.c_void_p.from_buffer(info, offset).value
    size = C.c_uint16.from_buffer(info, offset + 8).value
    if not address or size == 0 or size % 2 or size > 32:
        raise ValueError("invalid message list size {}".format(size))
    return tuple((C.c_uint16 * (size // 2)).from_address(address))


def component_name(info, offset, name_offset):
    count = C.c_uint16.from_buffer(info, offset + 8).value
    if count == 0:
        return None
    address = C.c_void_p.from_buffer(info, offset).value
    if count != 1 or not address:
        raise ValueError("expected one transport component")
    name_list = C.c_void_p.from_address(address + name_offset).value
    name_count = C.c_uint16.from_address(address + name_offset + 8).value
    if not name_list or name_count != 1:
        raise ValueError("expected one component name")
    return C.c_char_p.from_address(name_list).value.decode("ascii")


def main():
    library = C.CDLL("/lib64/libcarplay-test-iap2-session.so", mode=C.RTLD_GLOBAL)
    build = library.iap2u_InitAccInfo
    # x86-64 System V ABI. The caller passes the six address bytes by value
    # in stack slot 7 and the transport selector in slot 8.
    build.argtypes = [C.c_void_p] * 6 + [C.c_uint64, C.c_int]
    build.restype = None
    cases = [
        (1, (0xae00, 0xae02, 0xae03), (0xae01,), None, None),
        (4, (0x5703,), (0x5702, 0x4e0d), BT_NAME, WIFI_NAME),
        (5, (0xfffb,), (0xfffa, 0xfffc), None, WIFI_NAME),
    ]
    for mode, sent, received, bt, wifi in cases:
        # The stock wrapper clears 0x140 bytes before it calls this builder.
        info = C.create_string_buffer(0x140)
        build(info, None, None, None, None, None,
              int.from_bytes(TEST_ADDRESS, "little"), mode)
        actual = (message_list(info, 0x30), message_list(info, 0x40),
                  component_name(info, 0x108, 0x20), component_name(info, 0x118, 0x10))
        if actual != (sent, received, bt, wifi):
            raise ValueError("mode {} produced {!r}".format(mode, actual))
        print("identification verified mode {} send {} receive {} transports {}".format(
            mode, ",".join(format(code, "04X") for code in sent),
            ",".join(format(code, "04X") for code in received),
            ", ".join(name for name in (bt, wifi) if name) or "no BT/Wi-Fi component"))


if __name__ == "__main__":
    main()
