# Square lighting artifacts on NVIDIA Blackwell (open)

**Status:** open. Two hypotheses falsified; one live suspect, untested.

Symptom: flat, bright, axis-aligned rectangular patches in lit geometry —
seen on faces and clothing indoors, and on distant foliage along a river
treeline. Present in gameplay, cosmetic, no crash.

Host: NVIDIA GeForce RTX 5060 Ti (Blackwell), driver 610.57.04, 16311 MB VRAM,
larp under Wine, RT on.

## Falsified: DLSS

The artifacts were first reported in the same run that enabled DLSS for the
first time, so the upscaler was the obvious suspect — blocky ghosting on a
moving subject is a classic bad-motion-vector artifact.

Falsified by the user's own observation: **"bug was here prior to dlss."**
The artifacts predate the upscaler being turned on.

## Falsified: the view-heap null slots

larp's host view heap on this machine holds 1,000,000 views
(`descriptor/host.rs`, `PORTABLE_VIEWS`); the 2,097,152 path (`UNCAPPED_VIEWS`)
is AMD-only and `fits()` refused it here. larp reserves `SINGLES` (1<<17) plus
`STAGED` (1<<18) for its own dynamic slots, so:

    title_end(1_000_000) = 1_000_000 - (2 + 131_072 + 262_144) = 606_782

which matches the logged warning exactly:

    host view heap: title slots past 606782 read a null slot count=1245184 end=606782

The title declares a heap of 1,245,184 — **more than twice what it gets** — so
on the face of it over half its descriptor range reads null, and null
descriptors sample as zero. That fits "flat, wrongly-lit patches" well.

It is still wrong. larp carries an always-on high-water diagnostic at the one
place a title slot is mirrored (`host.rs`, `make_from`):

    host view heap: a title slot past its end, not made

**It fired zero times in the entire session.** The title's declared heap size
is a reservation, not usage: nothing was ever written past 606,782. The null
slots are never read, and the warning is capacity bookkeeping, not a defect.

## Live suspect: CS_ShadowRenderTiledCascades on Blackwell

`crates/larp-gpu/src/shader_replace.rs` selects how program
`191ecaed66eea3b1` (`CS_ShadowRenderTiledCascades`) is loaded. Upstream's own
comment names this symptom:

> Ada/Ampere/Turing (#1201) keep the `-O3` replacement **so blocky shadows do
> not regress**.

A *tiled* shadow-cascade compute shader is the right shape of cause for
axis-aligned rectangular patches of wrong lighting.

Blackwell appears in that policy only for a different reason: on driver
616.00..621.00, `-O3` triggers a `ptxas` OOM, so those drivers divert to the
`nvidia-od/` sidecar (or skip the replacement if it is absent).

This machine is Blackwell on **610.57.04** — below that window — so the policy
chose `UseO3`, and the log confirms the base file was used:

    shader replaced hash="191ecaed66eea3b1" stage="compute"
      file=...\shader-replace\191ecaed66eea3b1.compute.dxil

That is upstream's intended branch. But the "no blocky shadows" property is
asserted for Ada/Ampere/Turing only; Blackwell is covered in that code purely
for the OOM carve-out. **`-O3` on Blackwell is untested for blockiness**, and
this host is the uncovered case.

All 87 replacements loaded, no compile failures, so this is a correctness
question about the emitted code, not a load failure.

## The test (not yet run)

`LARP_NVIDIA_SHADOW_REPLACE` overrides the policy: `1`/`o3`/`on`, `od`, or
`0`/`off`/`skip`. The `nvidia-od/191ecaed66eea3b1.compute.dxil` sidecar is
present on disk, so all three states are reachable with no rebuild.

Compare the same scene (the river treeline reproduces it reliably) across:

| Setting | Shader used |
| --- | --- |
| unset (current) | base `-O3` replacement |
| `od` | `nvidia-od/` sidecar |
| `0` | no replacement; larp's translated shader |

If the patches change or clear between these, the artifact is localised to
`CS_ShadowRenderTiledCascades` and the fix is a Blackwell arm in
`nvidia_shadow_policy()`. If all three look identical, the shadow path is
ruled out too and the next suspect is the once-fired null UAV
(`format=39 raw=true width=182452224`).

## Still unisolated

The running binary is a local build (census logging added to
`emit/sites.rs`), not the shipped one. The change only adds a `note()` on
programs that are not replaced and should not alter emitted code, but that is
reasoning, not measurement. `larp.exe.stock` is preserved next to it, so a
swap is the control if the shadow test comes back clean.
