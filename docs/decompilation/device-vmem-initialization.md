# Device Creation + Virtual-Memory Configuration — Decompiled Analysis (GTA VI / Scarlett)

## Overview

Decompilation of the three functions that bring up the GPU device and the
Xbox unified-memory (VMem) subsystem in `game_scarlett_master.exe`
(v1.0.2.1-CYBERLEEK):

| Function | Size | Role |
|---|---|---|
| `FUN_142478440` | 4,674 B | **Device init**: hidden window → `D3D12XboxCreateDevice` → queue/fence creation → first UMA alloc |
| `FUN_141e1cf60` | 1,677 B | **VMem config**: the single `D3D12ConfigureVirtualMemoryX` call site + pool table build |
| `FUN_14193de10` | 1,481 B | **Per-resource arena ensure-map/alloc** (the hot path leonida must emulate) |

**Why this matters:** these are the exact calls a PC port has to satisfy. The
device is created through an *Xbox-extended* D3D12 interface (`D3D12XboxCreateDevice`),
and resources are mapped through device vtable slots that do not exist in desktop
D3D12 (offsets `0x3f8`, `0x428`). leonida's native dxgi/d3d12 bridge implements
those slots; the game never knows it is on a PC. The VMem config function tells us
the *shape* of the unified address space the rest of the engine assumes.

**Source:** Ghidra 12.1.4 headless, project `scarlett_fs`, C output in local
`work/decomp/` (`devinit_142478440.c`, `vmemcfg_141e1cf60.c`, `arena_a_14193de10.c`)
**Binary:** `game_scarlett_master.exe` (image base 0x140000000)
**Date:** 2026-12-04

## 1. Device init — `FUN_142478440` (4,674 B)

Sequence (all addresses are globals in the binary's `.bss`/`.data`):

1. **Hidden message window.** Registers class `"sgaWindowClass"`
   (`RegisterClassExA`, cbSize 0x50) and creates a window at position
   `(-2^31, -2^31)` with style `0xCF0000` (WS_CLIPCHILDREN | WS_CLIPSIBLINGS |
   WS_SYSMENU) — i.e. off-screen, never shown as a normal app window. Show state
   comes from global `DAT_14a943954`.
2. **Device creation.** Builds a 32-byte feature struct on the stack (first qword
   `0x00100000_00020004`, then a global, `0x20`, `1`) and calls:

   ```c
   hr = D3D12XboxCreateDevice(0 /*adapter*/, featStruct,
                              &DAT_1461e0638,  // out: aux interface
                              &DAT_1475df048); // out: device
   ```

   On failure the function aborts (the game cannot run without a device).
3. **Device pointer fan-out.** The returned device interface is cached into ~12
   global slots (`DAT_1475df040`, `…df038`, `…df030`, `…df028`, `…df020`,
   `…df018`, `…df010`, `…df008`, `…df000`, `…deff8`, `DAT_148759d00`). Subsystems
   grab the device from these globals rather than a single owner — typical of a
   statically-linked engine.
4. **Capability branch.** If flag `DAT_14a9438f4 == 1` and a capability check
   passes, sets `DAT_14765a6d9 = 1` and calls device vtable slot `+0x188` with
   `(0x11f, 1)`.
5. **First UMA allocation.**

   ```c
   p = XMemVirtualAlloc(0, 0x10000 /*64 KB*/, 0x20401000, 0x283, …);
   memset(p, 0, 0x10000);
   DAT_1475e7020 = DAT_1475e7028 = p;
   ```

6. **Queue/fence creation via device vtable.** Three calls to slot `+0xd0`
   (args `(window, device, 1, n)` for n=1..3), then:
   - slot `+0x40` with a descriptor from `_DAT_14615b0b0` → out `DAT_148759ff8`;
   - slot `+0x180` **four times** with descriptors from `_DAT_14615c130`,
     `DAT_14615c1b0`, `_DAT_14615c140`, `_DAT_14615c150` → out handles
     `DAT_1475e7038 / 0x…7040 / 0x…7048 / 0x…7050`.

   Four distinct queue-like objects are created at startup — consistent with a
   multi-queue design (copy/graphics/compute/transfer split).
7. **Per-queue wrapper objects.** `FUN_144f97130(0x6050)` allocates four 24,656-byte
   objects, initializes each (`FUN_142472560`), binds it to one of the four handles
   with an index 1–4 (`FUN_145a86180`), and stores them at `DAT_1468929d8…f0`.
   A fifth, smaller object (0x860 B) is created via `FUN_14247a670`.
8. **Sentinel init.** Globals `DAT_1475df050 … DAT_1475df090` are set to `-1`
   (empty-slot sentinels for a handle table).

## 2. VMem configuration — `FUN_141e1cf60` (1,677 B)

One-shot (guarded by `DAT_1471bf9f8`). This is **the** function that shapes the
unified address space:

1. **Hardware gate.** Reads a core count (`FUN_1455deb88`) and proceeds only if
   `cores > 8` **or** bit `(cores & 31)` of mask `0x1C2` is clear. Mask `0x1C2`
   has bits 1, 6, 7 set — so machines with exactly 1, 6, or 7 cores must also
   satisfy `> 8` (they bail). Effectively: any real multi-core box passes; this
   is a guard against very small/odd hardware.
2. **Config struct.** From a flag byte (`FUN_140075140`) it derives value `v ∈ {2,3}`
   (`(flag ^ 1) | 2`), then:

   ```c
   size = (v * 0x80000 + 0x3FFFFF) >> 16;   // → 5 or 7
   cfg[0] = 0;  cfg[1] = size + 2;          // → 7 or 9
   hr = D3D12ConfigureVirtualMemoryX(&cfg); // THE single call site in the binary
   ```

3. **Base pool.** `DAT_1471bf980 = v << 0x21` (16 MB or 24 MB), then two
   allocations with flag `0x20402000`:

   ```c
   DAT_1471bf970 = XMemVirtualAlloc(0, base, 0x20402000, 0x21, …); // tag 0x21
   DAT_1471bf978 = XMemVirtualAlloc(0, base, 0x20402000, 3,    0x801);
   ```

4. **Pool table.** A TLS-protected init builds an 8-slot pool registry
   (`DAT_1471c13a8 … DAT_1471c1428`) with C-style vtables `PTR_FUN_1461889f0` /
   `PTR_FUN_146188a00`, plus `atexit(FUN_14221a4e0)` for teardown.
5. **Table-driven pool loop.** Iterates a size table at `DAT_1471bf9b0` (entries up
   to index 0x18). For each non-zero size, by case:

   | Case | Alloc | Follow-up |
   |---|---|---|
   | 0 | `XMemVirtualAlloc(0, sz, 0x20003000, 0x183, 0x22004)` | `FUN_14221a4f0(p, sz)` |
   | 2 | `XMemVirtualAlloc(0, sz, 0x20003000, 0x283, 0x2404)` | `FUN_145b1a7d0(&DAT_1471c2808, sz, p, 0x20000, &DAT_1471c28b0)` |
   | 4 | `XMemVirtualAlloc(0, sz, 0x20003000, 0x183, 0x22004)` | `FUN_141d14170(&DAT_147444b30, p, sz)` |
   | 5 | `XMemVirtualAlloc(0, sz, 0x20003000, 0x183, 0x22004)` | `FUN_141d14170(&DAT_1474438b0, p, sz)` |
   | 1, 3 (default) | — | alternate path (`switchD_…_default`) |

   Every pool object gets vtable `PTR_FUN_146188a00` and is registered in the
   global array at `DAT_14aad45b8 + i`.

**Interpretation.** The engine assumes a *pre-configured* virtual memory layout:
one configure call, then a fixed set of typed pools (tags `0x21`, `3`, `0x183`,
`0x283`) carved from it. Everything downstream (`uma-memory-manager.md`,
`memory-system.md`) allocates *within* these pools. On PC, leonida's bridge must
make `D3D12ConfigureVirtualMemoryX` + the pool allocs produce address ranges that
behave like one big shared VA — which is exactly what drives the write-tracking /
shadow-compare cost measured in the perf plan.

## 3. Per-resource arena ensure — `FUN_14193de10` (1,481 B)

Signature: `bool ensure(arena_obj* a, desc* hint)`. This is the function that runs
whenever a resource needs its backing storage mapped/allocated — the per-resource
hot path a PC port emulates. Four paths:

- **Fast reuse.** If `hint` carries valid fields (`hint[2]`, `hint[3]`) and arena
  flag bit `0x10` is set, store `hint[2]` at `a+0x18`; if `hint[4] != 0` also set
  `a+0x20 = hint[2]`, log event `0x116`, and return success — no device call.
- **Path A (type word == 0x100 or bit 9; sub-mode < 2).** Builds a descriptor with
  the constant `0x1000100000001` and calls **device vtable slot `+0x3f8`**:

  ```c
  hr = (**(code**)(dev + 0x3f8))(dev, &desc, 0, {1}, -1, 0, 0, 0,
                                 &DAT_1463fa690, a + 0x20);
  ```

- **Path B (flag bit `0x10` at `a+0x44`).** Builds a range descriptor
  (`FUN_140c4b010`), and if no current pointer (`a+0x18 == 0`) sets status bits
  `| 0x400` and computes size as `value >> 10`, then calls **device vtable slot
  `+0x428`** with mode `6`:

  ```c
  hr = (**(code**)(dev + 0x428))(dev, addr, &range, 6, 0, &DAT_1463fa690, a + 0x20);
  ```

- **Path C (type bit 3; `DAT_14a943ab8 <= *(short*)(a+0x12) - 1`; flags & 0x18 == 0).**
  Uses the internal allocator `FUN_142474690(…)` (the XMem arena alloc — same
  family as the pools above), binds via `FUN_1416f7100`, sets flag bit `4`.
- **Fallback.** Walks a linked chunk list at `a+0x30`.

**Porting note.** Vtable slots `+0x3f8` and `+0x428` are *Xbox-extended* device
methods with no desktop D3D12 equivalent. leonida's native d3d12 bridge implements
them (mapping to its VA-emulation layer). Any patching strategy that touches
resource mapping must go through these two slots — they are the choke points where
"unified memory" becomes "two memories kept coherent".

## Cross-references

- `docs/decompilation/uma-memory-manager.md` — the pool/arena functions allocated *from* this layout
- `docs/decompilation/memory-system.md` — XMem API surface overview
- `docs/research/perf-optimization-plan.md` — where the emulation cost shows up per frame
