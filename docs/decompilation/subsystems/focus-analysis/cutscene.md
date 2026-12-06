# Cutscenes ("movie" subsystem) — focus analysis

Cutscenes are implemented as a **"movie"** sub-system: encoded video (Bink — see the `bink_script_utils`
render feature in [rendering.md](rendering.md)) resolved from named resources, driven by cinematic cameras.
Only **16 functions** score > 0 because the playback/decode path is literal-free; the anchors catch the
resource/loader layer.

## Key functions (observed)

| Address | size | deg (in/out) | What it does |
|---------|-----:|--------------|--------------|
| `0x14189e980` | 9119 | 2 / **31** | **Movie resource loader/resolver**: logs `movie resource "{0}" {1} found / not found / requires faux`. The entry point that turns a movie name into a playable resource (with a "faux" fallback when the real asset is absent). Largest + most-connected cutscene function. |
| `0x145e9d2a0` | 20355 | 1 / 171 | **Capability query** (shared with audio): `hasvideoencoder`, `hasscreenplayback`, `hasembeddedvideo`, `hasstreamingvideo`. |
| `0x14416cac0` | 152 | **4** / 3 | **Cinematic camera core** (`core_cameras_cinematic`) — in-degree 4, the hub that scripted cutscene cameras route through. |
| `0x145938750` | 604 | 3 / 9 | Parses a `moviedef "…"` block (movie definition). |
| `0x1456d5d80` | 328 | 4 / 7 | Reads `moviedata "…"` (per-movie data). In-degree 4. |
| `0x141723320` | 209 | 1 / 4 | `movieview "…"` — the view/presentation of a movie. |
| `0x1427ef4c0` / `0x1427ef740` | 501 / 5 | 1 / 12, 0 / 11 | Generic `movie` handlers (one is a tiny trampoline to the other). |
| `0x14245a1a0` | 858 | 2 / 8 | **Intro cutscene** (`dj_intro`) — in-degree 2. |
| `0x1419f23a0` / `0x1439cccf0` | 1915 / 1334 | 1 / 8,6 | Resolve the `movies/` asset directory. |
| `0x14577f9d0` | 57 | 2 / 3 | `common:/data/movievariations` — variant selection for movies. |
| `0x142216220` | 104 | 1 / 1 | `-skiptoiis` flag handler (skip-to-intro). |
| `0x142b8fb20` | 16094 | ? / ~310 | **AnimSceneStore init/registration** — the store that holds animation scenes used by cutscenes *and* gameplay. Highest out-degree in this set (see below). |

### The AnimSceneStore (`0x142b8fb20`, observed)

`FUN_142b8fb20` is a large **initialization/registration** function for the animation-scene store:
its only string literal is `"AnimSceneStore"`, and it wires ~310 distinct callees into global vtables
(`_DAT_147bdd*`). The bulk of those callees are a dense cluster of tiny handlers in the `0x142b93a00`–
`0x142b96c**` range — one per animation-scene type/operation. So this function is the **constructor that
registers every animation-scene handler**; the actual per-frame work lives in those registered callbacks,
not here.

- **Role (inferred):** central registry for named animation scenes (character/vehicle cinematic + gameplay
  sequences). Cutscenes resolve a movie *and* an animation scene; this store is where the animation side lives.
- **Port implication (inferred):** not a direct FPS lever by itself (it runs once at startup), but it is the
  map of every animation-scene handler — useful for finding which handlers do CPU work per frame if
  animation blending ever shows up in profiling. No unified-memory interaction observed here.

## Architecture summary (inferred)

A movie is named → resolved by the loader (`0x14189e980`) against `movies/` + `movievariations`, with a
**"faux" fallback** when the encoded asset isn't present (this is very likely why, on the current port, the
intro *audio* plays but the *video* is black — the real Bink resource resolves to its faux stand-in). The
`moviedef`/`moviedata`/`movieview` triple defines data + presentation, and `core_cameras_cinematic` drives the
scripted camera. **PC-relevant:** confirming whether the shipped build contains the real movie resources (vs
faux placeholders) is a concrete next step — it directly explains the "audio but no video" symptom observed in
the running port.
