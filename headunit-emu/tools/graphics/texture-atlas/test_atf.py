"""Independent ATF slot, BC3 selector and ETC2 channel-order fixtures."""
import struct
import unittest

from PIL import Image

from atf_decode import decode_atlas, read_atf
from atf_encode import encode_atlas


def dxt_reference(block):
    body = bytes([5, 2, 2, 1]) + struct.pack(">I", 16) + block + bytes(12)
    return b"ATF\0\0\0\xff\x03" + struct.pack(">I", len(body)) + body


class AtlasTests(unittest.TestCase):
    def test_bc3_selector_order(self):
        # Red and black endpoints, color selectors 0,1,2,3 in each row.
        block = bytes.fromhex("ff 00 00 00 00 00 00 00 00 f8 00 00 e4 e4 e4 e4")
        image = decode_atlas(dxt_reference(block))
        self.assertEqual([image.getpixel((x, 0))[0] for x in range(4)], [255, 0, 170, 85])

    def test_bc3_encoding_preserves_top_row(self):
        image = Image.new("RGBA", (4, 4), (0, 0, 0, 255))
        image.paste((255, 255, 255, 255), (0, 0, 4, 1))
        data = encode_atlas(image, dxt_reference(bytes(16)))
        # Pass the payload directly to Pillow's BC3 decoder.
        result = Image.frombytes("RGBA", (4, 4), data[20:36], "bcn", (3, "DXT5"))
        self.assertGreater(result.getpixel((2, 0))[0], 245)
        self.assertLess(result.getpixel((2, 3))[0], 10)

    def test_etc2_rgba_and_small_mips(self):
        image = Image.new("RGBA", (8, 4), (255, 0, 0, 128))
        data = encode_atlas(image, mips=4)
        self.assertEqual(int.from_bytes(data[8:12], "big"), len(data) - 12)
        width, height, levels = read_atf(data)
        self.assertEqual((width, height), image.size)
        self.assertEqual([[len(b) for b in slots] for slots in levels],
                         [[0, 0, 0, size] for size in (32, 16, 16, 16)])
        pixel = decode_atlas(data).getpixel((1, 1))
        self.assertTrue(all(abs(a-b) <= 8 for a, b in zip(pixel, (255, 0, 0, 128))), pixel)

    def test_reference_preserves_empty_mips(self):
        image = Image.new("RGBA", (4, 4), (0, 200, 0, 255))
        data = bytearray(encode_atlas(image))
        data[5] = 2
        data[15] = 3
        data.extend(bytes(32))
        struct.pack_into(">I", data, 8, len(data) - 12)
        rebuilt = encode_atlas(image, data)
        self.assertEqual(data[:16], rebuilt[:16])
        self.assertEqual(read_atf(rebuilt)[2][1:], [[b""] * 4] * 2)
        with self.assertRaises(ValueError):
            read_atf(rebuilt[:-1])
        damaged = bytearray(rebuilt)
        struct.pack_into(">I", damaged, 28, len(damaged))
        with self.assertRaises(ValueError):
            read_atf(damaged)


if __name__ == "__main__":
    unittest.main()
