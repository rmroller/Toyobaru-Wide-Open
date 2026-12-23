"""Observe synthetic USB trees only, without mounting images or opening devices.

On Windows run with wsl.exe -d Ubuntu -- python3 -B tools/graphics/tests/test_stock_media_observer.py
"""

import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "tools/graphics/stock_systemd_adapter/observe/usb-stock-summary.sh"
MANIFEST = ROOT / "analysis/graphics/a14-stock-usb-hashes.json"
ROOT_ROW = "1 0 0:1 / / rw,relatime - rootfs rootfs rw\n"


def summary(**changes):
    fields = dict(uptime=37, sysok=1, mountsok=1, interfaces=2, disks=2,
                  partitions=2, mounted=2, readonly=2, visible=2, tntfs=1,
                  ntfs=0, fuseblk=0, vfat=1, tntfs_supported=1, tntfs_loaded=1,
                  dirs=6, files=6, sizes=6, source=1, sink=1, distinct=1)
    assert changes.keys() <= fields.keys()
    fields.update(changes)
    return "GR86_USB_STOCK " + " ".join(f"{key}={value}" for key, value in fields.items()) + "\n"


NO_SOURCE = dict(dirs=0, files=0, sizes=0, source=0, distinct=0)


@unittest.skipUnless(os.name == "posix" and shutil.which("sh"), "requires POSIX sysfs-style names")
class StockMediaTests(unittest.TestCase):
    def setUp(self):
        folder = ROOT / "tmp"
        work = TemporaryDirectory(dir=folder if folder.is_dir() else ROOT, prefix="usb-observer-tests.")
        self.addCleanup(work.cleanup)
        self.here = Path(work.name)
        self.sys = self.here / "sys"
        self.proc = self.here / "proc"
        self.media = self.here / "media"
        for directory in (self.sys / "class/block", self.sys / "bus/usb/devices",
                          self.proc / "1", self.proc / "self", self.media):
            directory.mkdir(parents=True)
        (self.proc / "filesystems").write_text("nodev\tsysfs\n\ttntfs\n\tvfat\n")
        (self.proc / "modules").write_text("tntfs 10 1 - Live 0x0\n")
        self.rows = []
        self.sizes = {}
        self.manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))["files"]
        self.assertEqual(len(self.manifest), 6)

    def volume(self, letter, fs, number=1, *, usb_class="08"):
        index = ord(letter) - ord("a")
        base = "sd" + letter
        part = base + (str(number) if number else "")
        dev = f"8:{16 * index + number}"
        bus = f"1-{index+2}"
        interface = self.sys / "devices/pci/usb1" / bus / (bus + ":1.0")
        disk = interface / f"host{index}/target0/slot/block" / base
        if not disk.exists():
            disk.mkdir(parents=True)
            (interface / "bInterfaceClass").write_text(usb_class + "\n")
            (self.sys / "bus/usb/devices" / interface.name).symlink_to(interface)
            (self.sys / "class/block" / base).symlink_to(disk)
        node = disk / part if number else disk
        node.mkdir(exist_ok=True)
        (node / "dev").write_text(dev + "\n")
        path = f"usb-{base}{number or 1}-1-{index+2}-{number or 1}"
        point = self.media / path
        point.mkdir()
        self.rows.append(f"{len(self.rows)+2} 1 {dev} / /media/{path} ro,relatime "
                         f"shared:2 - {fs} /dev/{part} ro\n")
        if fs == "vfat":
            (point / "SINK.TXT").touch()
        else:
            for entry in self.manifest:
                file = point / entry["path"]
                file.parent.mkdir(parents=True, exist_ok=True)
                file.touch()
                # Model large stat results instead of allocating multi-GiB files.
                if entry["size"] > 2**32:
                    self.sizes[file] = entry["size"]
                else:
                    with file.open("wb") as handle:
                        handle.truncate(entry["size"])
        return point

    def pair(self, fs="tntfs"):
        return self.volume("a", fs), self.volume("b", "vfat")

    def observe(self, *, init=None, local=None, uptime="37"):
        for side, rows in (("1", init), ("self", local)):
            table = self.proc / side / "mountinfo"
            if rows is False:
                table.unlink(missing_ok=True)
            else:
                table.write_text(ROOT_ROW + "".join(self.rows if rows is None else rows))
        actual = self.run_sample(uptime, busybox=False)
        if shutil.which("busybox"):
            self.assertEqual(self.run_sample(uptime, busybox=True), actual)
        return actual

    def run_sample(self, uptime, *, busybox):
        script = SCRIPT.read_text(encoding="ascii")
        for name in ("sys", "proc", "media"):
            original = f"    {name}=/{name}\n"
            self.assertIn(original, script)
            script = script.replace(original, f'    {name}="$PWD/{name}"\n')
        self.assertIn("/bin/stat -c %s", script)
        script = script.replace("/bin/stat -c %s", "fixture_stat -c %s")
        backend = "/bin/stat"
        shell = ["sh"]
        if busybox:
            shell = ["busybox", "sh"]
            backend = "busybox stat"
            for tool in ("awk", "readlink"):
                script = script.replace("/usr/bin/" + tool, "busybox " + tool)
        cases = "".join(f"    {shlex.quote(str(file))}) echo {size} ;;\n"
                        for file, size in self.sizes.items())
        (self.here / "snippet").write_text(script)
        snapshot = self.here / "snapshot"
        snapshot.write_text("previous\n")
        wrapper = f"""
fixture_stat() {{
    test "$1" = -c && test "$2" = %s || return 1
    case "$3" in
{cases}    *) {backend} "$@" ;;
    esac
}}
set -- preserved
source=prior out=snapshot uptime_seconds={shlex.quote(uptime)}
. ./snippet
test "$1" = preserved && test "$source" = prior
"""
        result = subprocess.run(shell + ["-eu", "-s"], input=wrapper, cwd=self.here,
                                text=True, capture_output=True, timeout=10, check=True)
        self.assertEqual((result.stdout, result.stderr), ("", ""))
        data = snapshot.read_text()
        self.assertTrue(data.startswith("previous\n"))
        return data[len("previous\n"):]

    def test_stock_pair_and_reversed_order(self):
        self.volume("b", "tntfs")
        self.volume("a", "vfat")
        self.assertEqual(self.observe(), summary())

    def test_registered_driver_without_a_module_or_storage(self):
        (self.proc / "modules").write_text("")
        self.assertEqual(self.observe(), summary(interfaces=0, disks=0, partitions=0, mounted=0,
            readonly=0, visible=0, tntfs=0, vfat=0, tntfs_loaded=0, sink=0, **NO_SOURCE))

    def test_filesystem_classification_and_driver_state(self):
        self.pair()
        (self.proc / "filesystems").write_text("nodev\tfuse\n\tntfs\n\ttntfs_alt\n")
        (self.proc / "modules").write_text("tntfs_alt 10 1 - Live 0x0\ntntfs 10 1 - Loading 0x0\n")
        for fs in ("ntfs", "ntfs3", "fuseblk"):
            with self.subTest(fs=fs):
                rows = [line.replace("tntfs", fs) for line in self.rows]
                self.assertEqual(self.observe(init=rows, local=rows), summary(
                    tntfs=0, ntfs=int(fs != "fuseblk"), fuseblk=int(fs == "fuseblk"),
                    tntfs_supported=0, tntfs_loaded=0))
        (self.proc / "filesystems").unlink()
        (self.proc / "modules").unlink()
        self.assertEqual(self.observe(), summary(tntfs_supported="unknown", tntfs_loaded="unknown"))

    def test_wrong_size_missing_file_and_no_symlinks(self):
        source, sink = self.pair()
        large = next(iter(self.sizes))
        self.sizes[large] -= 2**32
        self.assertEqual(self.observe(), summary(sizes=5, source=0, distinct=0))
        self.sizes[large] += 2**32
        file = source / "REPRO_MNG.csv"
        file.rename(self.here / "outside")
        self.assertEqual(self.observe(), summary(files=5, sizes=5, source=0, distinct=0))
        file.symlink_to(self.here / "outside")
        (sink / "SINK.TXT").unlink()
        (sink / "SINK.TXT").symlink_to(self.here / "outside")
        (source / "AUDIO").rename(self.here / "external")
        (source / "AUDIO").symlink_to(self.here / "external")
        self.assertEqual(self.observe(), summary(dirs=4, files=3, sizes=3, source=0, sink=0, distinct=0))

    def test_no_merging_of_partial_stock_trees(self):
        source, _ = self.pair()
        other = self.volume("c", "ntfs")
        (source / "REPRO_MNG.csv").unlink()
        (other / "AUDIO/02/HASHLIST.DAT").unlink()
        self.assertEqual(self.observe(), summary(interfaces=3, disks=3, partitions=3, mounted=3,
            readonly=3, visible=3, ntfs=1, files=5, sizes=5, source=0, distinct=0))

    def test_distinct_disks_and_unpartitioned_media(self):
        self.volume("a", "tntfs", 1)
        self.volume("a", "vfat", 2)
        self.assertEqual(self.observe(), summary(interfaces=1, disks=1, distinct=0))
        self.volume("b", "vfat", 0)
        self.assertEqual(self.observe(), summary(mounted=3, readonly=3, visible=3, vfat=2))

    def test_unrelated_interface_or_disk_is_not_storage(self):
        self.pair()
        self.volume("c", "tntfs", usb_class="03")
        (self.sys / "class/block/sdd").mkdir()
        self.assertEqual(self.observe(), summary())

    def test_stale_root_wrong_source_and_non_stock_mounts(self):
        self.pair()
        failed = summary(mounted=1, readonly=1, visible=1, tntfs=0, **NO_SOURCE)
        self.assertEqual(self.observe(init=self.rows[1:]), failed)
        for old, new in (("8:1 ", "8:7 "), (" / /media", " /dir /media"),
                         ("usb-sda1-", "usb-sda9-"), ("/dev/sda1", "/dev/sdb1"),
                         ("tntfs", "ext4")):
            with self.subTest(old=old):
                rows = [self.rows[0].replace(old, new), self.rows[1]]
                self.assertEqual(self.observe(init=rows, local=rows), failed)

    def test_readonly_and_namespace_requirements(self):
        self.pair()
        rw = [self.rows[0].replace("ro,", "rw,"), self.rows[1]]
        self.assertEqual(self.observe(init=rw), summary(readonly=1, **NO_SOURCE))
        self.assertEqual(self.observe(local=rw), summary(**NO_SOURCE))
        self.assertEqual(self.observe(local=self.rows[1:]), summary(visible=1, **NO_SOURCE))
        other = self.rows[0].split()[4] + "/MSOC"
        nested = [*self.rows, f"9 2 0:4 / {other} ro - tmpfs tmpfs ro\n"]
        self.assertEqual(self.observe(local=nested), summary(visible=1, **NO_SOURCE))

    def test_sink_only_on_readonly_vfat_with_a_regular_marker(self):
        _, sink = self.pair()
        rw = [self.rows[0], self.rows[1].replace("ro,", "rw,")]
        self.assertEqual(self.observe(init=rw), summary(readonly=1, sink=0, distinct=0))
        other = [self.rows[0], self.rows[1].replace("vfat", "ntfs")]
        self.assertEqual(self.observe(init=other, local=other),
                         summary(vfat=0, ntfs=1, sink=0, distinct=0))
        (sink / "SINK.TXT").unlink()
        (sink / "SINK.TXT").mkdir()
        self.assertEqual(self.observe(), summary(sink=0, distinct=0))

    def test_bad_mountinfo_and_disappearing_sysfs(self):
        self.pair()
        self.assertEqual(self.observe(local=False), summary(mountsok=0, mounted=0, readonly=0,
            visible=0, tntfs=0, vfat=0, sink=0, **NO_SOURCE))
        self.assertEqual(self.observe(local=self.rows + self.rows[:1]), summary(
            mountsok=0, mounted=1, readonly=1, visible=1, tntfs=0, **NO_SOURCE))
        (self.sys / "class/block/sda/sda1/dev").unlink()
        self.assertEqual(self.observe(), summary(sysok=0, mounted=1, readonly=1, visible=1,
                                                 tntfs=0, **NO_SOURCE))

    def test_invalid_uptimes_produce_nothing(self):
        for value in ("", "37\nextra", "123456789012"):
            self.assertEqual(self.observe(uptime=value), "")


if __name__ == "__main__":
    unittest.main()
