# Audio — focus analysis

Only **43 functions** score > 0 on audio anchors. That is expected: string-literal anchoring captures the
*naming / config surface* (settings keys, DSP names, asset paths) but not the hot mix/DSP inner loops, which
carry no literals. The deep mixing path must be located by call-graph degree from these hubs instead.

## Key functions (observed)

| Address | size | deg (in/out) | What it does |
|---------|-----:|--------------|--------------|
| `0x145e9d2a0` | 20355 | 1 / **171** | **Capability/feature query mega-function**: reports `hasaudio`, `hasstreamingaudio`, `hasaudioencoder` (plus video — see cutscene.md). Highest out-degree in the whole binary; the "what does this build support" switchboard. |
| `0x142a94cb0` | 2908 | 2 / **24** | **Loudness / volume-curve hub**: `sfxloudness_volumecurvescalemin/max`, `sfxmusicloudness_hpfscale*`, `sfxloudness_to_voloffset`. Central to the SFX+music loudness model. |
| `0x141e77c40` | 1151 | 1 / 2 | **Sound-type dispatcher**: routes `audsequentialsound` / `audvariableblocksound` / `audgranularsound` / `audmathoperationsound`. The top of the per-sound playback path. |
| `0x1458219b0` | 298 | 2 / 3 | **Audio-driver settings (deep-read).** Full voice-budget + asset-path config: `NumVirtualVoices`, `NumPhysicalVoices{,_Reduced}`, `MaxPhysicalStereoVoices`, `NumPhysicalBufferVoices`, `NumGranularDecoders`, `DecodeLatencyCompensationFrames`, `PhysicalVoiceBudget{,_Reduced}`, plus RPF/Wave/Effects root paths. The `_Reduced` tiers are lower-spec fallbacks (see below). |
| `0x14580f7d0` | 396 | 2 / 4 | **Audio-engine settings (deep-read).** Doppler/physics-audio (`MaxRelativeVelocityForDoppler`, `SpeedOfSound`), sound-bucket counts, position-based-modulation grid scales (spatial HRTF), and the full `metadataPaths_*` set (Sounds/DynamicMixer/Curves/GameObjects/Music/OptimizedSynth/Categories/Speech2/SpeechAnimal/SpeechScanner/SpeechSFX). |
| `0x145817240` | 355 | 2 / 2 | **Mixer filter-cost settings**: `driversettings_mixcost_voice_filter_onepole/twopole/fourpole`, `_buffer`. |
| `0x1425a57b0` | 440 | 2 / 14 | **Audio frame timer** (`audioframetimer`) — ties the audio clock to the frame loop (also an FPS anchor). |
| `0x145ad1780` / `0x145cb1f70` | 734 / 451 | 2 / 9 | **Reverb**: `convolution_reverb_`, `reverb`. |
| `0x1425a8140` | 985 | 2 / 8 | **Radio DSP** (`radiodsp_%d`). |
| `0x145cb2b40` / `0x145cb2ce0` | 406 / 469 | 2 / 7 | **Score & speech DSP** (`scoredsp_%d`, `spchdsp_%d`) — music-score and voice processing. |
| `0x14262fe50` | 796 | 1 / 7 | **Entity voice** (`entvoice`). |
| `0x1425a4e10` | 119 | 2 / 7 | Loads `%s%saudioconfig.dat` — the audio config asset. |
| `0x1443ad8b0` | 436 | 1 / 15 | **"Fake Audio Mixer" init (deep-read)** — the software/fallback mixer. Creates an object named `Fake Audio Mixer`, calls `CoInitializeEx`, and **`ApuCreateHeap(size, 0x226e00)`** (the Xbox APU audio heap). This is the mixer that runs when the hardware path is unavailable — i.e. what a PC/Wine port uses. |
| `0x1425a4eb0` | 757 | 2 / 13 | **Sound-bucket pool initializer (deep-read).** Reads `engineSettings_NumBuckets` (default 24), `NumSoundsPerBucket`, `NumSoundsPerBucketReserved`, `NumRequestedSettingsPerBucket{,Reserved}`; allocates two parallel 184-byte-per-bucket arrays with per-bucket function pointers. The bucketed voice/sound-slot pool that ties audio to memory sizing and vehicle sounds. |

### Audio middleware layout (deep-read of the two settings initializers)

The audio system is a **voice-based spatial mixer** with a professional-middleware layout. Two startup
initializers register its config surface into global structs (`DAT_14aa31c*` / `DAT_14a9240*`):

- **Engine level** (`0x14580f7d0`): physics-coupled audio (Doppler velocity, speed of sound), sound bucketing,
  and position-based-modulation grid scales (the spatial-audio HRTF sampling grid at three resolutions). The
  `metadataPaths_*` set — including separate `Speech2/SpeechAnimal/SpeechScanner/SpeechSFX` trees plus
  `DynamicMixer`, `OptimizedSynth`, `Curves` — is the asset/metadata layout.
- **Driver level** (`0x1458219b0`): the voice budget (virtual vs physical voices, stereo cap, granular
  decoders) and decode-latency compensation in frames.

**Adaptive quality (observed):** several keys have a `_Reduced` variant (`NumPhysicalVoices_Reduced`,
`PhysicalVoiceBudget_Reduced`) — the audio engine ships lower-spec voice-budget tiers for weaker hardware.
This is a concrete knob: on a PC port, selecting the right tier (not the Xbox default) could cut audio CPU
cost if it ever shows up in profiling.

**Sound-bucket pool (`0x1425a4eb0`, deep-read):** the mixer organizes simultaneous sounds into *buckets* —
`engineSettings_NumBuckets` (default 24) buckets, each holding `NumSoundsPerBucket` slots (with a reserved tier).
Two parallel per-bucket arrays (184 bytes each, one carrying a function pointer) are allocated at startup. This is the
audio↔memory bridge: bucket count × sounds-per-bucket sets the live-voice pool size. A PC-port knob if audio CPU/memory
ever shows up in profiling — lower-spec builds can shrink it.

**Port implication (inferred):** these are one-shot config registrations, not per-frame hot loops — so they're
architecture documentation, not FPS levers. The real mix/DSP cost lives in the literal-free inner loops that
must be found by call-graph degree from `0x142a94cb0` (loudness) and `0x141e77c40` (sound-type dispatcher).

## Architecture summary (inferred)

A voice-based mixer: a **physical-voice budget** drives how many simultaneous voices play; sounds are
classified by type (sequential / variable-block / granular / math-op) and routed through per-source DSP
(radio, score, speech) + spatial effects (reverb). Loudness is modeled with volume curves for SFX and music.
The `audioframetimer` couples the audio clock to the render/frame loop. For a PC port the audio path is
largely platform-agnostic (it will run under Wine's audio), so this is a **lower optimization priority** than
memory/rendering — but the voice budget + frame timer are the knobs if audio ever becomes a CPU cost.
