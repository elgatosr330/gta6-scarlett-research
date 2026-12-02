# RPF9 "selector-9" encrypted header format — GTA VI (Scarlett) v1.0.2.1

Status: **fully solved and verified** against the leaked Xbox build
(`GTA6.Xbox.v1.0.2.1-CYBERLEEK`, `game_scarlett_master.exe`). Every statement
below was confirmed by decrypting real archives with this specification:

- `common.rpf` — 418/418 entry names resolved (payload key `0x10000002`)
- `audio.rpf` — 103/103 entry names resolved (payload key `0x10000018`;
  layout blob=96, metadata_end=432, prefix=416, split=0xfb0)

Working reference implementation: [`tools/rpf9_decrypt.py`](../../tools/rpf9_decrypt.py).
The cipher and parser are ports of Two-Play/openRAGE
(`crates/rage-rpf/src/rpf9/{cipher,native,index}.rs`), adapted to this build's
key layout. **Note:** forge9's hardcoded `TAG_IV` / positional key-index model
does *not* apply to selector-9 archives in this build — do not trust it for
them (it works fine on the unencrypted/selector-0 archives).

## 1. File header (pre-decryption)

```
offset  size  field
0x00    4     magic '9FPR'
0x04    4     len          — total header length in bytes
0x08    4     split        — boundary between primary and secondary index regions
0x1A    2     count        — number of directory entries (u16)
0x1C    4     blob_size    — size of the "blob" region (see below)
0x30    4     tail         — metadata_end - prefix
0x2E    1     selector     — 0 = plain, 9 = multi-region encrypted (this doc)
```

Derived layout:

```
blob         = 64 + align16(count * 8)
metadata_end = blob + u32@0x1C
prefix       = metadata_end - u32@0x30
```

Regions of the header byte range `[0, len)`:

| Region | Range | Decrypted with |
|---|---|---|
| directory | `[64, blob)` | key `0x10000001`, IV = `header_iv` (see §2) |
| first span | `[blob, prefix)` | **same CBC chain** — IV continues from the directory region |
| second span | `[prefix, split)` | payload key (per-archive), fresh chain with descriptor IV |
| third span | `[split, len)` | payload key, **IV reset** to the same descriptor IV |

## 2. Key material in the executable

All addresses are mapped VAs of `game_scarlett_master.exe` v1.0.2.1 (PE32+).
Convert VA→file offset via the PE section table; the reference tool anchors on
two known offsets to verify its mapping before trusting anything else:

| Item | Mapped VA | File offset (verified) |
|---|---|---|
| Initial S-boxes (16×256 B) | `0x146036F30` | `0x6035D30` |
| Middle T-tables (4096 × u32) | `0x146037F30` | `0x6036D30` |
| `header_iv` (16 B) | `0x1462FD470` | — value: `fa0ed653 4cad7ac1 0ec65fba aed601d6` |
| Key registry | `0x1466E5900` | — see below |

**Key registry**: 24 records × 24 bytes `{tag u64, addr u64, len u64}`. A record
is a CBC key when `(tag & 0xFFFFFFFF) == 0x02000000`, `len == 0x10F4`, and the
blob at `addr` starts with magic `0x4E3B9B8E`. The key id is `tag >> 32`.

**Key blob layout (0x10F4 bytes)**: `[u32 magic][60 × u32 round-key words][4096 B final S-boxes]`

Keys loaded from the v1.0.2.1 build: `0x1`, `0x3`, `0x10000001`–`0x10000002`,
`0x10000015`–`0x1000001a`. The fixed header key is always `0x10000001`; the
payload key varies per archive (descriptor, §3).

**tables.bin**: a 0x5000-byte extract of the cipher tables — first 0x1000 bytes
are the initial S-boxes (must match the exe at `0x6035D30`), next 0x4000 are
the middle T-tables. The reference tool re-verifies this against your own
executable before use, so a stale/foreign tables file fails loudly.

## 3. Directory & payload-key descriptor

After decrypting `[64, blob)`, the directory holds `count` entries of
`{u16 type, u32 offset}` at `64 + i*8`. The entry with **type == 1** points to
the descriptor: absolute position `blob + u32(at+4)`.

Descriptor layout (in the decrypted header):

```
offset  size  field
0       4     payload_key   — key id for the two remaining regions
4       2     iv_len        — must be 16
6       16    initial_iv    — IV for both [prefix,split) and [split,len) chains
```

## 4. Block cipher (table-driven, 16-byte blocks, CBC)

Per openRAGE `cipher.rs`. For a key: derive per-round T-table lookups from the
60 round-key words (rounds 1..13; word 0 is applied in the initial stage), then
for each 16-byte block:

1. **Initial stage**: four output words built by chaining the initial S-boxes
   over the input bytes, XORed with round-key words `kw[0..4)`.
2. **Rounds 1–13**: standard T-table mixing — for each of the four state words,
   XOR of four table lookups (one per source byte at fixed shifts) plus the
   round key; state rotated between rounds.
3. **Final stage**: a fixed 16-byte permutation of the final state bytes, each
   passed through one of 16 "final" S-boxes from the end of the key blob.

CBC decryption: `plain = block_decrypt(stored) ^ iv_prev; iv_next = stored`.
The IV chains across regions as specified in §1 (one shared chain for
directory+first span under `0x10000001`; two independent fresh chains under the
payload key).

## 5. Decrypted catalog structure

After decryption, `[0, len)` is a standard RPF9 native catalog:

```
offset  size  field
0x00    4     magic u32 = 0x5250_4639 ('9FPR')
0x04    4     extent — must equal header length
0x08    4     split (as in §1)
0x1A    2     directories (u16, as in §1)
0x1C    4     blob_size
0x20    2     table_count (u16)
0x22    2     secondary   — number of secondary tables (≤ table_count)
0x24    4     count       — entry slots
0x2C    1     width       — index cell size: 1, 2 or 4 bytes
0x2D    1     bit0        — wide_align
```

Region computation (`aligned(v,a) = (v+a-1)&~(a-1)`):

```
primary   = table_count - secondary
dalign,wide = (16,16) if wide_align else (4,8)
directory         = aligned(64, dalign)
blob              = aligned(directory + directories*8, wide)
descriptors       = aligned(blob + blob_size, wide)
indices           = aligned(descriptors + table_count*24, width)
data              = aligned(indices + primary*count*width, 8)
secondary_indices = aligned(split, width)
secondary_data    = aligned(secondary_indices + secondary*count*width, 8)
```

**Table descriptors** (24 bytes each, at `descriptors + col*24`):
`{type u64, records u32 @+8, offset u32 @+12, stride u16 @+16}`. Primary table
records live in `[data, split)`, secondary ones in `[secondary_data, extent)`;
record address = `base + offset + idx*stride`.

**Index matrix**: for entry slot `s` and column `c`: cell at
`mat + (s * cols + local) * width` where primary columns use `indices`/
`primary`, secondary use `secondary_indices`/`secondary`. A cell equal to the
all-ones value for `width` means "no record in this table".

**Table type identifiers (u64)** observed in this build:

| Constant | Value | Meaning |
|---|---|---|
| RESOURCE | `0xBA18_0AFB_232D_1B4B` | payload: resource record |
| CHUNKED  | `0x33F7_0DFA_F2C5_0989` | payload: chunked storage |
| RAW      | `0x4EAA_16DD_8299_95BC` | payload: raw record |
| HASH32   | `0xB707_6B62_45D3_5FB5` | entry name hash, 32-bit (joaat) |
| HASH64   | `0x73BC_B72D_CE74_F11F` | entry name hash, 64-bit (native MurmurHash3 variant — see [rpf9-name-hashes.md](rpf9-name-hashes.md)) |
| CHUNKS   | `0xE0C1_2D7A_5D48_84C5` | chunk table for CHUNKED payloads |
| ENCRYPTION | `0x2860_30A3_58A7_89FB` | per-member CTR encryption record (see §6) |

**Payload records** (offsets are 16-byte-aligned, hence the `<< 4`):

- RESOURCE: `offset = u32@r+12 << 4`, `stored = u32@r+8 << 4`,
  `size = (u32@r & 0x7FFFFFF0) + (u32@r+4 & 0xFFFFFFFF0)`,
  `type_id = byte@r+16`, `layout = byte@r+17`
- CHUNKED: `offset = u64@r (low 40 bits) << 4`, `stored = u64@r+8 (low 40 bits) << 4`,
  `size = u64@r+16 (low 44 bits)`, `type_id = byte@r+5`, `layout = byte@r+6`
- RAW: `offset = u32@r+4 << 4`, `stored = u32@r << 4`,
  `size = u64@r+8 (low 48 bits)`, `type_id = byte@r+14`, `layout = byte@r+15`

## 6. Member-level CTR encryption (known, not required for catalogs)

Entries may carry an ENCRYPTION table record; the CTR primitive uses separate
tables at mapped VAs `0x146040F30` / `0x146041F30` (magic family `0x2718ce5d`)
with `counter_block`/`crypt_ctr` per openRAGE `cipher.rs`. Not needed for
directory/name recovery; required only to decrypt individual member payloads.

## 7. Name hashes

- **h32**: Jenkins one-at-a-time (joaat), **case-sensitive as-is** — this build
  does *not* lowercase before hashing (verified against ground-truth pairs,
  e.g. `heightContentMode → 0x001098c1`).
- **h64**: native MurmurHash3 x64-128 variant with per-byte normalization
  inside word construction and a non-standard tail — full spec in
  [rpf9-name-hashes.md](rpf9-name-hashes.md). Verified 418/418 against
  `common.rpf` labels.

## 8. Verification summary

| Check | Result |
|---|---|
| PE mapping anchors (S-box/T-table offsets) | pass — asserted at startup of the reference tool |
| tables.bin S-boxes == exe bytes @0x6035D30 | pass |
| `common.rpf` decrypt + catalog parse | 418 entries, 418/418 names resolved (h64) |
| `audio.rpf` decrypt + catalog parse | 103 entries, 103/103 names resolved; magic OK post-decrypt |
| Brute force (all candidate keys × both IV candidates) | only the §2 key set yields valid directory structures — no alternative interpretation found |
