"""The isolated Linux peer follows observed device availability on A14."""
import unittest
from probe_qnx_vmvga_emmc_dualpair import host_devices_ready


def stamp(name, err=0):
    return f"GR86_TRACE_PATH t=38 errno={err} /dev/shmem/platform/{name}\r\n".encode()


class HostLaunch(unittest.TestCase):
    names = ("firstMeterDrawing", "netsvc_started", "mount_basefs_done",
             "audio_initialized", "ocpbridge_i2c_done")

    def test_each_path_required(self):
        for missing in self.names:
            with self.subTest(missing=missing):
                partial = b"".join(stamp(n) for n in self.names if n != missing)
                self.assertFalse(host_devices_ready(partial))
                self.assertFalse(host_devices_ready(partial + stamp(missing + "_other")))
                self.assertFalse(host_devices_ready(partial + stamp(missing)[:-1]))
                self.assertTrue(host_devices_ready(partial + stamp(missing)))

    def test_latest_observation_wins(self):
        seq = b"".join(map(stamp, self.names))
        for error in (2, 5, 110, 260):
            lost = seq + stamp(self.names[0], error)
            self.assertFalse(host_devices_ready(lost))
            self.assertTrue(host_devices_ready(lost + stamp(self.names[0])))

    def test_mixed_console_and_script_output(self):
        self.assertFalse(host_devices_ready(b"Guest OS setup done!\nQNX apps started!\n"))
        seq = b"".join(b"partial console text " + stamp(n) for n in self.names)
        self.assertTrue(host_devices_ready(seq))


if __name__ == "__main__":
    unittest.main()
