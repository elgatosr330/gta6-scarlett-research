# Leonida Patch: Skip Write-Tracking for CPU-Only Memory Regions

## Rationale

GTA VI's XMem allocations declare GPU access via the `protect` parameter. The two largest
allocations (8 GB master pools) use `protect=0x4` — **zero GPU access bits**. Leonida currently
registers ALL non-placeholder allocations for write-tracking (`title_memory_allocated`), which
means it shadow-compares these CPU-only regions every frame, wasting enormous CPU time on memory
the GPU never reads.

This patch skips tracking when the game declares no GPU access (`protect & GPU_ACCESS == 0`).

## Expected Impact

- Eliminates shadow-compare cost for the two 8 GB master pools (protect=0x4, 0x801)
- Reduces "watches" count in copystat logs (fewer regions to check)
- Should reduce the "preparing: copies X ms" component of frame time
- Zero risk: if the GPU can't access the memory, tracking it serves no purpose

## The Patch

File: `d3d12/crates/leonida-hle/src/modules/xmem.rs`
Location: `XMemVirtualAlloc` function, ~line 199

```diff
     if !at.is_null() && !placeholder {
-        leonida_gpu::title_memory_allocated(at as usize, size);
+        if asked & GPU_ACCESS != 0 {
+            leonida_gpu::title_memory_allocated(at as usize, size);
+        } else {
+            tracing::debug!(
+                at = format_args!("{at:p}"), size, protect = format_args!("{asked:#x}"),
+                "XMemVirtualAlloc: no GPU access declared, skipping write-tracking"
+            );
+        }
     }
```

## Verification

After applying and rebuilding:
1. Launch with `launch_tuned.sh`
2. Check log for the new debug lines: `grep "no GPU access declared" game_run_tuned.log | wc -l`
   (should show several hits — one per CPU-only allocation)
3. Compare `copies per frame` stats before/after:
   - "refreshes MB" should decrease (less data to compare)
   - "watches ms" should decrease (fewer regions watched)
   - "fps" should increase
4. Visual check: world still renders correctly (no regression)

## Risk Assessment

| Risk | Level | Mitigation |
|------|-------|------------|
| Game secretly GPU-reads a "CPU-only" region | Very Low | The protect value is the game's contract; if it lies, that's a game bug. Monitor for visual artifacts. |
| Placeholder path interaction | None | Change is in the `!placeholder` branch only |
| WC / GPU_READONLY paths affected | None | Those checks are separate `if` blocks below, unchanged |

## Build & Deploy

```bash
cd ~/tools/mandy
cargo build --release -p leonida-hle
# Back up existing binary
cp ~/.local/share/leonida/prefix/drive_c/windows/system32/leonida.exe \
   ~/.local/share/leonida/prefix/drive_c/windows/system32/leonida.exe.bak-pre-cpu-skip
# Deploy new binary
cp target/release/leonida.exe ~/.local/share/leonida/prefix/drive_c/windows/system32/leonida.exe
```

## Status

**NOT YET APPLIED.** Ready for owner to test. The currently deployed leonida.exe is known-good
(post d3dcompiler fix). Apply this patch, rebuild, deploy, and run a comparison session.
