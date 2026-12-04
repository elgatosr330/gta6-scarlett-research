# GTA VI (Scarlett) — Rendering Pipeline Architecture

**Source:** String/symbol analysis of `game_scarlett_master.exe` (120 MB PE, image base 0x140000000)
**Method:** `strings` + import table analysis + C++ mangled name demangling
**Status:** Complete architectural overview; function-level decompilation in progress

---

## 1. Frame Structure (HAL API)

The game uses a Hardware Abstraction Layer with 17 named entry points:

```
HAL::BeginFrame          ← frame start (sync, acquire back buffer)
HAL::BeginScene         ← scene graph traversal begins
  HAL::PushRenderTarget ← set output RTV/DSV
  HAL::PushBlendMode    ← blend state change
  HAL::PushFilters      ← post-process filter chain
  HAL::PushMask_BeginSubmit ← mask/stencil setup
  HAL::DrawProcessedComplexMeshes ← main geometry pass
  HAL::DrawProcessedPrimitive     ← primitive (non-mesh) drawing
  HAL::DrawableCompare    ← drawable state comparison (merge/cull decision)
  HAL::DrawableMerge      ← combine drawables into batches
  HAL::DrawableCxform     ← culling transform update
  HAL::DrawableCopyback   ← GPU→CPU readback
  HAL::DrawableCopyPixels ← pixel-level copy
  HAL::DrawablePaletteMap ← texture palette remap
  HAL::ClearSolidRectangle← fast clear
  HAL::drawGradientMaskCopyRectangles
  HAL::drawMaskClearRectangles
HAL::beginDisplay       ← present (flip to display)
```

**Key observation:** The HAL is thin — it's a command recorder, not the renderer itself.
The actual D3D12.X calls happen inside leonida (the HLE layer). The game records intent;
leonida translates to GPU commands.

---

## 2. Render Passes (Complete List)

### Depth/Prepass
| Pass Name | Purpose |
|-----------|---------|
| `alphaPrepass` | Depth-only for alpha-tested objects |
| `alphaPrepass_backface` | Backface variant |
| `alphaPrepassdecal` / `_draw` | Decal depth prepass |
| `alphaPrepassfire` / `_draw` | Fire particle prepass |
| `alphaPrepassSpatter` / `_draw` | Spatter/decal prepass |
| `alphaPrepass_vehicleglass_backface` | Vehicle glass specific |
| `alphaPrepass_vehicleLodGlass` | LOD-specific glass |
| `depth_draw` | Main opaque depth |
| `depthonly_draw` | Depth-only pass (shadow maps?) |

### Deferred Lighting (G-Buffer)
| Pass Name | Purpose |
|-----------|---------|
| `deferred_draw` | Standard deferred lighting |
| `deferred2gbuff_draw` | **2GB G-buffer** (unified memory optimization!) |
| `deferred2gbuff2pass_draw` | 2GB G-buffer, 2-pass split |
| `deferred2gbufffire_draw` | Fire variant of 2GB buffer |
| `deferredpacked_draw` | Packed G-buffer format |
| `deferreduvspace_draw` | UV-space deferred (screen-space effects) |
| `deferredalphaclipfire_draw` | Alpha-clipped fire in deferred |
| `deferredcustom_draw` | Custom/material-specific deferred |

> **CRITICAL:** The `2gbuff` passes are the unified memory optimization. On Xbox, a 2 GB
> G-buffer fits trivially in unified memory. On discrete GPU PCs, this either:
> (a) exceeds VRAM → forced to system RAM → catastrophic bandwidth penalty, or
> (b) leonida's shadow-tracking layer intercepts every write → CPU bottleneck.
> **This is likely the #1 performance killer for PC porting.**

### Transparency
| Pass Name | Purpose |
|-----------|---------|
| `alphaOit_draw` | Order-Independent Transparency |
| `alphaOit_fire_draw` | Fire OIT variant |
| `alphaResolve` | Resolve OIT accumulation buffer |
| `alphaTransmission_draw` | Refraction/transmission |
| `alphaTransmissionSpatter_draw` | Spatter transmission |
| `alphaTransmission_vehicleglass_backface_draw` | Glass transmission |

### Specialized Passes
| Pass Name | Purpose |
|-----------|---------|
| `water_draw` | Water surface |
| `fire_backface_draw` | Fire backfaces |
| `unlit_draw` | Unlit/emissive geometry |
| `tess_draw` | Tessellated geometry |
| `octaslod_draw` (+ fire/rez/wind variants) | **Octree LOD system** (8 variants!) |
| `shadtexture_ld_draw` | Shadow texture (local/detail) |
| `shadtexture_wdcascade_draw` | World cascade shadow texture |
| `deepsurface_uav_draw` | Deep surface compute (UAV) |
| `deepsurface_grassflatten_uav_draw` | Grass flattening |
| `deepsurface_pxm_uav_draw` | Pixel-level deep surface |
| `vfxvbuffer_draw` / `_alphaclip` | VFX vertex buffer rendering |
| `standard_vehicle_2lyr_compute` | Vehicle 2-layer compute |
| `avgLuminanceCompute` | HDR average luminance (tone mapping) |
| `cascadeshadows_rendering` | Cascade shadow maps |

---

## 3. GPU-Driven Rendering Pipeline

The game uses a **fully GPU-driven** architecture:

### Indirect Draw/Dispatch
- `DrawIndexedIndirectArgs` — indirect draw calls (GPU decides what to draw)
- `DrawIndirectArgs` — non-indexed indirect draws
- `DispatchIndirectArgs` — indirect compute dispatches

### Meshlet System (4 Variants)
| Type | Description |
|------|-------------|
| `preskinnedmeshlets` | Pre-skinned (baked animation) meshlets |
| `skinnedrigidmeshlets` | Skinned + rigid body meshlets |
| `preskinnedtessellatedmeshlets` | Pre-skinned + tessellation |
| `skinnedtessellatedrigidmeshlets` | Full: skinned + tessellated + rigid |

### GPU Culling
- `meshlet_culling` — per-meshlet visibility test on GPU
- `InstanceCulling` — per-instance culling (frustum/occlusion)
- `Entity batch culled meshlets` / `Entity batch meshlet alloced` — runtime stats

### Bucketed Rendering
- `engineSettings_NumBuckets` — render buckets (material/state groups)
- `engineSettings_NumRequestedSettingsPerBucket` — settings per bucket
- `water_bucket`, `GRASS_INSTANCE_LIST` — specialized buckets

**Pipeline flow:**
```
CPU: Submit draw list → GPU: Cull meshlets → GPU: Sort/bucket → 
GPU: Indirect draw per bucket → GPU: Compute passes between draws
```

---

## 4. Compute Graph System

Structured compute (not ad-hoc dispatches):

| Component | Purpose |
|-----------|---------|
| `compute_graph_ops` | Operation storage (DAG nodes) |
| `ComputeGraphStore` | Graph structure (edges, dependencies) |
| `ComputeGraphConstantsStore` | Per-node constant buffers |
| `ComputeSchemeStore` | Compute scheme definitions (kernel + params) |

This is a **data-driven compute DAG** — the game defines compute passes as data,
and a generic executor runs them. This means:
- Adding/removing compute passes doesn't require code changes
- The graph can be reconfigured at runtime (quality settings)
- **For PC optimization:** we can potentially prune/simplify the graph

---

## 5. Ray Tracing / BVH System

| Component | Purpose |
|-----------|---------|
| `XboxBvhBuilder::BuildRaytracingAccelerationStructureBatched2X` | Batched BVH construction |
| `XboxBvhBuilder::GetRaytracingAccelerationStructurePrebuildInfo` | Pre-build sizing |
| `D3D12XBOX_XDXR_STREAM_DESC` | **Streaming BVH** (dynamic world) |
| `BvhDrawableStore` | Drawable storage for RT |
| `BvhDwdStore` / `BvhFragmentStore` | Displacement/fragment data |

The BVH is **streamed** — it's not built once at load time. World chunks update the BVH
as they stream in/out. This is critical for an open world.

---

## 6. Indirect Lighting / GI

- `indirect_diffuse_lighting` — diffuse GI pass
- `indirect_light_probes` — light probe system (position-based sampling)
- `terrain_indirection_texture` — terrain uses texture-based indirection (GPU lookup)

---

## 7. World Streaming & Level Data

| Asset | Size | Purpose |
|-------|------|---------|
| `levels.rpf` | **76 GB** | World geometry, textures, data |
| `audio.rpf` | 28.5 GB | Audio assets |
| `movies.rpf` | 8.8 GB | Cutscene video (Bink) |
| `navmeshes.rpf` | 6.7 GB | Navigation meshes |
| `anim.rpf` | 4.4 GB | Animation data |

- `common:/data/levels/americas/fallback_heightmap.dat` — heightmap fallback
- `cellSizeX/Y` — spatial partitioning grid
- `deferred_tiled` — tile-based deferred rendering (matches spatial grid)

---

## 8. Video/Cutscene System

- **Bink codec** (Roll20/TechSmith): `BinkDoFrame`, `BinkDoFrameAsyncMulti`, 
  `BinkGetFrameBuffersInfo`, `BinkRegisterFrameBuffers`
- `hasStreamingVideo`, `hasStreamingAudio` — capability flags
- Frame buffers are registered with the video decoder for zero-copy GPU access

---

## 9. PC Porting Implications (Unified Memory → Discrete)

### The Core Problem
Xbox Series X|S has **16 GB unified GDDR6** shared between CPU and GPU. GTA VI is
architected around this:

1. **2 GB G-buffers** (`deferred2gbuff`): Trivial in unified memory; on discrete GPU,
   either exceeds VRAM or forces expensive CPU-GPU transfers.

2. **GPU-driven indirect draws**: The GPU reads draw lists from "system memory" (unified).
   On PC, these buffers must be in VRAM → upload bandwidth cost every frame.

3. **Streaming BVH**: World geometry streams into unified memory, GPU reads directly.
   On PC: CPU decodes → uploads to VRAM → GPU builds BVH → triple the bandwidth.

4. **Compute graph constants**: `ComputeGraphConstantsStore` likely lives in unified memory,
   updated by CPU each frame. On PC: constant buffer upload overhead.

5. **Meshlet culling data**: GPU reads culling results from unified memory. On PC:
   readback → CPU process → re-upload pipeline.

### Optimization Targets (Ranked by Impact)

| # | Target | Current Cost | Optimization | Expected Gain |
|---|--------|-------------|--------------|---------------|
| 1 | `deferred2gbuff` passes | 2 GB G-buffer in VRAM or RAM | Reduce to 512 MB tiled G-buffer; use leonida's card windows | **Huge** — eliminates the largest single memory pressure |
| 2 | GPU culling readback | Per-frame GPU→CPU→GPU round trip | Keep culling results in VRAM (fence-based sync) | **Large** — saves 1-2 ms/frame |
| 3 | BVH streaming upload | CPU decode + full upload per chunk | Compressed upload; incremental BVH update | **Medium-Large** |
| 4 | Compute graph constants | Per-frame constant buffer upload | Persistent mapped buffer; dirty-page tracking only | **Medium** |
| 5 | Indirect draw args | Upload draw lists each frame | Persistent VRAM buffer; GPU updates in-place | **Medium** |
| 6 | Meshlet data (4 types) | Large vertex/index buffers | Ensure they stay resident; avoid re-upload | **Small-Medium** |

### Leonida-Specific Levers

From our XMem decompilation + leonida source reading:

1. **Protect-based policy** (see `03-leonida-implementation-plan.md`): Skip write-tracking
   for CPU-only regions (the 8 GB master pools). This alone should reduce the shadow-compare
   cost significantly.

2. **Card windows**: Leonida's "card window" mechanism (2048 MB windows into VRAM) is the
   right abstraction for the 2GB G-buffer problem. Need to ensure the G-buffer fits within
   a single card window to avoid thrashing.

3. **Write-combined regions**: The `protect & 0x400` (WC) flag already tells leonida which
   regions are bulk-written. Ensure all GPU upload paths use WC for maximum throughput.

4. **Port #8 (PUBLISH_ASKED)**: Already enabled in v10 launch. Allows the kernel to ask
   publish their clean blocks — reduces unnecessary re-uploads.

---

## 10. What We Need from Decompilation

To implement the optimizations above, we need function-level understanding of:

| Target Function | Why | Status |
|----------------|-----|--------|
| `HAL::BeginFrame` caller | Frame pacing, sync points | Ghidra v2 running |
| `HAL::DrawProcessedComplexMeshes` caller | Main draw submission path | Ghidra v2 running |
| Compute graph executor | How compute passes are scheduled | Ghidra v2 running |
| BVH builder wrapper | Streaming update logic | Ghidra v2 running |
| G-buffer allocation/init | Where the 2GB buffer is created | String ref found, need fn |
| Indirect args updater | Per-frame draw list upload | Ghidra v2 running |
| Meshlet culling shader entry | GPU cull → readback path | Need shader decomp |

---

## 11. C++ Class Hierarchy (from Mangled Names)

Key classes identified from mangled symbols:

```
XboxBvhBuilder
  ├── BuildRaytracingAccelerationStructureBatched2X(ID3D12GraphicsCommandList*, uint, const D3D12XBOX_BUILD_RAYTRACING_ACCELERATION_STRUCTURE_BATCHED_DESC2*)
  └── GetRaytracingAccelerationStructurePrebuildInfo(const D3D12_BUILD_RAYTRACING_ACCELERATION_STRUCTURE_INPUTS*, const D3D12XBOX_XDXR_STREAM_DESC*, D3D12_RAYTRACING_ACCELERATION_STRUCTURE_PREBUILD_INFO*)

BvhDrawableStore
BvhDwdStore  
BvhFragmentStore

ComputeGraphStore
ComputeGraphConstantsStore
ComputeSchemeStore

HAL (static methods)
```

Xbox Live / Services classes (not render-relevant but confirm platform):
```
services::xbox::AchievementsManager
services::xbox::MultiplayerManager  
services::xbox::PresenceService
services::xbox::ProfileService
services::xbox::TitleStorageService
... (standard Xbox Live SDK)
```

---

## 12. Engine Settings (Tunable Parameters)

Strings reveal these engine settings exist (likely in a config or hardcoded):

- `engineSettings_MaxNumIrLoadRequests` — IR (intermediate representation?) load limit
- `engineSettings_NumBuckets` — render bucket count
- `engineSettings_NumRequestedSettingsPerBucket` — per-bucket settings
- `engineSettings_NumReservedBuckets` — reserved buckets
- `engineSettings_NumSoundsPerBucket` — audio bucketing
- `driverSettings_RpfConfig` / `driverSettings_RpfDirectory` — RPF archive config
- `backBufferCount` — swap chain length

These are potential tuning knobs for PC optimization without code changes.
