# Reference outputs (small, checked in)

These files are small analysis outputs from the v1.0.2.1 build, kept in git so
that tool changes can be re-verified without a full catalog run. They contain
**no game payload bytes and no key material** — only structure: PE metadata,
entry names/hashes/offsets/sizes.

| File | What it is | Size |
|---|---|---|
| `inspect-pe-imports.json` | Full import table of `game_scarlett_master.exe` (68 DLLs / 587 functions) — includes the `xmem.dll` and `d3d12_xs.dll` surface analyzed in [docs/research/pc-port-landscape.md](../docs/research/pc-port-landscape.md) §4 | 90 KB |
| `inspect-pe-certificates.json` | PE certificate chain (publisher identity) | 2 KB |
| `inspect-pe-load-config.json` | PE load config (SxS, CLR, guard flags) | 5 KB |
| `inspect-pe-resources.json` | PE resource directory summary | 2 KB |
| `key_verify.json` | Verification results for the key-registry locations documented in [docs/formats/rpf9-crypto-scarlett-1.0.2.1.md](../docs/formats/rpf9-crypto-scarlett-1.0.2.1.md) §2 (positions + sizes only, no key bytes) | 3 KB |
| `audio_entries.json` | Full decrypted catalog of `audio.rpf`: 103/103 entries with resolved names — the reference output for [tools/rpf9_decrypt.py](../tools/rpf9_decrypt.py) | 25 KB |
| `common_entries.json` | Full decrypted catalog of `common.rpf`: 418/418 entries named — the h64-hash verification set (see findings §3) | 134 KB |

## What is deliberately NOT in git

These artifacts are large and/or regenerable, or are key material:

| Artifact | Size | Why it's out / how to get it back |
|---|---|---|
| Per-archive forge9 catalogs (`catalog_*.json`) | ~380 MB total (levels alone 119 MB) | Regenerate with [tools/catalog.sh](../tools/catalog.sh) against your own copy. The aggregate inventory table is in [docs/findings.md](../docs/findings.md) §4. |
| `gta6_dict.txt` name dictionary | 40 MB / 1,016,449 lines | Regenerate with [tools/make_name_dict.py](../tools/make_name_dict.py) from the community-published harvested names (see below). Verified byte-identical to the reference. |
| `h64_dict.json` h64→name cache | 57 MB | Built lazily by `rpf9_decrypt.py` on first run, or pre-generated with `make_name_dict.py --with-h64`. |
| `ArchiveItems.txt` (harvested names) | 31 MB / 1,016,567 lines | Published by the community: [ahmed605/GTA6-StringsDatabase](https://github.com/ahmed605/GTA6-StringsDatabase). This is the name source for the v1.0.2.1 dictionary — names were harvested from archive payloads by that project, which is why they do not appear as plaintext in the executable. |
| `tables.bin` / `keys.bin` (cipher tables) | 20 KB / 95 KB | **Key material** — extracted from the executable. Never commit. `rpf9_decrypt.py` reads what it needs directly from your own exe at runtime; a `tables.bin`-style extract is only needed for forge9 (`FORGE9_DATA`). |
| Raw extracted game blobs (textures, TTPF pools, audio) | GBs | Game content — never commit. See [CONTRIBUTING.md](../CONTRIBUTING.md). |

## Re-verifying the tools (no full catalog run needed)

```sh
# 1. dictionary regenerates byte-identical to the reference pipeline
make_name_dict.py ArchiveItems.txt -o /tmp/dict.txt   # expect: unique hashes written: 1016449, skipped: 7

# 2. selector-9 decryption still resolves everything (needs your own copy)
rpf9_decrypt.py --exe <pkg>/game_scarlett_master.exe \
    --tables <your tables.bin> --dict /tmp/dict.txt -o /tmp/audio.json <pkg>/audio.rpf
# expect: names resolved 103/103, entries matching audio_entries.json above
```
