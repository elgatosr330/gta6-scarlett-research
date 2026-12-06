# Full-Game Subsystem Map (all 13 systems)

This is the **whole-binary** companion to the five priority-area docs in this folder. The same
signal-anchored scanner (`tools/focus_scan.py`) was extended from 5 areas to **13 subsystems** and
re-run over all **364,127** decompiled functions. Every function is scored per subsystem using strong
API-identifier hits + weak string-literal keyword hits, then ranked by score + call-graph degree.

> **Scope note.** The five priority areas (rendering / memory-XMem / fps / audio / cutscene) already have
> dedicated deep-dive docs here — this page gives their top functions for cross-reference and points to those
> docs. The eight *new* systems below are covered in full: networking, ui_scripting, animation, physics,
> ai_gameplay, vehicles, weapons, world_streaming.

## Coverage (functions scoring > 0 per subsystem)

| Subsystem | fns scored | Anchor layer captures |
|-----------|-----------:|-----------------------|
| rendering | 150 | feature registry, draw-target names, D3D12/RT entry points → [rendering.md](rendering.md) |
| memory (XMem/UMA) | 82 | the complete `XMem*` API surface + telemetry → [memory-xmem.md](memory-xmem.md) |
| fps / pacing | 52 | frame lifecycle, present, throttling, framebuffer count → [fps-pacing.md](fps-pacing.md) |
| audio | 43 | sound-type dispatch, loudness curves, driver/DSP settings → [audio.md](audio.md) |
| ui_scripting | 42 | UI text/prompts, gamepad input, named-script + ambient slots |
| vehicles | 38 | vehicle glass/livery render passes, engine/damage states, streamed audio |
| animation | 35 | anim-scene store, pose matcher, facial blendshapes/visemes, GPU skinning |
| world_streaming | 32 | chunk/region/cell LOD, chunklist loader, region codes |
| cutscene ("movie") | 16 | movie resource loader, moviedef/data/view, intro → [cutscene.md](cutscene.md) |
| networking | 16 | ROS session tickets, socket/HTTP layer, region authority |
| physics | 14 | inertia/gravity/friction config, GPU particle-physics unit ("ptxu") |
| weapons | 14 | weapon state flags, ammo management, melee/projectile |
| ai_gameplay | 11 | utility AI, navmesh pathfinding, threat assessment |

## Cross-cutting hubs (functions that span ≥3 subsystems)

These are the **load-bearing** functions — they touch several systems at once and are the highest-value
targets for a deep read next. A function appearing in many areas is usually a central registry, settings
reader, or dispatcher rather than one narrow feature.

| Address | size | deg (in/out) | Spans | Inferred role |
|---------|-----:|--------------|-------|---------------|
| `0x145e9d2a0` | 20355 | 1 / **171** | audio, cutscene, world_streaming, networking, ui_scripting | **Embedded AVM2/ActionScript-3 VM hub.** Highest out-degree in the binary. Holds the AS3 built-in name table (`appendChild`, `callProperty`, `fromCharCode`, `prototype`, `namespace`) *and* the Flash/AVM2 capability properties (`hasaudio`, `hasscreenplayback`, `hasstreamingvideo/audio`, `hastls`, `hasime`). See ui_scripting below. |
| `0x14374f390` | 6421 | 1 / 17 | rendering, vehicles, weapons | **Draw-pass / render-target registry.** The central `_draw`-suffixed pass dispatcher (`shadtexture_ld`, `visibilitydepth`, `fpweaponreddot`, vehicle glass). Where per-object draw passes are registered and dispatched. |
| `0x143dc6270` | 960 | 2 / 16 | fps, world_streaming, networking | **Online session-ticket parser (deep-read).** Reads a JSON-like ticket with fields `Result`, `Ticket`, `SecsUntilExpiration`, `Region`, `PlayerAccountId`, `Privileges`, `DisabledSecurityFlags`, `SessionId/Key/Ticket`, `CloudKey`, `PublicIp`, `PosixTime`, `IsSubAccount`. This is the multiplayer bootstrap: region-server cluster + encrypted session key + cloud-save key + anti-cheat privilege flags. Tolerates most missing fields, but **aborts** (non-returning fault) if `SessionKey` is absent or `PosixTime` fails to parse. |
| `0x14580f7d0` / `0x1458219b0` | 396 / 298 | 2 / 4, 2 / 3 | audio, physics, vehicles, fps | **Engine/driver settings structs.** Voice budgets, doppler velocity, decode-latency compensation — the config surfaces shared across audio + vehicle + pacing. |

## New subsystems (full detail)

### networking (16 fns)
A Rockstar Online Services (ROS) integration plus a generic socket/HTTP layer. The game is online-capable;
session tickets and region codes point at session auth / anti-cheat.

| Address | size | deg (in/out) | score | evidence (literal tokens) | Inferred role |
|---------|-----:|--------------|------:|---------------------------|---------------|
| `0x145ea23c0` | 8361 | 1 / 74 | 1 | `socket_data` | **Network I/O dispatch hub** (very high out-degree) — the socket read/write fan-out. |
| `0x143dc6270` | 960 | 2 / 16 | 3 | `sessionticket`, `sessionkey`, `region` | Session/region authority (see cross-cutting). |
| `0x143da7ad0` | 1977 | 1 / 17 | 1 | `ros-sessionticket` | **ROS session-ticket handling** — auth handshake. |
| `0x14562fc10` | 555 | 1 / 10 | 1 | `httpcall failed due to network error` | **HTTP client** wrapper. |
| `0x145bbbc60` | 167 | 2 / 6 | 1 | `networkdefstore` | Network definition store (config). |

### ui_scripting (42 fns)
UI = DirectWrite text + contextual action prompts + gamepad input — **driven by an embedded ActionScript 3 / AVM2 virtual machine** (see finding below).

> **Notable finding (observed).** The game ships a full **ActionScript 3 / AVM2 (Adobe Flash) scripting VM**.
> Its string-literal surface is concentrated in a few mega-functions; the bytecode interpreter itself is
> literal-free and shows up by call-graph degree. Key functions:
>
> | Address | size | role |
> |---------|-----:|------|
> | `0x145e9d2a0` | 20355 (out=171) | **VM builtin-dispatch hub** — the AS3 built-in name table + AVM2/Flash capability properties. |
> | `0x145ea23c0` | 8361 (out=74) | Second major VM function; also carries `socket_data` → bridges the VM with data I/O. |
> | `0x141d64380` | 2163 | VM helper (AS3 namespace URIs). |
> | `0x145e57da0` | 1237 | **Frame-bracket fn** (see fps) — references AS3, so the per-frame loop drives/updates the script VM. |
> | `0x144d2e140` / `0x140df0520` / `0x140df0c30` / `0x140d3d8d0` | 1233 / 530 / 559 / 264 | Smaller VM helpers (property access, namespaces). |
>
> **Port implication:** menus/prompts/scripted UI run through AVM2 bytecode on the CPU. It is not a direct
> world-render FPS cost, but it must execute correctly for any UI to work, and scripted behavior routes here.

| Address | size | deg (in/out) | score | evidence | Inferred role |
|---------|-----:|--------------|------:|----------|---------------|
| `0x145619720` | 5883 | 1 / 39 | 2 | `lockeddescription`, `description` | **UI text / description system** (item/weapon descriptions, large fan-out). |
| `0x144d42230` | 1234 | 2 / 8 | 2 | `gamepadanalogevent`, `controlleridx` | **Gamepad/controller input** handler. |
| `0x145a2aa50` | 246 | 1 / 6 | 2 | `enter_mount_prompt`, `enter_transport_prompt` | **Contextual action prompts** (the on-screen "press X to…" UI). |
| `0x145bfcef0` | 2065 | 2 / 5 | 2 | `script_%s_vol` | Script→audio volume bridge. |
| `0x142aaafa0` / `0x14196d2d0` | 929 / 2225 | — | 3 / 2 | `ambient_script_slot_` | **Ambient event script slots** (world ambience triggers). |

### animation (35 fns)
Skeletal + facial (blendshape/viseme) + pose matching, all funneled through one central anim-scene store.
GPU skinning ties into the rendering/BVH path.

| Address | size | deg (in/out) | score | evidence | Inferred role |
|---------|-----:|--------------|------:|----------|---------------|
| `0x142b8fb20` | 16094 | 1 / **306** | 1 | `animscenestore` | **Animation scene store** — the central animation dispatch/lookup (huge out-degree). |
| `0x1411155e0` | 1892 | 2 / 45 | 1 | `defaultposematcher` | **Pose matcher** (blends between poses). |
| `0x140cc5b40` | 1715 | 1 / 23 | 1 | `ped_standard_blendshape` | **Facial blendshapes** (character faces). |
| `0x142633c70` | 2878 | 1 / 7 | 2 | `plfaceanims`, `pedfaceanims` | Face-animation set. |
| `0x140cc5160` | 1649 | 2 / 20 | 2 | `bvh_skinning` | **GPU skinning** via BVH (ties to rendering). |

### physics (14 fns)
Mostly config-driven (inertia, gravity, friction, acceleration) plus a GPU particle-physics unit. The hot
collision loops are literal-free → located by degree, not anchors. ⚠️ `siged25519 … collisions` hits are
**false positives** (a crypto signature string matching the keyword "collision") — discard those rows.

| Address | size | deg (in/out) | score | evidence | Inferred role |
|---------|-----:|--------------|------:|----------|---------------|
| `0x145915250` | 677 | 2 / 2 | 3 | `ptxu_acceleration`, `ptxu_collision`, `ptxu_velocity` | **GPU particle-physics unit** ("ptxu"). |
| `0x144d71a90` | 1111 | 2 / 8 | 3 | `accelerationx/y/z` | Acceleration-vector handling. |
| `0x144454be0` | 546 | 1 / 6 | 4 | `inertiascale`, `anginertia`, `gravityfactor` | Inertia/gravity config. |
| `0x144896800` / `0x1448968e0` | 223 / 301 | — | 2 | `rollingfriction`, `friction` | Wheel/vehicle friction config (feeds vehicles). |

### ai_gameplay (11 fns)
Utility-based behavior + navmesh pathfinding + threat assessment. Small anchor surface because most AI logic
is literal-free; the real hubs are found by call-graph degree.

| Address | size | deg (in/out) | score | evidence | Inferred role |
|---------|-----:|--------------|------:|----------|---------------|
| `0x143cf00f0` | 3591 | 1 / 25 | 1 | `utility` | **Utility AI** (behavior scoring). |
| `0x143a8dda0` / `0x141c0a4c0` | 199 / 328 | — | 1 | `navmeshes`, `navmeshes_manifest%i` | **Navmesh pathfinding** + manifest. |
| `0x1409e42c0` / `0x141f69d80` | 201 / 77 | — | 1 | `updatethreat`, `updatethreatalphaonly` | **Threat assessment** update. |
| `0x145b1f820` | 117 | 2 / 4 | 1 | `general.hud.threatring` | AI→UI threat-ring binding. |

### vehicles (38 fns)
Heavy render integration (glass, livery, decals) + engine/damage states + streamed vehicle audio. Handling/
physics lives in the physics area (friction/inertia).

| Address | size | deg (in/out) | score | evidence | Inferred role |
|---------|-----:|--------------|------:|----------|---------------|
| `0x1432b5e50` | 16330 | 2 / 32 | 5 | `standard_vehicle_glass_crack`, `alphatransmission*` | **Vehicle glass/transparency render** (large). |
| `0x140cc69e0` | 1931 | 2 / 11 | 10 | `vehicleglass_backface_draw` | Vehicle-glass draw passes. |
| `0x1458fd140` | 409 | 2 / 8 | 4 | `engine_1_fire`…`engine_4_fire` | **Engine damage/fire states**. |
| `0x1420f7550` | 342 | 1 / 5 | 4 | `stream_vehicle_%d`, `stream_vehicle_aircraft_%d` | Streamed vehicle audio. |

### weapons (14 fns)
State flags + ammo management + melee/projectile; render integration via the draw-pass registry.

| Address | size | deg (in/out) | score | evidence | Inferred role |
|---------|-----:|--------------|------:|----------|---------------|
| `0x145aa1420` | 3938 | 1 / 9 | 4 | `aggrsammoleft`, `vicammotype` | **Ammo management** (counts/types). Also spans world_streaming (hostile types). |
| `0x141f69f10` | 1047 | 1 / 5 | 4 | `sfisoutofammo`, `sfisweaponreloading`, `sfisweaponready` | **Weapon state flags**. |
| `0x142635a40` | 3113 | 1 / 6 | 2 | `ammothrowamt`, `wpnmelee` | Melee/projectile handling. |
| `0x141d90340` | 159 | 1 / 5 | 2 | `weaponrequests` | Weapon request queue. |

### world_streaming (32 fns)
Chunk/region/cell-based open-world LOD with a chunklist-driven loader and region codes. This is the pop-in
system that decides what geometry/assets are resident — directly relevant to the memory working-set pressure.

| Address | size | deg (in/out) | score | evidence | Inferred role |
|---------|-----:|--------------|------:|----------|---------------|
| `0x1441db790` | 3028 | 4 / 44 | 1 | `chunked` | **Streaming chunk manager** (high degree). |
| `0x1410f2eb0` | 2205 | 2 / 20 | 1 | `%s%s/config/chunklist.txt` | **Chunklist loader** (config-driven). |
| `0x143dc6270` | 960 | 2 / 16 | 2 | `secsuntilexpiration`, `region` | Region/tile lifetime authority (see cross-cutting). |
| `0x143dc4780` | 3259 | 1 / 19 | 1 | `regioncode` | **Region code** manager. |
| `0x1447d1140` | 323 | 1 / 5 | 2 | `cellsizex:`, `cellsizey:` | Cell-size config (grid resolution). |

## Priority-area top functions (cross-reference)

Full analysis lives in the linked docs; these are just the top-ranked entries for a single-glance view.

- **rendering** → [rendering.md](rendering.md): RT-BVH builders `0x142490110`/`0x140fe4e50`, draw-pass registry `0x14374f390`.
- **memory (XMem/UMA)** → [memory-xmem.md](memory-xmem.md): UMA setup `0x141e1cf60` (`D3D12ConfigureVirtualMemoryX`), per-resource hub `0x14193de10`, telemetry `0x1455fde00`.
- **fps / pacing** → [fps-pacing.md](fps-pacing.md): frame bracket `0x145e57da0`/`0x141bce860` (enter/update/**userpresent**/exit).
- **audio** → [audio.md](audio.md): sound-type dispatch `0x141e77c40`, loudness hub `0x142a94cb0`, capability mega-fn `0x145e9d2a0`.
- **cutscene ("movie")** → [cutscene.md](cutscene.md): movie resource loader with "faux" fallback `0x14189e980` (likely explains audio-without-video on the port).

## Method + confidence

Same scanner as the priority docs, extended to 13 areas (`tools/focus_scan.py`, path-agnostic; run
`python3 focus_scan.py [CORPUS_DIR] [OUT_DIR]`). Output `focus_all.tsv` (all 364k rows × 13 scores) stays
**local only** per the DMCA guardrail — only this distilled map is published.

- **Observed** — address, size, degree, and the literal/API token that fired (read directly from a function).
- **Inferred** — role assigned from anchor + call context; not independently confirmed.
- **Known noise** — short keyword substrings over-match (e.g. physics "collision" matching an ed25519 crypto
  string; fps "tick" matching "ticket"). Rows with a single weak hit and no strong API anchor are low-confidence.
