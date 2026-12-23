"""Read actual disposable FAT32 disks without mounting them or invoking QEMU."""

from dataclasses import replace
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from tools.graphics import a14_usb_media as usb


def word(data, offset):
    return struct.unpack_from("<H", data, offset)[0]


def dword(data, offset):
    return struct.unpack_from("<I", data, offset)[0]


class UsbMediaTests(unittest.TestCase):
    def fixture(self):
        pair = usb.create_usb_media()
        self.addCleanup(pair.directory.rmdir)
        self.addCleanup(pair.source.unlink, missing_ok=True)
        self.addCleanup(pair.sink.unlink, missing_ok=True)
        return pair

    def read_marker(self, disk, label, filename):
        with disk.open("rb") as stream:
            mbr = stream.read(512)
            self.assertEqual(mbr[:440], bytes(440))
            self.assertEqual(mbr[510:], b"\x55\xaa")
            self.assertEqual(mbr[446], 0)  # not active
            self.assertEqual(mbr[450], 0x0C)
            self.assertEqual(mbr[462:510], bytes(48))
            start, count = struct.unpack_from("<II", mbr, 454)
            self.assertEqual(start, 1)
            self.assertEqual((start + count) * 512, disk.stat().st_size)
            stream.seek(start * 512)
            bpb = stream.read(512)
            sector, spc = word(bpb, 11), bpb[13]
            reserved, copies = word(bpb, 14), bpb[16]
            fat_sectors, root = dword(bpb, 36), dword(bpb, 44)
            self.assertEqual((sector, spc, reserved, copies), (512, 1, 32, 2))
            self.assertEqual((word(bpb, 17), word(bpb, 19), word(bpb, 22)), (0, 0, 0))
            self.assertEqual((dword(bpb, 28), dword(bpb, 32)), (start, count))
            self.assertEqual(bpb[71:82].rstrip(), label)
            self.assertEqual(bpb[82:90], b"FAT32   ")
            self.assertEqual(bpb[90:510], bytes(420))
            self.assertEqual(bpb[510:], b"\x55\xaa")
            clusters = (count - reserved - copies * fat_sectors) // spc
            self.assertEqual(clusters, 65_525)
            self.assertEqual(fat_sectors, ((clusters + 2) * 4 + sector - 1) // sector)
            self.assertEqual(dword(bpb, 67), dword(mbr, 440))
            info_lba, backup = word(bpb, 48), word(bpb, 50)
            self.assertEqual((info_lba, backup), (1, 6))
            stream.seek((start + info_lba) * sector)
            info = stream.read(sector)
            self.assertEqual(info[:4], b"RRaA")
            self.assertEqual(info[484:488], b"rrAa")
            self.assertEqual(info[508:], b"\x00\x00\x55\xaa")
            self.assertEqual((dword(info, 488), dword(info, 492)), (clusters - 2, 4))
            stream.seek((start + backup) * sector)
            self.assertEqual(stream.read(2 * sector), bpb + info)
            stream.seek((start + reserved) * sector)
            fat = stream.read(fat_sectors * sector)
            self.assertEqual(stream.read(len(fat)), fat)
            self.assertEqual(dword(fat, 0), 0x0FFFFF00 | bpb[21])
            self.assertEqual(dword(fat, 4), 0x0FFFFFFF)
            self.assertEqual(fat[16:], bytes(len(fat) - 16))
            first_data = start + reserved + copies * fat_sectors

            def read_one_cluster(index):
                self.assertIn(index, (2, 3))
                self.assertGreaterEqual(dword(fat, 4 * index) & 0x0FFFFFFF, 0x0FFFFFF8)
                stream.seek((first_data + (index - 2) * spc) * sector)
                return stream.read(spc * sector)

            entries = read_one_cluster(root)
            self.assertEqual(entries[:11], bpb[71:82])
            self.assertEqual(entries[11], 0x08)
            self.assertEqual(entries[64:], bytes(len(entries) - 64))
            file = entries[32:64]
            self.assertEqual(file[:8].rstrip() + b"." + file[8:11].rstrip(), filename)
            self.assertEqual(file[11], 0x20)
            index = word(file, 20) << 16 | word(file, 26)
            self.assertNotEqual(root, index)
            data = read_one_cluster(index)
            size = dword(file, 28)
            self.assertLessEqual(size, len(data))
            self.assertEqual(data[size:], bytes(len(data) - size))
            return data[:size]

    def test_readback(self):
        media = self.fixture()
        self.assertEqual(media.directory.parent,
                         Path(__file__).resolve().parents[3] / "tmp" / "qnx-linux-vmvga-runs")
        self.assertEqual(set(media.directory.iterdir()), {media.source, media.sink})
        self.assertEqual(self.read_marker(media.source, b"GR86SRC", b"SOURCE.TXT"), b"GR86SRC\r\n")
        self.assertEqual(self.read_marker(media.sink, b"GR86DST", b"SINK.TXT"), b"GR86DST\r\n")

    def test_argv_for_host_and_docker(self):
        media = self.fixture()
        first = media.qemu_args()
        for docker, ports, writable in ((False, (2, 3), False), (True, (1, 2), False),
                                        (False, None, True), (True, (2, 3), True)):
            with self.subTest(docker=docker, ports=ports, writable=writable):
                args = media.qemu_args("linux_usb", docker=docker, ports=ports,
                                       writable_sink=writable)
                self.assertEqual(args[::2], ["-drive", "-device"] * 2)
                ids = set()
                for i, path in enumerate((media.source, media.sink)):
                    drive_args, path_arg = args[4 * i + 1].split(",file=")
                    expected = (f"/opt/out/{media.directory.name}/{path.name}" if docker
                                else str(path).replace(",", ",,"))
                    self.assertEqual(path_arg, expected)
                    drive = dict(item.split("=") for item in drive_args.split(","))
                    disk_id = drive.pop("id")
                    self.assertEqual(drive, {"if": "none", "format": "raw",
                                             "readonly": "off" if i and writable else "on"})
                    device, options = args[4 * i + 3].split(",", 1)
                    self.assertEqual(device, "usb-storage")
                    options = dict(item.split("=") for item in options.split(","))
                    ids.update((disk_id, options.pop("id")))
                    expected = {"drive": disk_id, "bus": "linux_usb.0", "removable": "on"}
                    if ports is not None:
                        expected["port"] = str(ports[i])
                    self.assertEqual(options, expected)
                self.assertEqual(len(ids), 4)
        self.assertEqual(first, media.qemu_args())
        self.assertIn("readonly=on", first[1])
        self.assertIn("readonly=on", first[5])
        self.assertIn("bus=xhci.0,port=2", first[3])
        self.assertIn("bus=xhci.0,port=3", first[7])

    def test_new_directories_and_independent_device_ids(self):
        one, two = self.fixture(), self.fixture()
        self.assertNotEqual(one.directory, two.directory)

        def ids(pair):
            return {f for arg in pair.qemu_args() for f in arg.split(",") if f.startswith("id=")}

        self.assertTrue(ids(one).isdisjoint(ids(two)))

    def test_reject_non_fixture_and_malformed_options(self):
        media = self.fixture()
        for kwargs in ({"xhci_id": ""}, {"xhci_id": "x,port=3"}, {"ports": (1, 1)},
                       {"ports": (0, 1)}, {"ports": (2, 5)}, {"ports": (1, True)},
                       {"docker": "false"}, {"writable_sink": "false"}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                media.qemu_args(**kwargs)
        with self.assertRaises(ValueError):
            replace(media, directory=media.directory / "wrong").qemu_args()
        with media.sink.open("r+b") as stream:
            stream.truncate(512)
        with self.assertRaises(ValueError):
            media.qemu_args(writable_sink=True)

    def test_partial_build_is_removed(self):
        created = []

        def fail_second(stream, *_):
            created.append(Path(stream.name))
            if len(created) == 2:
                raise OSError("synthetic write failure")

        with patch.object(usb, "_write_disk", fail_second), self.assertRaises(OSError):
            usb.create_usb_media()
        self.assertEqual(len(created), 2)
        self.assertFalse(created[0].parent.exists())


if __name__ == "__main__":
    unittest.main()
