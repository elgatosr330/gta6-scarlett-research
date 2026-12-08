# What the decompilation can and cannot answer (2026-12-08)

Measured against the local decompile corpus (`GTA 6 Decompilation/work/`, a
sibling folder — never committed).

## Scale

    work/decomp_full/        364,130 .c files   (the full Ghidra C run)
    work/decomp_mainloop_bink/     9 .c files
    work/decomp/                   5 .c files   (memory/UMA/device/APU)
    rdata_strings_full.txt    20,114 strings
    string_xrefs.txt          71,930 refs
    function_entries.txt     585,170 entries
    total                        2.0 GB

Binary: `game_scarlett_master.exe`, 120 MB, `.text` 95.2 MB, image base
`0x140000000`, entry `0x1456A1EC8`.

## The constraint: it is symbol-free

Functions are named by ADDRESS (`devinit_142478440.c`, `vmemcfg_141e1cf60.c`).
There are no subsystem names in the binary:

- `rdata_strings_full.txt` contains section names and CRT boilerplate.
  **Zero** matches for `shadow`, `lighting`, `decal`, `texture`.
- A 2,000-file sample of `work/decomp_full/*.c` mentions those terms **zero**
  times.

So the decompile **cannot** be searched for "the lighting system" or "the
decal pass". It answers *"what does the code at address X do"*, not *"where is
feature Y"*.

## What that means for graphics work

The practical index into the title's renderer is **not** the decompile. It is
larp's own replacement sources:

    <larp-checkout>/shaders/replace/<hash>.<stage>.hlsl    (86 files)

Each begins with a prose header naming the console program and describing
exactly what it reads and writes, down to table offsets, e.g.

    // 191ecaed66eea3b1, compute: CS_ShadowRenderTiledCascades_9945271c_Wrapped.
    // One group per tile of 16 x 16 pixels in the title's tile list: the
    // tile's word (table 0 +0x780, a typed buffer, at the index table 1
    // +0x20 gives for the list plus the group) holds its x and y in tiles
    // and 16 bits of flags. ... reads the G-buffer and the depth (table 0
    // +0x680, +0x3c0, +0x560, +0x540, +0x320, +0x440), rebuilds the position
    // and a normal, picks a shadow cascade, takes three compares against its
    // shadow map (+0x360) ... writes two targets (table 0 +0x7e0 ... +0x7c0)

That is a far better description of the renderer than symbol-free C, and
`tools/shader-names.sh` extracts 213 hash->name pairs from it.

## Where the decompile IS the right tool

- Tracing a specific address already identified from a log, a crash, or a
  hooked call site (larp's hooks carry RVAs, e.g.
  `async_compute: Site { rva: 0x19F_4F78 }`).
- `subsystem_map.txt`, `call_graph.pkl` and `memory_call_graph.txt` for
  structure without names.
- `xmem_call_sites.txt` — all 12 memory-API sites, already extracted.
- Confirming what a larp hook patches, by reading the bytes it replaces.

**Workflow:** go name -> hash -> HLSL header -> table offsets -> *then* the
decompile for the call sites that touch those offsets. Not the reverse.

**Implemented (2026-12-09):** this workflow is now a generated index —
[feature-index.md](feature-index.md) joins all 86 replacement-shader headers to
the title's string-named feature registry (209 features across `FUN_141adcc20` /
`FUN_1415f2230`) with per-feature addresses, plus the table offsets each header
names. Machine-readable: `feature-index-larp.tsv`, `feature-index-title.tsv`.
Regenerate: `python3 tools/feature_index.py [larp-checkout] [decomp-corpus]`.
The join is token overlap on names (`inferred`): the 16-hex console shader hashes
do not appear anywhere in the decompile (full-corpus grep, zero hits), so names
are the only bridge.
