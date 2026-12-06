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

## Architecture summary (inferred)

A modern GPU-driven deferred renderer: **HBC/meshlet culling** produces a visibility buffer →
**tiled/clustered deferred lighting** fills the G-buffer → **cascade shadows + RT (BVH, `sr_tracing`)** for
direct/indirect light → **TAA/VRS/FSR** temporal + upscaling → **post FX** (ACES, bloom, local exposure).
Water and terrain are heavy specialized sub-systems with their own simulation + virtual texturing. The whole
thing is feature-flagged by name, which makes it both easy to map (this doc) and a clean set of toggles for
a PC port to scale down (disable RT, drop water micro-geom, lower tile counts) to hit frame budget.
