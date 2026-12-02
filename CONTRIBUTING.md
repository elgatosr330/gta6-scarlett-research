# Contributing

This repository collects **reverse-engineering research** on the leaked Xbox
Series (Scarlett) build of Grand Theft Auto VI — format documentation,
analysis notes, and small tools. It is a community research effort and is not
affiliated with Rockstar Games, Take-Two Interactive, or Microsoft.

## The one rule: no game content

This repository must never contain:

- Game files in any form (`.rpf`, `.xvd`, executables, DLLs, extracted assets)
- Key material (`tables.bin`, `keys.bin`, cipher tables, IVs copied out of the
  executable — except short documented constants that identify *where* to read
  them from your own copy)
- The name dictionary or harvested-name lists (regenerable; see
  [data/README.md](data/README.md))

Tools in this repo follow the community norm: they **read key material at
runtime from a copy of the executable you already have** and ship no keys. If
you are adding a tool, keep it that way. Do not attach game files, extracted
assets, or logs that quote them to issues or pull requests.

## What is welcome

- Format documentation (RPF9, TTPF/BCPack, AWC, BVH4, …) with evidence:
  offsets, magic values, verification method, and which build/version it was
  verified against.
- Analysis of the leaked executable's structure (imports, VM config, memory
  model) — observations only, no large binary blobs.
- Tools that run on a user-supplied copy of the game (`--exe`, `--tables`
  style arguments; never hardcoded absolute paths to someone else's leak).
- Research write-ups with **citations**: URL + access date for every external
  claim (see [docs/research/pc-port-landscape.md](docs/research/pc-port-landscape.md)
  as the house style).

## How to run the tools

You need your own readable copy of the Xbox package v1.0.2.1 (the folder that
contains `game_scarlett_master.exe`). See [README.md](README.md#quickstart).

Before shipping a change to an existing tool, re-verify it against the
checked-in reference outputs in [`data/`](data/) — e.g. `tools/rpf9_decrypt.py`
must resolve 103/103 names on `audio.rpf`, matching
[`data/audio_entries.json`](data/audio_entries.json).

## Pull requests

1. Fork and branch (`research/<topic>` or `tool/<name>`).
2. Keep docs factual: separate *observed* (verified against the build) from
   *inferred* (hypothesis) — label both explicitly.
3. Cite sources for anything external; note confidence where a claim rests on
   self-reported numbers.
4. Small, reviewable diffs beat large dumps.

## Legal posture

This is research documentation and tooling, not a game distribution or a
runtime that runs the game. Take-Two has actively enforced against projects
that require leaked files as input (see the legal landscape section of
[docs/research/pc-port-landscape.md](docs/research/pc-port-landscape.md)).
Keep this repo in its current category: analysis, formats, and tools with no
game content.
