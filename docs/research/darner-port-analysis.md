# Darner: the leading GTA VI PC port — claims, architecture, and what we can take from it

Research write-up compiled 2026-12-03 using the web-research skill. Every external
claim carries a source URL and access date; claims verified against fetched
primary-source text are marked **[verified]**, self-reported project numbers are
marked **[self-reported]**. This continues [pc-port-landscape.md](pc-port-landscape.md)
(2026-12-01) and [project-whiplash-and-similar.md](project-whiplash-and-similar.md)
(2026-12-02).

**Bottom line:** Darner is the most advanced public port in the VIctory family. It
runs the Xbox Series build natively on Windows (no CPU emulation), hits 26–30 fps
rendered at native 1440p Series X profile + DLSS on an RTX 5070, and — critically for
us — its maintainers **built, ran and measured Leonida on the same PC** before choosing
their base. Its two biggest measured optimizations (GPU-read-only UAV clipping: +16 %;
copy-back by memory class: ~8 %) are direct analogues of code paths in our leonida
`shadow.rs`, and its ray-tracing A/B data explains what we saw in our v13a run.

---

## 1. What Darner is

- **Identity:** "an emulator for Xbox Series X|S games on Windows PCs" — it runs the
  game's own x86-64 code natively and emulates console system + graphics services with
  its own D3D12 backend and shader recompiler. One game runs so far (GTA VI).
  [README, mirror](https://github.com/tyr0nsur/Darner), accessed 2026-12-03 **[verified]**.
- **Official repo:** `codefloe.com/TrustNo1/Darner` — TrustNo1's fork of the VIctory
  line, per [AIMING-LEONIDA README](https://github.com/loxm732-prog/AIMING-LEONIDA)
  (accessed 2026-12-03 **[verified]**). The codefloe URL is JS-rendered and did not
  answer plain curl; the GitHub mirrors sync every minute/hour.
- **Lineage:** Marvisak/**VIctory** → forks (`fxceless/victory-fork`,
  `avatarmanz/VIctory-7900XTX`, `codec-d/cool_fox`, `DexNom/VIctory`,
  `Belobug/VIctory-Belobug-AMD`) → **foxhound** (`readmet3xt-lab/foxhound` @ `02fc18a`)
  → **Darner**. Darner moved onto foxhound's tree on 2026-11-26 because "on the same PC
  it ran the same rooms at close to twice the frame rate" **[self-reported, README]**.
- **License:** GPL-3.0-or-later (mirror metadata: `GPL-3.0`, accessed 2026-12-03
  **[verified]**). No game files/code/assets in the repo; explicit asset policy doc.
- **Scale of activity:** mirror at 714 stars / 91 forks, created 2026-11-25, pushed
  daily (GitHub API, accessed 2026-12-03 **[verified]**). README claims "22 releases
  between 2026-11-26 and 2026-11-30, 801 merged pull requests" **[self-reported]**.
- **Ecosystem derivatives** (all found via GitHub search, accessed 2026-12-03):
  `loxm732-prog/AIMING-LEONIDA` (Series S + FSR 3.1/FG tuning on a 10 GB RDNA 2 card),
  `HUAXIANs/VIctory-RTX` (Darner-based RTX runtime, "2.3x DXR 1.1 HW RT"),
  `Davidonchik/VILauncher` ("launcher for Darner (formerly VIctory-NVIDIA)"),
  `superhero-520/darner-lite` (tuned for limited VRAM), `Draco7z/ViceX-darner`
  (story-mode trainer mod), `Sweet-Victory/vicky-mod` (source-level play-as-Vicky).

**Relationship to our stack:** Darner is the same VIctory family that "Whiplash"
distributes, and it names **Leonida** explicitly among the projects it benchmarked:
> "We built, ran and measured many projects on the same NVIDIA PC: Leonida, Marvisak's
> VIctory, fxceless's fork, the 7900 XTX fork, Belobug's, DexNom's, CGBJ's cool_fox,
> Kelvaroq's, Neptune, xcl … and then foxhound." — [README](https://github.com/tyr0nsur/Darner) **[verified]**

The per-project comparison numbers are not in the README (they live in their PR history);
the outcome is recorded: foxhound won at ~2x. That is the single most important external
data point for our project — an independent team measured our base runtime and found a
~2x gap to the best of the family on NVIDIA.

## 2. Performance claims (all [self-reported], hardware stated)

| Build / config | Hardware | Result |
|---|---|---|
| foxhound base, Series X native 1440p, DLSS Quality | RTX 4070 SUPER, Ryzen 7800X3D, 32 GB | Opening gameplay **34–37 ms (27–30 fps)**; "our CPU work per frame sets it". Cutscenes median 36–38 ms, p95 49–58 ms. Open water ~47 ms (21 fps), GPU-bound. ~8 GB VRAM. |
| Darner v2026.12.x, same config + FG | RTX 5070 12 GB, Ryzen 9800X3D, 64 GB | Opening rooms **26–30 fps rendered**; frame generation 2x–6x on top (Streamline). "Before this base (Series S 720p→1080p DLSS): 15–17 fps in the same rooms." |
| Darner, Series S profile + FSR 3.1 upscaling + FSR 3 FG | 10 GB RDNA 2 card (AIMING-LEONIDA) | Measured end-to-end; four byte-exact patches against Darner `28ef3dd` (FSR without loader, FG without the DLSS gate, detail sites ported, ReVIctory play switches). |

Known-wrong list from their README **[self-reported]**: no ray tracing by default
(title's own RT = "about 3 fps and a broken picture"); reflections are an estimate;
Windows 10 needs the Agility D3D12 runtime.

**Context for us:** our best in-world numbers on the RTX 5060 Ti via leonida/Wine/Linux
are ~1.4–13 fps (see [perf-optimization-plan.md](perf-optimization-plan.md)). Their
27–30 fps is native Windows + D3D12; we are under Wine/vkd3d with the same shadow/
copy-back architecture. The gap has two components: host path (Wine) and layer
efficiency — their measurements let us estimate both.

## 3. Architecture (from `docs/architecture.md`, [verified] against fetched text)

Crates: `darner-hle` (HLE system modules: xgameruntime, files, …), `darner-gpu`
(D3D12 backend → host D3D12), `darner-shader` (Xbox shader containers → host shaders),
`darner-formats` (texture layouts/tiles/detiling, BCPack, audio codecs incl. XMA via
FFmpeg tables), `darner-pipeline` (converter trait + content-addressed cache),
`darner-game` (title-specific formats/hooks). Import resolution order: our HLE impl →
host function if `HostPolicy` allows → title-shipped DLL → named stub.

This is structurally the same shape as leonida/mandy (`leonida-gpu`, loader, shader
recompiler) — same problem decomposition, which is why their findings transfer.

## 4. Findings we can act on (ranked by measured size × portability to leonida)

### 4.1 GPU-read-only UAV clipping — `DARNER_GPU_RO_SKIP` (+16 % CPU-bound) **[self-reported A/B]**

The single biggest measured win in their stack (`docs/findings.md`, RTX 3080 A/B,
Series X profile):

- **Root cause:** `XMemVirtualAlloc` returned early on `MEM_REPLACE_PLACEHOLDER` without
  recording GPU protection bits. A raw UAV spanning a 174 MiB heap (27 MiB
  `PAGE_GRAPHICS_EXECUTE_READ` prefix + 147 MiB readwrite suffix) then declared the RO
  prefix shader-writable. Every CPU upload-buffer fill reading that prefix **stalled
  waiting for in-flight submissions or was diverted into card_steps (~4,000–7,500
  fills/frame)**.
- **Fix:** track `PAGE_GRAPHICS_READONLY`/`EXECUTE`/`EXECUTE_READ` per range in the
  xmem layer and subtract those intervals in `Shadow::shader_writes`.
- **Measured (RTX 3080, DLSS Performance — CPU/submission-bound):** median FPS
  20.8 → 24.15 (**+16.1 %**); card_steps fills/frame 3,986 → 1,023 (**−74 %**);
  "waiting for flights" −69 to −94 %; GPU-RO UAV bytes clipped **206.4 MB/frame**.
  Native 1440p (GPU-bound): +5.8 %, preparing −14 %.
- **Verification pattern worth copying:** `DARNER_GPU_RO_CHECK=1` diagnostics mode
  leaves the full ranges declared and checks every flagged 64 KiB piece against recorded
  RO ranges — 0 warnings across boot/menu/cutscene/gameplay (~320 compare passes/frame).

**Port to leonida:** our `shadow.rs` has the same `shader_writes`/UAV-declaration path.
This is a bounded, verifiable change with a diagnostics-check analogue. **Top candidate.**

### 4.2 Copy-back by memory class — `DARNER_UNIFIED_BACK` (~8 % early / ~5 % late) **[self-reported A/B]**

(`docs/unified-memory-classes.md`, RTX 5090 + 9950X3D, Series S profile, 4K DLSS Perf):

- They keep the XMem protection class per range (`shadow::title_memory_protection` fed
  by xmem) and classify: `gpu-ro`, `wc` (write-combined, ~3 GB in the title),
  `coherent` (~1.3 GB), `noncoherent` (~4 GB), `cpu-only` (the 16 GB page pool).
- `DARNER_UNIFIED_BACK=<classes>` copies shader writes back **only** for named classes;
  a byte floor (`DARNER_WC_NO_BACK_MIN_BYTES`) leaves small wc copies on the card.
- **"The time is in passes, not bytes":** after their 1 MiB rule, ~650 small wc compare
  passes/frame remained at ~15 µs each ≈ **~10 ms/frame**. The byte floor removes them.
- **Correctness trap (they hit it):** small wc buffers also hold data a later pass reads
  through *another* host copy of the same bytes; left on the card, face skinning data
  went stale and "vertices of the characters' faces were pulled to one point beside the
  head." Their rule: a piece is copied back when **any other copy holds any of it**
  (for copies under 1 MiB). Exposure analysis: title read-back from wc lies in 64–256 B
  copies; floor ≥256 B keeps it right.
- Measured: opening 31.3 → 28.9 ms, later scenes 23.7 → 22.4 ms (~8 % / ~5 %).

**Port to leonida:** this is exactly our watch/compare layer (our logs show "5699
refreshes 5027 MB" + "571 watches 425 ms, 4485 MB checked" per frame). The class table
and the shared-range rule are directly reusable; the stale-data trap is a warning for our
own A/B validation (check faces/skinning specifically).

### 4.3 Ray tracing: what their BVH builder A/B says about our v13a **[self-reported]**

(`docs/findings.md`, RX 7900 XTX, boat scene):

- RT ON (`DARNER_BVH_BUILDER=1`): ~35 → ~23.5 fps (−33 %); preparing 20.5 → 31 ms;
  builder cost ≈ **40 ms of card time/frame** on RDNA 3.
- **First minutes with the builder: cutscenes at 1–4 fps (270–930 ms frames)** — and
  this is *not* missing pipeline cache (`darner warm` found nothing left to make;
  ~88,605 pipelines known). It is the builder **unpacking shipped static structures**:
  700–1,040 builder dispatches/frame, 30–75 MB of packed structures per 10 s,
  500–1,050 pages/frame touched with no copy yet; settles to 180–280 dispatches after
  ~2 minutes. The card sits 6–20 % busy while "the title had not submitted" (~190 ms of
  a 270 ms frame).
- Picture with builder ON: blown-out light and black patches, worse than the estimate.

**Relevance:** this matches our v13a observations (slow start, shader-compiling
indicator, then partial visibility) almost exactly. Two implications: (a) on current
hardware the title's RT is a net loss — their default-off stance is validated; (b) if we
ever want RT, the startup structure-unpacking phase needs its own treatment (it looks
like a one-time ~2 min cost that could be pre-warmed).

### 4.4 Frame budget shape (RX 7900 XTX, Series X 1440p) **[self-reported]**

Of a 55 ms frame on the water: **submission-preparing thread 48 ms** ("it is the
wall"), card ~41 ms busy. List calls: **36,000/frame = 230 ms of work spread over 8
threads** (street chase: 67,000 / 430 ms). Descriptor records: 400k slots looked at,
40k mirrored/frame, most empty. Their optimization ladder took frames from 280 → 46–65 ms
via: leaving descriptor records to the draws (280→124), dedicated prep thread (103→75),
thin list calls on 8 threads (75→68), merged submissions + texture prefetch (68→63),
AVX2 compare of title bytes under shader writes (14→4–7 ms), guarded-store inspection
(69→~6 ms).

**Relevance:** confirms the same four cost families we identified in leonida (noticing
title writes, noticing shader writes, moving, waiting) and that **CPU submission prep is
the wall on both stacks**. Their "thin list calls" threading and descriptor-record
deferral are candidate techniques if our own instrumentation shows the same shape.

### 4.5 Texture copy-back correctness (boat-sinking bug) **[self-reported]**

Ocean height/displacement maps are compute-written textures sampled by CPU physics; when
not copied back, "the boat stays up" became "sank in every run." Fixed via read-back
(`DARNER_TEXTURE_BACK`). **Relevance:** a template for the class of silent-correctness
failures we must check in any copy-back reduction — and a candidate explanation pattern
for our own "silent exit from world rendering" failure mode (a stale/missing CPU-read
buffer can degrade simulation without any log error).

### 4.6 Linux / Proton status **[self-reported, experimental]**

(`docs/linux-proton.md`, 2026-11-27/28): cross-compiled with `cargo-xwin` (MSVC target),
run via `umu-launcher` + **Proton Experimental** (vkd3d-proton 3.2.0) on an RTX 5080:
~2-minute run, ~670 host pipelines logged, ended "title suspended". Older
proton-cachyos/vkd3d 3.1.0 crashed in NVIDIA's shader compiler (`vkCreateComputePipelines`
illegal instruction; two specific translated compute shaders implicated). DLSS SR works
under Proton via `PROTON_ENABLE_NVAPI=1` (verified with their device check on an RTX 3080);
frame generation not supported there. Their sampling profiler breaks under Wine
(suspends title threads) — they use kernel `perf record -p <pid>` instead.

**Relevance:** validates that the native-Windows-binary-under-Wine path works for this
title family on Linux, and gives us a concrete vkd3d-proton version floor (3.2.0) plus a
known-bad shader pair to watch for in our own Wine runs.

## 5. What we should NOT copy

- **Native Windows D3D12 as the primary target.** Their numbers are native-Windows;
  porting their layer wholesale would abandon our Linux/Wine position and the leonida
  base the user chose. We take *findings*, not codebases (GPL-3.0 also makes copying
  code a licensing event, not just an engineering one).
- **RT by default.** Their own data says it's a ~30 % loss with a broken picture on
  current hardware; our v13a agrees. Keep RT as an experiment track only.
- **Frame generation** as a performance fix — it raises shown fps, not rendered fps, and
  is off by default in their stack too.

## 6. Action items for our plan (feed into perf-optimization-plan.md)

1. **leonida `GPU_RO_SKIP` analogue** — record XMem protection per range; subtract RO
   intervals from shader-write tracking; add a `*_CHECK=1` diagnostics mode that flags
   any GPU write landing in an RO range. Expected: the largest single win if our logs
   show the same card_steps/fill-stall shape (check "copies … MB" and flight-wait lines).
2. **leonida memory-class copy-back** — class table + `UNIFIED_BACK`-style switch + byte
   floor, with the shared-range rule for correctness; validate faces/skinning in A/B.
3. **v13a interpretation update** — slow start = static-structure unpacking (one-time),
   not pipeline cache; RT stays parked.
4. **Wine/vkd3d version check** — confirm our vkd3d-proton ≥ 3.2.0 equivalent; watch for
   the two named bad shaders if we ever see `vkCreateComputePipelines` failures.
5. **Track the official repo** (codefloe.com/TrustNo1/Darner) and its PR history for the
   Leonida-vs-foxhound comparison numbers — that dataset is the missing piece for
   quantifying our host-path vs layer-efficiency gap.

## Sources

- Mirror README + docs: https://github.com/tyr0nsur/Darner (fetched 2026-12-03; mirror of
  codefloe.com/TrustNo1/Darner, synced every minute) — README, `docs/findings.md`,
  `docs/unified-memory-classes.md`, `docs/linux-proton.md`, `docs/architecture.md`,
  `docs/README-nvidia.md` (foxhound's README).
- https://github.com/loxm732-prog/AIMING-LEONIDA — lineage + official repo link.
- GitHub API: repo metadata for tyr0nsur/Darner; search results for the derivative
  projects (all accessed 2026-12-03).
