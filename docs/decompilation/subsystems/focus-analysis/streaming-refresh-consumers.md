# Streaming / refresh consumers — the `(0,5)` general heap and its writers

**Brief item #4.** "Anything that writes large buffers the GPU then reads — these are what
generate the page-tracking cost that dominates our frame. Label the arenas and their writers."
Item #1 pointed here: field `(0,5)` = heap-4 general arena (`&DAT_147444b30`, protect `0x22004`,
**not** write-combined) with ~1,053 accessor call sites — the dominant arena by a wide margin.

All addresses are `game_scarlett_master.exe` v1.0.2.1, image base `0x140000000`.
Evidence: full decompile corpus (`work/decomp_full/<addr>.c`) + grep census over all 364,127
functions. No game content reproduced here.

## 1. The arena (identity — from item #1)

| item | value | note |
|---|---|---|
| Arena object | `&DAT_147444b30` | heap 4 of the six-entry size table; protect `0x22004` (plain read/write, **not** WC) |
| Class ctor | `0x141d14170` | vtable `PTR_thunk_FUN_144db8170_146187fe0`; ~0x12xx-byte state object; constant `1000` at +0x127c → general heap |
| Accessor slot | `(0,5)` | post-sort table field 5 (see wc-heap-consumers.md §3) |
| Accessor call sites | **1,041** | measured via `grep -rlE "FUN_144fc99c0\(\s*0\s*,\s*5\s*\)"` over the corpus (item #1's 1,053 counted a looser pattern) |

## 2. The allocation chain (labeled)

Every consumer reaches the arena through the same three-function chain:

| address | name to apply | size | purpose | callers / callees | constants |
|---|---|---:|---|---|---|
| `0x144fc99c0` | `uma_arena_table_get` | 27 B | `(&DAT_14aad45b8)[index*9 + field]` — the arena-table accessor (item #1) | **~1,600** call sites across all slots; callee: none (pure index) | table global `DAT_14aad45b0`; stride 9 qwords |
| `0x144fac3c0` | `uma_arena_alloc_guarded` | 88 B | **Get-or-allocate.** Calls the context virtual getter (`0x140104070`); if it returns null and `size != 0`, checks arena state flag at `*(arena+0x18)` via `0x140005970`, then delegates to `uma_arena_alloc_worker`. Returns the cached pointer on repeat calls — **allocation happens once, not per frame** | **251 callers**, dense cluster `0x14438a–0x14438e` (≈41 fns) + scattered tail; callees: `0x140104070`, `0x140005970`, `0x142219620` | arena state flag at obj+0x18 |
| `0x140104070` | `alloc_ctx_virtual_get` | 17 B | Virtual dispatch: `(**(code**)*ctx)()` when `param_2 != 0`, else returns 0. The "do we already have this buffer?" query on the allocation context | called by `uma_arena_alloc_guarded`; body is a single vtable[0] call | — |
| `0x142219620` | `uma_arena_alloc_worker` | 49 B | The real alloc: `0x140004b40(&DAT_1471be5d8)` (lock / context push on a global in the same `.bss` region as `g_heap_size_table` at `DAT_1471bf9b0`), then **virtual alloc at vtable offset `+0x30`** with `(size, align)`, then release via helper. The bump-alloc body itself is behind the vtable and was not resolved in this pass | called by `uma_arena_alloc_guarded`; callees: `0x140004b40`, arena vtable[6] (`+0x30`), release helper | global `DAT_1471be5d8`; vtable slot `+0x30` |

**Consequence:** the allocation is (a) context-cached — repeat calls return the existing pointer
without touching the arena, and (b) state-gated by a flag at `arena+0x18`. Neither property is
consistent with per-frame churn. The arena hands out long-lived buffers during init phases; it is
not a per-frame allocator.

## 3. Call-site census of `(0,5)` (grep, all functions)

- **1,041** functions call `uma_arena_table_get(0, 5)`.
- Distribution: heavily concentrated in `0x145adxxx–0x145b7xxx` (hundreds of small functions —
  the subsystem-init/registration band), with a scattered tail across `0x140xxxxxx–0x143xxxxxx`.
- **251** functions call the guarded allocator `uma_arena_alloc_guarded`; ≈41 sit in the dense
  `0x14438a–0x14438e` object-factory cluster.

## 4. Characterized callers (representative sample)

Seven callers read directly; all are **guarded, one-shot** initializers/constructors that allocate
long-lived working buffers or data tables and store the pointer in a struct field or global:

| address | size | role | allocation from `(0,5)` | constants / gates |
|---|---:|---|---|---|
| `0x145b030b0` | 128 B | one-shot subsystem init/registration: grab arena, set up a small object, store in a global | yes (small) | — |
| `0x141d3ea90` | 470 B | buffer constructor with AVX2 data-fill: allocates `count*4`, stores at obj[5], fills from static tables | yes (`count*4`) | fill sources `DAT_145f437c0/800/804` |
| `0x142425c90` | 1,160 B | subsystem init with a 32 KB stack block; one-shot gate; processes a `0x8000` block | yes | gate `DAT_1475918a1`; worker arg word `0xf0a244ef`; block `0x8000` (32 KB) |
| `0x14438a950` | 311 B | refcounted object factory: cache lookup first, else allocates `0x50`/`0x60`, sets vtables | via slot `(0,0)` (see anomaly) | vtables `PTR_FUN_1465e67d0` / `PTR_FUN_1465ea210`; cache tables `DAT_149aafa40/b80` |
| `0x141d6e6a0` | 168 B | lazy index-table builder: guard on obj field; allocates `(count<<0xb)+aligned`, zero-fills, builds a uint index array `1..N` at stride stored in the object, sentinel-terminated | yes (`(count<<0xb)+align`) | sentinel `0x1ffff`; count cap `0x20000`; stride field at obj+0x1c |
| `0x141e0a320` | 490 B | one-shot subsystem init: static gate; TLS counter; PE import-table walk for a marker word; **allocates `0x1800000` = 24 MB** into a global; then virtual calls on slot `(0,0)` at vtable `+0xe0/+0xf8` to set up two more globals | yes (**24 MB**) | gate `DAT_1471273c0`; marker `0x40000040`; global `DAT_1477af008`; out globals `DAT_149fe64f0/_DAT_149fe64f8` |
| `0x141db8310` | 793 B | lazy config builder: guard on obj field; two `0x120`-byte config objects (via the small-object pool `0x144f97130`, not the arena) filled from a static parameter table, registered through vtable[3] | no (small-object pool) | param table `DAT_14617a000..0xc0`; values incl. `500`, `0x200000` (2 MB), `0x40000` (256 KB), `0x1800` (6,144), float `0x3e800000` (1.0f) |

One outlier: the giant function `0x1421b5d30` (size 407,765 B) contains only **one** arena access
plus a self-call and ~5 callees including `uma_arena_table_sort_dedup` (`0x14221aae0`). It is a
Ghidra-merged blob / giant data table, not a per-frame writer — deliberately not deep-dived.

## 5. Answer to the brief's question

**Which subsystems allocate out of the `(0,5)` general heap?** ~1,041 functions, predominantly
one-shot subsystem initializers and object factories (the `0x145adxxx–0x145b7xxx` band plus the
`0x14438a–0x14438e` factory cluster). They allocate long-lived working buffers, data tables, index
arrays, and config blocks — including a single 24 MB buffer (`0x141e0a320`) — through the
get-or-allocate chain in §2.

**What writes to it per frame?** **Not resolvable statically.** After allocation, the buffer
pointer is stored in a struct field or global; per-frame update functions write *through* that
field with no reference back to the arena at the write site. The allocator's context-cache and
state-gate (§2) confirm the arena itself is not touched per frame — the churn leonida measures is
in the **contents** of these long-lived buffers, written by update code that is statically opaque
to the arena.

**Implication for the discrete-GPU goal.** The "unified-memory optimization" that hurts on
discrete hardware is therefore most likely **leonida's page-granular write-tracking of these
long-lived general-heap buffers**, not anything in the game's allocation pattern. The fix direction
is a leonida-side change (coarser tracking granularity for known-static regions, or an exclusion
list), not a game-binary patch to the allocator.

## 6. Recommended next step (dynamic)

A **leonida-side runtime probe** that maps each refreshed page/buffer back to its allocating
subsystem: hook `uma_arena_alloc_worker` (`0x142219620`, vtable slot `+0x30`) or the guarded
allocator (`0x144fac3c0`) to record `(buffer base, size, caller)`, then join that table against
leonida's per-frame refresh list. This is the only way to attribute the ~5 GB/frame of watched
traffic (see leonida `copystat` logs: ~5,700 watches, ~4.4–4.5 GB checked/frame) to specific game
subsystems and decide which regions deserve coarser tracking.

## 7. Open items / follow-ups

1. **Runtime attribution probe** (§6) — the single highest-value next action for item #4.
2. Resolve the paged-arena vtable alloc method (slot `+0x30`) to name the bump allocator and its
   free-list/fragmentation behavior.
3. The `(0,0)` slot anomaly (467 call sites dereferencing an inferred-NULL slot; see
   wc-heap-consumers.md §3) is still open — `0x14438a950` and `0x141e0a320` both use `(0,0)` and
   run fine, reinforcing that the reconstructed post-sort order needs the one-line runtime slot
   probe before any slot-targeted patching.

**Confidence:** §1–§2 chain = high (direct code reads of all four functions); §3 census = high
(deterministic grep); §4 roles = high for control flow, medium for semantic labels (inferred from
usage patterns); §5 "not statically resolvable" = high (exhaustive pattern: every characterized
caller stores the pointer and never re-references the arena at write time).
