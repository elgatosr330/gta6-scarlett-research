# The spinner is not a streaming wait

**Date:** 2026-12-07. **Status:** decisive negative result.

## The symptom

After the opening cutscene (skipped or played), the game sits indefinitely at:

- **45 fps, 17 draws/frame**, card ~5% busy
- a **black screen** with a **loading spinner** bottom-right
- **subtitles advancing** and audio advancing
- no errors anywhere

## Why streaming was the suspect

`dstorage.rs:499` comments the completion poll: *"The title polls this
(entry 0, a `Sleep(1)` loop) and never reads the result itself."* **That poll
loop is the spinner.** And statuses complete **strictly in order**
(`dstorage.rs:948-967`):

```rust
if waiting.into_iter().chain(self.running.first().copied()).any(|s| s < seq) {
    return;   // an earlier read still outstanding -> this status stays E_PENDING
}
```

so a single stuck read would block every status behind it for ever, with no
error. That fit the symptom exactly.

## Measured: it is not that

With `LEONIDA_DSTORAGE_TRACE=2` and `LEONIDA_DSTORAGE_LOG` (leonida's own
per-request stream log), across 25 s of the spinner being up:

| counter | t=0 | t=25 s |
|---|---|---|
| completed requests | 96,478 | **96,478** |
| highest sequence | 98,037 | **98,037** |
| submits | 1,566 | **1,566** |
| statuses completed | 1,559 | **1,559** |
| failed requests | 0 | **0** |

Nothing in flight, nothing failed, nothing moving. Further:

- **`P` lines = `S` lines = 1,559** — every completed status was polled and
  seen by the title.
- The 1,560 "missing" sequence numbers are **not** stuck reads: `next_seq`
  (`dstorage.rs:912`) is a **single counter shared by reads and statuses**, so
  status sequences simply never produce an `R` line. The count matching 1,559
  completed statuses is the giveaway.
- The `M` heartbeat line is still written once a second, so the subsystem is
  alive and idle rather than hung.

**The title has stopped asking for data. It is not waiting for data.**

## What that leaves

The render loop runs (45 fps), audio is alive and idle (`polls=374`,
`activate == deactivate`, no blocked watchdog ticks), streaming is idle and
complete, and nothing errors. 17 draws/frame is about what subtitles plus a
spinner would cost on their own.

The remaining candidate is the one subsystem we have **no instrumentation for
at all**: Bink. `movies.rpf` is open and `bink2scarlett.dll` is loaded, and
mandy's `bink.rs` only implements *skipping* --

> Opening, closing, buffers, sound and the decoding threads stay the DLL's.

So if the cutscene is a Bink movie whose **video frames never reach the
screen**, the result is exactly what we see: a black picture, working audio,
working subtitles, a spinner the title shows while it believes the movie is
still arriving, and silence in every log leonida writes.

## Next step

Instrument the Bink path. mandy wraps a handful of Bink exports already for the
skip feature (`bink.rs`), so the wrapper shape exists; what is missing is a
counter on the player-loop exports -- how many frames the title asks for, and
how many the DLL returns. CNF/darner's `callhook.rs` would make this
straightforward if a finer hook is needed.

Until then, do **not** attribute the spinner to streaming, memory or audio.
Each has now been measured and cleared.
