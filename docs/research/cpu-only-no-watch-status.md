# CPU-Only No-Watch Optimization — Status

**Date:** 2026-12-04  
**Status:** Patch applied to source tree, build blocked (needs mingw64-gcc)

## What It Does

Skips `MEM_WRITE_WATCH` for XMem allocations that have no GPU access bits
(`protect & 0x7800 == 0`). The game's 8 GB master arena and other CPU-only
regions make up the majority of watched memory but never go to the GPU, so
tracking their writes is pure overhead.

## Evidence (from perf log, pre-fix v10)

```
570 watches 414 ms, 4471 MB checked, 4452 MB unchanged
copies: 70-82 ms, 21 MB per frame
```

~99% of watched memory is unchanged per frame. Most of it is CPU-only regions
that the GPU never reads. Eliminating them from the watch set should reduce
both the "watches" and "copies" time proportionally.

## Patch Location

- **Source:** `~/tools/mandy/d3d12/crates/leonida-hle/src/modules/xmem.rs` (line ~156)
- **Patch file:** `patches/cpu-only-no-watch.patch` (this repo)
- **Env var gate:** `LEONIDA_CPU_ONLY_NO_WATCH=1`

## Build Requirements

Cross-compilation to Windows requires:
```bash
sudo dnf install -y mingw64-gcc
# Then in ~/tools/mandy/d3d12:
cargo build --release --target x86_64-pc-windows-msvc
```

The `.cargo/config.toml` already has the `lld-link` + xwin-sdk linker config.
The blocker is the C compiler for native dependencies (Lua, etc.).

## A/B Test Protocol

1. Launch with `LEONIDA_CPU_ONLY_NO_WATCH=0` (or unset) → record 30s of per-frame logs
2. Launch with `LEONIDA_CPU_ONLY_NO_WATCH=1` → record 30s of per-frame logs  
3. Compare: "watches X ms", "copies Y ms Z MB", FPS
4. Expected: watches time drops significantly (CPU-only regions no longer tracked)

## Risk Assessment

- **Low risk:** Behind env var, easy to disable
- **Edge case:** If a region's protection is later changed to include GPU access,
  leonida's protection-change handler would need to start watching it. This path
  exists in `xmem.rs` (`XMemSetProtect`) but needs verification that it adds
  `MEM_WRITE_WATCH` when transitioning from CPU-only to GPU-accessible.
- **Worst case:** Set env var back to 0, rebuild, redeploy. No data loss.

## Next Steps (when owner is available)

1. Install mingw64-gcc
2. Build + deploy new leonida.exe (back up existing first)
3. A/B test with/without `LEONIDA_CPU_ONLY_NO_WATCH=1`
4. If positive: make it default-on, remove env var gate
5. Commit to upstream (git.leonida.now) as a PR
