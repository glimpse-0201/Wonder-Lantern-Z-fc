# SPDX-License-Identifier: LicenseRef-Wonder-Lantern-Community-2.0
# Copyright (c) 2026 Wonder Lantern Z fc contributors
"""Cloud Color (.NP3) host conversion for Nikon Z fc photo LUT slots.

Phase 1 of the z30-upstream rebase (see docs/porting-z30-rebase.md). The
NP3 parsing and white-box Flexible Color engine live in ``np3.py`` and
``cloud_np3/``, imported verbatim from WonderLantern/wonder-lantern-z30
(a7c0521); their license headers apply (WLCL 2.0 AND MIT for the service
layer, MIT-NC for the white-box engine — non-commercial use only, see
licenses/Z30-Direct-ISP-Tool-*.txt).

Two output formats, both written as a normal photo LUT slot file
(``ZFC/LUT/LUT01.YF4`` .. ``LUT16.YF4``):

- ``direct``: 1,024-byte Direct-ISP .YF4 (MP01 + HS01 + RG01), the format
  upstream Z30 uses. NOTE: the camera-side loader in this branch still
  requires the exact 512 B + 64 MiB file size
  (features/photo/photo_lut.py, R_FS_SIZE), so a 1 KiB file is scanned and
  previewed from its header but rejected at still-capture load time.
  Accepting it needs the phase-2 camera-side size-gate change; until then
  use ``full`` for on-camera stills.
- ``full``: 512 B + 64 MiB complete table built by rendering the recipe to
  an RGB grid and reusing the existing .cube -> .YF4 pipeline, so it works
  with the current firmware patch unchanged. The MP01/HS01 preview blocks
  in the header are fitted from the same grid by that pipeline.

Only Flexible Color (0310) recipes are supported; the engine raises
ValueError for anything else. The recipe is fitted against Nikon's
Standard picture control, so set the camera's Picture Control to Standard
when using the result (upstream enforces this in firmware; the Z fc port
does not yet).
"""
from pathlib import Path
import struct

from . import photo_lut
from .cloud_np3 import compiler as _compiler
from .cloud_np3 import service as _service

FORMATS = ('direct', 'full')


def validate_direct_yf4(blob: bytes) -> dict:
    """Check a 1 KiB Direct-ISP .YF4 blob against the Z fc header layout."""
    if len(blob) != _compiler.RGB65_FILE_BYTES:
        raise ValueError(f'Expected {_compiler.RGB65_FILE_BYTES} bytes, got {len(blob)}')
    magic, version, header_bytes, _ = struct.unpack_from('<4I', blob, 0)
    if magic != photo_lut.YF4_MAGIC:
        raise ValueError('Bad YF4 magic')
    if version != 1 or header_bytes != photo_lut.YF4_HEADER_BYTES:
        raise ValueError(f'Unexpected YF4 version/header: {version}/{header_bytes}')
    mipu_magic, = struct.unpack_from('<I', blob, photo_lut.MIPU_BLOCK_OFFSET)
    if mipu_magic != photo_lut.MIPU_MAGIC:
        raise ValueError('Missing MP01 block at the Z fc MIPU offset')
    hs_magic, = struct.unpack_from('<I', blob, photo_lut.HSL_BLOCK_OFFSET)
    if hs_magic != photo_lut.HSL_MAGIC:
        raise ValueError('Missing HS01 block at the Z fc HSL offset')
    title = blob[48:80].split(b'\0', 1)[0].decode('ascii', 'replace')
    return dict(bytes=len(blob), title=title)


def _grid_to_cube_text(grid) -> str:
    """Render grid [b, g, r] -> .cube text (red fastest, as parse_cube_text expects)."""
    size = grid.shape[0]
    lines = [f'LUT_3D_SIZE {size}']
    for b in range(size):
        for g in range(size):
            for r in range(size):
                pr, pg, pb = (float(v) for v in grid[b, g, r])
                lines.append(f'{pr:.6f} {pg:.6f} {pb:.6f}')
    return '\n'.join(lines) + '\n'


def convert_np3(np3_path, out_path, fmt='full', title='') -> dict:
    """Convert a Flexible Color .NP3 to a Z fc photo LUT slot file.

    fmt='direct' writes the 1 KiB Direct-ISP file; fmt='full' writes the
    64 MiB complete table the current camera-side loader accepts.
    """
    if fmt not in FORMATS:
        raise ValueError(f'Unknown format {fmt!r}; expected one of {FORMATS}')
    np3_path = Path(np3_path)
    out_path = Path(out_path)
    if fmt == 'direct':
        result = _service.convert_np3_to_yf4(np3_path, out_path, title=title)
        check = validate_direct_yf4(out_path.read_bytes())
        return dict(format=fmt, **result, validated=check)
    recipe = _service.read_supported_np3(np3_path)
    grid = _service.render_np3_grid(np3_path, size=33)
    cube_text = _grid_to_cube_text(grid)
    result = photo_lut.build_yf4_from_cube_text(
        cube_text, out_path,
        title=title or recipe.get('name') or np3_path.stem,
        source=str(np3_path))
    return dict(format=fmt, bytes=result['bytes'], file=result['output'],
                title=(title or recipe.get('name') or np3_path.stem))


def slot_path(card_root, slot) -> Path:
    """Path of a 1-based photo LUT slot file under a card root (ZFC/LUT/)."""
    if not 1 <= int(slot) <= photo_lut.LUT_SLOTS:
        raise ValueError(f'Slot must be 1..{photo_lut.LUT_SLOTS}, got {slot}')
    return Path(card_root) / 'ZFC' / 'LUT' / photo_lut.slot_filename(slot)


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(
        description='Convert a Flexible Color .NP3 recipe to a Z fc photo LUT slot file.')
    parser.add_argument('np3', help='input .NP3 file (Flexible Color 0310 only)')
    parser.add_argument('output', help='output .YF4 path, e.g. ZFC/LUT/LUT01.YF4')
    parser.add_argument('--format', choices=FORMATS, default='full',
                        help='full = 64 MiB table (works with current patch); '
                             'direct = 1 KiB Direct-ISP (needs phase-2 loader change)')
    parser.add_argument('--title', default='', help='slot title shown on camera (ASCII)')
    args = parser.parse_args(argv)
    result = convert_np3(args.np3, args.output, fmt=args.format, title=args.title)
    print(result)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
