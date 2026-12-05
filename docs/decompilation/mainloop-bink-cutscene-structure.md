# Main-Loop Candidates + Bink Cutscene Subsystem — Structure Notes

DMCA-safe analysis: addresses, sizes, API names, and behavioral descriptions only.
No decompiled source, no game content, no proprietary strings are reproduced here.
Source binary: `game_scarlett_master.exe` (Xbox build). Tool: Ghidra 12.1 headless.

Companion to [device-vmem-initialization.md](device-vmem-initialization.md).

## Method note — why several targets "resolved to an enclosing function"
The ranked main-loop/Bink addresses are Capstone *call-targets*, not always Ghidra function
starts. The decomp script resolves each via `getFunctionAt -> getFunctionContaining ->
createFunction`. When a target sits inside a larger recognized function, we decompile the
**enclosing** function (giving full context around the call site). One target (`mainloop_4`)
could not be resolved at all (see below) and is left as a MISS.

## 1. Top-in-degree "main-loop" candidates — what they actually are

| tag | requested @ | decompiled fn @ | size | identity |
|-----|-------------|-----------------|------|----------|
| mainloop_top | 0x141d3a0d2 | FUN_141d39c00 | ~11.5 KB req / 42,774 C chars | **C++ object constructor/initializer** |
| mainloop_2   | 0x145e586ce | force_145e586ce (forced) | 1 B | jump thunk (calls through computed ptr) |
| mainloop_3   | 0x145df49fd | FUN_145df49d0 | 77 B | **lazy singleton getter** |
| mainloop_4   | 0x145cf8238 | — (MISS) | ~62.7 KB per Capstone | not resolvable as a Ghidra function |

### FUN_141d39c00 — subsystem object constructor (NOT the per-frame tick)
- Sets a vtable: `*obj = &PTR_FUN_1465a8b10` (C++ polymorphic object).
- Zeroes 32-byte member blocks at offsets +0x214/+0x218/+0x21c/+0x21f.
- Self-referential pointer: `obj[0x226] = obj + 0x228`.
- Repeatedly **grows six member arrays** (at +0x216/+0x21a/+0x21e and +0x218/+0x21c/+0x220):
  - allocate via `FUN_144d9c140(n, size)` (engine heap primitive),
  - `memcpy` old contents, free the old buffer via `thunk_FUN_140003ab0`,
  - target capacity read from globals `DAT_14abb6918+0xc` and `DAT_14abbe8c8+0xc`.
- Fills float member arrays with `0x3f800000` (= **1.0f**, identity scale/weight values).

**Interpretation:** this is startup-time construction of a large engine subsystem object,
consistent with the earlier finding that XMem/UMA arenas are built once at boot and not
touched per-frame. The real per-frame tick/streaming code is *not* in this top-in-degree set.

### FUN_145df49d0 — lazy singleton getter
Reads global `DAT_146cb6ba8`; if null, constructs it via
`FUN_140c884b0(&DAT_146cb6ba8, &LAB_144289c60)` then registers/initializes with
`FUN_1403aa8f0(obj, FUN_144289c70, &LAB_1429cb210, FUN_140004380)`. Classic one-shot global.

### mainloop_4 @ 0x145cf8238 — MISS
Capstone reports a ~62,760 B function here (45 callers), but Ghidra's `createFunction` refused
the address (not an accepted code boundary for that extent). Needs an alternate approach
(e.g. decompile the enclosing region, or analyze from raw disassembly) in a later pass.

## 2. Bink cutscene subsystem — D3D12 + ray-tracing coupled

The cutscene path is organized as **twin A/B stream** functions (near-identical sizes),
indicating dual-stream playback.

| role | fn @ | size | notes |
|------|------|------|-------|
| open A   | FUN_140bd9980 (@0x140bd9989) | 51 B  | stream init |
| open B   | FUN_142490a20 (@0x142490bd9) | 689 B | twin open path |
| nextframe A | FUN_140fe4e50 (@0x140fe526c) | 1,993 B | **D3D12 + RT-AS** |
| nextframe B | FUN_142490110 (@0x14249052c) | 1,993 B | twin of A (identical size) |
| goto/seek | FUN_14248b570 (@0x14248b811) | 2,262 B | seek within cutscene |
| pause    | FUN_144ee2b60 (@0x144ee2db1) | 612 B  | playback control |

### open (FUN_140bd9980)
Calls `FUN_140bd99c0()`, then initializes two sub-structures of the stream object via
`FUN_144da62a0(*ctx, stream+0x28)` and `FUN_144da62a0(*ctx, stream+0x38)`; returns the stream.

### nextframe (FUN_140fe4e50 / FUN_142490110) — the fragile path
- Pulls an **`ID3D12GraphicsCommandList6`** from `stream+0x48`.
- Declares a **`D3D12XBOX_BUILD_RAYTRACING_ACCELERATION_STRUCTURE_BATCHED_DESC2`** on the stack.
- Issues virtual calls through the command-list vtable (e.g. slot **+0xd0**).
- Toggles a global flag `DAT_1475a4824`.
- Large stack frame (~0x610 B) with a variable-length array (`local[148]`).

**Interpretation:** cutscene frames are rendered by driving D3D12 graphics command lists that
also perform **batched ray-tracing acceleration-structure builds**. On the leonida/Wine bridge,
`ID3D12GraphicsCommandList*` + `D3D12XboxBuildRaytracingAccelerationStructure*` are exactly the
calls hardest to emulate — a strong candidate explanation for the observed intro-cutscene
rendering fragility (black world / partial frames) while audio plays.

## 3. Takeaways for the UMA -> discrete-memory goal
1. Top-in-degree "main-loop" fns are **constructors/initializers** (startup arena building), not
   the frame tick — so per-frame streaming/memory management must be located elsewhere.
2. The engine heap primitives `FUN_144d9c140` (alloc) + `thunk_FUN_140003ab0` (free) are used
   throughout construction and are prime candidates for UMA->discrete-memory patching.
3. Cutscene rendering is D3D12 + RT-AS coupled; improving the bridge's handling of those calls
   (or providing a non-RT fallback path) is likely higher-leverage than game-side memory edits
   for getting cutscenes to display.

## Artifacts (local, not in this repo)
Decompiled C for the 9 successful targets lives under the local decompilation workspace at
`work/decomp_mainloop_bink/*.c`. Per DMCA policy those files are **not** committed here.
