# The mandy / leonida era (retired 2026-12-07)

Everything here drove **mandy** (the leonida D3D12 translation runtime), which
was our baseline until larp replaced it. See [`docs/BASELINE.md`](../../docs/BASELINE.md)
for why.

Kept because the findings are real and were expensive to obtain. Nothing here
runs against the current baseline.

## Contents

| path | what it is |
|---|---|
| `tools/` | 13 launch and diagnostic scripts for mandy |
| `patches/` | 10 patches we wrote against the leonida source |
| `prefix-bits/` | the 28 KB of saves from the leonida prefix (pre-gameplay) and the `settings.xml` we edited, with its stock backup |

## What these patches found

Each was a real defect or a real measurement, independent of which runtime we
run now:

- **`xmem-write-watch-predicate.patch`** -- leonida watched memory the CPU
  cannot write. The predicate asked "can the GPU reach this?" when a *write*
  watch needs "can the CPU write this?". Correct fix; measured at only 0.7% of
  watched bytes, which is itself the lesson: a site census is not a byte census.
- **`apu-lost-wakeup-and-instrumentation.patch`** -- an auto-reset event
  signalled once per command and never re-signalled while results remained: a
  textbook lost wakeup. Correct by construction; **inert for this title**, which
  connects with `options=1` so the event is never created. Also added the
  failure-path counters `apu.rs` entirely lacked.
- **`pipeline-early-slow.patch`** -- `slow-pipelines.txt` (4,191 keys, each
  >= 1 s to compile) and `early-pipelines.txt` (2,143, built from *used*
  pipelines) were disjoint, so known-slow pipelines were never started early.
  **Verified**: `started_early` went 2,144 -> 3,573, and a measured 86.9 ms
  single-frame stall became 0.0 ms.
- **`tiles-wine-sparse-guard.patch`** -- vkd3d's sparse binding has taken NVIDIA
  machines down entirely under Proton (`intermapRegisterDmaMapping`). leonida
  used that path unguarded.

## The findings that outlived the runtime

- The **D3D12 Agility SDK** was missing entirely: Direct3D 12 stopped at shader
  model 6.5 while the translated shaders need 6.6, so *"the game's pipelines are
  refused"*. `tools/get-d3d12.sh` still fetches it.
- **Microsoft's `d3dcompiler_47.dll` vs Wine's builtin**: 21 of 56 runtime
  shaders failed under the builtin, 11 on the play path, and a failed compile is
  silently dropped. Measured: indirect draws 895-4,068/frame -> 0; draws landing
  208-321 -> 3,369.
- **DXVK reports NVIDIA GPUs with AMD's vendor id** by design, which silently
  disabled the NVIDIA shader-lowering path. larp handles this automatically.
- The **magenta ground** was our own launcher applying an upstream opt-in that
  upstream documents as *causing* magenta.
- **Thread priorities are inert** under our Wine: `RLIMIT_NICE=0`, so
  `setpriority` is skipped and every `SetThreadPriority` succeeds while changing
  nothing.
- **`Sleep(1)` is 1.05 ms** here; the 15.6 ms coarse-tick theory was false.
- On mandy the frame was **Wine page-tracking syscall cost**, not bandwidth and
  not the GPU -- ~302 ms refreshes + 128 ms protection changes against **2.4 ms
  of actual copying**. That diagnosis was correct *for mandy*, and is simply not
  the shape of the problem on larp (94% GPU).

## Method lessons worth keeping

- **Measure a control before believing a cause.** Several confident diagnoses
  died to a single control run: VRAM contention, the 128-slot pool, timer
  granularity, the WC heap as a traffic problem.
- **"We have not verified it" is not "it is unjustified."** Stripping the
  launcher to only *our* measured settings removed upstream's measured defaults
  and turned the ground black.
- **Count vs bytes vs time are different censuses** and do not substitute.
