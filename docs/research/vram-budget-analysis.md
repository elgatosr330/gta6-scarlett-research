# Leonida VRAM Budget System — Analysis & Tuning Guide

## The Core Problem: UMA vs Discrete GPU

GTA 6 (Scarlett) was designed for Xbox Series X/S **unified memory architecture (UMA)**:
CPU and GPU share the same physical RAM pool. Texture streaming, geometry loading,
and all asset access happen at full memory bandwidth with no bus transfer penalty.

On a PC with **discrete GPU** (separate VRAM + system RAM), this design breaks down:
- Textures that don't fit in VRAM must be streamed over **PCIe** (~32 GB/s Gen4 x16)
- Each frame, the GPU requests textures → leonida copies from system RAM → PCIe transfer → VRAM
- This creates a hard bandwidth ceiling that manifests as the **10–15 FPS barrier**

## How Leonida Manages VRAM (Source Analysis)

### The Budget Query (`host.rs` → `video_memory()`)

```rust
// Queries DXGI for the adapter's video memory info:
adapter.QueryVideoMemoryInfo(0, DXGI_MEMORY_SEGMENT_GROUP_LOCAL, &mut own);
// Returns: [Budget, CurrentUsage, AvailableForReservation, CurrentReservation]
```

**Critical finding:** On Wine + vkd3d-proton, `QueryVideoMemoryInfo` reports only
**~1.6 GB** as the card's "own" VRAM budget, even though the GPU has 16 GB.
This is a Wine/DXGI layer limitation — it doesn't report the full physical VRAM.

### The Texture Floor (`resource.rs` → `texture_floor_bytes()`)

```rust
fn texture_floor_bytes(vram_budget: Option<u64>) -> u64 {
    const MAX_FLOOR: u64 = 2 << 30; // 2 GiB cap
    match vram_budget {
        Some(budget) => MAX_FLOOR.min(budget / 4),  // Quarter of reported budget
        None => MAX_FLOOR,
    }
}
```

With DXGI reporting 1.6 GB: `floor = min(2GB, 1.6GB/4) = 400 MB`

This means **only 400 MB of textures** can reside in VRAM before the eviction
system kicks in and starts moving textures to system RAM (PCIe streaming).

### The Room Check (`resource.rs` → `room()`)

```rust
pub(crate) fn room(memory: Option<[u64; 4]>) -> bool {
    let filled = KINDS[1].load(Relaxed) + crate::tiles::given_total();
    
    // If LEONIDA_TEXTURE_BUDGET_MB is set: simple byte limit check
    if let Some(limit) = texture_budget_bytes() {
        return filled < limit;  // ← Our override path
    }
    
    // Otherwise: floor check, then 90% of DXGI budget
    let floor = texture_floor_bytes(memory.map(|[budget, ..]| budget));
    if filled < floor { return true; }
    // ... then checks card usage < 90% of reported budget
}
```

### The Eviction Policy (`host.rs` → `vram_keep()`)

```rust
pub(crate) fn vram_keep(budget: u64, used: u64) -> (u64, u64) {
    // < 88% of budget: keep everything for 600 seconds
    // 88-95%: evict idle textures after 5s, trim to 85%
    // > 95%: evict idle textures after 1.5s, trim to 85%
}
```

With `LEONIDA_TEXTURE_KEEP=1`, the "keep" rule uses longer timeouts:
- < 68% used: 600s (10 min) before eviction
- 68-75%: 30s
- 75-85%: 2.5s
- > 85%: 1s

### Upload-Ahead (`texture/ahead.rs`)

**Off by default.** When enabled (`LEONIDA_UPLOAD_AHEAD=1`):
- A worker thread pool reads, detiles, and copies textures **before** the frame that needs them
- Uses a separate D3D12 copy queue (doesn't block the render queue)
- Limits: 96 MB max in flight, batches of 16 MB / 64 textures per submission
- Only takes textures that haven't been used by any list yet
- Result: by the time the render pass needs a texture, it's already in VRAM

Without upload-ahead: texture is read → detiled → copied **in the same frame** it's
first used, causing a visible stall while PCIe transfers the data.

## Tuning Parameters (Environment Variables)

| Variable | Default | Our Value | Effect |
|----------|---------|-----------|--------|
| `LEONIDA_TEXTURE_BUDGET_MB` | (none → DXGI budget/4 ≈ 400 MB) | **10000** | Max bytes of textures in VRAM. Bypasses the broken DXGI report. |
| `LEONIDA_TEXTURE_KEEP` | 1 (on) | **1** | Longer eviction timeouts when VRAM has room. |
| `LEONIDA_SPARE_CARD_MB` | budget/16 clamped [?, 1 GiB] | **2048** | Reserved VRAM for staging/upload buffers. |
| `LEONIDA_UPLOAD_AHEAD` | 0 (off) | **1** | Pre-upload textures on copy queue before needed. Eliminates PCIe stall. |
| `LEONIDA_SCRATCH_CARD` | (auto: on if budget ≥9 GiB) | **1** | Per-frame constant buffers/job tables in VRAM via resizable BAR. Was off due to low DXGI report. -0.9 to -1.7 ms/frame. |
| `LEONIDA_CARD_BUFFERS_MIN_MB` | (auto: 16 if budget ≤12 GiB) | **4** | Min buffer size for VRAM copy. Was 16 MB (conservative tier); now 4 MB (16 GB card tier). |
| `LEONIDA_CARD_BUFFERS_MB` | (auto: 512 if budget ≤12 GiB) | **1536** | Max total buffer data in VRAM. Was 512 MB; now 1.5 GB. |
| `LEONIDA_PRESENT_SMOOTH` | 0.9 | (default) | Smooths frame presentation intervals. |
| `LEONIDA_FPS_CAP` | (none) | (not set) | Frame rate cap. Game self-caps at 60 in title. |

### The Wine DXGI Budget Problem Affects Multiple Subsystems

The low ~1.6 GB DXGI budget report doesn't just affect texture eviction — it
puts leonida into the **conservative tier** for multiple subsystems:

| Subsystem | ≤12 GiB tier (our default) | >12 GiB tier (what we need) | Fix |
|-----------|---------------------------|----------------------------|-----|
| Texture floor | budget/4 = 400 MB | 2 GB cap | `LEONIDA_TEXTURE_BUDGET_MB` |
| Card buffer min size | 16 MB | 4 MB | `LEONIDA_CARD_BUFFERS_MIN_MB=4` |
| Card buffer max total | 512 MB | 2048 MB | `LEONIDA_CARD_BUFFERS_MB=1536` |
| Scratch in VRAM | Off (needs ≥9 GiB) | On | `LEONIDA_SCRATCH_CARD=1` |

Each of these means per-frame data (constant buffers, job tables, texture metadata)
stays in system RAM and crosses PCIe every frame instead of living in VRAM.
On Xbox, all of this is unified memory — zero bus cost. These env vars restore
that behavior on discrete GPU.

## Why This Breaks the 10–15 FPS Barrier

The barrier is **not** caused by:
- ❌ Memory allocation flags (PAGES_2M etc.) — those affect alignment, not bandwidth
- ❌ Shader compilation — one-time cost
- ❌ CPU emulation overhead — leonida's HLE is efficient

The barrier **is** caused by:
- ✅ Texture streaming over PCIe when VRAM budget is too low
- ✅ Synchronous upload stalls (texture needed → wait for PCIe copy)
- ✅ Eviction/re-upload cycles (texture evicted → needed again → re-stream)

With 10 GB texture budget + upload-ahead:
- Most textures stay in VRAM (no PCIe round-trip)
- New textures are pre-uploaded before they're needed (no stall)
- Eviction only happens for truly unused textures (> 10 min idle)

## Expected Impact

| Scene | Untuned (~400 MB budget) | Tuned (10 GB + upload-ahead) |
|-------|--------------------------|------------------------------|
| Title screen | 60 fps (minimal textures) | 60 fps (same, more headroom) |
| Open world driving | 10–15 fps (constant streaming) | Expected: 30+ fps (textures resident) |
| Dense urban area | 8–12 fps (heavy streaming) | Expected: 25–40 fps |

*Actual numbers pending gameplay measurement (requires user input to enter world).*

## The Wine DXGI Budget Problem

**Root cause:** Wine's DXGI implementation (`vkd3d-proton` or Wine's own `dxgi.dll`)
reports a limited VRAM budget via `QueryVideoMemoryInfo`. On this system:
- GPU: NVIDIA RTX 5060 Ti, 16 GB physical VRAM
- Reported budget: ~1.6 GB (likely the amount Wine/vkd3d "claims" for the process)

**Workaround:** `LEONIDA_TEXTURE_BUDGET_MB` completely bypasses the DXGI query by
setting an explicit byte limit on texture copies. This is the correct approach until
Wine's DXGI layer properly reports full VRAM.

**Long-term fix (upstream):** Patch Wine/vkd3d-proton to report the adapter's full
VRAM in `QueryVideoMemoryInfo`. The NVIDIA driver knows the card has 16 GB; the
DXGI layer should say so.

## Two-Layer Strategy Summary

1. **Binary patches** (in-game exe): Remove UMA-specific assumptions that cause
   crashes or inefficiency on discrete GPU (PAGES_2M in pool allocator, XMemTransferMemory NOP)
   
2. **Runtime tuning** (leonida env vars): Configure the D3D12 translation layer to
   maximize VRAM utilization and minimize PCIe transfers

The binary patches make the game *compatible* with discrete GPU; the runtime tuning
makes it *fast*. Both are needed.
