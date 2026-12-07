# Focus analysis — item #3: the WASAPI mixer

**Status:** complete. **Confidence:** HIGH (negative result, verified by full-corpus census).

Target: `game_scarlett_master.exe` v1.0.2.1, image base `0x140000000`.
Corpus: `work/decomp_full/<addr>.c` (364,127 functions).

## 0. The answer up front

**There is no software WASAPI mixer in this game binary.** The question "is the mixer
paced by the frame loop or by its own clock?" does not apply to this exe: the game does
not run a per-frame software mixer at all. Audio output is exclusively the **Xbox APU
(Audio Processing Unit) hardware queue**. The game enqueues commands to the APU and polls
results — both on the dedicated audio thread established in item #2 (`audio-thread.md`).

On PC/Wine, leonida translates this APU/XMA path into Opus decode + host OS audio output,
which paces itself on the **OS device clock**, not the game's frame loop.

## 1. Evidence (full-corpus API census)

Searched all 364,127 decompiled functions for every common audio-output API:

| API family | call sites in this binary |
|---|---|
| `IAudioRenderClient::GetBuffer` / `ReleaseBuffer` (WASAPI) | **0** |
| `XAudio*` / `InitializeAudioRenderStream` (XAudio2) | **0** |
| `waveOut*`, `PlaySound*`, `DirectSound*`, `WriteBuffer` (legacy) | **0** |
| `XApuEnqueueCommand` | 5 |
| `XApuGetResultCount` | 4 |
| `XApuDequeueResult` | 4 |
| `XApuConnect` / `XApuDisconnect` | 2 / 2 |
| `CoCreateInstance` (COM) | 1 |

The **only** audio-output surface is the APU. There is a single `LoadLibraryW` site in the
whole binary (the thread-pool factory's `dbghelp.dll` / `rpcrt4.dll` for crash dumps — see
`audio-thread.md` §4); no audio DLL is loaded at runtime. The only other "audio" symbols are
feature-query functions (`hasStreamingAudioGet`, `hasAudioEncoderGet`, in `0x144d19100` /
`0x144d19160`) — capability checks, not output paths.

## 2. What this means for the two real problems

### Frame time (~66–106 ms at 2,000–2,500 draws)
Audio is **not** a contributor to frame time via a software mixer: there is no per-frame
mixer work in this binary. The APU enqueue/drain is fire-and-forget on the audio thread and
does not sit on the render path. Frame time is a rendering/streaming problem (see
`hot-path.md`, `rendering.md`), not an audio-mixing problem.

### Audio stall / "chopped, distorted at 0.2 fps; music dies, SFX continue"
Because there is no frame-paced game mixer to underfeed, the distortion **cannot** come from
the game failing to fill a WASAPI buffer each frame. It must come from one of:
1. **APU slot-pool exhaustion** — `g_apu_free_count` (`DAT_149ae8c6c`) hits 0, so
   `apu_pump_queues` (`0x144f20950`) stops enqueuing new work (the second queue is gated on
   free count). New audio can't be submitted → stall.
2. **The dedicated audio thread blocking** — item #2 established the pump runs on
   `audio_thread_main` (`0x141e95040`). If that thread blocks (GPU-sync wait, job-system
   starvation of the `0x14537f810` worker), the APU queue starves.
3. **leonida host-side Opus decode/output stalling** — leonida decodes Opus inline on the
   calling thread and feeds the OS device; if that path backs up, output distorts.

The "music dies but SFX continue" split is consistent with (1)/(2): long streamed-Opus music
buffers need sustained APU slot availability, while short SFX one-shots can slip through the
remaining free slots. This is now a **leonida-side + APU-slot-pool** investigation, not a
game-mixer fix.

## 3. Redirect (what to do next instead of "fix the mixer")

- The game side needs no mixer change — there is nothing to change here.
- Focus on the **APU slot pool** (`DAT_149ae8c6c` free count, `DAT_149ae8c84` limit, 128-slot
  freelist `DAT_149ae8b6a`/`DAT_149ae8b6c`) and whether it exhausts under leonida's slower
  drain. A runtime probe of `g_apu_free_count` over time would confirm exhaustion directly.
- Focus on **leonida's host audio output** pacing (its own clock) and the inline Opus decode
  cost on the audio thread — that is where a PC-side stall would originate.

## 4. Method note

Full-corpus grep census for every audio-output API family (WASAPI, XAudio2, legacy Win32,
APU). Negative results are as strong as positive ones here: zero call sites across all
364,127 functions is definitive. No decompiled source text reproduced — API names, counts,
addresses, and inferred roles only (DMCA-safe).
