# Write-Combined (WC) Heap — consumers and ownership

**Brief item #1.** Find every consumer of the 4th XMem heap, the one allocated with
`PAGE_WRITECOMBINE` (protect `0x2404`) in `xmem_configure_virtual_memory`. Rationale: WC memory
exists for streaming CPU→GPU writes, so its pages are dirty by construction — page-granular
tracking is the wrong instrument. We measure ~73% of per-frame page refreshes already "copy
nothing" and are walked anyway; the WC heap is the prime suspect for that waste.

All addresses are `game_scarlett_master.exe` v1.0.2.1, image base `0x140000000`.
Evidence: full decompile corpus (`work/decomp_full/<addr>.c`) + grep census. No game content reproduced here.

## 1. The WC arena — identity (proven)

| item | value | note |
|---|---|---|
| Arena object | `&DAT_1471c2808` | static .bss address; the only direct reference outside setup is none — all access goes through the sorted table (§3) |
| Constructor | `0x145b1a7d0` (`uma_arena_paged_ctor`) | sets vtable `PTR_FUN_1461883a0`; base at obj+0x20, size at obj+0x38; internal page allocator init via `0x14554f680(obj+7, size, granularity, ctx)` |
| Granularity | `0x20000` = **128 KB** | ctor arg; a second user of the same ctor (`0x145b1a6e0`) uses `0x4000` (16 KB) and stores its arena in `DAT_148420808` — different subsystem |
| Allocation | `XMemVirtualAlloc(0, size, 0x20003000, 0x283, 0x2404)` | **protect `0x2404` = PAGE_WRITECOMBINE** — the only WC heap of the four real heaps; the other three use protect `0x22004` |
| Context block | `&DAT_1471c28b0` | passed to ctor, stored at obj+0x28 |

Setup function `0x141e1cf60` (`xmem_configure_virtual_memory`, 1677 B) — proven flow:

1. One-shot gate `DAT_1471bf9f8`; CPU feature check via `0x1455deb88()` with bitmask `0x1c2`.
2. `D3D12ConfigureVirtualMemoryX` with a computed 16-byte struct (size from `0x144da2350() + 2`, flag word `(b^1)|2` shifted by `0x21`).
3. Two bookkeeping allocations: `DAT_1471bf970 = XMemVirtualAlloc(size, 0x20402000, 0x21, protect)` and `DAT_1471bf978 = XMemVirtualAlloc(size, 0x20402000, 3, 0x801)`.
4. TLS-guarded init of a **free-list chain** at `DAT_1471c13a8..DAT_1471c1428` — nine base+size pairs (stride `0x10`), vtable `PTR_FUN_1461889f0`, plus `atexit(0x14221a4e0)`.
5. Walk of the 6-entry size table `g_heap_size_table` (`DAT_1471bf9b0`):

| entry | protect | arena object | ctor / class | pre-sort table slot |
|---:|---|---|---|---|
| 0 | `0x22004` | `&DAT_1471c1560` | `0x14221a4f0` — vtable `PTR_FUN_1462fc060`; registers sub-regions via `0x141cf0cb0` with growing strides (`8, 0x10, 0x18, 0x20, …`) → multi-tier/bucketed allocator | slot 0 (`DAT_14aad45b8`) |
| 1 | — (no alloc) | local object `&DAT_1471c1460` | zero-init, vtable `PTR_FUN_146188a00` → **empty arena** | slot 1 (`DAT_14aad45c0`) |
| **2** | **`0x2404` (WC)** | **`&DAT_1471c2808`** | `uma_arena_paged_ctor`, 128 KB | **slot 2 (`DAT_14aad45c8`)** |
| 3 | — (no alloc) | copy of slot 1's pointer | empty arena (dedup candidate) | slot 3 (`DAT_14aad45d0`) |
| 4 | `0x22004` | `&DAT_147444b30` | `0x141d14170` — vtable `PTR_thunk_FUN_144db8170_146187fe0`; ~0x12xx-byte state object, constant `1000` at +0x127c → general heap | slot 4 (`DAT_14aad45d8`) |
| 5 | `0x22004` | `&DAT_1474438b0` | same class as entry 4 | slot 5 (`DAT_14aad45e0`) |

Slots 6–8 (`DAT_14aad45e8/f0/f8`) are **never written by any function in the corpus** (grep: zero
users for e8/f0; f8 read only by the sort fn) → assumed `.bss`-zero.

## 2. Correction to the earlier handoff mapping

The prior handoff claimed "WC arena = table offset +1, reachable as `FUN_144fc99c0(0,1)`".
**Not supported by the setup code**: case 2 writes the WC arena into pre-sort slot **2**
(`DAT_14aad45c8`), and slots 1/3 are empty local objects. The post-sort position is what the
accessor sees, so §3 decides it.

## 3. Accessor + sort (proven mechanism, inferred final order)

- `0x144fc99c0(index, field)` (`uma_arena_table_get`, 27 B) = `(&DAT_14aad45b8)[index*9 + field]`.
  Table-pointer global: `DAT_14aad45b0` (set to the table at end of setup).
- `0x14221aae0` (`uma_arena_table_sort_dedup`, 575 B) — one-shot (gates `DAT_1471bfa08` /
  `DAT_1471bfa00`): ascending insertion sort of the 9 object pointers, then a dedup pass that
  runs **only if the first two sorted elements are equal** (which they are, given three leading
  zeros).

Pre-sort table: `[c1560, local@1471c1460, WC@c2808, copy-of-local, 44b30, 438b0, 0, 0, 0]`.
Ascending sort puts the zeros first; dedup collapses them to one. **Inferred post-sort table:**

| field | object | heap |
|---:|---|---|
| (0,0) | NULL | — |
| (0,1) | `DAT_1471c1460` local empty arena | none |
| (0,2) | `&DAT_1471c1560` | heap 0 (`0x22004`) |
| **(0,3)** | **`&DAT_1471c2808`** | **WC (`0x2404`), 128 KB** |
| (0,4) | `&DAT_1474438b0` | heap 5 (`0x22004`) |
| (0,5) | `&DAT_147444b30` | heap 4 (`0x22004`) |

**Anomaly (unresolved):** 467 call sites use field `(0,0)` and dereference the result
immediately; a NULL slot 0 would crash at startup, yet the game runs. Either something writes
slots e8/f0/f8 in a way Ghidra did not symbolize (bulk write), or the reconstructed sort has a
subtle error. **A one-line runtime probe printing `g_uma_arena_table[0..8]` settles this
definitively** — recommended before any patching that targets a specific slot.

## 4. Call-site census of the accessor (grep, all 364,127 functions)

| field | calls | under inferred mapping |
|---:|---:|---|
| (0,5) | **1053** | heap 4 general arena — *the* dominant arena; item #4 (streaming/refresh consumers) should start here |
| (0,0) | 467 | NULL slot — see anomaly above |
| (0,2) | 8 | heap 0 bucketed arena |
| **(0,3)** | **4** | **WC arena** |
| **(0,1)** | **4** | empty local arena |
| (0,4/6/7/8) | 1 each | heap 5 / unused slots |

The four `(0,1)` files and the four `(0,3)` files are **the same four functions** — one subsystem
that treats slots 1 and 3 as a *pair*:

## 5. The consumer subsystem (labeled)

| address | name to apply | purpose | callers / callees | constants |
|---|---|---|---|---|
| `0x1400bc0e0` | `uma_buffer_free` | Free a buffer that may live in the arena pair. TLS+0x880 fast path (clear cache, done); else on slot 1 then slot 3: vtable `+0xc0`(ptr) "contains?" → `+0x108`(ptr) "get handle" → `+0x80`(handle) "release"; fallback range checks vs `[DAT_149e1dac0,+DAC8]` and `[DAT_149e1dad0,+DAC8]` then generic free `thunk_FUN_140003ab0(ptr, 1)` | **213 callers** (cluster `0x1400f2xxx–0x14010xxxx` + others); callees: accessor, `thunk_FUN_140003ab0` | TLS offset `0x880`; vtable slots `+0xc0/+0x108/+0x80` |
| `0x144faf900` | `uma_wc_batch_register` | One-shot (gate `DAT_147bc7fc8`): iterate two sub-arrays of `0x18`-stride records, dispatch vtable[2] on **both** slot 1 and slot 3 arenas per record via `0x140093420` | caller: `0x144faf870`; callee: `0x140093420` | record stride `0x18`; gate `DAT_147bc7fc8` |
| `0x144faf870` | `uma_buffer_obj_init` | Per-object init: if obj+8 ≠ 0 → build region list via `0x140108550`, call `uma_wc_batch_register`, cache object in **TLS+0x880** (the free path's fast path) | ~10 callers, same cluster (`0x1400f27f0` …); callees: `0x140108550`, `0x144faf900` | TLS offset `0x880`; region list at out+0x20, entries 3×qword (addr lo/mask/hi) |
| `0x1400f27f0` | `uma_buffer_obj_ctor` | Ctor for the buffer object (vtable `PTR_FUN_146209118`): calls obj init; if param₂ ≠ 0 tries table registration `0x144eca830(&DAT_149aafb80, obj)` — on failure dispatches vtable[2] on arena **(0,0)** via `0x140093420` | cluster-internal; callees: `0x144faf870`, `0x144eca830/860`, accessor, `0x140093420` | vtable `PTR_FUN_146209118`; table `DAT_149aafb80` |
| `0x140093420` | `arena_vt2_dispatch` | 16 B: if gate ≠ 0 call `arena->vtable[2]()` — the "register/commit region" primitive for the paged arena class | callers: `0x144faf900`, `0x1400f27f0` (+ others in cluster) | vtable offset `+0x10` |
| `0x14088b8a0` | `uma_arena_stats_snapshot` | Diagnostics: for all 9 slots call vtable `+0x68`/`+0x60` ("used size", fast/slow variants; `-1` = unknown) → `DAT_147450e50 + i*0x10`, and vtable `+0xe0` ("total size"; one variant just returns the stored size field obj+0x38) → `DAT_147450e58 + i*0x10` | callers: `0x14088ade0`, `0x14088adf0`; callees: accessor ×9, method variants `0x14088c090/0x14088c080`, `0x1450e4f70` | stats block `DAT_147450e50..ed8` (9×2 qwords) |
| `0x1422798e0` | `uma_arena_pair_shutdown_report` | At shutdown: total sizes of slots 3 and 1 (vtable `+0xe0`, with a slot-equality guard) + u16 from `*DAT_1498d4b30` → 0x20 record (vtable `PTR_FUN_14619b600`) via allocator `0x144f97130(0x20)`, registered with `0x145eb5b60`; then teardown-callback registration at `DAT_148fdce30+0xf8..0x158` (callbacks `LAB_142279a20` / `0x140004380`) | caller: `0x14227b160`; callees as listed | record size `0x20`; teardown block offsets `+0xf8/+0x148/+0x150/+0x158` |
| `0x14227b160` | `shutdown_sequence_main` | Large exit sequence (~40 destructor-style calls); the WC pair report is its **first** call | caller: `0x142241ab0` | — |

## 6. Answer to the brief's question

**Which subsystem allocates out of the WC heap?** A single buffer-object pool (ctor cluster
`0x1400f2xxx–0x14010xxxx`, vtable `PTR_FUN_146209118`). Objects are constructed, their regions
batch-registered into the arena pair (slot 1 + slot 3 = empty local + WC under the inferred
mapping), cached per-thread in TLS+0x880, and freed through `uma_buffer_free` (213 callers).
**No per-frame allocation loop from the WC arena appears among the accessor call sites** — the
WC heap is a *registration* target for long-lived buffer objects, not a churning per-frame pool.

**What writes to it?** Not resolvable statically: all access goes through vtable dispatch on the
arena object (slots `+0x10/+0xc0/+0xe0/+0x108/+0x80`), and the vtable body was not resolved in
this pass. The 128 KB page granularity is the key fact for leonida: any watcher tracking this
arena at page granularity will see whole 128 KB units flip dirty together — consistent with (but
not proof of) the "73% refreshes copy nothing" measurement, since WC pages are dirty by
construction on first CPU write and then stable.

**Where the real traffic is:** field `(0,5)` = heap 4 general arena (`&DAT_147444b30`) with
**1,053 call sites** — that is where item #4 (streaming/refresh consumers) should focus next.

## 7. Open items / follow-ups

1. **Runtime slot probe** (one line at startup): print `g_uma_arena_table[0..8]`. Resolves the
   §3 anomaly and makes every slot-targeted patch safe. No source change to the game needed if
   done via a leonida-side hook on the table global.
2. Resolve vtable `PTR_FUN_1461883a0` body → name slots `+0x10/+0xc0/+0xe0/+0x108/+0x80` for the
   paged-arena class (and `PTR_FUN_1462fc060`, `PTR_thunk_FUN_144db8170_146187fe0` for the other two classes).
3. Item #4: walk the 1,053 `(0,5)` call sites — that arena is the dominant one and the likely
   source of the per-frame refresh volume leonida measures.

**Confidence:** §1–§3 mechanism = high (direct code reads); post-sort slot order = medium
(inferred from sort+dedup reconstruction, contradicted by the 467-call-site anomaly); §5 roles =
high for control flow, medium for vtable-slot semantics (inferred from usage patterns).
