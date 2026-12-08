# `LEONIDA_AUDIO_CAPTURE` cannot work under Wine

**Date:** 2026-12-04. **Status:** proven, with a working replacement method.

## Symptom

Setting `LEONIDA_AUDIO_CAPTURE=<file.wav>` produces, ~0.5 s after launch:

```
WARN leonida_hle::modules::audio::capture: audio capture stopped: File not found. (0x80070002)
```

and no `.wav` is ever created.

## The message is misleading

"File not found" reads like a bad output path. It is not. From
`d3d12/crates/leonida-hle/src/modules/audio/capture.rs`, `record()` runs in this
order:

| # | Call |
|---|---|
| 1 | `CoInitializeEx` |
| 2 | `OpenProcess` |
| 3 | **`ActivateAudioInterfaceAsync(VIRTUAL_AUDIO_DEVICE_PROCESS_LOOPBACK, ...)`** |
| 4 | `GetActivateResult` spin |
| 5 | `client.Initialize(...)` |
| 6 | `GetService::<IAudioCaptureClient>` |
| 7 | `File::create(path)` ← the .wav path is first touched **here** |
| 8 | `tracing::info!("recording the title's audio")` |

Every step up to 6 propagates with `?`. The failure is at **step 3**, four steps
before the path is used — and step 8 never logs, which confirms it.

`0x80070002` is `HRESULT_FROM_WIN32(ERROR_FILE_NOT_FOUND)`. Here the "file" not
found is the **virtual audio device**, not the .wav.

## Root cause

`VIRTUAL_AUDIO_DEVICE_PROCESS_LOOPBACK` is WASAPI process loopback capture
(Windows 10 2004+). Measured against the Flatpak Wine 25.08 runtime's
`mmdevapi.dll`:

| Check | Result |
|---|---|
| exports `ActivateAudioInterfaceAsync` | yes (2 hits) |
| contains `Process_Loopback` device string | **0 occurrences** |

The entry point exists; the virtual device behind it does not. Activation
therefore cannot resolve, and returns `ERROR_FILE_NOT_FOUND`.

**This is not fixable from our side.** It is a missing Wine feature, not a
configuration error.

### What was tried and did NOT work

Setting a Windows-style path, `LEONIDA_AUDIO_CAPTURE=Z:\home\<user>\...\x.wav`
(`z: -> /` is a valid mapping in the prefix). Identical failure, identical
timestamp offset. Recorded because the Linux-path hypothesis is the obvious
first guess and it is wrong.

## Replacement method: observe PipeWire sink-inputs

The bisect does not need leonida's own recorder. Under Wine the title's audio
arrives on the Linux side as ordinary PipeWire streams:

```
Sink Input #23466  application.name = "leonida.exe"
                   application.process.binary = "wine-preloader"
                   media.name = "audio stream #1"
                   Sample Specification: float32le 2ch 48000Hz
                   Corked: yes    Mute: no    Volume: 100%
Sink Input #23471  application.name = "leonida.exe"
                   media.name = "audio stream #2"
```

**leonida presents two separate streams.** Sampling each one's presence,
`Corked` flag and volume over time gives the same upstream/downstream split the
.wav was meant to provide:

| Observation when the music dies | Conclusion |
|---|---|
| stream disappears, or `Corked` flips to yes | nothing is being submitted — **upstream** (title or leonida stopped feeding it) |
| stream present, uncorked, normal volume, but silent | samples flow but are silence — **upstream**, inside decode/mix |
| stream healthy and carrying audio while speakers are silent | **downstream** (Wine / pipewire / device) |

Sampler: `pw_sampler.sh` (scratchpad), writes `~/leonida-tools/pw_timeline.txt`.

### Not yet concluded

`Corked: yes` was observed on `audio stream #1` during a run. **This is not yet
evidence of the bug** — an idle stream corks normally. It only becomes a finding
if the cork correlates in time with the audible cutout, which has not been
captured yet. Flagged here so the observation is not later mistaken for a result.

## Side finding: the audio path looks healthy up to the cutout

From the same runs, before any cutout was reached:

```
apu: audio decoder connected streams=256 memory=1064960 options=1
dsp: audio DSP connected base_length=393216 ir_seconds=30 max_streams=128
audio: audio memory for the title from our allocator mb=401
apu: Opus stream activated stream=0..43      (139 activation events)
```

Decoder, DSP and allocator all come up, and 44 distinct Opus streams activate.
No audio warnings or errors in either run other than the capture one above. So
whatever kills the music happens after a healthy start, which is consistent with
the reported symptom (music dies mid-session while SFX continue).

## Caveat worth keeping

`capture.rs::start()` raises the process timer resolution whenever this module
logs at DEBUG, and the docstring notes the title's millisecond waits change with
it. Since the recorder cannot run under Wine anyway, our runs are free of that
perturbation — which makes them the *cleaner* reproduction, not a degraded one.
