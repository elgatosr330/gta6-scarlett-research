# The magenta ground: we skipped the passes upstream says cause it

**Date:** 2026-12-04. **Status: CONFIRMED FIXED** 2026-12-05 (run 9).

## The symptom

Gameplay screenshots show the road surface rendering bright **magenta**. This
was recorded for weeks as "the black ground" -- the colour was never looked at.
Magenta is the conventional missing/invalid-output placeholder, which is a far
more tractable lead than "black".

## The cause, in upstream's words

`d3d12/scripts/play-nvidia.ps1:456-459`:

> the resolve and ray-activation passes run again (every ray a miss), as
> klbf-lab 64ff6a0 found: **with them skipped, foliage in shade, blinds and the
> deck at the save showed magenta blocks and stair-stepped bars.** Series X
> 1440p, the standard moves: magenta 0.00 per mille in 316 frames (bars in every
> turn before), frames 60-91 ms, brightness as before (2026-11-27).

So upstream's defaults are:

```powershell
$settings.LEONIDA_BVH_MISS      = '1'
$settings.LEONIDA_RT_RESOLVE    = '1'; $settings.LEONIDA_ACTIVATE_RAYS = '1'
```

and the skip list is **opt-in only** (`play-nvidia.ps1:462`):

```powershell
if ($env:LEONIDA_SKIP_RT_RESOLVE -eq '1' -and (Test-Path $rtList)) {
    $settings.LEONIDA_SKIP_PIPELINES = (Get-Content $rtList -Raw).Trim() }
```

## What we were doing

`launch_tuned.sh` applied the skip list **unconditionally**, and set none of the
three defaults:

```bash
# === Ray tracing off (saves 60-91 ms/frame per mandy measurements) ===
RT_HASHES_FILE="$HOME/tools/mandy/d3d12/scripts/rt_off_hashes.txt"
if [ -f "$RT_HASHES_FILE" ]; then
    export LEONIDA_SKIP_PIPELINES=$(cat "$RT_HASHES_FILE")
fi
```

Two errors in four lines:

1. **Inverted the gate.** Upstream makes skipping opt-in *because* it causes
   magenta. We made it the default and never set `RT_RESOLVE` /
   `ACTIVATE_RAYS`. Both are read by the Rust crates, so they were live knobs we
   simply never set.
2. **Misread the number.** "60-91 ms" is not a *saving*. `play-nvidia.ps1:459`
   reports it as the frame time **with those passes running** -- i.e. the cost of
   the magenta-free configuration, which is close to the 66-76 ms we already
   measure. The comment inverted its meaning.

## The correction

`launch_tuned.sh` now sets upstream's three defaults and gates the skip list
behind `LEONIDA_SKIP_RT_RESOLVE=1`, exactly as upstream does. The startup banner
no longer prints "RT off: YES" as if it were a win.

## Verified

Run 9 (2026-12-05) was the first run with upstream's configuration actually in
force -- the log confirms `LEONIDA_RT_RESOLVE=1`, `LEONIDA_ACTIVATE_RAYS=1`,
`LEONIDA_BVH_MISS=1` and an empty `LEONIDA_SKIP_PIPELINES`.

Operator's report: **"everything looked normal except for the usual cutscene
bugs."** The magenta ground is gone. It had been present in every gameplay
screenshot before this change.

Worth stating plainly: this was never a Linux or NVIDIA porting problem. It was
our launcher applying an upstream opt-in that upstream documents as *causing*
the symptom, justified by a comment that misread upstream's number. The fix was
to stop doing something, not to add anything.

The separate cutscene/audio defect is unaffected by this change, as expected --
different subsystem. It remains open; see
[apu-lost-wakeup.md](apu-lost-wakeup.md).

## Provenance

Found by the cross-project change review (74 agents, 2026-12-04),
[change-review-ours-vs-others-20261204.md](change-review-ours-vs-others-20261204.md),
in the "Transferable from other projects / mandy upstream" section, item 1.
It is an instance of that review's broader pattern finding: **our launcher
comments state numbers that the code or upstream contradicts.**
