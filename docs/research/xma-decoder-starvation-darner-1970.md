# Audio starvation: mandy has half of darner's fix

**Date:** 2026-12-04. **Status: FALSIFIED 2026-12-05.** The mechanism cannot
operate on this machine: thread priorities are inert under our Wine. The
asymmetry described below is real in the source but has no effect here. Kept
because the *structural* observation it led to is still the best explanation we
have -- see "What survives" at the end.

Found by reviewing how the other ports handle audio.

## darner's issue #1970

`/home/cj/tools/darner-ref/crates/darner-hle/src/modules/audio.rs:909-917`:

> Starts the decoding thread on the first enabled voice... The thread runs at
> `DARNER_XMA_PRIORITY=<-2..2>` (not given: above normal). The GPU's helper and
> submission threads run above normal too (`DARNER_HELPER_PRIORITY=1`), and **on
> a CPU of 8 cores their ten-odd threads starved the decoder: a voice's output
> ring ran dry under a submission's load and the audio lagged and stuttered
> (#1970)**. At the helpers' level it takes its turn again.

darner's README restates it as the reason helper priority exists at all:

> "The game's audio decoder runs at the same level **so sound does not stutter on
> 8-core CPUs**."

## The asymmetry in mandy

| | mandy | darner |
|---|---|---|
| GPU helper threads | `cores.rs:117` `helpers_raised()` -> `THREAD_PRIORITY_ABOVE_NORMAL` | `DARNER_HELPER_PRIORITY`, default +1 |
| controlled by | `LEONIDA_HELPER_PRIORITY`, **"on unless `0`"** (`cores.rs:96`) | same |
| XMA decoder thread | **nothing** (`audio.rs:686-698`: spawn, then straight into the loop) | `DARNER_XMA_PRIORITY`, default +1, `SetThreadPriority` before the loop |

mandy's `wake_decoder()` in full (`d3d12/crates/leonida-hle/src/modules/audio.rs:686`):

```rust
std::thread::Builder::new()
    .name("leonida XMA decoder".into())
    .spawn(|| {
        loop {
            xma().pump();
            // A 256-byte output block lasts 2.7 ms at 48 kHz mono.
            std::thread::park_timeout(std::time::Duration::from_millis(2));
        }
    })
```

No priority call. The only `SetThreadPriority` in `leonida-hle` is
`kernel.rs:429`, an HLE export serving the **title's** threads, not leonida's.

**So mandy raises its GPU helpers above the title's threads and leaves its own
audio decoder at normal.** That is precisely the configuration darner measured
as starving the decoder.

## Our machine is the affected configuration

```
CPU   : AMD Ryzen 7 7700X 8-Core Processor   (darner: "on a CPU of 8 cores")
LEONIDA_HELPER_PRIORITY : unset -> ON by default -> helpers ABOVE_NORMAL
XMA decoder             : NORMAL
```

And the symptom matches the mechanism rather than merely resembling it:

| darner #1970 | our report |
|---|---|
| "a voice's output ring ran dry **under a submission's load**" | audio dies when rendering load is heavy, not at idle |
| decoder starves, output path healthy | PipeWire streams stayed present, uncorked, 100% volume, zero errors |
| continuous streams suffer | **music** dies while one-shot SFX (footsteps) keep playing |

## Two things this does NOT explain, ruled out by our own logs

- **Opus rate conversion.** mandy's `apu.rs:234-244` returns `E_NOTIMPL` for
  anything but `DECODE_OPUS`; darner implements the converting kinds. Checked
  all three run logs for `"processing kind not implemented"`: **0 hits**. The
  title never asks. Not our bug.
- **Bink cutscene skipping.** darner never skips in-world cutscenes because
  doing so crashed the title's script (#211); mandy has no such gate. But
  `LEONIDA_SKIP_BINK` is **not set** in our launcher, so nothing is being
  skipped. Not our bug.

## The test, in order

1. **Control (running now).** Clean run, local AI unloaded, settings unchanged.
   Does the music still cut? If it does not, the whole thing was VRAM/GPU
   contention and this finding is moot for us.
2. **No-rebuild A/B.** If it still cuts, set `LEONIDA_HELPER_PRIORITY=0`. That
   drops the helpers back to normal and removes the asymmetry from the *other*
   side -- no patch, no rebuild. Music surviving implicates the priority gap.
3. **The real fix.** Port darner's logic into `wake_decoder()` as
   `LEONIDA_XMA_PRIORITY` (default +1, clamped -2..2). Step 2 only equalises by
   slowing the helpers down; step 3 raises the decoder instead, which is what
   darner actually ships and keeps the helpers' benefit.

Step 2 is worth running first purely because it costs one play session and no
build.


---

# FALSIFIED: thread priorities do nothing on this machine

Measured 2026-12-05:

```
ulimit -Se / -He        -> 0 / 0
/proc/self/limits       -> Max nice priority   0   0
id -nG                  -> cj wheel video        (NOT @gamemode)
```

wineserver gates its only `setpriority()` call on `RLIMIT_NICE`: it computes
`nice_limit = 20 - rlimit_nice` and returns **before** `setpriority` whenever
`nice_limit >= 0`. With the limit at 0, `nice_limit = 20`, so the call is never
made. Wine prints *"RLIMIT_NICE is <= 20, unable to use setpriority safely"* and
applies nothing.

Consequences -- all of these are no-ops here, and all return success:

- `LEONIDA_HELPER_PRIORITY` (so leonida's helpers are **not** above normal)
- `LEONIDA_TITLE_PRIORITIES`, `LEONIDA_PROCESS_PRIORITY`
- darner's `DARNER_XMA_PRIORITY` / `DARNER_HELPER_PRIORITY`
- larp's `LARP_XMA_PRIORITY`
- every `SetThreadPriority` in `kernel.rs:429-434`

**So the asymmetry this document is about -- "mandy raises its GPU helpers above
normal and leaves its XMA decoder at normal" -- does not exist at runtime.**
Neither side is raised. The #1970 starvation mechanism requires the helpers to
actually outrank the decoder, and here nothing outranks anything.

This also explains a trap worth remembering: `runtime.rs:294` logs `set=true`
for `SetPriorityClass` while applying no change. A success return from a Windows
priority API under Wine means nothing.

To make this family testable at all, `cj` would have to join `@gamemode`
(`/etc/security/limits.d/10-gamemode.conf`: `@gamemode - nice -10`), re-login,
and wineserver would have to print *"Using setpriority to control niceness in
the [-10,10] range"*. Until then, do not spend a playthrough on a priority A/B.

## What survives, and it is the better finding

Stripping the priority story away leaves a **structural** asymmetry that is real
and that matches our symptom exactly:

| decoder | where it runs |
|---|---|
| **Opus** (`apu.rs`) | **inline, on the title's own calling thread** -- `apu.rs:7-9` "We decode each command when it is queued"; `grep spawn apu.rs` returns nothing |
| **XMA** (`audio.rs`) | on a **dedicated pump thread** -- `audio.rs:687-702` |

If the title's audio thread blocks or loses the CPU, **Opus stops dead while XMA
keeps playing from its own thread**. That is precisely what we observe: music
and streamed dialogue stop, one-shot SFX continue.

Note the correction this forces: larp's fix for the same observation is a
priority knob, which is inert here. A port would have to give Opus a **dedicated
pump thread**, not raise a priority.

### Timer granularity: tested and FALSIFIED (2026-12-05)

The same review raised a second candidate -- `larp-hle/src/runtime.rs:184-189`
notes the title's audio mixer *"sleeps about 4 ms per 5.3 ms block ... a desktop
process waits in 15.6 ms ticks unless it asks for finer ones."* If `Sleep(1)`
returned in 15.6 ms under our Wine, the mixer would run ~3x slow.

Measured directly, with no GPU and no game: `tools/timertest.c`, cross-compiled
with the MSVC toolchain and run under the **same Flatpak Wine and prefix** the
game uses.

```
QPC frequency: 10000000 Hz
--- WITHOUT timeBeginPeriod ---
    Sleep(1) average: 1.055 ms     worst single wait: 1.061 ms
--- WITH timeBeginPeriod(1) (returned 0 = TIMERR_NOERROR) ---
    Sleep(1) average: 1.054 ms     worst single wait: 1.069 ms
```

**Wine's `Sleep(1)` is already ~1.05 ms, worst case 1.07 ms, and
`timeBeginPeriod(1)` changes nothing** -- it returns success and the granularity
is identical because it is already fine. There is no 15.6 ms tick here and no
3x-slow mixer. Dead end, closed for 10 minutes of work and zero playthroughs.

Method note worth keeping: mingw at `~/tools/mingw64` is **incomplete** (no
`crt2.o`, no import libs), which is the real content of the old
"cross-compile blocked" note. The working route is MSVC:

```sh
~/leonida-tools/binwrap/clang-cl /c /O2 /Fo:x.obj x.c
~/leonida-tools/mamba/envs/leonida/bin/lld-link /winsysroot:~/.local/share/xwin-sdk \
    /subsystem:console /out:x.exe x.obj winmm.lib
```

clang-cl drives `link.exe` by default, so compile and link must be separate
steps. The Flatpak wine wrapper only mounts `/home/cj/Documents`,
`/home/cj/tools/mandy/scripts` and `/home/cj/.local/share/leonida`, so a test
binary must live under one of those or Wine cannot open it.
