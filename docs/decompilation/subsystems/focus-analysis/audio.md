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
| `0x1458219b0` | 298 | 2 / 3 | **Driver voice-budget settings**: `driversettings_numphysicalvoices`, `_reduced`, `physicalvoicebudget`, `maxphysicalstereovoices`. |
| `0x14580f7d0` | 396 | 2 / 4 | **Engine audio settings + metadata paths**: `enginesettings_speedofsound`, `numsoundsperbucket`, `metadatapaths_sounds`, `metadatapaths_dynamicmixer`. |
| `0x145817240` | 355 | 2 / 2 | **Mixer filter-cost settings**: `driversettings_mixcost_voice_filter_onepole/twopole/fourpole`, `_buffer`. |
| `0x1425a57b0` | 440 | 2 / 14 | **Audio frame timer** (`audioframetimer`) — ties the audio clock to the frame loop (also an FPS anchor). |
| `0x145ad1780` / `0x145cb1f70` | 734 / 451 | 2 / 9 | **Reverb**: `convolution_reverb_`, `reverb`. |
| `0x1425a8140` | 985 | 2 / 8 | **Radio DSP** (`radiodsp_%d`). |
| `0x145cb2b40` / `0x145cb2ce0` | 406 / 469 | 2 / 7 | **Score & speech DSP** (`scoredsp_%d`, `spchdsp_%d`) — music-score and voice processing. |
| `0x14262fe50` | 796 | 1 / 7 | **Entity voice** (`entvoice`). |
| `0x1425a4e10` | 119 | 2 / 7 | Loads `%s%saudioconfig.dat` — the audio config asset. |

## Architecture summary (inferred)

A voice-based mixer: a **physical-voice budget** drives how many simultaneous voices play; sounds are
classified by type (sequential / variable-block / granular / math-op) and routed through per-source DSP
(radio, score, speech) + spatial effects (reverb). Loudness is modeled with volume curves for SFX and music.
The `audioframetimer` couples the audio clock to the render/frame loop. For a PC port the audio path is
largely platform-agnostic (it will run under Wine's audio), so this is a **lower optimization priority** than
memory/rendering — but the voice budget + frame timer are the knobs if audio ever becomes a CPU cost.
