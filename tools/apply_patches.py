#!/usr/bin/env python3
"""Apply declarative byte patches to a PE executable.

Part of the UMA -> discrete-GPU rebuild track: Ghidra analysis identifies
call sites and code paths (see docs/research/xmem-call-sites.md); this tool
turns an agreed patch list into a patched binary without re-running any
analysis. Patches are addressed by RVA so they survive section layout as long
as the input build is unchanged; verify with --check before trusting output.

Patch file format (JSON):
{
  "target": {
    "sha256": "<expected sha256 of input exe, or omit>",
    "note": "game_scarlett_master.exe v1.0.2.1"
  },
  "patches": [
    {"rva": "0x1a2b3c", "bytes": "e8 11 22 33 44", "note": "..."},
    ...
  ]
}

Usage:
  apply_patches.py PATCHES.json INPUT.exe -o OUTPUT.exe [--check] [--dry-run]

--check verifies each patch's current bytes match an optional "expect" field
(or, without expect, just reports them) so a patch list written against one
build is not silently misapplied to another.
"""
import argparse
import hashlib
import json
import struct
import sys


def parse_hex(s: str) -> bytes:
    return bytes.fromhex(s.replace(" ", "").replace(",", ""))


def load_pe(path: str):
    with open(path, "rb") as f:
        data = bytearray(f.read())
    if data[:2] != b"MZ":
        sys.exit("not a PE file (no MZ)")
    e_lfanew = struct.unpack_from("<I", data, 0x3C)[0]
    if data[e_lfanew:e_lfanew + 4] != b"PE\x00\x00":
        sys.exit("no PE signature")
    coff_off = e_lfanew + 4
    machine, nsections = struct.unpack_from("<HH", data, coff_off)
    opt_size = struct.unpack_from("<H", data, coff_off + 16)[0]
    # optional header starts at coff_off+20; PE32+ magic=0x20B, ImageBase at +0x18
    magic = struct.unpack_from("<H", data, coff_off + 20)[0]
    is_64 = magic == 0x20B
    if not is_64:
        sys.exit(f"only PE32+ (64-bit) supported, got magic 0x{magic:x}")
    image_base = struct.unpack_from("<Q", data, coff_off + 20 + 0x18)[0]
    sec_off = coff_off + 20 + opt_size
    sections = []
    for i in range(nsections):
        so = sec_off + i * 40
        name = data[so:so + 8].rstrip(b"\x00").decode("latin1")
        vsize, vaddr, rawsize, rawptr = struct.unpack_from("<IIII", data, so + 8)
        sections.append((name, vaddr, vsize, rawptr, rawsize))
    return data, image_base, sections


def rva_to_offset(rva: int, sections):
    for name, vaddr, vsize, rawptr, rawsize in sections:
        if vaddr <= rva < vaddr + max(vsize, rawsize):
            off = rawptr + (rva - vaddr)
            if off >= rawptr + rawsize:
                sys.exit(f"RVA 0x{rva:x} maps past end of section {name!r}")
            return off
    sys.exit(f"RVA 0x{rva:x} not in any section")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("patches_json")
    ap.add_argument("input_exe")
    ap.add_argument("-o", "--output", required=True)
    ap.add_argument("--check", action="store_true",
                    help="verify/expect bytes before patching (fail on mismatch)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    spec = json.load(open(args.patches_json))
    data, image_base, sections = load_pe(args.input_exe)

    sha = hashlib.sha256(bytes(data)).hexdigest()
    want_sha = (spec.get("target") or {}).get("sha256")
    if want_sha and want_sha.lower() != sha:
        sys.exit(f"input sha256 mismatch:\n  expected {want_sha}\n  actual   {sha}")

    patches = spec.get("patches", [])
    print(f"input : {args.input_exe} (sha256 {sha[:16]}..., image base 0x{image_base:x})")
    print(f"patches: {len(patches)}")

    ok = True
    for i, p in enumerate(patches):
        rva = int(p["rva"], 16) if isinstance(p["rva"], str) else int(p["rva"])
        newb = parse_hex(p["bytes"])
        off = rva_to_offset(rva, sections)
        cur = bytes(data[off:off + len(newb)])
        expect = p.get("expect")
        if expect is not None and parse_hex(expect) != cur:
            print(f"[{i}] MISMATCH rva=0x{rva:x} off=0x{off:x}")
            print(f"    expected {expect}")
            print(f"    actual   {' '.join(f'{b:02x}' for b in cur)}")
            ok = False
            continue
        note = p.get("note", "")
        if args.check and expect is None:
            print(f"[{i}] rva=0x{rva:x} off=0x{off:x} current={' '.join(f'{b:02x}' for b in cur)}  {note}")
        elif not args.dry_run:
            data[off:off + len(newb)] = newb
            print(f"[{i}] PATCHED rva=0x{rva:x} off=0x{off:x}: "
                  f"{' '.join(f'{b:02x}' for b in cur)} -> {' '.join(f'{b:02x}' for b in newb)}  {note}")

    if not ok:
        sys.exit("byte verification failed; no output written")
    if args.dry_run:
        print("dry run: nothing written")
        return
    with open(args.output, "wb") as f:
        f.write(data)
    out_sha = hashlib.sha256(bytes(data)).hexdigest()
    print(f"output: {args.output} (sha256 {out_sha[:16]}...)")


if __name__ == "__main__":
    main()
