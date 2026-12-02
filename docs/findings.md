# GTA VI (Scarlett) Xbox Leak — Reverse Engineering Findings

Target: leaked Xbox Series package **v1.0.2.1** (`GTA6.Xbox.v1.0.2.1-CYBERLEEK`),
analyzed read-only. Method: REA workflow + custom tooling (forge9 cataloger,
Python RPF9 decrypter). This repository contains the analysis and tools; it
contains **no game content** — see [CONTRIBUTING.md](../../CONTRIBUTING.md).

---

## 1. Official identity (observed — from shipped manifests)

Read directly from `MicrosoftGame.Config` and `appxmanifest.xml`:

| Field | Value |
|---|---|
| Display name | Grand Theft Auto VI |
| Publisher | Rockstar Games (CN `3164F9C2-2C28-4832-BBE3-A642A4EF0054`) |
| Identity Name | `RockstarGamesInc.28872443D20A7` |
| Version | **1.0.2.1** (matches folder name) |
| TitleId | `7952987A` |
| StoreId | `9NL3WWNZLZZN` |
| MSAAppId | `000000004060F900` |
| Executable | `game_scarlett_master.exe` (app Id "GTAO") |
| TargetDeviceFamily | **Scarlett** (Xbox Series X\|S) |
| Localization | 35 language resource sets |
| VM config | SMTEnabled; XboxLockhart / AnacondaTitleMemory = Advanced |

This is a genuine retail-format Xbox build, not a devkit dump: full Appx identity, store IDs, and publisher certificate chain are present.

## 2. Engine & tech stack (observed — PE imports + shipped DLLs)

`game_scarlett_master.exe`:
- PE32+ amd64; imphash `eb03ed12c66f4960e523f3c2c37b3970`; 68 imported DLLs / 587 functions. Full import table: [`data/inspect-pe-imports.json`](../../data/inspect-pe-imports.json).
- Imports are the standard GDK surface: `api-ms-win-core-*` contract DLLs, **`xmem.dll`** (console memory manager — see [research/pc-port-landscape.md](../research/pc-port-landscape.md) §4 for why this matters), **`d3d12_xs.dll`** (DirectX 12 on Xbox), `WS2_32`, and the MSVC runtime family (`MSVCP140*`, `VCRUNTIME140*`).

Shipped side-by-side DLLs corroborate specific subsystems:
- **`Bink2Scarlett.dll`** — Bink video; matches the 797 `.bk2` entries found in the asset inventory (cutscene/movie playback).
- **`amd_fidelityfx_upscaler_xbox.dll` + `amd_fidelityfx_loader_xbox.dll`** — AMD FidelityFX upscaling shipped for console.
- **`XCurl.dll`, `libHttpClient.GDK.dll`** — HTTP/network stack.
- **`XboxBvhBuilder.dll`** — matches the large `core_bvh4` / `*_bvh4` binary-volume-hierarchy stores in the inventory (collision/physics data).

Inference: RAGE engine, D3D12 backend on Scarlett, Bink for cinematic content.

## 3. RPF9 container format + crypto — fully solved

The leak's archives use Rockstar's **RPF9** format with a "selector-9" multi-region encrypted header. Full specification: **[formats/rpf9-crypto-scarlett-1.0.2.1.md](formats/rpf9-crypto-scarlett-1.0.2.1.md)**. Working tool: [`tools/rpf9_decrypt.py`](../../tools/rpf9_decrypt.py). Summary of what was recovered from the executable and verified against real data:

**Header layout & encryption (observed, verified by decryption):**
- Header regions `[64..blob)` + `[blob..prefix)` are decrypted as one shared CBC chain under fixed key **`0x10000001`**, with `header_iv` read from the exe at mapped VA `0x1462FD470`.
- The decrypted directory contains a type-1 descriptor giving each archive's **payload key id** (varies per archive: common.rpf = `0x10000002`, audio.rpf = `0x10000018`) plus a 16-byte initial IV.
- Regions `[prefix..split)` and `[split..len)` are each fresh CBC chains under that payload key.
- Confirmed by brute force (all candidate keys × both IV candidates): this is the only combination that yields valid directory structures. Note: forge9's hardcoded `TAG_IV` / positional key-index model does **not** apply to this build — do not trust it for selector-9 archives.

**Key registry in the exe (observed):**
- Located at mapped VA `0x1466E5900`: 24 records × 24 bytes `{tag u64, addr u64, len u64}`.
- CBC keys identified by tag low32 == `0x02000000` + magic `0x4e3b9b8e`; key id = `tag >> 32`.
- Key blob layout: `[u32 magic][60 × u32 round-key words][4096 B output S-boxes]`.
- Loaded CBC keys present in this build: `0x1`, `0x3`, `0x10000001`–`0x10000002`, `0x10000015`–`0x1000001a`.

**Name hashes (observed, verified 418/418 against common.rpf):**
- h32 = **joaat** — but this build does **not** lowercase before hashing.
- h64 = a native **MurmurHash3 x64-128 variant**. It differs from standard MurmurHash3 in three ways: per-byte normalization (A–Z→a-z, `\`→`) applied *inside* word construction; a non-standard tail (`h2 ^= mix2(word(tail[8..]))` if len>8, then `h1 ^= mix1(word(tail[..min(8)]))`); and length XOR using only the low byte of the length. Standard transcriptions fail — this exact variant was verified against all 418 common.rpf labels. Full spec: [formats/rpf9-name-hashes.md](formats/rpf9-name-hashes.md).

**Known but not yet needed:**
- Payload members may carry per-member **CTR encryption** (ENCRYPTION table records). The CTR primitive lives in openRAGE `cipher.rs` (`counter_block`/`crypt_ctr`) with separate tables at mapped VAs `0x146040F30` / `0x146041F30`, magic family `0x2718ce5d`. Not required for directory/name recovery.

## 4. Complete asset inventory (observed)

All **22 RPF archives** cataloged: 11 top-level + 10 nested under `pack/` via forge9, plus `audio.rpf` via the custom decrypter (its selector-9 header defeated forge9's assumptions). Catalogs were generated with [`tools/catalog.sh`](../../tools/catalog.sh) and [`tools/rpf9_decrypt.py`](../../tools/rpf9_decrypt.py); per-archive JSON catalogs are regenerable artifacts and not committed (see [data/README.md](../../data/README.md)).

**Totals: 1,037,182 entries · ~451,180 named (~43%) · ~249 GB stored.**

| Archive | Entries | Named | Stored |
|---|---:|---:|---:|
| levels.rpf | 403,488 | 213,411 | 136.0 GB |
| story000.rpf | 144,001 | 118,842 | 33.8 GB |
| audio.rpf | 103 | 103 | 26.6 GB |
| core_bvh4.rpf | 295,244 | 25 | 14.9 GB |
| packs.rpf (nested) | 76,018 | 30,439 | 8.7 GB |
| navmeshes.rpf | 15,657 | 9,532 | 8.3 GB |
| movies.rpf | 515 | 515 | 8.2 GB |
| anim.rpf | 84,940 | 67,219 | 8.0 GB |
| shared_minigame000.rpf | 2,665 | 1,755 | 1.5 GB |
| core_restofworld.rpf | 1,156 | 907 | 1.3 GB |
| data.rpf | 5,622 | 4,398 | 0.5 GB |
| shaders.rpf | 3 | 3 | 0.4 GB |
| textures.rpf | 1,387 | 2 | 0.35 GB |
| story000_restofworld.rpf | 507 | 469 | 0.26 GB |
| story000_script.rpf | 3,072 | 2,118 | 0.14 GB |
| shared_minigame000_bvh4.rpf | 1,331 | 5 | 0.11 GB |
| script.rpf | 1,015 | 981 | 0.01 GB |
| common.rpf | 418 | 418 | — |
| core_restofworld001.rpf | 28 | 27 | — |
| core_licenses_data.rpf | 6 | 5 | — |
| appdata0.rpf | 2 | 2 | — |
| story000_bvh4.rpf | 4 | 4 | — |

Entry kinds: `bin` 947,251 · `awc` 64,514 · `psin` 18,640 · nested `rpf` 4,248 · `rbf` 1,278 · **`bk2` (Bink) 797** · `xml` 349 · `sgd5` 2.

Notes:
- `levels.rpf` + `story000.rpf` are the world/story content (≈170 GB combined).
- `core_bvh4` stores are mostly unnamed binary chunks — consistent with generated BVH collision data (`XboxBvhBuilder.dll`).
- Texture stores use a different naming scheme, hence low "named" counts there.

## 5. Texture stores (partially solved)

- `textures.rpf` itself is **unencrypted**; nested `.rpf` texture stores expose plaintext names + metadata.
- The actual surface data uses **BCPack/rANS** compression with no public decoder; spec research documented in [formats/ttpf-spec.md](formats/ttpf-spec.md). Decoding pixel data remains open.

## 6. audio.rpf — decrypted (this session)

- Layout: blob=96, metadata_end=432, prefix=416, split=0xfb0, payload key `0x10000018`.
- **103/103 entries named** after cracking the h64 hash — e.g. `sfx/core.score` (~2 GB) and radio-station SFX banks. Reference output: [`data/audio_entries.json`](../../data/audio_entries.json).

## 7. Unexamined / open items (bounded unknowns)

| File | Status |
|---|---|
| `Catalog000.bin` | 815 KB PE32+ binary, 1 section — identified only; exports/imports not yet analyzed |
| `gameos.xvd` | 348 MB high-entropy blob (7.65 bits/byte, no compression magic at any offset) — unexplained; likely encrypted or a custom container. NOT the source of any name data in this repo |
| `resources.pri` | MRM PRI v2 resource index (`mrm_pri2`) — identified, not parsed in depth (1 KB only) |
| `Update.alignmentchunk` | 1 byte — trivial |
| ~59% of inventory entries | Unnamed: hashes absent from the name dictionary. Resolved names are candidates; original case/spelling is not recoverable from hashes alone |

## 8. Artifacts in this repository

- [`tools/rpf9_decrypt.py`](../../tools/rpf9_decrypt.py) — complete working tool: decrypts any selector-9 archive header, resolves both h32/h64 name hashes. Parameterized (`--exe --tables --dict -o`); ships no keys.
- [`tools/catalog.sh`](../../tools/catalog.sh) — batch-catalogs every `.rpf` in a package with forge9 (selector-9 archives need `rpf9_decrypt.py`).
- [`tools/make_name_dict.py`](../../tools/make_name_dict.py) — regenerates the name dictionary (joaat + native h64) from a harvested-names file.
- [`data/`](../../data/) — small checked-in reference outputs (PE analysis, key verification, audio/common entry inventories) used to re-verify tool changes; see [data/README.md](../../data/README.md).

## Suggested next steps (on request)

1. Deep-dive `Catalog000.bin` (PE exports/imports — likely the title's content catalog).
2. Attempt `gameos.xvd` identification (entropy analysis, container probing).
3. Implement CTR payload decryption if member-level data extraction is wanted.
4. Enumerate `XMem*` call sites in the executable to spec a unified-memory replacement for discrete-GPU ports — see [research/pc-port-landscape.md](../research/pc-port-landscape.md) §5.
