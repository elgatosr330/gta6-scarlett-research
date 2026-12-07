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

**Coverage so far:** ~116 functions + ~19 globals across all **13 subsystems** — the five priority areas
(audio/APU pump + dedicated thread chain, cutscene/movie, memory/XMem-UMA + paged-WC + general-heap streaming,
rendering hubs, FPS/frame-pacing) plus the eight gameplay systems (networking, ui_scripting/AVM2 VM, animation,
physics, ai_gameplay, vehicles, weapons, world_streaming). The remaining 364k functions are un-named; this
ledger grows as naming work proceeds (see [`subsystems/focus-analysis/subsystem-map.md`](subsystems/focus-analysis/subsystem-map.md) for the full ranked census).

**Cross-system hubs** (one function, several roles — listed once, referenced from each area):
`0x145e9d2a0` = AVM2/AS3 VM builtin hub **and** video-capability query; `0x145ea23c0` = network I/O dispatch
hub **and** the second major VM function (carries `socket_data`); `0x145e57da0` = frame-lifecycle bracket that
drives the script VM; `0x142b8fb20` = AnimSceneStore init (cutscene + animation); `0x143dc6270` = session-ticket
parser **and** region/tile lifetime authority.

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

### Audio — dedicated thread chain & system tick (observed, from audio-thread.md)

The APU pump runs on a **dedicated self-paced audio thread**, not the render/frame loop. Chain:
`audio_thread_main → {sleep_wrapper | job_worker} → audio_system_tick → apu_process_frame →
apu_pump_queues → apu_submit_pending_queue`. See [`subsystems/focus-analysis/audio-thread.md`](subsystems/focus-analysis/audio-thread.md).

| address | name | purpose (one line) | conf |
|---|---|---|---|
| `0x141e95040` | `audio_thread_main` | the dedicated audio-thread loop; self-paced via QPC + Sleep, with a pure CPU spin-wait mode (`param+0x3dd84==1`) that burns CPU to hit cadence | observed |
| `0x1443ae230` | `audio_tick_sleep_wrapper` | direct-thread path: one-shot setup then `Sleep(interval)` (interval `DAT_149ae9988`=2) → `audio_system_tick`; cancellation-checked | observed |
| `0x14537f810` | `audio_tick_job_worker` | scheduled-job path: seq-gated (`owner+0x78`), runs the tick, decrements refcount and `SetEvent(owner+0x88)` on last ref (sentinel `0x80000001`) | observed |
| `0x1406d8da0` | `audio_system_tick` | per-frame audio-system update over the large audio object; stride-`0x820` sub-objects, stride-`0x600` streams, drains APU results, then calls `apu_process_frame` | observed |
| `0x144f20630` | `apu_process_frame` | per-frame APU pump: pumps queues, walks the stream ring (count `DAT_149ae8950`, array `DAT_149ae8948`), state transitions, AVX2 ring compaction (`vpmaskmovq`) | observed |
| `0x144f20950` | `apu_pump_queues` | drains two pending queues: head `DAT_149ae8c70` (unconditional) then `DAT_149ae8c80` gated on `g_apu_free_count != 0` | observed |
| `0x1443a6420` | `audio_system_init` | reads driver setting `driverSettings_NumFrameBuffers_Gen9` (default **300**); registers the job worker (`_DAT_149ae9990 = audio_tick_job_worker`); sets sleep interval=2, 256-slot × `0x400` zero-table | observed |
| `0x1455e86a0` | `thread_pool_factory` | general worker-thread creation: `CreateThread(…, 0x10000 /*64 KB stack*/, pool_worker_entry, …)`; crash-dump via `LoadLibraryW("dbghelp.dll")`/`rpcrt4.dll`; two semaphores | observed |
| `0x1455e8b00` | `pool_worker_entry` | the worker entry point passed to `CreateThread` by `thread_pool_factory` (likely vehicle for launching `audio_thread_main`) | inferred |

**WASAPI mixer — negative result (observed, full-corpus census):** there is **no software WASAPI/XAudio
mixer** in this binary. Zero call sites across all 364,127 functions for `IAudioRenderClient::GetBuffer`/
`ReleaseBuffer`, `XAudio*`, `waveOut*`, `PlaySound*`, `DirectSound*`. Audio output is **exclusively the
APU hardware queue** on the dedicated thread above. On PC/Wine, leonida translates APU/XMA → Opus decode +
host-OS output paced by the OS device clock, not the frame loop. So the audio stall is an **APU slot-pool /
audio-thread / leonida-host-output** problem, not a game-mixer fix. See
[`subsystems/focus-analysis/wasapi-mixer.md`](subsystems/focus-analysis/wasapi-mixer.md).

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

### Memory — general heap / streaming-refresh consumers (observed, from streaming-refresh-consumers.md)

The `(0,5)` **general heap** (`&DAT_147444b30`, protect `0x22004`, *not* WC) is the dominant arena by a wide
margin (~1,041 accessor call sites). Every consumer reaches it through one get-or-allocate chain; allocation
happens **once at init**, not per frame — so leonida's ~5 GB/frame watched traffic is in the *contents* of these
long-lived buffers, written by statically-opaque update code. See
[`subsystems/focus-analysis/streaming-refresh-consumers.md`](subsystems/focus-analysis/streaming-refresh-consumers.md).

| address | name | purpose (one line) | conf |
|---|---|---|---|
| `0x144fc99c0` | `uma_arena_table_get` | the arena-table accessor: `(&DAT_14aad45b8)[index*9 + field]`; ~1,600 call sites across all slots; pure index, no callee | observed |
| `0x144fac3c0` | `uma_arena_alloc_guarded` | **get-or-allocate**: virtual getter first (`alloc_ctx_virtual_get`); if null and size≠0, state-gate on `*(arena+0x18)`, then delegate to `uma_arena_alloc_worker`; returns cached pointer on repeat (251 callers) | observed |
| `0x140104070` | `alloc_ctx_virtual_get` | the "do we already have this buffer?" query: single vtable[0] call when `param_2 != 0`, else 0 | observed |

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

## Cutscene / movie subsystem (observed, from cutscene.md)

Cutscenes are a **"movie"** sub-system: encoded video (Bink) resolved from named resources with a **"faux"
fallback** when the real asset is absent — very likely why the intro *audio* plays but the *video* is black on
the current port. Driven by cinematic cameras; animation side lives in `AnimSceneStore`. See
[`subsystems/focus-analysis/cutscene.md`](subsystems/focus-analysis/cutscene.md).

| address | name | purpose (one line) | conf |
|---|---|---|---|
| `0x14189e980` | `movie_resource_loader` | the movie resource loader/resolver: logs `movie resource "{0}" {1} found / not found / requires faux`; turns a movie name into a playable resource (largest + most-connected cutscene fn, out-degree 31) | observed |
| `0x145e9d2a0` | `video_capability_query` | capability query (shared with audio): `hasvideoencoder`, `hasscreenplayback`, `hasembeddedvideo`, `hasstreamingvideo`; out-degree 171 | observed |
| `0x14416cac0` | `cinematic_camera_core` | `core_cameras_cinematic` — the hub scripted cutscene cameras route through (in-degree 4) | observed |
| `0x145938750` | `moviedef_parser` | parses a `moviedef "…"` block (movie definition) | observed |
| `0x1456d5d80` | `moviedata_reader` | reads `moviedata "…"` (per-movie data), in-degree 4 | observed |
| `0x141723320` | `movieview_handler` | `movieview "…"` — the view/presentation of a movie | observed |
| `0x1427ef4c0` | `movie_handler_a` | generic `movie` handler (out-degree 12) | observed |
| `0x1427ef740` | `movie_handler_b` | tiny trampoline to `movie_handler_a` | observed |
| `0x14245a1a0` | `intro_cutscene` | the intro cutscene (`dj_intro`), in-degree 2 | observed |
| `0x1419f23a0` | `movies_dir_resolver_a` | resolves the `movies/` asset directory | observed |
| `0x1439cccf0` | `movies_dir_resolver_b` | resolves the `movies/` asset directory (cont.) | observed |
| `0x14577f9d0` | `movievariations_selector` | `common:/data/movievariations` — variant selection for movies | observed |
| `0x142216220` | `skiptoiis_flag_handler` | `-skiptoiis` flag handler (skip-to-intro) | observed |
| `0x142b8fb20` | `animscene_store_init` | **AnimSceneStore** init/registration: wires ~310 animation-scene handlers into global vtables; the map of every anim-scene handler (runs once at startup, not a direct FPS lever); also the central animation dispatch store | observed |

## Other game systems — hubs (from subsystem-map.md)

The eight non-priority gameplay systems. Roles are `inferred` from anchor tokens + call-graph degree unless noted;
the full ranked census with per-function evidence is in [`subsystems/focus-analysis/subsystem-map.md`](subsystems/focus-analysis/subsystem-map.md).

### Networking (ROS + socket/HTTP)
| address | name | purpose (one line) | conf |
|---|---|---|---|
| `0x145ea23c0` | `network_io_dispatch_hub` | the socket read/write fan-out (`socket_data`, out-degree 74); also the second major AVM2 VM function bridging script + data I/O | observed |
| `0x143dc6270` | `session_ticket_parser` | parses the ROS session ticket (JSON-like: `SessionKey`, `Region`, `CloudKey`, `Privileges`, …); **aborts** if `SessionKey` absent or `PosixTime` unparseable; also the region/tile lifetime authority for world streaming | observed |
| `0x143da7ad0` | `ros_session_ticket_handler` | ROS session-ticket auth handshake (`ros-sessionticket`) | inferred |
| `0x14562fc10` | `http_client_wrapper` | HTTP client (`httpcall failed due to network error`) | inferred |
| `0x145bbbc60` | `networkdef_store` | network definition store (config) | inferred |

### UI / scripting — embedded AVM2 (ActionScript 3) VM + DirectWrite UI
The game ships a full **AVM2/AS3 Flash scripting VM**; menus/prompts/scripted UI run through it on the CPU.
| address | name | purpose (one line) | conf |
|---|---|---|---|
| `0x145e9d2a0` | `avm2_vm_builtin_hub` | the AS3 built-in name table + AVM2/Flash capability properties (`hasaudio`, `hasscreenplayback`, …); highest out-degree in the binary (171); **same fn** as cutscene's `video_capability_query` | observed |
| `0x141d64380` | `avm2_namespace_helper` | VM helper for AS3 namespace URIs | inferred |
| `0x145619720` | `ui_text_description_system` | UI text / item-weapon descriptions (large fan-out, out-degree 39) | inferred |
| `0x144d42230` | `gamepad_input_handler` | gamepad/controller input (`gamepadanalogevent`, `controlleridx`) | observed |
| `0x145a2aa50` | `contextual_action_prompts` | on-screen "press X to…" prompts (`enter_mount_prompt`, `enter_transport_prompt`) | observed |
| `0x145bfcef0` | `script_audio_volume_bridge` | script→audio volume bridge (`script_%s_vol`) | inferred |

### Animation (skeletal + facial + GPU skinning)
| address | name | purpose (one line) | conf |
|---|---|---|---|
| `0x1411155e0` | `pose_matcher` | blends between poses (`defaultposematcher`, out-degree 45) | inferred |
| `0x140cc5b40` | `facial_blendshapes` | character facial blendshapes (`ped_standard_blendshape`) | observed |
| `0x142633c70` | `face_animation_set` | face-animation set (`plfaceanims`, `pedfaceanims`) | observed |
| `0x140cc5160` | `gpu_skinning_bvh` | GPU skinning via BVH (ties to the rendering/BVH path) | observed |

### Physics (config-driven + GPU particle unit)
⚠️ `siged25519 … collisions` hits in the census are **false positives** (crypto string matching "collision").
| address | name | purpose (one line) | conf |
|---|---|---|---|
| `0x145915250` | `gpu_particle_physics_unit` | GPU particle-physics unit ("ptxu": acceleration/collision/velocity) | observed |
| `0x144d71a90` | `acceleration_vector_handler` | acceleration-vector handling (`accelerationx/y/z`) | inferred |
| `0x144454be0` | `inertia_gravity_config` | inertia/gravity config (`inertiascale`, `anginertia`, `gravityfactor`) | observed |
| `0x144896800` | `wheel_friction_config_a` | wheel/vehicle friction config (feeds vehicles) | inferred |
| `0x1448968e0` | `wheel_friction_config_b` | wheel/vehicle friction config (cont.) | inferred |

### AI / gameplay (utility + navmesh + threat)
Most AI logic is literal-free; hubs located by call-graph degree.
| address | name | purpose (one line) | conf |
|---|---|---|---|
| `0x143cf00f0` | `utility_ai` | utility-based behavior scoring (`utility`, out-degree 25) | inferred |
| `0x143a8dda0` | `navmesh_pathfinding_a` | navmesh pathfinding (`navmeshes`) | observed |
| `0x141c0a4c0` | `navmesh_manifest_b` | navmesh manifest loader (`navmeshes_manifest%i`) | observed |
| `0x1409e42c0` | `threat_assessment_update_a` | threat-assessment update (`updatethreat`) | observed |
| `0x141f69d80` | `threat_assessment_update_b` | threat-assessment update, alpha-only variant (`updatethreatalphaonly`) | observed |

### Vehicles (render + engine/damage + streamed audio)
Handling/physics lives in the physics area.
| address | name | purpose (one line) | conf |
|---|---|---|---|
| `0x1432b5e50` | `vehicle_glass_render` | vehicle glass/transparency render (`standard_vehicle_glass_crack`, `alphatransmission*`; large, out-degree 32) | observed |
| `0x140cc69e0` | `vehicle_glass_draw_passes` | vehicle-glass draw passes (`vehicleglass_backface_draw`) | observed |
| `0x1458fd140` | `engine_damage_fire_states` | engine damage/fire states (`engine_1_fire`…`engine_4_fire`) | observed |
| `0x1420f7550` | `streamed_vehicle_audio` | streamed vehicle audio (`stream_vehicle_%d`, `stream_vehicle_aircraft_%d`) | observed |

### Weapons (state + ammo + melee/projectile)
Render integration via the draw-pass registry.
| address | name | purpose (one line) | conf |
|---|---|---|---|
| `0x145aa1420` | `ammo_management` | ammo counts/types (`aggrsammoleft`, `vicammotype`); also spans world_streaming (hostile types) | observed |
| `0x141f69f10` | `weapon_state_flags` | weapon state flags (`sfisoutofammo`, `sfisweaponreloading`, `sfisweaponready`) | observed |
| `0x142635a40` | `melee_projectile_handling` | melee/projectile handling (`ammothrowamt`, `wpnmelee`) | inferred |
| `0x141d90340` | `weapon_request_queue` | weapon request queue (`weaponrequests`) | observed |

### World streaming (chunk/region/cell LOD)
The pop-in system that decides what geometry/assets are resident — directly relevant to memory working-set pressure.
| address | name | purpose (one line) | conf |
|---|---|---|---|
| `0x1441db790` | `streaming_chunk_manager` | streaming chunk manager (`chunked`, in-degree 4, out-degree 44) | observed |
| `0x1410f2eb0` | `chunklist_loader` | config-driven chunklist loader (`%s%s/config/chunklist.txt`) | observed |
| `0x143dc4780` | `region_code_manager` | region-code manager (`regioncode`, out-degree 19) | observed |
| `0x1447d1140` | `cell_size_config` | grid cell-size config (`cellsizex:`, `cellsizey:`) | observed |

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
| `DAT_149ae8c70` | `g_apu_queue_head_a` | APU pending-queue head, drained unconditionally by `apu_pump_queues` | observed |
| `DAT_149ae8c80` | `g_apu_queue_head_b` | APU pending-queue head, drained only while `g_apu_free_count != 0` | observed |
| `DAT_149ae8c84` | `g_apu_free_limit` | limit compared against the free-slot count in `apu_pump_queues` | observed |
| `DAT_149ae8950` | `g_apu_stream_ring_count` | u16 count of live APU streams (ring) | observed |
| `DAT_149ae8948` | `g_apu_stream_ring` | pointer array for the APU stream ring walked by `apu_process_frame` | observed |
| `DAT_149ae8930` | `g_apu_active_stream_count` | active-stream count, LOCK/UNLOCK-decremented in `apu_process_frame` | observed |
| `DAT_147444b30` | `general_heap_arena_obj` | the `(0,5)` general-heap arena (heap 4, protect `0x22004`, not WC); dominant arena by call-site count | observed |
| `DAT_14aad45b8` | `g_uma_arena_table` | the UMA arena table indexed by `uma_arena_table_get` (stride 9 qwords) | observed |
