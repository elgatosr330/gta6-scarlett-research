# Naming Ledger — consolidated registry of resolved functions & globals

**Single source of truth for "what each address is."** Every function/global we have named lives here,
grouped by subsystem, so the corpus has one organized picture instead of names scattered across ~15 docs.
Per-subsystem *deep dives* (mechanism, call graphs, evidence) stay in [`subsystems/focus-analysis/`](subsystems/focus-analysis/);
this file is the flat index that points at them.

**Target:** `game_scarlett_master.exe` v1.0.2.1, image base `0x140000000`.
**How to extend:** append a row to the right subsystem table (keep one line of purpose). Keep it DMCA-safe —
addresses, names, sizes, flag/constant words, API/import names only; **no decompiled C source, no game content,
no binaries**. Mark each row's confidence: `observed` (read directly from bytes/decompile) or `inferred`
(role assigned from context).

**Coverage so far:** ~35 functions + ~10 globals across audio(APU), memory(XMem/UMA), and the paged/WC arena.
The remaining 364k functions are un-named; this ledger grows as naming work proceeds (see
[`subsystems/focus-analysis/subsystem-map.md`](subsystems/focus-analysis/subsystem-map.md) for what's left).

---

## Audio — APU / XAudio pump (observed, from the labeling brief)

The Opus/XMA submission path is fully recovered. Slot pool = 128; `0x3c0` frames = 960 = 20 ms @ 48 kHz.

| address | name | purpose (one line) | conf |
|---|---|---|---|
| `0x144f20990` | `apu_submit_pending_queue` | walks pending work (stride `0x28`); calls the gate per item; on 0 **breaks** and `memmove`s the remainder to the front | observed |
| `0x144f20a60` | `apu_slot_acquire` | the gate; 128-slot pool; returns 0 when the free list is exhausted (`head == 0x80`) | observed |
| `0x144f20ad0` | `apu_enqueue_process` | enqueues `kind=3` PROCESS, `frame_count=0x3c0` (960 = 20 ms @ 48 kHz) | observed |
| `0x144e64eb0` | `apu_slot_release` | pushes the slot back, sets slot = -1 | observed |
| `0x144eaa820` | `apu_drain_results_a` | `XApuGetResultCount` + `XApuDequeueResult`; releases slots on RESET(`kind=5`,`state==2`) or DEACTIVATE(`kind=2`) — head of a 3-fn cluster (`…820/830/840`) | observed |
| `0x144eaa830` | `apu_drain_results_b` | drain-results cluster (cont.) | observed |
| `0x144eaa840` | `apu_drain_results_c` | drain-results cluster (cont.) | observed |
| `0x144eaa940` | `apu_set_stream_state` | writes the per-stream state word | observed |
| `0x144eaa970` | `apu_on_deactivate_result` | release path for DEACTIVATE | observed |
| `0x140048390` | `apu_enqueue_reset` | `kind=5`, then `apu_set_stream_state(stream, 2)` | observed |
| `0x144f20900` | `apu_enqueue_deactivate` | `kind=2`, then `apu_set_stream_state(stream, 3)` | observed |
| `0x1443aee50` | `apu_connect` | `XApuConnect` | observed |

## Memory — XMem / UMA layer (observed)

| address | name | purpose (one line) | conf |
|---|---|---|---|
| `0x141e6c110` | `xmem_init_main_pool` | uses all six XMem entry points | observed |
| `0x141e86440` | `xmem_init_secondary_pool` | all six XMem entry points | observed |
| `0x141e1cf60` | `xmem_configure_virtual_memory` | `D3D12ConfigureVirtualMemoryX`; walks a 4-entry heap table; 3 heaps protect `0x22004`, **1 at `0x2404` (PAGE_WRITECOMBINE)** | observed |
| `0x140f2c460` | `xmem_map_pages_a` | large `XMemMapPhysicalPages` path | observed |
| `0x140f2c470` | `xmem_map_pages_b` | large `XMemMapPhysicalPages` path (cont.) | observed |
| `0x14193de10` | `xmem_arena_alloc` | XMem arena allocation entry | observed |

## Memory — paged / write-combined arena (observed this session + wc-heap doc)

The WC streaming arena (`&DAT_1471c2808`) uses vtable `0x1461883a0`. See
[`subsystems/focus-analysis/paged-arena-vtable.md`](subsystems/focus-analysis/paged-arena-vtable.md).

| address | name | purpose (one line) | conf |
|---|---|---|---|
| `0x145b1a7d0` | `uma_arena_paged_ctor` | sets vtable `PTR_FUN_1461883a0`; base at obj+0x20, size at obj+0x38; page-alloc init via `0x14554f680` (128 KB granularity) | observed |
| `0x145b1a6e0` | `uma_arena_paged_ctor_user2` | second user of the same ctor, 16 KB granularity; stores its arena in `DAT_148420808` (different subsystem) | observed |
| `0x14221a620` | `arena_alloc` | **vtable `+0x00`** — the real allocator: lock `DAT_1471bfa88` → `FUN_1410ca6d0(this+0x38, max(1,a2), a3?:0x10)` → returns `[this+0x20]+offset` (or 0 on `-1`) | observed |
| `0x14221a690` | `arena_state_guard` | **vtable `+0x30`** — cheap predicate: fails (`int3`) if `[this+0x4c]==0` or `([this+0x40][N]+8 & 0x3ffffff)==0`; not an allocator | observed |
| `0x142219620` | `uma_arena_alloc_worker` | guarded dispatch of slot `+0x30` under lock `DAT_1471be5d8` (name is a misnomer — it validates, does not allocate); Ghidra truncated its epilogue at a trailing `int3` | observed |
| `0x1410ca6d0` | `arena_core_alloc` | core paged/bump body called by `arena_alloc`; returns an offset or `-1` | inferred |
| `0x14221a4f0` | `uma_arena_bucketed_ctor` | heap-table entry 0 class; multi-tier/bucketed allocator, vtable `PTR_FUN_1462fc060`, registers sub-regions via `0x141cf0cb0` | observed |
| `0x141cf0cb0` | `arena_register_subregions` | registers sub-regions with growing strides (`8, 0x10, 0x18, 0x20, …`) | observed |
| `0x141d14170` | `uma_general_heap_ctor` | heap-table entries 4/5 class; ~0x12xx-byte state object, constant `1000` at +0x127c → general heap | observed |
| `0x14221a4e0` | `uma_arena_atexit` | `atexit` handler for the free-list chain | observed |

## Locks / low-level helpers (inferred from call pattern)

| address | name | purpose (one line) | conf |
|---|---|---|---|
| `0x140004b40` | `critsec_enter` | `EnterCriticalSection(&lock)` wrapper — called with a lock-object pointer as the sole arg | inferred |
| `0x144d9dab0` | `critsec_leave` | `LeaveCriticalSection(&lock)` wrapper — pairs with `critsec_enter` | inferred |

## Globals (data symbols)

| symbol | name | note | conf |
|---|---|---|---|
| `DAT_149ae8c98` | `g_apu_slot_by_stream` | per-stream slot index (stride `0xc`) | observed |
| `DAT_149ae8c90` | `g_apu_state_by_stream` | per-stream state word (stride `0xc`) | observed |
| `DAT_149ae8b6a` | `g_apu_freelist_head` | u16 free-list head (`0x80` = exhausted) | observed |
| `DAT_149ae8b6c` | `g_apu_freelist` | u16[128] free list | observed |
| `DAT_149ae8c6c` | `g_apu_free_count` | free-slot count | observed |
| `DAT_149ae8960` | `g_apu_connection` | APU connection handle | observed |
| `DAT_1471bf9b0` | `g_heap_size_table` | 4 × 8 bytes; the XMem heap size table walked by `xmem_configure_virtual_memory` | observed |
| `DAT_1471c2808` | `wc_streaming_arena_obj` | the single write-combined streaming arena object (vtable `0x1461883a0`) | observed |
| `DAT_1471be5d8` | `lock_uma_alloc_worker` | critical section for `uma_arena_alloc_worker` | observed |
| `DAT_1471bfa88` | `lock_arena_alloc` | critical section for `arena_alloc` (vtable `+0x00`) | observed |
