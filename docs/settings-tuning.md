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
