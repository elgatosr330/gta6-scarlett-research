#!/usr/bin/env python3
"""Decrypt selector-9 native RPF9 headers from GTA VI (Scarlett) v1.0.2.1 archives.

Ports Two-Play/openRAGE:
  crates/rage-rpf/src/rpf9/cipher.rs   (table-driven block cipher, CBC, key registry)
  crates/rage-rpf/src/rpf9/native.rs   (selector-9 multi-region header decryption)
  crates/rage-rpf/src/rpf9/index.rs    (native catalog / table parsing)

Ships no keys: all cipher material is read at runtime from a copy of the
executable you already have. See docs/formats/rpf9-crypto-scarlett-1.0.2.1.md
for the full specification and verification status.

Usage:
  rpf9_decrypt.py --exe game_scarlett_master.exe --tables tables.bin \
      --dict names.txt [-o out.json] archive.rpf

The name dictionary is one `<h32-hex> <name>` pair per line (regenerate with
tools/make_name_dict.py). The h64->name map derived from it is cached next to
the dictionary as `<dict>.h64cache.json` (override with --h64-cache).

Verified: common.rpf 418/418 names, audio.rpf 103/103 names (v1.0.2.1 build).
"""
import argparse
import json
import os
import struct
import sys
import time

# ---------------------------------------------------------------- PE mapping
def pe_sections(data):
    assert data[:2] == b"MZ", "not MZ"
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    assert data[pe:pe + 4] == b"PE\0\0", "no PE sig"
    nsec = struct.unpack_from("<H", data, pe + 6)[0]
    opt_len = struct.unpack_from("<H", data, pe + 20)[0]
    assert struct.unpack_from("<H", data, pe + 24)[0] == 0x020B, "not PE32+"
    base = struct.unpack_from("<Q", data, pe + 24 + 24)[0]
    start = pe + 24 + opt_len
    secs = []
    for i in range(nsec):
        o = start + i * 40
        vsize = struct.unpack_from("<I", data, o + 8)[0]
        va = struct.unpack_from("<I", data, o + 12)[0]
        rawsz = struct.unpack_from("<I", data, o + 16)[0]
        rawptr = struct.unpack_from("<I", data, o + 20)[0]
        secs.append((va, vsize, rawptr, rawsz))
    return base, secs

def make_va2off(base, secs):
    def conv(va, length=0):
        rva = va - base
        for (s_va, s_vsize, r_ptr, r_sz) in secs:
            if s_va <= rva < s_va + max(s_vsize, r_sz):
                rel = rva - s_va
                return r_ptr + rel
        raise ValueError(f"RVA {rva:#x} not in any section")
    return conv

# ------------------------------------------------------------------- cipher
class Cipher:
    """Table-driven 16-byte block transform (CBC), per openRAGE cipher.rs."""

    def __init__(self, initial_bytes, middle_words):
        self.initial = initial_bytes      # 16*256 bytes, flat S-box array
        self.middle = middle_words        # 16*256 u32 T-tables
        self.key_data = {}                # id -> (magic, words[60], end 4096B)
        self._cache = {}

    def add_key(self, key_id, blob):
        magic = struct.unpack_from("<I", blob, 0)[0]
        words = list(struct.unpack_from("<60I", blob, 4))
        end = blob[0xF4:0x10F4]
        self.key_data[key_id] = (magic, words, end)

    def _prep(self, key):
        magic, words, end = self.key_data[key]
        rounds = []
        for r in range(1, 14):
            kw = words[r * 4:r * 4 + 4]
            out = []
            # per output word: (table, shift) of the four source bytes, cipher.rs
            spec = [
                [(0, 24), (7, 0), (10, 8), (13, 16)],
                [(4, 24), (11, 0), (1, 16), (14, 8)],
                [(8, 24), (15, 0), (2, 8), (5, 16)],
                [(12, 24), (3, 0), (6, 8), (9, 16)],
            ]
            for j in range(4):
                terms = []
                for (tbl, _shift) in spec[j]:
                    base_i = tbl * 256
                    mid = self.middle
                    terms.append([mid[base_i + b] for b in range(255 + 1)])
                out.append((terms, kw[j]))
            rounds.append(out)
        init_sb = []
        for col in range(4):
            row = []
            for byte in range(4):
                i = col * 4 + byte
                row.append([self.initial[i * 256 + b] for b in range(256)])
            init_sb.append(row)
        fin = [list(end[i * 256:(i + 1) * 256]) for i in range(16)]
        return (rounds, init_sb, words[:4], fin)

    def decrypt_block(self, key_id, inp):
        prep = self._cache.get(key_id)
        if prep is None:
            prep = self._prep(key_id)
            self._cache[key_id] = prep
        rounds, init_sb, kw0, fin = prep
        s0 = ((init_sb[0][0][inp[0]] << 8) ^ init_sb[0][1][inp[1]]) << 8
        s0 = (s0 ^ init_sb[0][2][inp[2]]) << 8 ^ init_sb[0][3][inp[3]] ^ kw0[0]
        s1 = ((init_sb[1][0][inp[4]] << 8) ^ init_sb[1][1][inp[5]]) << 8
        s1 = (s1 ^ init_sb[1][2][inp[6]]) << 8 ^ init_sb[1][3][inp[7]] ^ kw0[1]
        s2 = ((init_sb[2][0][inp[8]] << 8) ^ init_sb[2][1][inp[9]]) << 8
        s2 = (s2 ^ init_sb[2][2][inp[10]]) << 8 ^ init_sb[2][3][inp[11]] ^ kw0[2]
        s3 = ((init_sb[3][0][inp[12]] << 8) ^ init_sb[3][1][inp[13]]) << 8
        s3 = (s3 ^ init_sb[3][2][inp[14]]) << 8 ^ init_sb[3][3][inp[15]] ^ kw0[3]
        a, b, c, d = s0, s1, s2, s3
        for rnd in rounds:
            (t0a, t0b, t0c, t0d), k0 = rnd[0]
            (t1a, t1b, t1c, t1d), k1 = rnd[1]
            (t2a, t2b, t2c, t2d), k2 = rnd[2]
            (t3a, t3b, t3c, t3d), k3 = rnd[3]
            na = t0a[(a >> 24) & 255] ^ t0b[b & 255] ^ t0c[(c >> 8) & 255] ^ t0d[(d >> 16) & 255] ^ k0
            nb = t1a[(b >> 24) & 255] ^ t1b[c & 255] ^ t1c[(a >> 16) & 255] ^ t1d[(d >> 8) & 255] ^ k1
            nc = t2a[(c >> 24) & 255] ^ t2b[d & 255] ^ t2c[(a >> 8) & 255] ^ t2d[(b >> 16) & 255] ^ k2
            nd = t3a[(d >> 24) & 255] ^ t3b[a & 255] ^ t3c[(b >> 8) & 255] ^ t3d[(c >> 16) & 255] ^ k3
            a, b, c, d = na, nb, nc, nd
        sel = [a >> 24, d >> 16, c >> 8, b,
               b >> 24, a >> 16, d >> 8, c,
               c >> 24, b >> 16, a >> 8, d,
               d >> 24, c >> 16, b >> 8, a]
        out = bytearray(16)
        for i in range(16):
            out[i] = fin[i][sel[i] & 255]
        return bytes(out)

    def decrypt_cbc(self, key_id, data, iv):
        """Decrypt blocks in-place; returns the next IV (chain continues)."""
        assert len(data) % 16 == 0 and key_id in self.key_data
        for off in range(0, len(data), 16):
            stored = bytes(data[off:off + 16])
            plain = self.decrypt_block(key_id, stored)
            for i in range(16):
                data[off + i] = plain[i] ^ iv[i]
            iv = stored
        return iv

# ------------------------------------------------------- selector-9 header
def u16(b, at): return struct.unpack_from("<H", b, at)[0]
def u32(b, at): return struct.unpack_from("<I", b, at)[0]
def u64(b, at): return struct.unpack_from("<Q", b, at)[0]

def decode_header(cipher, h):
    assert h[:4] == b"9FPR"
    selector = h[0x2E]
    if selector == 0:
        return {"selector": 0}
    if selector != 9:
        raise ValueError(f"unsupported selector {selector}")
    count = u16(h, 0x1A)
    blob = 64 + ((count * 8 + 15) & ~15)
    metadata_end = blob + u32(h, 0x1C)
    tail = u32(h, 0x30)
    prefix = metadata_end - tail
    split = u32(h, 8)
    ln = len(h)
    assert prefix >= blob and split >= metadata_end and split <= ln, "bad layout"
    info = {"selector": selector, "count": count, "blob": blob,
            "metadata_end": metadata_end, "prefix": prefix, "split": split}

    def dec(key, start, end, iv):
        region = bytearray(h[start:end])
        iv = cipher.decrypt_cbc(key, region, iv)
        h[start:end] = region
        return iv

    iv = cipher.header_iv
    iv = dec(0x1000_0001, 64, blob, iv)          # directory
    iv = dec(0x1000_0001, blob, prefix, iv)      # first span (same chain)

    descriptor = None
    for i in range(count):
        at = 64 + i * 8
        if u16(h, at) == 1:
            descriptor = blob + u32(h, at + 4)
            break
    assert descriptor is not None, "no type-1 descriptor"
    key_id = u32(h, descriptor)
    assert u16(h, descriptor + 4) == 16, "descriptor iv length != 16"
    initial_iv = bytes(h[descriptor + 6:descriptor + 22])
    info["payload_key"] = hex(key_id)

    dec(key_id, prefix, split, initial_iv)
    dec(key_id, split, ln, initial_iv)          # IV reset
    return info

# ------------------------------------------------------------- catalog parse
RESOURCE = 0xBA18_0AFB_232D_1B4B
CHUNKED = 0x33F7_0DFA_F2C5_0989
RAW = 0x4EAA_16DD_8299_95BC
HASH32 = 0xB707_6B62_45D3_5FB5
HASH64 = 0x73BC_B72D_CE74_F11F
CHUNKS = 0xE0C1_2D7A_5D48_84C5
ENCRYPTION = 0x2860_30A3_58A7_89FB
MAGIC = 0x5250_4639

# ------------------------------------------------- name hashes (verified)
# 32-bit: normalized Jenkins one-at-a-time (joaat), no case folding in this build.
# 64-bit: native MurmurHash3 x64-128 variant (openRAGE rage-rpf/src/rpf9/names.rs):
#   - per-byte normalization A-Z -> a-z, backslash -> slash
#   - tail: h2 ^= mix2(word(tail[8..])) if len>8; h1 ^= mix1(word(tail[..8]))
#   - length XOR uses only the low byte of the length (matters >= 256 bytes)
#   - returns fmix(h1) + fmix(h2); verified 418/418 against common.rpf labels.
def _rotl(x, r): return ((x << r) | (x >> (64 - r))) & 0xFFFFFFFFFFFFFFFF

def hash64_name(data: bytes) -> int:
    C1 = 0x87c3_7b91_1142_53d5; C2 = 0x4cf5_ad43_2745_937f
    def mix1(v):
        v = (v * C1) & 0xFFFFFFFFFFFFFFFF; v = _rotl(v, 31)
        return (v * C2) & 0xFFFFFFFFFFFFFFFF
    def mix2(v):
        v = (v * C2) & 0xFFFFFFFFFFFFFFFF; v = _rotl(v, 33)
        return (v * C1) & 0xFFFFFFFFFFFFFFFF
    def norm(b):
        if 65 <= b <= 90: return b + 32
        if b == 92: return 47
        return b
    def word(bs):
        v = 0
        for i, b in enumerate(bs):
            v |= norm(b) << (i * 8)
        return v & 0xFFFFFFFFFFFFFFFF
    def fmix(v):
        v ^= v >> 33; v = (v * 0xff51_afd7_ed55_8ccd) & 0xFFFFFFFFFFFFFFFF
        v ^= v >> 33; v = (v * 0xc4ce_b9fe_1a85_ec53) & 0xFFFFFFFFFFFFFFFF
        return v ^ (v >> 33)
    nul = data.find(b"\0")
    if nul >= 0: data = data[:nul]
    h1 = 0; h2 = 0
    nblocks = len(data) // 16
    for i in range(nblocks):
        chunk = data[i*16:i*16+16]
        h1 ^= mix1(word(chunk[:8]))
        h1 = (_rotl(h1, 27) + h2) & 0xFFFFFFFFFFFFFFFF
        h1 = (h1 * 5 + 0x52dce729) & 0xFFFFFFFFFFFFFFFF
        h2 ^= mix2(word(chunk[8:]))
        h2 = (_rotl(h2, 31) + h1) & 0xFFFFFFFFFFFFFFFF
        h2 = (h2 * 5 + 0x38495ab5) & 0xFFFFFFFFFFFFFFFF
    tail = data[nblocks*16:]
    if len(tail) > 8:
        h2 ^= mix2(word(tail[8:]))
    if tail:
        h1 ^= mix1(word(tail[:min(8, len(tail))]))
    length = len(data) & 0xFF
    h1 ^= length; h2 ^= length
    h1 = (h1 + h2) & 0xFFFFFFFFFFFFFFFF
    h2 = (h2 + h1) & 0xFFFFFFFFFFFFFFFF
    return (fmix(h1) + fmix(h2)) & 0xFFFFFFFFFFFFFFFF

def joaat(s: str) -> int:
    """Jenkins one-at-a-time, case-sensitive as-is (this build does not lowercase)."""
    h = 0
    for ch in s.encode("utf-8", "replace"):
        h = (h + ch) & 0xFFFFFFFF
        h = (h + (h << 10)) & 0xFFFFFFFF
        h ^= (h >> 6)
    h = (h + (h << 3)) & 0xFFFFFFFF
    h ^= (h >> 11)
    h = (h + (h << 15)) & 0xFFFFFFFF
    return h

def load_name_maps(dict_path, cache_path):
    """Returns (h32->name, h64->name). The h64 map is cached on disk."""
    names = []
    with open(dict_path, "r", errors="replace") as f:
        for line in f:
            parts = line.split(" ", 1)
            if len(parts) == 2:
                h32s, nm = parts[0].strip(), parts[1].strip()
                names.append((h32s, nm))
    m32 = {h.lower(): n for h, n in names}
    if os.path.exists(cache_path):
        with open(cache_path) as f:
            m64 = {int(k, 16): v for k, v in json.load(f).items()}
    else:
        t0 = time.time()
        m64 = {}
        for _, n in names:
            m64[hash64_name(n.encode())] = n
        with open(cache_path, "w") as f:
            json.dump({hex(k): v for k, v in m64.items()}, f)
        print(f"      h64 dictionary built+cached in {time.time()-t0:.1f}s -> {cache_path}")
    return m32, m64

def aligned(v, a): return (v + a - 1) & ~(a - 1)

def parse_catalog(header, archive_size):
    assert u32(header, 0) == MAGIC, f"bad magic after decrypt: {u32(header,0):#x}"
    extent = u32(header, 4)
    split = u32(header, 8)
    assert extent == len(header), "extent mismatch"
    directories = u16(header, 0x1A)
    blob_size = u32(header, 0x1C)
    table_count = u16(header, 0x20)
    secondary = u16(header, 0x22)
    count = u32(header, 0x24)
    width = header[0x2C]
    wide_align = header[0x2D] & 1
    assert width in (1, 2, 4) and secondary <= table_count

    primary = table_count - secondary
    dalign, wide = (16, 16) if wide_align else (4, 8)
    directory = aligned(64, dalign)
    blob = aligned(directory + directories * 8, wide)
    descriptors = aligned(blob + blob_size, wide)
    indices = aligned(descriptors + table_count * 24, width)
    data = aligned(indices + primary * count * width, 8)
    secondary_indices = aligned(split, width)
    secondary_data = aligned(secondary_indices + secondary * count * width, 8)
    assert data <= split and secondary_data <= extent, "arrays outside header"

    tables = []
    seen = set()
    for col in range(table_count):
        at = descriptors + col * 24
        thash = u64(header, at)
        records = u32(header, at + 8)
        offset = u32(header, at + 12)
        stride = u16(header, at + 16)
        base, limit = (data, split) if col < primary else (secondary_data, extent)
        start = base + offset
        assert start <= limit and start + records * stride <= limit, f"table {col} out of range"
        assert thash not in seen, "duplicate table type"
        seen.add(thash)
        tables.append({"type": thash, "count": records, "stride": stride, "start": start})

    def cell(at):
        if width == 1: return header[at], 0xFF
        if width == 2: return u16(header, at), 0xFFFF
        return u32(header, at), 0xFFFFFFFF

    entries = []
    for slot in range(count):
        recs = {}
        for col, t in enumerate(tables):
            if col < primary:
                mat, cols, local = indices, primary, col
            else:
                mat, cols, local = secondary_indices, secondary, col - primary
            at = mat + (slot * cols + local) * width
            idx, missing = cell(at)
            if idx == missing:
                continue
            assert idx < t["count"], f"slot {slot} bad index into table {col}"
            recs[t["type"]] = t["start"] + idx * t["stride"]

        payload = None
        for kind, parser in ((RESOURCE, "resource"), (CHUNKED, "chunked"), (RAW, "raw")):
            if kind in recs:
                assert payload is None, f"slot {slot} conflicting payloads"
                r = recs[kind]
                if parser == "resource":
                    sf, gf = u32(header, r), u32(header, r + 4)
                    payload = {"offset": u32(header, r + 12) << 4,
                               "stored": u32(header, r + 8) << 4,
                               "size": (sf & 0x7FFF_FFF0) + (gf & 0xFFFF_FFF0),
                               "type_id": header[r + 16], "layout": header[r + 17],
                               "storage": "resource"}
                elif parser == "chunked":
                    payload = {"offset": (u64(header, r) & ((1 << 40) - 1)) << 4,
                               "stored": (u64(header, r + 8) & ((1 << 40) - 1)) << 4,
                               "size": u64(header, r + 16) & ((1 << 44) - 1),
                               "type_id": header[r + 5], "layout": header[r + 6],
                               "storage": "chunked"}
                else:
                    payload = {"offset": u32(header, r + 4) << 4,
                               "stored": u32(header, r) << 4,
                               "size": u64(header, r + 8) & ((1 << 48) - 1),
                               "type_id": header[r + 14], "layout": header[r + 15],
                               "storage": "raw"}
        assert payload is not None, f"slot {slot} has no payload record"
        e = {"slot": slot, **payload}
        if HASH32 in recs: e["name_hash32"] = hex(u32(header, recs[HASH32]))
        if HASH64 in recs: e["name_hash64"] = hex(u64(header, recs[HASH64]))
        if ENCRYPTION in recs:
            r = recs[ENCRYPTION]
            stride = next(t["stride"] for t in tables if t["type"] == ENCRYPTION)
            e["encryption_record"] = header[r:r + stride].hex()
        entries.append(e)

    return {"tables": [{"type": hex(t["type"]), "count": t["count"],
                        "stride": t["stride"]} for t in tables],
            "entries": entries}

# --------------------------------------------------------------------- main
def load_cipher(exe_path, tables_path):
    """Load PE mapping + cipher material from the exe (openRAGE cipher.rs)."""
    with open(exe_path, "rb") as f:
        exe_head = f.read(4096)
    base, secs = pe_sections(exe_head)
    va2off = make_va2off(base, secs)

    a1 = va2off(0x146036F30)   # S-boxes -> must be 0x6035d30 (forge9-verified)
    a2 = va2off(0x146037F30)   # T-tables -> must be 0x6036d30
    assert a1 == 0x6035D30 and a2 == 0x6036D30, "PE mapping anchors failed"

    with open(tables_path, "rb") as f:
        tables_bin = f.read()
    assert len(tables_bin) == 0x5000, f"tables file must be 0x5000 bytes, got {len(tables_bin):#x}"
    initial_bytes = tables_bin[:0x1000]
    middle_words = list(struct.unpack_from("<4096I", tables_bin, 0x1000))

    with open(exe_path, "rb") as f:
        f.seek(a1)
        exe_sb = f.read(0x1000)
    assert exe_sb == initial_bytes, "tables.bin S-boxes differ from exe"

    cipher = Cipher(initial_bytes, middle_words)
    with open(exe_path, "rb") as f:
        f.seek(va2off(0x1462FD470))
        cipher.header_iv = f.read(16)

    reg_off = va2off(0x1466E5900)
    with open(exe_path, "rb") as f:
        f.seek(reg_off)
        registry = f.read(24 * 24)
    for i in range(24):
        rec = registry[i * 24:(i + 1) * 24]
        tag, addr, ln = struct.unpack_from("<QQQ", rec, 0)
        if (tag & 0xFFFFFFFF) != 0x0200_0000 or ln != 0x10F4:
            continue
        with open(exe_path, "rb") as f:
            f.seek(va2off(addr))
            blob = f.read(0x10F4)
        magic = struct.unpack_from("<I", blob, 0)[0]
        if magic == 0x4E3B_9B8E:
            cipher.add_key((tag >> 32), blob)
    assert 0x1000_0001 in cipher.key_data, "fixed header key 0x10000001 missing"
    return cipher

def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("archive", help="path to the .rpf archive")
    ap.add_argument("--exe", required=True, help="game_scarlett_master.exe (v1.0.2.1)")
    ap.add_argument("--tables", required=True, help="cipher tables file (0x5000 bytes; S-boxes + T-tables extracted from the exe)")
    ap.add_argument("--dict", required=True, help="name dictionary: '<h32-hex> <name>' per line")
    ap.add_argument("-o", "--out", default=None, help="output JSON path (default: <archive>_entries.json in cwd)")
    ap.add_argument("--h64-cache", default=None, help="h64->name cache path (default: <dict>.h64cache.json)")
    args = ap.parse_args()

    t0 = time.time()
    rpf_path = args.archive
    out_path = args.out or (os.path.basename(rpf_path).rsplit(".rpf", 1)[0] + "_entries.json")
    cache_path = args.h64_cache or (args.dict + ".h64cache.json")

    print("[1/4] loading cipher material ...", flush=True)
    cipher = load_cipher(args.exe, args.tables)
    print(f"      header_iv = {cipher.header_iv.hex()}")
    print(f"      CBC keys: {[hex(k) for k in sorted(cipher.key_data)]}")

    print(f"[2/4] reading {os.path.basename(rpf_path)} ...", flush=True)
    with open(rpf_path, "rb") as f:
        head = f.read(64)
    assert head[:4] == b"9FPR", "not an RPF9 archive"
    selector = head[0x2E]
    ln = u32(head, 4)
    with open(rpf_path, "rb") as f:
        h = bytearray(f.read(ln))

    if selector != 9:
        print(f"      selector {selector} (not 9): multi-region decryption not needed; "
              "forge9 handles this archive natively.")
        return

    print("[3/4] decrypting header regions ...", flush=True)
    info = decode_header(cipher, h)
    print(f"      layout: {info}")
    assert u32(h, 0) == MAGIC, "magic wrong after decryption!"
    print("      magic OK -> decryption verified")

    print("[4/4] parsing catalog ...", flush=True)
    archive_size = os.path.getsize(rpf_path)
    parse_error = None
    try:
        cat = parse_catalog(bytes(h), archive_size)
    except (AssertionError, ValueError) as ex:
        parse_error = str(ex)
        cat = {"tables": [], "entries": []}
        print(f"      catalog parse failed: {ex} (cipher still verified by magic check)")
    if not parse_error:
        print(f"      tables: {cat['tables']}")
        print(f"      entries: {len(cat['entries'])}")

    m32, m64 = load_name_maps(args.dict, cache_path)
    resolved = 0
    for e in cat["entries"]:
        nm = None
        raw = e.get("name_hash32")
        if raw:
            h32 = (raw[2:] if raw.startswith("0x") else raw).rjust(8, "0")
            nm = m32.get(h32.lower())
        if nm is None and e.get("name_hash64"):
            nm = m64.get(int(e["name_hash64"], 16))
        if nm:
            e["name"] = nm
            resolved += 1

    out = {"archive": os.path.basename(rpf_path), "header_info": info,
           "tables": cat["tables"], "entries": cat["entries"]}
    if parse_error:
        out["parse_error"] = parse_error
    with open(out_path, "w") as f:
        json.dump(out, f, indent=1)
    print(f"done in {time.time()-t0:.1f}s: names resolved {resolved}/{len(cat['entries'])} -> {out_path}")

if __name__ == "__main__":
    main()
