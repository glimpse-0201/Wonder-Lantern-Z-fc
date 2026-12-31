"""CameraProfile (zfc-c1.81) completeness and stock-firmware verification.

The firmware-dependent test skips when the official container is absent
(../firmware/Z_fc_0181.bin relative to the repo, or $WL_FIRMWARE).
"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from zfc_extensions.platform import profile, zfc_181  # noqa: E402

# wl.stock export names published by the upstream Z30 profile
# (wonder-lantern-z30 @ a7c0521, src/z30_extensions/platform/profile.py).
UPSTREAM_EXPORTS = {
    'libc.memcpy_arm', 'lv.focal_gate_call', 'lv.widget_gate', 'lv.widget_table',
    'mem.ram_hi', 'mem.ram_lo', 'mtp.count_only', 'mtp.handle_to_file',
    'mtp.prop_list_object', 'mtp.record_acquire', 'mtp.record_release',
    'prop.read_flag', 'video.matrix_copy', 'video.mux_configure',
    'video.mux_configure_error', 'video.orientation', 'video.stock_matrix',
    'wifi.country_table_ref',
}


def firmware_path():
    env = os.environ.get('WL_FIRMWARE')
    if env:
        return Path(env)
    return ROOT.parent / 'firmware' / 'Z_fc_0181.bin'


class TestProfileZfc181(unittest.TestCase):
    def test_no_missing_required_fields(self):
        self.assertEqual(profile.get().missing(), [])

    def test_upstream_exports_all_present(self):
        self.assertTrue(UPSTREAM_EXPORTS <= set(profile.get().exports))

    def test_verify_against_official_firmware(self):
        path = firmware_path()
        if not path.is_file():
            self.skipTest(f'official firmware not present: {path}')
        stock = zfc_181.load_source(path)
        self.assertEqual(profile.get().verify(stock), [])


if __name__ == '__main__':
    unittest.main()
