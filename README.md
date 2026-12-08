# gta6-scarlett-research

> **Playing it:** `bash tools/play.sh` — runs the game through **larp**
> (LarpCity). See [docs/BASELINE.md](docs/BASELINE.md) for the current
> setup and why it replaced mandy/leonida on 2026-12-07.


Community reverse-engineering research on the leaked **Xbox Series (Scarlett)
build of Grand Theft Auto VI, v1.0.2.1** — format documentation, verified
analysis, and small tools. No game content, no keys: everything here runs
against a copy you already have.

> **Legal note.** This project is not affiliated with Rockstar Games, Take-Two
> Interactive, or Microsoft. It documents formats and structure observed in a
> leaked commercial build. Take-Two has been actively enforcing against porting
> projects (DMCA waves on 2026-11-24 and 2026-12-01 — see the legal landscape
> section of [docs/research/pc-port-landscape.md](docs/research/pc-port-landscape.md)).
> This repo stays in the docs+tools category on purpose; keep it that way (see
> [CONTRIBUTING.md](CONTRIBUTING.md)).

## What is solved

| Area | Status | Where |
|---|---|---|
| RPF9 "selector-9" encrypted header format + crypto | **Fully solved**, verified by decryption (common.rpf 418/418, audio.rpf 103/103 names) | [docs/formats/rpf9-crypto-scarlett-1.0.2.1.md](docs/formats/rpf9-crypto-scarlett-1.0.2.1.md), [tools/rpf9_decrypt.py](tools/rpf9_decrypt.py) |
| Entry name hashes (h32 joaat as-is; h64 native MurmurHash3 variant) | **Fully solved**, verified 418/418 against common.rpf labels | [docs/formats/rpf9-name-hashes.md](docs/formats/rpf9-name-hashes.md), [tools/make_name_dict.py](tools/make_name_dict.py) |
| Complete asset inventory: all 22 archives, **1,037,182 entries**, ~451k named (~43%), ~249 GB stored | Done (catalogs regenerable, not committed) | [docs/findings.md](docs/findings.md) §4, [tools/catalog.sh](tools/catalog.sh), [data/README.md](data/README.md) |
| Build identity & tech stack (GDK surface, xmem/d3d12_xs imports, Bink/FidelityFX/BVH subsystems) | Documented from shipped manifests + PE analysis | [docs/findings.md](docs/findings.md) §1–2, `data/inspect-pe-*.json` |
| TTPF texture-pool layout (BCPack/rANS surface data) | Spec merged from community sources; **pixel decoding still open** | [docs/formats/ttpf-spec.md](docs/formats/ttpf-spec.md) |
| RDNA2 → DXIL shader lifter design | Stage-1 architecture doc | [docs/shaders/rdna2-dxil-lifter-design.md](docs/shaders/rdna2-dxil-lifter-design.md) |
| PC port landscape + unified-memory (UMA) analysis for discrete-GPU rebuilds | Research write-up with verified sources and a phased rebuild blueprint | [docs/research/pc-port-landscape.md](docs/research/pc-port-landscape.md) |
| XMem/UMA call-site inventory of `game_scarlett_master.exe` (Ghidra 12.1.4): **74 sites**, 29 imports, decoded flags/kinds | Done; first in-binary patches verified at 60 fps | [docs/research/xmem-call-sites.md](docs/research/xmem-call-sites.md), [docs/research/uma-patch-plan.md](docs/research/uma-patch-plan.md) §5–6 |
| VRAM budget tuning for discrete GPU (the PCIe bottleneck fix) | **Key optimization**: keep textures in 16 GB VRAM instead of streaming over PCIe | [docs/research/vram-tuning.md](docs/research/vram-tuning.md), [tools/launch_tuned.sh](tools/launch_tuned.sh) |
| Run pipeline: game boots and presents on Linux (Wine 11 + vkd3d-proton 3.1 + **DXVK 3.2 dxgi fix**), 60 fps title scene | Verified; Windows path documented | [docs/run/linux-windows-run-pipeline.md](docs/run/linux-windows-run-pipeline.md) |
| First in-binary UMA patches: 5× pool-bit drops + 1× transfer NOP (verified `expect` bytes, applied to test copy) | **Applied and running at 60 fps** (title scene verified) | [patches/all-combined.json](patches/all-combined.json), [tools/apply_patches.py](tools/apply_patches.py) |
| Full decompile of the title binary + organized picture: **364,127 functions, 100% of `.text`** (Ghidra 12.1.4); all 13 subsystems mapped, ~116 hub functions named | Done; runtime-agnostic (describes the game, not the runtime) — entry point + naming ledger + per-subsystem deep dives | [docs/decompilation/README.md](docs/decompilation/README.md), [docs/decompilation/naming-ledger.md](docs/decompilation/naming-ledger.md) |

## Repository layout

```
docs/findings.md                  full RE findings report (the main document)
docs/formats/                     RPF9 crypto spec, name-hash spec, TTPF spec
docs/shaders/                     RDNA2→DXIL lifter design
docs/research/                    PC port landscape, UMA patch plan, XMem call-site inventory
docs/decompilation/               full title-binary decompile: organized picture, naming ledger, 13-subsystem map + deep dives
docs/run/                         Linux/Windows run pipeline (incl. the DXVK dxgi swapchain fix)
patches/                          declarative byte-patch sets (JSON) for UMA→discrete-GPU optimization
tools/rpf9_decrypt.py             selector-9 header decrypter + catalog parser (no keys shipped)
tools/catalog.sh                  batch archive cataloging via forge9
tools/make_name_dict.py           name-dictionary generator (joaat + native h64)
data/                             small checked-in reference outputs for re-verifying tools
```

## Quickstart

You need your own readable copy of the Xbox package v1.0.2.1 (the folder that
contains `game_scarlett_master.exe`). Nothing in this repo decrypts or works
around any protection; all key material is read at runtime from your exe.

```sh
# 1. Name dictionary (from the community-published harvested names)
curl -LO https://raw.githubusercontent.com/ahmed605/GTA6-StringsDatabase/main/ArchiveItems.txt
python3 tools/make_name_dict.py ArchiveItems.txt -o gta6_dict.txt --with-h64 h64.json

# 2. Decrypt a selector-9 archive (e.g. audio.rpf) and resolve entry names
python3 tools/rpf9_decrypt.py \
    --exe <pkg>/game_scarlett_master.exe \
    --tables <your tables.bin> \
    --dict gta6_dict.txt -o audio.json <pkg>/audio.rpf

# 3. Catalog the rest of the package with forge9 (MIT: nineforge0/forge9)
./tools/catalog.sh --leak <pkg> --forge9 ./forge9 --out catalogs/ \
    --data <dir-with-keys-and-tables> --dict gta6_dict.txt
```

Notes: `tables.bin` is a 0x5000-byte cipher-table extract (S-boxes + T-tables)
that forge9 expects in its data dir; `rpf9_decrypt.py` verifies it against your
exe before use. Selector-9 archives fail under forge9's single-chain model —
use the decrypter for those. See [data/README.md](data/README.md) for what is
excluded from git and how to regenerate every large artifact.

## Related projects

The active PC-port ecosystem (runtimes, forks, trackers) is mapped in
[docs/research/pc-port-landscape.md](docs/research/pc-port-landscape.md). The
most relevant:

- [ProjectLeonida/mandy](https://git.leonida.now/leonida/mandy) (moved from GitHub 2026-12-03, DMCA'd) — "Leonida Continued": native x86-64 execution of the Xbox build with reimplemented console system software; all 26,503 RDNA2 shaders translated. GPLv3.
- [lobomfz/VIctory-xmem](https://github.com/lobomfz/VIctory-xmem) — zero-copy unified-memory mapping (patched RADV) + residency paging; the key reference for discrete-GPU UMA work. GPL-3.0.
- [PlutonusDev/OpenEra](https://github.com/PlutonusDev/OpenEra) — clean-room D3D12.X→D3D12 layer with unified memory arenas. GPL-3.0.
- [nineforge0/forge9](https://github.com/nineforge0/forge9) (MIT), Two-Play/openRAGE, [breadbbbb/rpf9-explorer](https://github.com/breadbbbb/rpf9-explorer) — upstream RPF9 tooling this work builds on (cited, not vendored).
- [awesome-gta6-re](https://github.com/4lwayz/awesome-gta6-re) (CC0) — the community index of everything else.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). The short version: analysis, format
docs with evidence, and key-free tools are welcome; game files and key material
are not. Cite sources for external claims (URL + access date), and label
*observed* vs *inferred*.
