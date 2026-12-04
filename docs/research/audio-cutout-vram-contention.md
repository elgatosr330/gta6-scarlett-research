# The audio cutout may be starvation, not an audio bug

**Date:** 2026-12-04. **Status:** strong hypothesis, decisive test not yet run.

## What the PipeWire bisect established

Run 3 captured the cutout live. At the moment the user reported "audio cut,
cutscene broke":

| Observation | Value |
|---|---|
| leonida sink-input #1 | present, `corked=yes` (idle half of the pair) |
| leonida sink-input #2 | present, `corked=no`, `mute=no`, `vol=100%` |
| Opus activations | still rising (47 -> 61 across the cutout) |
| audio warnings/errors in log | **zero** |

Nothing was torn down, corked, muted or attenuated, and decode kept running.
So the failure is **not** in the output path (Wine/pipewire/device) and **not**
a stream teardown. That half of the bisect is settled.

## What the screenshot showed

The cutscene was *rendering correctly* -- both characters, correct lighting,
subtitle "It's actually not my car. I actually stole it." Two other things were
visible:

1. **The ground renders magenta.** The "black ground" issue is really a missing
   /invalid texture placeholder. Logged here; not yet investigated.
2. **The title bar read `0 fps 3606.1 ms/frame 1927 draws/frame`.**

## The likely cause: VRAM starvation, not audio

`nvidia-smi` during the run:

```
llama-server (local AI)   12,716 MiB
leonida.exe                1,738 MiB     <- texture budget is configured for 10,000 MB
GPU utilization                 100 %
```

leonida had **~17% of the VRAM it is tuned for**, on a GPU already pinned at
100% by the language model. The frame breakdown shows the damage:

```
0.4 fps, 2638.7 ms/frame
    1931.2 preparing  (copies 56.9 ms / 43.3 MB, textures 0.8 ms)
     692.4 on the GPU
    1166.9 copying back 17.3 MB     <- should be ~2 ms over PCIe
```

**1167 ms to read back 17 MB** is a stall against a saturated GPU, not a
bandwidth cost.

## Why this explains the audio symptom exactly

At 0.4-0.3 fps the title's main loop runs ~2.7-3.6 s per iteration. Audio is
real time and cannot stretch to match. That predicts, with no audio bug at all:

| Symptom reported | Predicted by starvation? |
|---|---|
| continuous music dies | **yes** -- a streamed source starves when refill is 3 s late |
| one-shot SFX (footsteps) keep playing | **yes** -- fire-and-forget, already resident |
| cutscene "breaks" | **yes** -- cutscenes are paced off audio/time |
| audio device fine, streams healthy | **yes** -- nothing fails, it is just late |
| no audio errors logged | **yes** -- starvation is not an error condition |

Every observation fits. No audio-specific defect is required to explain any of
it.

## This is not yet proven

The hypothesis is strong but untested. It is also **not** established that
earlier sessions' audio reports were contaminated the same way -- the local AI
was resident for at least some of them ("I forgot to unload my local ai model"),
but that was not recorded per-run. Some or all of the historical audio and
cutscene observations may be measurements of VRAM starvation rather than of a
bug.

### The decisive test

Run the identical diagnostic with the local AI **unloaded**, so leonida gets the
full ~16 GB and the baseline ~97 ms/frame:

- **music survives** -> the audio "bug" was starvation. Close it, and the real
  work is the frame-time path, which was always the actual problem.
- **music still dies at ~10 fps** -> there is a genuine audio defect, and the
  PipeWire sampler is already in place to characterise it with a clean baseline.

Either outcome is progress, and the run costs one play session.

## Method note

`pw_sampler.py` (scratchpad) is the reusable instrument: it samples every
leonida PipeWire sink-input every 3 s, flags state changes, and correlates with
the log's Opus counter. It replaces `LEONIDA_AUDIO_CAPTURE`, which cannot run
under Wine at all -- see [audio-capture-unusable-under-wine.md](audio-capture-unusable-under-wine.md).

Screenshots on this host must use `spectacle -b -n -f` (KDE Plasma Wayland).
`ffmpeg x11grab` and ImageMagick `import` both capture a **pure black** root
(`Colors: 1`) because XWayland's root holds no compositor surfaces.
