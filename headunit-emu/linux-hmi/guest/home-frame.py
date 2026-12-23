"""Recognize the bench's four stock first-row icons in an AIRPlayer BMP capture."""
import struct
import sys


def home_frame(path):
    # LayerManagerControl exports the whole 1600x480 surface as a packed BGRA bitmap.
    with open(path, "rb") as image:
        header = image.read(54)
        if len(header) < 54 or header[:2] != b"BM":
            return False
        offset = struct.unpack_from("<I", header, 10)[0]
        width, height, planes, bits = struct.unpack_from("<iiHH", header, 18)
        if (width, abs(height), planes, bits) != (1600, 480, 1, 32):
            return False
        row = 118 if height < 0 else height - 1 - 118
        for x, expected in ((131, (134, 109, 191)), (309, (255, 90, 32)),
                            (487, (80, 187, 80)), (668, (255, 157, 0))):
            image.seek(offset + (row * width + x) * 4)
            rgb = image.read(3)[::-1]
            if len(rgb) != 3 or any(abs(a - b) > 20 for a, b in zip(rgb, expected)):
                return False
    return True


if __name__ == "__main__":
    sys.exit(0 if home_frame(sys.argv[1]) else 1)
