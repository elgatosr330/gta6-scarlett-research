# Top-200 by In-Degree — Function Inventory (Batch 1)

**Status:** complete · **Toolchain:** Ghidra 12.1.4 headless + Capstone artifacts · **Target:** `game_scarlett_master.exe` (120 MB, 585,170 functions)
**DMCA note:** this document contains only addresses, sizes, caller counts, and behavioral descriptions. No decompiled source, no game assets, no keys are reproduced here.

---

## TL;DR

The 200 most-called ("hub") functions in the binary are **infrastructure, not gameplay**. None of them contain floating-point math or atomic operations — the signatures of per-frame simulation/rendering logic. They are memory/allocator routines, object constructors, integer lookup/dispatch tables, and SIMD data workers. This confirms (independently of the leonida-side profiling) that the **per-frame streaming/memory/rendering tick is *not* in the top-in-degree set** and must be located by a different method (outgoing-call analysis from the real tick, or import/string-driven tracing).

---

## Scope & Method

- **Queue:** `decomp_queue_top200.txt` — the 200 viable functions (500 B – 384 KB) ranked by in-degree (number of distinct callers) from the full call graph. Format: `rank addr size_bytes n_callers`.
- **Resolution strategy** (`DecompileQueueBatch.java`): for each queued address, try `getFunctionAt` → `getFunctionContaining` → `createFunction`, then decompile with a 300 s first / 120 s subsequent timeout and a 384 KB output guard.
- **Resume-safe:** targets whose `.c` already exists (>100 B) are skipped; the run is idempotent.
- **Result:** **200/200 OK, 0 MISS, 0 FAIL.** (Cleaner than the prior main-loop+Bink batch, which was 9/10.)

---

## Headline Findings

| Metric | Value | Meaning |
|---|---|---|
| Resolved to a *larger enclosing* function | **189 / 200 (94%)** | The queued address fell mid-function; `getFunctionContaining` expanded it to the real container. In-degree was attributed to internal call sites, so "hub" counts are inflated by intra-function calls. |
| Contain floating-point literals | **0 / 200** | No per-frame simulation/rendering math in this set. |
| Contain atomic/interlocked ops | **0 / 200** | No lock-free concurrency primitives here. |
| Call ≥1 other `FUN_` | **199 / 200** | Nearly all are dispatching bodies, not leaf stubs. |
| Reference a vtable (`PTR_`) | **17 / 200** | A subset are C++ object setup/constructors. |

### Size distribution (by decompiled-C length)

| Bucket | Count | Typical content |
|---|---|---|
| < 300 chars | 4 | trivial field setters / initializers |
| 300 – 999 | 23 | small helpers, accessors |
| 1k – 4.9k | 69 | medium logic (object setup, block ops) |
| ≥ 5k chars | **104** | large / real compute workers |

---

## Category Breakdown (representative examples)

Addresses are the *resolved* function entry points Ghidra reported. Behavior is described from the decompilation; no source is reproduced.

### 1. Memory-block / arena operations
- **`0x1455dbaa0`** (queue rank #1, 2,144 B C). A large stack frame (`__chkstk`/`alloca_probe`, a 16 KB local buffer) that validates a sentinel from a global getter, then copies/fills memory in **16 KB-aligned chunks**, calling a `memcpy`-like thunk and two block helpers. The single most-called function in the set — consistent with a generic arena/block initializer used across the engine.

### 2. Integer lookup / dispatch tables
- **`0x1456471f0`** (queue rank #3, 3,671 B C). A giant branchy `int → constant` mapper: hundreds of comparisons against encoded negative indices returning small integer codes. A central dispatcher/lookup, which explains its very high caller count.

### 3. SIMD / vectorized data workers
- **`0x1400e0280`** (largest in the set, ~7,968 B raw → ~100 KB C). Dozens of 16-byte register-spill locals indicate heavy SSE/AVX use. Low caller count (22) but a large body — a leaf-ish compute worker (transform/data processing), not a hub.

### 4. C++ object setup / constructors
- 17 functions reference vtables (`PTR_`), e.g. `0x14087d4c0`, `0x140164290`, `0x1404c3340`. These install vtable pointers and zero member blocks — object construction, matching the earlier finding that top-in-degree "main-loop" candidates are constructors/initializers, not the per-frame tick.

### 5. Trivial setters / stubs
- **`0x145791ed0`** (220 B C). A two-field write (`*p = v; p[1] = 0`). The smallest class — glue code that is called often because it is cheap.

---

## Shared Infrastructure Hubs (most-referenced callees across all 200)

Counting every `FUN_` callee referenced anywhere in the 200 decompilations surfaces the true memory-management core:

| Callee | References | Role (inferred) |
|---|---|---|
| `FUN_14525fba0` | **129×** | most-referenced helper in the set — a central allocation/management routine |
| `FUN_140003ab0` | 66× | the **free/deallocation** path (matches the allocator pair identified earlier: alloc `FUN_144d9c140(n,size)`, free `thunk_FUN_140003ab0`) |
| `FUN_14004c030` | 44× | memory subsystem helper |
| `FUN_1400062d0` | 44× | memory subsystem helper |
| `FUN_1451b4f00` | 35× | memory subsystem helper |

The dominance of the allocator pair (`FUN_14525fba0` / `FUN_140003ab0`) across the top-200 is direct evidence that **this ranking is measuring the memory subsystem's hot infrastructure**, not game logic.

---

## Methodological Correction (raw-disasm triage vs. Ghidra C)

An earlier raw-disassembly pass (`queue_labels_notes.md`) labeled several top hubs as "thunk pools" and "/GS stack-bounds validators" based on `int3`-separated regions and `gs:[…]` accesses in the partial disassembly. **Ghidra's full-function decompilation does not support those labels:**

- Rank #1 was read as a "packed trampoline stub pool"; Ghidra resolves it to a coherent 16 KB-aligned memory-block routine (`0x1455dbaa0`).
- Rank #3 was read as a "/GS cookie validator"; Ghidra resolves it to an integer lookup/dispatch table (`0x1456471f0`).

**Takeaway for future batches:** the raw-disasm heuristic mischaracterizes hub addresses because it sees partial/int3-split views. Treat **Ghidra's C as authoritative**; use raw disasm only to confirm boundaries, not to label behavior. (Note: `gs:[…]` / `__security_cookie` signatures appear in raw disasm but are abstracted away by the decompiler into named locals, so they cannot be detected in the `.c` output.)

---

## Implications for the UMA-patching Goal

The project's goal is to locate and patch the **unified-memory (XMem/UMA) optimizations** that assume a single address space, replacing them with discrete RAM+VRAM paths. This batch shows:

1. The top-in-degree set is the **memory allocator/object infrastructure**, built once at boot — consistent with the earlier finding that XMem/UMA arenas are created at startup and not touched per-frame.
2. The **per-frame streaming/memory/rendering tick is absent** from this ranking (no float math, no atomics). It lives in lower-in-degree functions reachable from the real frame loop.
3. Therefore, continuing to walk *down* the pure in-degree ranking has diminishing returns for the UMA goal. Higher-value next steps are **outgoing-call analysis from the confirmed per-frame tick** and **import/string-driven tracing of the streaming path** (see "Next Steps").

This independently reinforces the leonida-side conclusion that the runtime bottleneck is in the open-source write-tracking/shadow layer, not in game-binary memory arenas.

---

## Next Steps (perpetual decompilation loop)

- **Batch 2+:** continue down the in-degree ranking (next 200) to complete coverage of the ~14,877 viable+called functions — but weight it lower for the UMA goal per the above.
- **Render-logic import-caller batch** (`DecompileRenderLogic_v2.java`, staged): decompile the callers of D3D12/Xbox rendering imports — a more direct route to the render path than in-degree.
- **Per-frame tick localization:** identify the real frame loop by outgoing-call fan-out (a function that calls *many* distinct subsystems each frame), then trace its memory/streaming callees. This is the highest-value target for UMA-patching.
- **`.data` section deep analysis** (not started): arena descriptors, budget globals, and config tables referenced by the allocator hubs above.
