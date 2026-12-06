# Rendering — focus analysis

The renderer is organized around a **string-named feature registry**: render passes, effects and
sub-systems are looked up by name through one function (`FUN_141adcc20("<name>")`, observed). Grepping the
whole corpus for that call yields **146 distinct registered features** — effectively the renderer's table of
contents. Grouped below (observed names; grouping inferred from naming).

## The 146 registered render features, grouped

- **Water (20)** — `water`, `water_bucket`, `water_pool`, `water_shading`, `water_shading_surface_detail`,
  `water_micro_geom`(+`_renderer`,`_distance_texture`), `water_tessellation_surface_primitives`,
  `water_combined_reflections`, `water_interaction_foam`, `water_hierarchical_transmittance_occluders`,
  `water_compressed_simulation_rendertarget`, `water_river_flow_tile_cache`, `water_underwater_mask`(+`_mesh_helper`),
  `water_vehicle_related`, `water_clip_fx`, `waterTex`, `OceanWaveSim`
- **Lighting — tiled/clustered + deferred (15)** — `tiled_lighting`( `_standard`,`_wetness`,`_underwater`,`_global_glints`),
  `deferred_lighting`, `deferred_tiled`, `deferred_volume`, `deferred_cube`, `deferred_mirror`,
  `deferred_studio_shot`, `deferred_to_gbuffer_fill`, `indirect_diffuse_lighting`, `indirect_light_probes`, `lod_lights`
- **Ray tracing / stochastic rendering (4)** — `sr_tracing`, `sr_denoising`, `rtdirectionalshadows`, `bvh_skinning`( `_smh`)
- **Shadows (5)** — `cascadeshadows_classify`/`_processing`/`_rendering`, `shadowmask`, `depth_pyramid`
- **TAA / upscaling / VRS (7)** — `TemporalAA`, `taa_utilities`, `VRSImage`, **`FSRCreateMasks`** (AMD FSR),
  `Mosaic`, `BilateralGrid` (denoise), `BlurredEdges`
- **Terrain virtual texturing (3)** — `terrain_geometry`, `terrain_indirection_texture`, `terrain_virtual_texture`
- **Sky / atmosphere (6)** — `sky_system`, `sky_scattering`, `sky_dome`, `scattering_transmittance_system`, `HeatHaze`, `Coronas`, `lens_flares`
- **Post FX (10)** — `postfx`( `_aces`,`_footage`,`_lut`,`_splines`), `Bloom`, `LocalExposure`, `avgLuminanceCompute`, `prefilter_env_map`, `ambient_map`
- **GPU particles / VFX (17)** — `GpuParticleEmit`/`Update`/`Sort`/`Collision`, `vfx_decal_standard_new`,
  `vfx_lightningStrike`, `vfx_proj_decal_hit_detection`/`_trail`/`_vbuffer`, `vfx_trail`, `vfx_triangleClip`,
  `vfx_vegetation`, `vfx_volumeNodensity`, `firevbuffer`( `_emissive`), `fireVolumes`, `FoamTrails`
- **GPU-driven culling (6)** — `meshlet_culling`, `InstanceCulling`, `visibility_buffer`, `EntityCoarseVoxelization`, `shader_binning_utils`, `compute_graph_ops`, `instance_rotation_fixup`
- **Skinning / characters (9)** — `ped_skinning_cs`, `ped_skin_processing`, `ped_standard_head_cs`, `hair_resolve`, `subsurfacescatter`, `smh_accessory`, `smh_modify`, `rope_standard`, `cable`, `vehicle_deform`
- **Vehicles (2)** — `standard_vehicle_2lyr_compute`, `standard_vehicle_glass_crack`
- **UI / minimap / radar (7)** — `uimap`, `uiMap`, `minimap`( `_hd_buildings`,`_interior`), `radar`, `ColorPicker`, `qr_code`
- **Trails / modes (10)** — `ScreenTrail`, `PlaneTrails`, `TrailIntersect`, `FocusModeTrail`, `deadEyeTargets`, `ContourMode`, `FreezeFrame`, `TelescopicSight`, `DistantObjects`, `EntityMask`
- **Misc (rest)** — `decoration`( `_blend`), `billboard_nobump`, `AnimImgFilter`, **`bink_script_utils`** (Bink video), `height_buffer_offset`, `TurbulentDisplace`, `WindNew`, `weathering`, `weatherparticle`, `puddleDetectCS`, `standard_rdp_base`, `standard_emissive_lightmap`( `_v2`), `alphaResolve`, `im`

### PC-relevant signals (observed)
- **`FSRCreateMasks`** — the engine ships AMD FSR upscaling masks; a native PC upscaling path already exists in-engine.
- **`bink_script_utils`** — cutscenes use the Bink codec (see [cutscene.md](cutscene.md)).
- **`deadEyeTargets`** — "Dead Eye" is a Red Dead mechanic → shared R* engine code across titles.
- **Terrain virtual texturing + `visibility_buffer`/HBC culling** — both are large memory-bandwidth savers and the two systems most entangled with the UMA→discrete problem.

## Key hub functions (observed)

| Address | size | deg (in/out) | What it does |
|---------|-----:|--------------|--------------|
| `0x142478440` | 4674 | 2 / 36 | **Renderer bootstrap**: creates the D3D12 device (`D3D12XboxCreateDevice`), references `XboxBvhBuilder`, reserves XMem arena. Highest out-degree in the render set — wires up nearly everything. |
| `0x145523fd0` | 648 | **6** / 2 | **Mesh-type dispatcher**: maps a mesh id → `skinned`/`preskinned`/`meshlets`/`skinnedmeshlets`/`tessellated`/… render path. In-degree 6 = the hub that routes geometry into the GPU-driven meshlet pipeline. |
| `0x140cbd110` | 399 | 1 / 7 | **Tiled/deferred lighting init**: registers `deferred_lighting`, `deferred_volume`, `tiled_lighting`( `_standard`) via the feature registry. |
| `0x14374f390` | 6421 | 1 / 17 | **Render-target / pass registry**: builds the named G-buffer + aux target list (`unlit`, `shadtexture_ld`, `trailmapSurface`, `trailmapDeformData`, …) each suffixed `_draw`. Largest function in the render set. |
| `0x142490110` / `0x140fe4e50` | 1993 | 1–2 / 6 | **RT acceleration-structure (BVH) build** via `ID3D12GraphicsCommandList6` + `D3D12Xbox…BUILD_RAYTRACING_ACCELERATION_STRUCTURE_BATCHED`. |
| `0x142490a20` / `0x140ea6c60` | 689 | 1–2 / 5 | RT AS build via `ID3D12GraphicsCommandList8` + `…_STRUCTURE_DESC`. |
| `0x140cc1f50` | 1356 | 1 / 17 | **Cascade shadow maps** (`cascadeshadows_rendering`, `shadtexture_wdcascade`). |
| `0x1415eaf50` | 1259 | 1 / 5 | Screen-space shadow config (`screenshadow%s.raylength/samples min/max`). |

### The full render-pass / material inventory (`0x14374f390`, observed)

`0x14374f390` registers **97 named passes/materials** through the feature registry (`FUN_141adcc20`).
Categorized, this is the definitive list of what the renderer draws:

- **Deferred G-buffer core:** `deferred`, `deferred2gbuff{,2pass}`, `deferredalphaclip{,accumulation,tint}`, `deferredmirror{,alphaclip,decal,…}`, `deferredpacked`, `deferreduvspace`, `deferredcustom`
- **Alpha / transparency pre-passes:** `alphaPrepass*` and `alphaTransmission*` (each × decal / spatter / liquid-mask / vehicleglass-backface / vehicleLodGlass)
- **GPU-driven visibility / culling** *(FPS-relevant)*: `visibilitydepth{,alphaclip}`, `visibilityms{,alphaclip}`, `vxsvisibility`, `portal_prepass_stencil_culling`, plus `posonly` / `depthonly` — the HBC/visibility-buffer + stencil-cull front end that decides what gets lit.
- **Reflections / water:** `reflectiongbuffer*`, `reflectionparaboloid`, `waterreflection{,alphaclip,tint}`, `resolve_mirror_reprojection`, `resolve_portal_reflection`
- **Imposters / LOD:** `imposter{,nodiscard,shadow}`, `octaslod{,rez,wind,windrez}` (octree LOD), `vehicleFarAway*`
- **Vehicle material matrix** *(combinatorial → VRAM/bandwidth)*: `vehicleLiveryOn/Off × DetailMapsOn/Off × NoDeformation` (12+ variants) + `vehiclevariation*`, `propvehicle*`, `vehicleglass_backface`, `vehicleinteriordepthbounds`
- **Deep surface / grass / trails:** `deepsurface*_uav`, `trailmapSurface`, `trailmapDeformData`, `trailmapProp{Grass,DeepSurface}Flatten`
- **World-dynamic cascade shadows:** `shadtexture_wdcascade`, `fading_wdcascade`, `topdown_wdcascade`, `wdcascade`
- **Masks / misc:** `entitymask{,2}`, `blurmask`, `windshieldwipermask`, `puddledetect`, `FPWeaponRedDot{,MotionBlurMask}`, `unlit`, `glow`, `cube`

**Port implication (inferred):** the culling front end (`visibility*` + `portal_prepass_stencil_culling`) is where draw-call reduction happens on a discrete GPU — if leonida's emulation of those visibility passes is slow or falls back to CPU culling, that directly caps FPS. The 12+ vehicle-material variants and multi-pass G-buffer are the main VRAM/bandwidth multipliers.

## Deep-reads: draw-pass binding, GPU culling front-end, per-ped lighting, water sim

Five more hubs read in full this pass. All are one-shot **registration/initialization** functions (they build named
tables at startup), which makes them a clean map of the renderer's structure — and several expose concrete PC-port levers.

### Draw-pass binding: materials bind to passes by name

The renderer resolves every draw pass through one name→id function (`FUN_1415f2230("<name>")`). Two hubs show how that
table is populated:

- **`0x1415e2a60`** (size 1516, out 24) — **transparency/decal pass initializer**. Mode-dispatch on a param; the init
  mode builds a 128-object pool and registers the *base* alpha passes that every transparent material binds to:
  `draw`, `alphaTransmission_draw`, `alphaTransmissionSpatter_draw`, `alphaPrepass_draw`, `alphaPrepassSpatter_draw`,
  `decal_draw`, `alphaTransmissiondecal_draw`, `alphaTransmissionSpatterdecal_draw`, `alphaPrepassdecal_draw`,
  `alphaPrepassSpatterdecal_draw` — then ~25 hashed resource registrations. This is the "generic" side of each
  material's pass pair.
- **`0x1457097e0`** (size 2334) — **fire material's pass-binding table**. For the fire family it registers the *variant*
  side of ~12 pairs, storing {generic, fire} id pairs: `draw`/`fire_draw`, `alphaOit_draw`/`alphaOit_fire_draw`,
  `alphaTransmission_draw`/`alphaTransmissionfire_draw`, `alphaPrepass*_draw`/`alphaPrepass*fire_draw`,
  `vehicleglass_backface_draw`/`fire_vehicleglass_backface_draw` (+ its transmission/prepass variants),
  `ld_draw`/`ldfire_draw`, `shadtexture_ld_draw`/`shadtexture_ldfire_draw`, `wdcascade_draw`/`wdcascadefire_draw`.

**Port implication (inferred):** this is the combinatorial **material × pass matrix** made concrete. Each material family
(fire, vehicle livery, …) instantiates a full set of alpha/OIT/transmission/prepass/decal/shadow variants. On a discrete
GPU that multiplies draw calls and per-pass state changes; a PC port can collapse unused variants (e.g. drop the `alphaOit`/
spatter paths it doesn't need) to cut draw-call overhead.

### GPU-driven culling front-end (`0x145c3bf70`)

**Entity-batch meshlet allocator** (size 711). Allocates the buffers the HBC/meshlet culler writes into: an "Entity batch
meshlet alloced" buffer plus a **256 KB (`0x40000`)** "Entity batch culled meshlets" buffer, in **two pools**
(double-buffered). Logs both names via the engine logger. This is where the GPU culler emits its visible-meshlet list
before the draw pass.

**Port implication (inferred):** these are XMem-backed GPU buffers. On a discrete GPU under leonida, every one of these
culling buffers that gets staged/copied per frame is pure emulation bandwidth — a direct FPS cost with no game-side patch
available (the game just allocates; leonida moves the bytes).

### Per-ped / FPS volumetric lighting (`0x1415efd90`)

**Per-character light initializer** (size 3983, out 12). Registers `pedlight`, `pedLight.volumeColor`, `pedFpsLight`,
`pedFpsLight.volumeColor` and reads ~40 hashed lighting parameters. "volumeColor" = volumetric light color;
`pedFpsLight` is the light attached to the player/first-person character.

**Port implication (inferred):** per-ped lights feed the tiled/clustered deferred-lighting pass — more live lights = more
per-tile shader work. Capping the number of simultaneous per-ped lights (or disabling volumetric color) is a concrete
lighting-cost lever for hitting frame budget on discrete hardware.

### DeepOcean water simulation (`0x141e49230`)

**Water sim + keyframe-variation setup** (size 2310, out 22). Builds the water shader-variant table using the pattern
`%s_Variation%d_KeyFrame%d_Sim%d` (observed with `DeepOcean`: `DeepOcean_Variation0_KeyFrame0_Sim0..2`, then
`Variation1…`) and sets up **256×256** simulation grids. Ties rendering (water), animation (keyframes) and FPS (sim cost).

**Port implication (inferred):** the water sim is a per-frame compute/texture-update cost; its grid resolution and the
number of active Variation/KeyFrame/Sim variants are tunable quality knobs for a PC port.

## Deep-reads: terrain virtual texturing, HUD texture binding, FreezeFrame mode

Three more render-feature initializers read in full. All are one-shot **registry/init** functions that build a named
sub-system at startup — together they pin down the biggest memory-bandwidth saver (virtual texturing) and the UI/HUD
resource path.

### Terrain virtual-texturing init (`0x1432860d0`)

**Terrain VT pool/page setup** (size 850, out 14). Resolves the `terrain_virtual_texture` feature through the registry
(`FUN_141adcc20("terrain_virtual_texture", 0)`) into a global handle, registers ~9 hashed resource/property names,
then allocates a GPU resource and checks its format against a capability bitmask (a DXGI-format support test), and
clears a **2 KB (`0x800`)** control block. This is the front end of the terrain virtual-texturing sub-system — the
page/pool machinery that keeps only resident terrain pages in VRAM.

**Port implication (inferred):** virtual texturing is one of the two systems most entangled with the UMA→discrete
problem (see [memory-xmem.md](memory-xmem.md)). On Xbox, VT pages live in the shared pool and the GPU reads them in
place; on a discrete GPU under leonida, every page fault / residency change is a host↔VRAM copy. The 2 KB control block
and the format-capability check are the game-side surface — but the per-frame page-churn cost lives in leonida's XMem
emulation, not here. A PC port wins by pinning hot terrain pages and reducing churn, which is a leonida-side policy
change, not a game patch.

### HUD / UI texture parameter binding (`0x145809fe0`)

**HUD texture initializer** (size 869). Binds ~10 named texture resources to a struct by resolving each through the
name→id path (`FUN_14047e780` + `FUN_14047e790(handle, &out, <hash>)`) and storing them at fixed offsets
(`+0x180…+0x1a0`), then reads a float engine setting and scales it by a global. This is the HUD's texture-parameter
table — the set of UI textures (minimap, radar, overlays) bound for the frame.

**Port implication (inferred):** low FPS leverage on its own (UI is cheap), but it confirms the UI/HUD reuses the same
name→id resource registry as the 3D renderer — so a single patch point can enumerate every named texture in the game.

### FreezeFrame mode init (`0x141d17140`)

**FreezeFrame feature initializer** (size 695, out 12). Resolves `FreezeFrame` through the registry and stores the
handle at `param_1+0x118`, plus a small XOR/rolling-decryption loop over a 0x15-byte name blob. "FreezeFrame" is one of
the registered render *modes* (listed with `ScreenTrail`, `TelescopicSight`, etc.) — a frame-capture/slow-mo style
effect, **not** a frame-pacing function (the scanner's fps tag is a string match on "freezeframe").

**Port implication (inferred):** negligible FPS cost; documented so the mode list stays complete and it isn't re-read.

## Deep-reads: VFX transmission table, weapon-sight init + scanner-tag corrections

### The 436-out-call mega-function resolved (`0x145c7cbf0`)

The single largest function in the binary (size **23,286**, out-degree **436**) is a **one-shot
dispatch-table builder for the VFX transmission (old) sub-system** — not a per-frame hot path. Evidence:
- `void FUN_145c7cbf0(void)` — no parameters, void return; it writes a large block of globals
  (`_DAT_14999f1*`…`_DAT_14999f5*`) at entry → classic startup table init.
- Its only string literal is **`"VFX_TRANSMISSION_OLD"`** — the sub-system it builds (the scanner's
  "vehicles1" tag was a mis-attribution).
- The dominant callees are `FUN_144083f70` + `FUN_144083f30`, each called **245× in pairs** — a ~245-entry
  table where every slot is filled with a {handler, handler} function-pointer pair (e.g.
  `_DAT_…488 = FUN_144083f70; _DAT_…498 = FUN_144083f30`).
- The remaining ~200 distinct callees are each called **once** — per-entry sub-initializers at the tail.

**Port implication (inferred):** the "436 out-degree" is table *breadth* (number of VFX transmission cases
registered), not per-frame call volume. It runs once at startup, so it has negligible FPS cost. Documented to
close out the highest-degree node in the binary and correct its subsystem tag.

### FPWeaponRedDot sight initializer (`0x1432b5c40`)

**First-person weapon red-dot / iron-sight init** (size 518). Sets up a vtable'd feature struct, then binds two
draw passes through the name→id resolver: `"FPWeaponRedDot" + "_draw"` → `FUN_1415f2230("FPWeaponRedDot_draw")`
and `"FPWeaponRedDotMotionBlurMask" + "_draw"`, storing both ids in globals. These are the two weapon-sight passes
listed in the render-pass inventory.

**Port implication (inferred):** a small overlay pass (cheap on its own), but it confirms weapon sights reuse the
same name→id pass registry — one more consumer of the material×pass matrix.

### Scanner-tag corrections (two keyword false positives resolved)

Two high-signal functions were mis-attributed by the substring scanner; both are now characterized so they aren't
re-investigated under the wrong subsystem:
- **`0x144d28900`** — tagged "clrdsp" (audio+ui) but is a **keyboard keymap / action-table builder**: it fills a
  struct with function pointers + key-name strings (`"Begin"`, `"Break"`, `"ClrDsp"`, `"Delete"`, `"F1"`, `"F10"`…).
  "ClrDsp" is a *key action name*, not an audio DSP. → input/UI, not audio.
- **`0x141d1bbf0`** — tagged "frame/muzzle" (fps) but is a **weapon attachment / part-name validator**: it walks
  weapon-part slots (`"Frame"`, `"Frame2"`, `"Muzzle"`, `"Accs"`, `"Barrel"`, `"Stock"`, `"Sight"`, `"Trigger"`,
  `"Under"`, `"Size"`), dedup-checks each against an id array, and validates the name via a lookup. "Frame" is a
  *weapon frame part*, not a render frame. → weapon-modding game logic, not FPS.

## Architecture summary (inferred)

A modern GPU-driven deferred renderer: **HBC/meshlet culling** produces a visibility buffer →
**tiled/clustered deferred lighting** fills the G-buffer → **cascade shadows + RT (BVH, `sr_tracing`)** for
direct/indirect light → **TAA/VRS/FSR** temporal + upscaling → **post FX** (ACES, bloom, local exposure).
Water and terrain are heavy specialized sub-systems with their own simulation + virtual texturing. The whole
thing is feature-flagged by name, which makes it both easy to map (this doc) and a clean set of toggles for
a PC port to scale down (disable RT, drop water micro-geom, lower tile counts) to hit frame budget.
