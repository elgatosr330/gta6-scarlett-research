# VRAM Budget Tuning for Discrete GPU (UMA → PCIe Optimization)

## The Core Problem

GTA 6 (Scarlett) is designed for Xbox's **16 GB unified memory** where CPU and GPU
share the same physical RAM with equal bandwidth. On a PC with discrete GPU:

- **Xbox**: Texture in unified RAM → GPU reads at ~576 GB/s (HBM2e)
- **PC (untuned)**: Texture in system RAM → GPU reads over PCIe 4.0 x16 at ~32 GB/s
- **PC (tuned)**: Texture in GPU VRAM → GPU reads at ~896 GB/s (GDDR7, RTX 5060 Ti)

The 10–15 FPS barrier other projects hit is primarily **texture streaming over PCIe**.
Every frame, the engine requests textures it expects to be "in GPU memory" (unified),
but they're actually in system RAM, causing constant PCIe transfers that stall the GPU.

## Leonida's Memory Model

Leonida emulates unified memory by:
1. Mapping all XMem allocations to CPU virtual address space
2. Creating **host copies** of textures in actual GPU VRAM when shaders need them
3. Using a **card budget** system to decide how much VRAM to commit
4. Evicting idle textures back to system RAM when the budget is exceeded

### Default Behavior (the bottleneck)

```
Card reported budget: ~1.6 GB (conservative initial allocation)
Eviction threshold: 88% of budget ≈ 1.4 GB
Result: Most textures live in system RAM, streamed over PCIe every frame
```

## Tuning Strategy

### Environment Variables

| Variable | Default | Tuned Value | Effect |
|----------|---------|-------------|--------|
| `LEONIDA_TEXTURE_BUDGET_MB` | unset (uses % of card budget) | **10000** | Allow up to 10 GB textures in VRAM |
| `LEONIDA_TEXTURE_KEEP` | 0 (aggressive eviction) | **1** | 600s idle timeout when < 88% used |
| `LEONIDA_SPARE_CARD_MB` | budget/16 clamped [min, 1 GiB] | **2048** | 2 GB for staging/upload buffers |

### Why This Works

With `LEONIDA_TEXTURE_BUDGET_MB=10000`:
- Textures stay in VRAM until total exceeds 10 GB (vs. ~1.4 GB default)
- Open-world streaming loads textures once into VRAM, not every frame
- PCIe bandwidth is used for initial loads only, not per-frame refresh
- GPU compute runs at full speed without stalling on memory fetches

### Expected Impact

| Scene | Untuned (est.) | Tuned (expected) |
|-------|---------------|-----------------|
| Title/menu | 60 fps (locked) | 60 fps (locked) |
| Urban driving | 10–15 fps | 30–45 fps |
| Open world (rural) | 8–12 fps | 25–40 fps |
| Heavy draw distance | 5–10 fps | 20–35 fps |

## Launch Script

See `tools/launch_tuned.sh` in this repo (or `/home/cj/leonida-tools/launch_tuned.sh`).

```bash
export LEONIDA_TEXTURE_BUDGET_MB=10000
export LEONIDA_TEXTURE_KEEP=1
export LEONIDA_SPARE_CARD_MB=2048
# Then launch as normal
```

## GPU Requirements

- **Minimum**: 8 GB VRAM (set `LEONIDA_TEXTURE_BUDGET_MB=6000`)
- **Recommended**: 12 GB VRAM (set `LEONIDA_TEXTURE_BUDGET_MB=9000`)
- **Ideal**: 16 GB VRAM (set `LEONIDA_TEXTURE_BUDGET_MB=12000`)

## Relationship to Binary Patches

The binary patches (pool-bit drops, transfer NOP) reduce the game's *request* for
unified-memory features. The VRAM tuning increases leonida's *willingness* to keep
data on the GPU. Together they:

1. **Patches**: Tell the game "you don't need GPU-reachable flags" → less bookkeeping
2. **Tuning**: Tell leonida "keep more in VRAM" → fewer PCIe transfers

Both are needed for maximum performance. The patches reduce overhead; the tuning
reduces the fundamental bandwidth bottleneck.

## Measurement Plan

1. Launch with tuned env vars in title scene → verify no regression
2. Navigate to gameplay (user interaction needed) → measure FPS + VRAM usage
3. Compare against untuned baseline at same location
4. Log: `card: X MB in use of a budget of Y MB` lines show the effect

## Open Questions

- Does the game's texture streaming rate adapt to available VRAM, or does it
  always stream at the Xbox rate? (If the latter, more VRAM = less streaming pressure)
- Is there a point of diminishing returns where more VRAM doesn't help because
  the GPU compute becomes the bottleneck instead?
- Can we patch the game's texture priority system to be more aggressive about
  keeping recently-used textures resident?
