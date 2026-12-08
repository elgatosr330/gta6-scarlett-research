# The title's own settings (settings.ini)

`~/.local/share/larp/data/7952987A/settings.ini` holds **106 keys**. All were
at `default` until this session.

## How it is read (the trap)

**The file is read ONCE, at launch.** larp logs what it took:

    settings  ...\settings.ini: 21 of 103 options set: upscaler=off, ...

Edits made while the title runs do **nothing**, despite several keys being
documented "Takes effect at once" (that refers to larp's in-game panel, F9).
A whole session of live-edit A/B tests measured nothing before this was
caught. **Always confirm that log line before attributing any change.**

Rejected values are logged too, e.g. `ssro_sample_count` takes `1,2,4,8` and
refused `low`.

## Measured, valid (cold start, verified applied, identical views)

Applied: `object_detail_distance=0.5`, `small_cull_threshold=2`, plus 18
lighting/shadow keys at minimum.

| same view | all default | 20 settings applied |
| --- | --- | --- |
| draws/frame | 10,672 | 9,125 (**-14.5%**) |
| frame time | 80.9 ms | 77.3 ms (-4.4%) |
| fps | 12.4 | 12.9 (**+4%**) |

### What it proves: draws are not the cost

A 14.5% draw cut bought 4% more frames. This independently confirms the
submission-latency diagnosis from `framewaits` (fence signal-to-value up to
71.96 ms, card idle ~80% of the frame, 3.5 `ExecuteCommandLists` for
thousands of draws). Two unrelated measurements agree: **the frame is spent
waiting, not drawing.**

**Consequence: the title's graphics settings cannot fix the frame rate.**
Further draw-cutting keys (`grass_lod`, `imposter_quality`,
`object_detail_distance=0.25`, the 13 `texture_distance_*` keys) would buy
single-digit percentages at real visual cost. Gains must come from larp's
submission path.

Settings remain relevant for **VRAM** (`texture_detail`: documented as taking
~3/4 off the nearest textures' card memory) against 91-97% occupancy, which
is a separate problem.

## Keys of interest, still untried

    texture_* / streaming      13 texture_distance_* keys, texture_detail,
                               texture_streaming_quality, texture_level_bias,
                               texture_quality, decoration_texture_shift
    async_compute_enabled      the title's own switch; larp patches the title's
                               g_rdev_async_compute_enabled_q to 0 regardless
                               (apps/larp/src/subrender.rs:794)
    vrs_enabled, bvh_quality, transfer_queues_enabled, map_msaa
    pipeline_cache_dir, keep_graphics_pipelines

Restore point: `settings.ini.bak-tuning` is the all-default original.
