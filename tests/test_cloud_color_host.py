"""Host-side Cloud Color (.NP3) conversion tests.

No .NP3 fixture is committed (recipes are third-party material); the real
end-to-end conversion test runs only when WL_TEST_NP3 points at a Flexible
Color .NP3 file. Everything else is synthetic.
"""
import os
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

from zfc_extensions.host import cloud_color, np3, photo_lut
from zfc_extensions.host.cloud_np3 import compiler


def _direct_blob(title=b'TestPreset'):
    blob = bytearray(compiler.RGB65_FILE_BYTES)
    struct.pack_into('<4I', blob, 0, photo_lut.YF4_MAGIC, 1,
                     photo_lut.YF4_HEADER_BYTES, 0)
    blob[48:48 + len(title)] = title
    struct.pack_into('<I', blob, photo_lut.MIPU_BLOCK_OFFSET, photo_lut.MIPU_MAGIC)
    struct.pack_into('<I', blob, photo_lut.HSL_BLOCK_OFFSET, photo_lut.HSL_MAGIC)
    return bytes(blob)


def test_validate_direct_yf4_accepts_layout():
    assert cloud_color.validate_direct_yf4(_direct_blob()) == {
        'bytes': 1024, 'title': 'TestPreset'}


@pytest.mark.parametrize('mutate', [
    lambda b: b[:512],
    lambda b: bytes([b[0] ^ 1]) + b[1:],
    lambda b: b[:photo_lut.MIPU_BLOCK_OFFSET] + b'XXXX' + b[photo_lut.MIPU_BLOCK_OFFSET + 4:],
    lambda b: b[:photo_lut.HSL_BLOCK_OFFSET] + b'XXXX' + b[photo_lut.HSL_BLOCK_OFFSET + 4:],
])
def test_validate_direct_yf4_rejects_bad_layout(mutate):
    with pytest.raises(ValueError):
        cloud_color.validate_direct_yf4(mutate(_direct_blob()))


def test_grid_to_cube_text_roundtrip():
    np = pytest.importorskip('numpy')
    size = 4
    axis = np.linspace(0.0, 1.0, size)
    b, g, r = np.meshgrid(axis, axis, axis, indexing='ij')
    grid = np.stack((r, g, b), axis=-1)  # identity look, indexed [b, g, r]
    parsed_size, rows = photo_lut.parse_cube_text(cloud_color._grid_to_cube_text(grid))
    assert parsed_size == size
    assert len(rows) == size ** 3
    assert rows[0] == (0.0, 0.0, 0.0)
    assert rows[-1] == (1.0, 1.0, 1.0)
    # Red varies fastest in .cube order.
    assert rows[1][0] > 0 and rows[1][1] == 0 and rows[1][2] == 0


def test_slot_path():
    assert cloud_color.slot_path('/card', 1) == Path('/card/ZFC/LUT/LUT01.YF4')
    assert cloud_color.slot_path('/card', 16) == Path('/card/ZFC/LUT/LUT16.YF4')
    with pytest.raises(ValueError):
        cloud_color.slot_path('/card', 17)


def test_convert_rejects_unknown_format(tmp_path):
    with pytest.raises(ValueError):
        cloud_color.convert_np3(tmp_path / 'x.np3', tmp_path / 'o.YF4', fmt='nu20')


def test_np3_parser_rejects_garbage(tmp_path):
    bad = tmp_path / 'bad.np3'
    bad.write_bytes(b'not an np3 file at all')
    with pytest.raises(Exception):
        np3.read_np3(bad)


@pytest.mark.skipif(not os.environ.get('WL_TEST_NP3'),
                    reason='set WL_TEST_NP3 to a Flexible Color .NP3 for end-to-end')
def test_convert_real_np3_direct(tmp_path):
    out = tmp_path / 'LUT01.YF4'
    result = cloud_color.convert_np3(os.environ['WL_TEST_NP3'], out, fmt='direct')
    assert result['bytes'] == 1024
    assert out.stat().st_size == 1024
