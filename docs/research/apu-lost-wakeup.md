# The Opus audio stall: a lost wakeup on an auto-reset event

**Date:** 2026-12-04. **Status: real defect, but INERT for this title.** See
"The fix cannot have helped" below. The stall it was meant to explain persists.

## How the symptom was narrowed down

Each step eliminated a hypothesis, several of them mine:

| Step | Result |
|---|---|
| PipeWire sink-input sampling across a live cutout | streams present, uncorked, `mute=no`, `vol=100%`, no teardown -> **output path exonerated** |
| Clean run with the local AI unloaded | 13-15 fps, 66-76 ms/frame, 2,043-2,717 draws, GPU 70% -- inside our healthy band -- **and the audio cut anyway** -> frame rate and VRAM contention **falsified** |
| Decode-rate vs frame-rate correlation | decode collapsed at 23:47:32 while fps was *improving* (13.4 -> 15.5 -> 18.1) -> **CPU/render pressure falsified** |
| New `apu.rs` instrumentation | `refused_queue_full=0`, `no_decoder=0` -> **leonida refuses nothing**; the title stops sending |
| ACTIVATE vs PROCESS counters | a ~50 s window with **zero** of either, then 28,000 decodes in one 10 s bucket -> a **stall with a backlog**, not a failure |

A stall that ends in a catch-up flood, with nothing erroring, is a lost wakeup.

## The defect

Three facts in `d3d12/crates/leonida-hle/src/modules/apu.rs`:

1. **The event is auto-reset.** `apu.rs:256`
   ```rust
   let event = unsafe { CreateEventW(std::ptr::null(), 0, 0, std::ptr::null()) };
   ```
   Second argument `0` = auto-reset, third `0` = initially non-signalled.

2. **It is signalled once per command.** `apu.rs:436`
   ```rust
   if id.options & SIGNAL != 0 && !connection.event.is_null() {
       unsafe { SetEvent(connection.event) };
   }
   ```

3. **Dequeuing a result never re-signals.** `XApuDequeueResult`, `apu.rs:494`,
   pops one result and returns `S_OK` without touching the event.

**Auto-reset events do not count.** Signalling one that is already signalled
still releases exactly one waiter; the extra signals are discarded. So commands
enqueued back to back collapse into a single pending wake. A title that waits
for one wake per result wakes once, drains one result, and blocks again **with
results still queued** -- until some later, unrelated command signals the event,
at which point it drains the entire backlog at once.

That is precisely the measured shape:

```
23:47:0x - 23:47:3x   ACTIVATE 32-57    decoded +2000..+6000    normal
23:47:4x - 23:48:3x   -- nothing, ~50 s --                      STALL
23:48:4x - 23:48:5x   ACTIVATE 191      decoded +28000          catch-up flood
23:49:0x              ACTIVATE 12       decoded +2000           normal
```

### Why music dies but footsteps keep playing

Opus (`apu.rs`) and XMA (`audio.rs`) are **separate decoders on separate paths**.
Music and streamed dialogue are Opus and go through this event; one-shot SFX are
XMA voices through the SHAPE emulation and never touch it. A lost wakeup here
silences the first and leaves the second untouched -- exactly what was reported.

Continuous streams are also the most exposed: they submit the most commands back
to back, which is what makes signals coalesce in the first place.

## The fix

Re-signal while work remains -- the standard pairing for an auto-reset event with
a queue:

```rust
if !state.results.is_empty() && !connection.event.is_null() {
    // SAFETY: our event.
    unsafe { SetEvent(connection.event) };
}
```

`patches/apu-lost-wakeup-and-instrumentation.patch`.

**This is correct regardless of whether it proves to be the cause.** An
auto-reset event guarding a multi-entry queue must be re-signalled while entries
remain; not doing so is a lost-wakeup bug by construction.

## Not yet verified

The code defect is real. Whether it is *the* cause of the audible cutout is not
established -- that needs a run where the stall does not recur. Two outcomes:

- **stalls gone** -> cause confirmed.
- **stalls remain** -> a real bug was still fixed, and the next suspect is the
  audio streaming path (`dstorage`), which currently logs only at setup. It has
  a per-submit `debug!` (`dstorage.rs:1368`) and a per-request `trace!`
  (`:1454`) that need no rebuild, only a `RUST_LOG` change.

## Instrumentation added alongside

`apu.rs` previously had three `tracing::` calls in the whole file and **none on
a failure path**, so "the title stopped asking" and "leonida refused" were
indistinguishable. Added, all throttled (powers of two, then every 1000th) so
they cannot flood the way `leonida_gpu::draw=debug` did at 136 MB in 75 s:

- `QUEUE_FULL` -- the title's command refused
- `PROCESS` on a stream with no active decoder (`INVALID_STREAM`)
- a periodic decode counter carrying both refusal totals
- `commands_per_stream` on the connect line -- **measured: 2**, the minimum of
  the permitted 1-16, so the queue is shallow and easy to fill


---

# The fix cannot have helped: this title never creates the event

Run 6, with the re-signal in place: **audio cut anyway**, same shape (steady
500.0 decodes/s, then a dead stop with rendering steady at 13.5-13.9 fps).

Then the reason, from the connect line and the constants:

```
audio decoder connected ... options=1 commands_per_stream=2       (our title)
const RESULT_EVENT: u32 = 8;                                      (apu.rs:48)
```

`1 & 8 == 0`. The event is created only `if input.options & RESULT_EVENT != 0`
(`apu.rs:254`), so for this title `connection.event` is **null**. The
`SetEvent` at `apu.rs:436` never fires, and the re-signal added here sits behind
the same `!connection.event.is_null()` guard. **It is dead code for this
title.** It remains a correct fix for a title that does set the bit, which is
why it stays in the patch -- but it has nothing to do with our cutout, and the
`RESULT_EVENT` bit should have been checked against `options=1` before building.

## What that leaves

This title **polls** for results (`XApuGetResultCount` / `XApuDequeueResult`).
Those two functions are **byte-for-byte the same semantics in darner**, so the
polling path is not a mandy divergence.

The decisive observation is that **ACTIVATE stops too**, and ACTIVATE does not
depend on results. So the title's audio thread is not waiting on the APU -- it is
not running its audio logic at all, while the render loop runs on untouched.
That thread is either

- **blocked somewhere outside the APU** -- Wine's WASAPI (`mmdevapi` ->
  `winepulse` -> PipeWire), or the audio streaming path; or
- **alive and deliberately idle**, in which case the stall is in the title's
  own logic and mandy can only observe it.

A poll counter on `XApuGetResultCount` discriminates these with one run: a count
that keeps rising through a silent window means the thread lives; a count that
**freezes** means it is blocked outside the APU. Added as
`"audio decoder: the title is still polling"`, with backlog depth, dequeues and
empty dequeues alongside.

Also worth recording: mandy's own `docs/runtime_imports.md:250-254` documents
that this title's audio code has a lock-holding failure path (measured there for
a missing endpoint: "the audio engine never mixes, a main-thread command buffer
fills up"). A WASAPI call that blocks mid-session would stall the same mixer.


---

# Run 7 (poll counter in): inconclusive, by timing

The poll heartbeat fires every 2,000 `XApuGetResultCount` calls, which at the
measured ~180 polls/s is one line per ~11 s. Run 7:

```
23:59:38  last decode progress line   (decoded=20000)
23:59:39  last poll heartbeat         (polls=18000 decoded=20507)
23:59:45  last log line of any kind   -- the user closed the game
```

Decoding did stop at ~23:59:39: at 500/s the `decoded=22000` line was due by
~23:59:43 and never came. But the window between the stall and the close is
~6 s, shorter than one heartbeat, so there is **no poll sample inside the
stall** and the alive-vs-blocked question is unanswered.

**What the next run needs:** keep playing for at least **20 s after the music
dies** before closing. Two heartbeats inside the silence settle it either way.

Also fixed: the stall analyser only detected gaps *between* two progress lines,
so a stall that runs into the end of the log -- the common case when the game
is closed soon after the cut -- was invisible to it. It now also reports a
trailing stall measured against the log's last timestamp.


## Run 6 had two stalls, not one

Re-running the analyser over the archived run 6 log with trailing-stall
detection:

```
STALL 23:52:53 -> 23:54:15    82 s, then +2000 decodes   (recovered)
STALL 23:54:27 -> 23:55:45    78 s, +0 decodes          (ran into the close)
```

So within one session the Opus path stalled, recovered for ~12 s, and stalled
again until the game was closed. Whatever blocks it is not a one-off and does
not clear on its own after the first recovery. (No poll verdict from this run
either -- the binary predates the counter.)
