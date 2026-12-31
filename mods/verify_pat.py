#!/usr/bin/env python3
"""Independent structural check of a Wonder Lantern Mod .PAT (WLCP format 2).

Deliberately uses only the standard library and re-derives the container
layout from the format constants shared by upstream card.py, this repo's
src/zfc_extensions/card.py and the reference repo's core/card.py, so a bug
in any one parser cannot hide here. Optionally cross-checks with those
parsers when their source trees are given:

    python3 mods/verify_pat.py mods/build/MENU_EXA.PAT \
        --upstream ../wonder-lantern-z30 --zfc . --ref ../ref-lIrrin67-zfc

Exit code 0 only when every check passes. This verifies host-side structure
only; it says nothing about on-camera loading.
"""
import argparse
import binascii
import hashlib
import struct
import sys
from collections import Counter
from pathlib import Path

HEADER = struct.Struct("<4sIIIII")   # magic, format, resident_id, link_base, body_bytes, body_crc32
SECTION = struct.Struct("<HHI")      # type, flags, payload_bytes
META = struct.Struct("<4sHHHBBI24s32s24s")  # 96-byte WLMD, matches sdk wl_mod_meta_t
SECTION_NAMES = {1: "TAIL", 2: "RELOCS", 3: "EDITS", 4: "INIT", 5: "META"}
RELOC_KINDS = {0: "ABS32", 1: "MOVT"}


def cstr(raw):
    return raw.split(b"\0", 1)[0].decode("utf-8", "replace")


def parse_meta(payload):
    if len(payload) != META.size:
        raise ValueError(f"META payload {len(payload)} B, expected {META.size} B")
    magic, meta_ver, version, min_api, priority, flags, caps, mod_id, name, author = META.unpack(payload)
    if magic != b"WLMD" or meta_ver != 1:
        raise ValueError(f"bad META header {magic!r} v{meta_ver}")
    return {
        "mod_id": cstr(mod_id), "name": cstr(name), "author": cstr(author),
        "version": f"{version >> 8}.{version & 0xFF}", "min_core_api": min_api,
        "priority": priority, "flags": flags, "required_caps": caps,
    }


def check(blob):
    """Return (report_lines, problems)."""
    lines, problems = [], []

    def fail(msg):
        problems.append(msg)

    lines.append(f"size          {len(blob)} B")
    lines.append(f"sha256        {hashlib.sha256(blob).hexdigest()}")
    if len(blob) < HEADER.size:
        return lines, ["truncated: shorter than the 24 B header"]
    magic, fmt, resident_id, link_base, body_bytes, body_crc = HEADER.unpack_from(blob)
    lines.append(f"header        magic={magic!r} format={fmt} resident_id={resident_id:#x} "
                 f"link_base={link_base:#010x} body={body_bytes} B crc32={body_crc:#010x}")
    if magic != b"WLCP":
        fail(f"magic {magic!r} != b'WLCP'")
    if fmt != 2:
        fail(f"format {fmt} != 2")
    if resident_id != 0:
        fail(f"resident_id {resident_id:#x} != 0 (mods must be universal)")
    if link_base % 0x10000:
        fail(f"link_base {link_base:#x} is not 64 KiB aligned")
    body = blob[HEADER.size:]
    if len(body) != body_bytes:
        fail(f"body length {len(body)} != header {body_bytes}")
    if binascii.crc32(body) != body_crc:
        fail("body crc32 mismatch")

    sections, at = [], 0
    while at < len(body):
        if at + SECTION.size > len(body):
            fail("truncated section header")
            break
        kind, flags, length = SECTION.unpack_from(body, at)
        payload = body[at + SECTION.size:at + SECTION.size + length]
        if length % 4 or len(payload) != length:
            fail(f"section {kind}: bad payload length {length}")
            break
        sections.append((kind, flags, payload))
        at += SECTION.size + length
    if at != len(body):
        fail(f"sections end at {at}, body is {len(body)} B")
    lines.append("sections      " + ", ".join(
        f"{SECTION_NAMES.get(k, k)}(type={k},flags={f},{len(p)} B)" for k, f, p in sections))
    kinds = [k for k, _, _ in sections]
    if not kinds or kinds[0] != 1:
        fail("TAIL section must come first")
    if len(set(kinds)) != len(kinds):
        fail(f"duplicate section types: {kinds}")
    by_kind = {k: p for k, _, p in sections}
    tail = by_kind.get(1, b"")
    if len(tail) % 4:
        fail("tail is not word aligned")

    # Relocations: u32 entries, kind in top 4 bits, offset in low 28 bits.
    relocs = []
    raw = by_kind.get(2, b"")
    if len(raw) % 4:
        fail("RELOCS payload is not a multiple of 4")
    for (word,) in struct.iter_unpack("<I", raw[:len(raw) // 4 * 4]):
        relocs.append((word & 0x0FFFFFFF, word >> 28))
    for offset, kind in relocs:
        if kind not in RELOC_KINDS:
            fail(f"reloc at {offset}: unknown kind {kind}")
        if offset % 2 or offset + 4 > len(tail):
            fail(f"reloc offset {offset} outside tail ({len(tail)} B)")
    if [o for o, _ in relocs] != sorted(o for o, _ in relocs):
        lines.append("note          reloc offsets are not sorted (allowed, but unusual)")
    lines.append(f"relocs        {len(relocs)} "
                 f"({', '.join(f'{RELOC_KINDS.get(k, k)}x{n}' for k, n in sorted(Counter(k for _, k in relocs).items())) or 'none'})"
                 + (f", offsets {min(o for o, _ in relocs)}..{max(o for o, _ in relocs)}" if relocs else ""))

    # Edits: u32 count, then per edit u32 addr, u16 len, u16 nreloc,
    # expected[len], replacement[len], pad to word, nreloc u32 reloc words.
    edits, raw = [], by_kind.get(3, b"")
    if len(raw) < 4:
        fail("EDITS payload shorter than its count word")
    else:
        count, = struct.unpack_from("<I", raw, 0)
        pos = 4
        for _ in range(count):
            if pos + 8 > len(raw):
                fail("truncated edit record")
                break
            address, length, nrel = struct.unpack_from("<IHH", raw, pos)
            pos += 8 + 2 * length + (-2 * length) % 4 + 4 * nrel
            edits.append((address, length, nrel))
        if pos != len(raw):
            fail(f"EDITS payload has {len(raw) - pos} trailing bytes")
    lines.append(f"edits         {len(edits)}"
                 + "".join(f"\n                {addr:#010x} {length} B ({nrel} relocs)" for addr, length, nrel in edits))

    init = list(struct.unpack(f"<{len(by_kind.get(4, b'')) // 4}I", by_kind.get(4, b"")))
    for offset in init:
        if offset % 2 or offset >= len(tail):
            fail(f"INIT offset {offset} outside tail")
    lines.append(f"init          {init}")

    meta = None
    if 5 in by_kind:
        try:
            meta = parse_meta(by_kind[5])
            lines.append(f"meta          {meta['mod_id']} v{meta['version']} \"{meta['name']}\" by {meta['author']}")
            lines.append(f"              min_core_api={meta['min_core_api']} priority={meta['priority']} "
                         f"flags={meta['flags']} required_caps={meta['required_caps']:#x}")
        except ValueError as error:
            fail(str(error))
    else:
        fail("no META section (not built with tools/build_mod.py)")

    # Core finds META in the loaded tail as the first 4-aligned WLMD word
    # followed by meta_version 1; it must be the real one and match the section.
    hits = [o for o in range(0, len(tail) - 95, 4)
            if tail[o:o + 4] == b"WLMD" and tail[o + 4:o + 6] == bytes((1, 0))]
    lines.append(f"tail WLMD     aligned offsets {hits}")
    if not hits:
        fail("no WLMD meta inside the tail (Core could not identify the mod)")
    elif 5 in by_kind and tail[hits[0]:hits[0] + 96] != by_kind[5]:
        fail("first tail WLMD does not match the META section (Core would read the wrong meta)")
    return lines, problems


def cross_check(blob, args):
    """Parse with the upstream / this-repo / reference parsers when given."""
    lines, problems = [], []
    if args.upstream:
        sys.path.insert(0, str(Path(args.upstream) / "src"))
        from z30_extensions import card as upstream_card
        patch = upstream_card.parse(blob)
        sites, imports = upstream_card.mod_links(patch)
        lines.append(f"upstream      card.parse ok: tail={len(patch.tail)} B relocs={len(patch.relocs)} "
                     f"edits={len(patch.edits)} init={patch.init} meta={patch.meta.mod_id if patch.meta else None} "
                     f"sites={len(sites)} imports={len(imports)} pack-roundtrip={upstream_card.pack(patch) == blob}")
        if upstream_card.pack(patch) != blob:
            problems.append("upstream pack(parse(blob)) != blob")
    if args.zfc:
        sys.path.insert(0, str(Path(args.zfc) / "src"))
        from zfc_extensions import card as zfc_card
        patch = zfc_card.parse(blob)
        lines.append(f"zfc           card.parse ok: tail={len(patch.tail)} B relocs={len(patch.relocs)} "
                     f"edits={len(patch.edits)} init={patch.init} "
                     f"extra={[(k, f, len(d)) for k, f, d in patch.extra]} "
                     f"pack-roundtrip={zfc_card.pack(patch) == blob} "
                     f"(no meta field yet: META lands in extra, stage 2b)")
        if zfc_card.pack(patch) != blob:
            problems.append("zfc pack(parse(blob)) != blob")
    if args.ref:
        sys.path.insert(0, str(Path(args.ref)))
        from core.card import unpack_wlcp
        result = unpack_wlcp(blob)
        meta = result["meta"]
        lines.append(f"reference     unpack_wlcp ok: sections="
                     f"{[(k, f, len(d)) for k, (f, d) in result['sections'].items()]} "
                     f"meta={meta.mod_id if meta else None} edits={len(result['edits'])}")
    return lines, problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("pat", type=Path)
    parser.add_argument("--upstream", type=Path, help="wonder-lantern-z30 checkout (cross-check card.parse)")
    parser.add_argument("--zfc", type=Path, help="this repo root (cross-check card.parse)")
    parser.add_argument("--ref", type=Path, help="reference repo root (cross-check core.card.unpack_wlcp)")
    args = parser.parse_args(argv)
    blob = args.pat.read_bytes()
    print(f"{args.pat}:")
    lines, problems = check(blob)
    try:
        extra_lines, extra_problems = cross_check(blob, args)
        lines += extra_lines
        problems += extra_problems
    except Exception as error:  # a parser rejecting the file is a finding, not a crash
        problems.append(f"cross-check failed: {type(error).__name__}: {error}")
    print("\n".join(f"  {line}" for line in lines))
    for problem in problems:
        print(f"PROBLEM: {problem}")
    print("OK" if not problems else f"FAILED ({len(problems)} problem(s))")
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
