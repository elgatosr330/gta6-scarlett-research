# Tuning the title's own settings (2026-12-07)

## The finding that prompted this

`~/.local/share/larp/data/7952987A/settings.ini` holds **106 keys, every one
at `default`** - the title's console settings, untouched. That matters because
the measured bottleneck is CPU-side submission latency with 4,500-11,400
draws a frame (`run-20261207-full-capture.md`), and draw count is exactly
what several of these keys control.

This is not blind tweaking: it aims at the one number the bottleneck is made
of. Most of the useful keys are documented "Takes effect at once", so they
can be A/B'd live with no reload - confirmed in practice below.

## Measured: object_detail_distance = 0.5

Same vantage, standing still, five samples each.

| | baseline (`default`) | `0.5` |
| --- | --- | --- |
| draws/frame | 10,672 | **~7,720 (-28%)** |
| frame time | 80.9 ms | **~71.1 ms (-12%)** |
| fps | 12.4 | **~14.1 (+14%)** |

The baseline was unusually clean - five samples within +/-0.15 fps - and the
change was watched landing mid-session:

    12.6 fps  10,701 draws   <- before it applied
    13.2 fps  10,612 draws
    13.9 fps   7,797 draws   <- applied, no reload
    14.0 fps   7,809 draws

**Caveat:** a later sample returned to 10,957 draws, which is the camera
having moved rather than the setting lapsing. So treat the figures as
approximate. A 28% draw reduction is far outside the noise, and it moved
frame time in the direction the submission-bottleneck model predicts, which
is the point.

Values available: `0.25, 0.5, 0.75, 1, 1.5, 2, 4`. `0.25` is untried.

## Applied but NOT measured: small_cull_threshold = 2

Set on top of the above. No usable reading: consecutive samples ran 7,559 ->
10,856 -> 9,792 -> 9,853 draws while the player moved, so scene variation was
several times larger than any effect being measured. **No claim is made about
it.** Values: `0, 0.5, 1, 2, 4`.

Lesson for the next session: these measurements need the camera held still.
Scene variation swamps everything otherwise.

## Untried keys worth a look

For draw count / submission cost:

    grass_lod                 0.25 .. 4
    imposter_quality          low | medium | high | ultra
    tree_quality              low | medium | high | ultra
    vehicle_lod_bias          -1 .. 1
    vehicle_hd_count
    people_texture_limit, people_props_texture_limit
    texture_distance_*        (13 separate distance keys)

For the square-lighting artifact - **a much finer instrument than anything
used so far**, because each is live-switchable with no rebuild:

    rt_directional_shadows
    rt_local_shadows
    rt_dynamic_shadows
    rt_lod_light_shadows
    directional_screen_space_shadow_quality
    shadow_*                  (7 keys: soft, long, grass, particle, alpha...)

Turning RT shadow categories off one at a time, live, would narrow the
artifact far more cheaply than the rebuild-and-relaunch cycle used so far.

Also notable:

    async_compute_enabled     the title's own switch; larp patches the
                              title's g_rdev_async_compute_enabled_q to 0
                              regardless (apps/larp/src/subrender.rs:794),
                              so this probably cannot win
    vrs_enabled               variable rate shading
    bvh_quality               ray-tracing structure quality
    transfer_queues_enabled
    texture_detail            "1 level down" / "2 levels down" - documented
                              as taking ~3/4 off the nearest textures'
                              card memory, relevant at 91-97% VRAM

## Restoring

`settings.ini.bak-tuning` holds the all-default file.

---

# RETRACTION (same session): settings.ini is read ONCE, at startup

Everything measured above is **invalid**. larp reads `settings.ini` at launch
and does not re-read it; the log says so plainly at startup:

    settings  ...\settings.ini: every option at default (the title's own
              values); fixed by the environment: frame_rate=60

and logs **nothing at all** for any of the edits made during the session.

## What that means

- **`object_detail_distance = 0.5` was never applied.** The -28% draws /
  +14% fps attributed to it was the player moving the camera. The setting had
  no part in it.
- `small_cull_threshold`, `rt_dynamic_shadows`,
  `directional_screen_space_shadow_quality` and the twelve lighting keys set
  to `low` were **never applied either**. The "no change" observations from
  those tests are not evidence of anything.
- The apparent split of the artifact into "gone on the character, still on the
  environment" was a misread of a compressed screenshot, confirmed by the
  user as a false reading.

"Takes effect at once" in the file's own comments evidently refers to changing
a value through larp's in-game panel (F9), not to editing the file while the
title runs.

## How this was missed, and the check that catches it

The draw count did drop from ~10,672 to ~7,720 shortly after the edit, which
looked like confirmation. It was coincidence: the player was moving. The
tell was there and was explained away - a later sample returned to 10,957,
and the next view sat at ~10,700, both rationalised as "scene variation"
rather than treated as evidence the setting had never applied.

**The check:** before attributing any change to a setting, confirm the layer
logged picking it up. For larp:

    grep -ai "settings" play.log

A startup line reporting "every option at default" after you have written
non-default values means the file was read before your edit, or not re-read.

## What still stands

Nothing in this document's measurements. The only surviving content is the
inventory: `settings.ini` holds 106 keys, all at `default`, including
`object_detail_distance`, `small_cull_threshold`, `grass_lod`,
`imposter_quality`, the four `rt_*_shadows` toggles and twelve lighting
quality keys. They remain worth testing - **from a cold start, one per
launch**, which is far more expensive than this session assumed.

Restore point: `settings.ini.bak-tuning` is the all-default original.

---

# Valid measurement (cold start, settings verified applied, identical views)

Replaces everything retracted above. The settings were confirmed read:

    settings.ini: 20 of 103 options set: ...object_detail_distance=0.5,
    small_cull_threshold=2...

and the player confirmed the before/after views were **identical**.

| same view | all default | 20 settings applied |
| --- | --- | --- |
| draws/frame | 10,672 | 9,125 (**-14.5%**) |
| frame time | 80.9 ms | 77.3 ms (-4.4%) |
| fps | 12.4 | 12.9 (**+4%**) |

The applied set was `object_detail_distance=0.5`, `small_cull_threshold=2`
plus eighteen lighting/shadow keys at minimum.

## What it means: draws are not the cost

**Cutting draws by 14.5% bought 4% more frames.** Twenty quality settings at
minimum - GI, lighting, volumetrics, reflections, all four RT shadow
categories - moved 12.4 fps to 12.9.

This independently confirms the submission-latency diagnosis reached from
`framewaits` (fence signal-to-value up to 71.96 ms, the card idle ~80% of the
frame, 3.5 ExecuteCommandLists for thousands of draws). Two unrelated
measurements now agree: the frame is spent waiting, not drawing.

## Consequence for tuning

**The title's graphics settings cannot fix the frame rate.** Further
draw-cutting keys (`grass_lod`, `imposter_quality`, `object_detail_distance
= 0.25`, the `texture_distance_*` family) would buy single-digit percentages
at real visual cost and are not worth pursuing for performance.

They remain useful for *VRAM* (`texture_detail`, documented as taking ~3/4
off the nearest textures' card memory, against 91-97% occupancy), which is a
different problem.

Gains must come from larp's submission path - fewer round-trips per frame, or
heapfeed's ~5,200 per-frame copies moved off the caller's thread - not from
configuration.
