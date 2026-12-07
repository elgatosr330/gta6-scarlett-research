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

**Coverage so far:** ~53 functions + ~10 globals across audio(APU), memory(XMem/UMA + paged/WC arena), rendering hubs, and FPS/frame-pacing.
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
| `0x1410ca6d0` | `arena_core_alloc` | **best-fit free-list block allocator** over 20-byte page descriptors at `this+0x8`; each descriptor's word@+8 packs a low-22-bit (`0x3ffffff`) size/next-free field with bit 26 = free flag; align-rounds `(size+align-1)&~(align-1)`, exact-fit fast path, returns `-1` on fail. Shares the same descriptor array `arena_state_guard` validates | observed |
| `0x14221a4f0` | `uma_arena_bucketed_ctor` | heap-table entry 0 class; multi-tier/bucketed allocator, vtable `PTR_FUN_1462fc060`, registers sub-regions via `0x141cf0cb0` | observed |
| `0x141cf0cb0` | `arena_register_subregions` | registers sub-regions with growing strides (`8, 0x10, 0x18, 0x20, …`) | observed |
| `0x141d14170` | `uma_general_heap_ctor` | heap-table entries 4/5 class; ~0x12xx-byte state object, constant `1000` at +0x127c → general heap | observed |
| `0x14221a4e0` | `uma_arena_atexit` | `atexit` handler for the free-list chain | observed |

## Rendering — hubs (observed, from the focus doc)

The renderer is a **string-named feature registry**: 146 passes/effects are looked up by name through one
function. See [`subsystems/focus-analysis/rendering.md`](subsystems/focus-analysis/rendering.md) for the full inventory.

| address | name | purpose (one line) | conf |
|---|---|---|---|
| `0x141adcc20` | `render_feature_lookup` | the string-named feature registry; all 146 render features are looked up by name through this one function | observed |
| `0x142478440` | `renderer_bootstrap` | creates the D3D12 device (`D3D12XboxCreateDevice`), references `XboxBvhBuilder`, reserves XMem arena; highest out-degree in the render set | observed |
| `0x145523fd0` | `mesh_type_dispatcher` | maps a mesh id → `skinned`/`preskinned`/`meshlets`/`skinnedmeshlets`/`tessellated`/… path (in-degree 6) | observed |
| `0x140cbd110` | `tiled_deferred_lighting_init` | registers `deferred_lighting`, `deferred_volume`, `tiled_lighting(_standard)` via the feature registry | observed |
| `0x14374f390` | `render_target_pass_registry` | builds the named G-buffer + aux target list (97 passes/materials, each suffixed `_draw`); largest fn in the render set | observed |
| `0x142490110` | `rt_as_build_a` | RT acceleration-structure build via `ID3D12GraphicsCommandList6` + `…_BUILD_RAYTRACING_ACCELERATION_STRUCTURE_BATCHED` | observed |
| `0x140fe4e50` | `rt_as_build_b` | RT AS build (cont.) | observed |
| `0x142490a20` | `rt_as_build_c` | RT AS build via `ID3D12GraphicsCommandList8` + `…_STRUCTURE_DESC` | observed |
| `0x140ea6c60` | `rt_as_build_d` | RT AS build (cont.) | observed |
| `0x140cc1f50` | `cascade_shadow_maps` | `cascadeshadows_rendering`, `shadtexture_wdcascade` | observed |
| `0x1415eaf50` | `screenspace_shadow_config` | `screenshadow%s.raylength/samples min/max` config | observed |

## FPS / frame pacing (observed, from the focus doc)

The frame loop is a clean **enter → construct → update → present → exit** bracket with a throttle governor.
See [`subsystems/focus-analysis/fps-pacing.md`](subsystems/focus-analysis/fps-pacing.md).

| address | name | purpose (one line) | conf |
|---|---|---|---|
| `0x145e57da0` | `frame_lifecycle_bracket` | `enterframe`/`frameconstructed`/`exitframe`/`update`; the per-frame enter/construct/exit bracket | observed |
| `0x141bce860` | `frame_present_tick` | `enterframe`/`frameconstructed`/`exitframe`/**`userpresent`**; wraps the Present call at frame end | observed |
| `0x1456329c0` | `frame_throttle_governor` | logs `"was throttled"`; the frame-rate governor that caps/paces when over budget | observed |
| `0x1443a6420` | `framebuffer_count_set` | `driversettings_numframebuffers_gen9`; sets triple/N-buffering depth | observed |
| `0x1423c1290` | `fps_counter_asset` | `persistent_assets/fps_counter` | observed |
| `0x1425a57b0` | `audio_frame_timer` | couples the audio clock to the frame loop (shared with audio) | observed |
| `0x145c0af10` | `metadatastore_timer_updater` | `updateTimersInOldLocation`; high-degree hub refreshing internal timers on the update tick (low confidence as an FPS lever) | observed |

## Locks / low-level helpers (observed)

**Not** Win32 `CRITICAL_SECTION` — a **custom reentrant user-mode spinlock**. Lock object layout:
word@+0 = owner thread-id in the high 32 bits; +8 (`[2]`) = recursion count; +0x10 (`[1]`) = waiter queue.

| address | name | purpose (one line) | conf |
|---|---|---|---|
| `0x140004b40` | `spinlock_enter_reentrant` | acquire: if owner==current thread (TLS-cached id) just bump recursion@+8; else spin-claim (`owner<<32\|1`) and yield via `FUN_144f4b620` when contended | observed |
| `0x144d9dab0` | `spinlock_leave_reentrant` | release: decrement recursion@+8; on 0, spin-release the owner word and wake one waiter via `FUN_1400062d0` | observed |
| `0x144f4b620` | `spinlock_yield` | contention back-off called from `spinlock_enter_reentrant` (likely `SwitchToThread`/`Sleep`) | inferred |
| `0x1400062d0` | `waiter_signal` | wakes a queued waiter on release (condition-variable / event signal) | inferred |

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
