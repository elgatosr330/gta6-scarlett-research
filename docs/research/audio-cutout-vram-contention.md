# The audio cutout may be starvation, not an audio bug

**Date:** 2026-12-04. **Status: FALSIFIED.** The decisive test was run and the
hypothesis in this document is WRONG. Kept because the PipeWire bisect result in
it is sound and still load-bearing, and because the wrong turn is worth
recording. See "Result of the decisive test" at the bottom.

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


---

# Result of the decisive test: the hypothesis above is WRONG

Run 4, with the local AI unloaded and nothing else changed:

```
GPU memory before launch : 1,297 MiB / 16,311 MiB   (llama-server gone)
frame rate at the cutout : 13.1-15.1 fps, 66.4-76.3 ms/frame
draws/frame              : 2,043-2,717
GPU utilisation          : 70%
```

That frame time sits inside our healthy historical band (`game_run_ge.log`
83.7 ms, `game_run_stock.log` 106.0 ms at comparable draw counts).

**The audio cut anyway.**

So the audio failure is **real, reproducible, and independent of frame rate and
of GPU/VRAM contention**. Everything above about starvation explaining the
symptom is wrong and should not be cited.

## What the contention did do

It was real, and it was large -- at equal draw counts (~2,000-2,500) the
contended runs were 14-24x slower:

| run | draws/frame | median ms/frame |
|---|---|---|
| `game_run_ge.log` | 2281 | 83.7 |
| `game_run_stock.log` | 2002 | 106.0 |
| `game_run_tuned.log` | 2493 | 146.8 |
| audiodiag run 1 (contended) | 2320 | 2056.4 |
| audiodiag run 2 (contended) | 2987 | 2033.0 |
| audiodiag run 3 (contended) | 1935 | 1977.2 |

So contention was worth measuring and is worth avoiding. It simply was not the
cause of the audio bug.

## The mistake, recorded

The error was reading a **60 fps stretch** early in run 3 as evidence that the
renderer was healthy and something later broke it. It was not: that stretch ran
at **6-13 draws/frame** -- a loading screen. Draw count, not frame time, was the
variable that mattered, and comparing frame times across different draw counts
is meaningless. The control table above is the comparison that should have been
made first.

## What run 4 actually found

Opus activations per 10 s bucket:

```
23:39:2x - 23:40:1x    33-58 per bucket     normal
23:40:2x - 23:41:1x    0                    ~60 s with NO activations
23:41:2x               286                  burst
23:41:3x               91
```

Audio decode stops dead for about a minute, then floods.

**Opus and XMA are separate decoders.** `apu.rs` handles Opus (music, streamed
dialogue); `audio.rs` handles XMA voices through the SHAPE emulation (one-shot
SFX). The reported symptom -- music dies, footsteps continue -- is exactly a
failure confined to the Opus path, with XMA unaffected. That is now the subject
of the investigation. See
[xma-decoder-starvation-darner-1970.md](xma-decoder-starvation-darner-1970.md)
for the thread-priority lead, which targets the **XMA** decoder and so may be
aimed at the wrong decoder entirely.

## Why the logs cannot yet answer it

`apu.rs` contains exactly three `tracing::` calls in the whole file
(`apu.rs:237`, `:267`, `:346`) and **none of them is on a failure path**:

| path | result | logged? |
|---|---|---|
| queue depth exceeded | `QUEUE_FULL` | **no** |
| `PROCESS` on a stream with no decoder | `INVALID_STREAM` | **no** |
| unknown command kind | `INVALID_COMMAND` | **no** |
| the decode work itself | — | **no** |

So "the title stopped submitting audio commands" and "leonida refused the
title's audio commands" produce *identical* logs. This is the same silent-refusal
pattern already documented for the pipeline methods and the `card-compare`
shader.

`patches/apu-instrumentation.patch` adds throttled logging to all three failure
paths plus a periodic decode counter, and logs `commands_per_stream` (the queue
depth, 1-16, chosen by the title) which the connect line never recorded.
