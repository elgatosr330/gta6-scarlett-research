# There are TWO audio failures, not one

**Date:** 2026-12-05. **Status:** decomposition established by measurement.
Failure A explained and self-inflicted; failure B still open.

For weeks "the audio cuts" was treated as a single bug. Run 9 plus the
operator's report separates it into two with different mechanisms, different
triggers and different fixes.

## Failure A -- chopped/distorted audio at low frame rate

**Trigger:** frame rate collapses (run 9: 0.2 fps, 5,579-6,050 ms/frame, caused
by `llama-server` holding 13 GB and pinning the GPU).

**Sound:** operator: *"very chopped as if it was distortion"*, then silence.

**What the decoder was doing at the same moment** (watchdog, 2 s cadence):

```
16:51:14  polls=307  decoded=82  frames=32,417,568
16:51:20  polls=271  decoded=72  frames=32,623,968
16:51:28  polls=251  decoded=67  frames=32,873,568     <- 0.2 fps here
```

Decode is **healthy**: 61-82 per tick, frames climbing monotonically,
`bad_packet=0`, `bad_arg=0`, zero watchdog "not calling the APU" ticks across
the whole run.

**Mechanism.** The decoder is innocent; the loss is downstream. The title's
audio mixer is frame-paced, so at 5.8 s per frame it refills the WASAPI buffer
once per 5.8 s. The buffer drains long before the next refill and the device
replays or drops fragments.

**Chopping is the diagnostic.** A decode failure yields *clean silence* -- the
samples never exist. Chopping and distortion mean samples exist and are being
delivered late and in pieces, i.e. an output-side underrun. The operator's
description is what distinguishes A from B, and it rules the decoder out
without further instrumentation.

**Fix:** none needed in leonida. Do not run the game with the local AI
resident. At 13-15 fps this failure does not appear.

## Failure B -- clean cutout at "the usual spot"

**Trigger:** a particular point in play, independent of frame rate. Run 4
reproduced it at a **healthy 13-15 fps / 66-76 ms with the AI unloaded**, which
is inside our normal band (`game_run_ge.log` 83.7 ms, `game_run_stock.log`
106.0 ms at comparable draw counts).

**Sound:** music and streamed dialogue stop; one-shot SFX (footsteps) continue.
Not described as chopped.

**What the decoder was doing:** it **stopped**. Runs 5/6:

```
23:47:0x - 23:47:3x   ACTIVATE 32-57    decoded +2000..+6000    normal
23:47:4x - 23:48:3x   -- nothing, ~50 s --                      STALL
23:48:4x - 23:48:5x   ACTIVATE 191      decoded +28000          catch-up flood
run 6:  two stalls in one session -- 82 s (recovered), then 78 s (to close)
```

Both ACTIVATE and PROCESS cease; `refused_queue_full=0` and `no_decoder=0`
throughout, so **leonida refuses nothing** -- the title stops asking. Opus
(`apu.rs`) and XMA (`audio.rs`) are separate decoders, which is why footsteps
survive.

**Status: open.** The discriminator is built but has not yet caught an instance.

## Why they were conflated

Both present as "the audio cut". A shares the *outcome* with B but nothing else:

| | A (low fps) | B (usual spot) |
|---|---|---|
| frame rate | 0.2 fps | 13-15 fps, healthy |
| sound | chopped, distorted | clean stop |
| Opus decode | **running** (67/tick) | **stopped** |
| watchdog polls | normal | the open question |
| cause | our own GPU contention | unknown |
| fix | unload the local AI | not yet found |

Treating them as one bug is why the contention hypothesis looked plausible for
so long: it is a correct explanation **of A**, and it was being tested against
reports of **B**.

## The baseline the discriminator needs (established run 9)

The title polls `XApuGetResultCount` continuously whether or not audio work
exists:

| state | polls / 2 s tick | decoded / tick |
|---|---|---|
| idle (loading, no audio) | ~375 | 0 |
| active (audio playing) | ~251 | 67 |

So during a failure-B stall:

- **polls hold at ~250-375** -> the audio thread is alive; the stall is in the
  title's own logic.
- **polls fall to 0** -> the thread is blocked outside the APU (Wine WASAPI,
  streaming). The watchdog prints
  `THE TITLE IS NOT CALLING THE APU` with a running `silent_secs`.

## Next run, to close B

1. **Local AI unloaded** -- otherwise failure A masks B and wastes the session.
2. **Play past the usual spot**, and stay in **~20 s after** the cut.

Run 9 failed on both counts: the AI was resident (0.2 fps) and the run lasted
3 min 17 s, ending before the spot.
