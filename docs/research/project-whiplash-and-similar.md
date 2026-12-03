# "Project Whiplash" and the VIctory renderer-port family

Research write-up compiled 2026-12-02. Every external claim carries a source
URL and access date; claims verified against fetched primary-source text are
marked **[verified]**, self-reported project numbers are marked
**[self-reported]**, and a disputed claim is marked **[disputed]** with both
sides quoted. This continues [pc-port-landscape.md](pc-port-landscape.md)
(2026-12-01) — see that doc for the legal landscape and the console memory
model; this one goes deep on one specific finding: **the renderer-port
family of patches that "Whiplash" distributes is already present, unused,
inside the `mandy`/leonida runtime this repository targets.**

---

## 1. What "Whiplash" is

"Whiplash" is a name in the VIctory port family's ecosystem for a prebuilt,
separately-launchered distribution of a VIctory-lineage runtime — not a
GitHub project of its own.

- **No public GitHub repository.** It is not listed or linked anywhere in the
  community trackers as a repo; it ships as prebuilt files with its own
  launcher. [isaac-btw/AmericasLauncher issue #93](https://github.com/isaac-btw/AmericasLauncher/issues/93),
  accessed 2026-12-02 **[verified]**: user `1rishj` asked the maintainer to
  support Whiplash "similarly to the existing nvidia-victory build, allowing
  users to provide their own build files." Maintainer `isaac-btw` declined:
  *"I don't plan to add Whiplash to my launcher because its files contain a
  virus. I don't want to take the risk."* Commenter `CrustaSoong` disputed
  this, asking *"Is there evidence to support this?"* and noting such claims
  often come from people spreading malware themselves. The thread ends with
  no evidence supplied either way. **[disputed]** — record the claim, but
  do not repeat it as fact; no reproduction attempted or intended here.
- **Save-format evidence treats it as a distinct platform.** [NotHGM/save-garage](https://github.com/NotHGM/save-garage)
  README, accessed 2026-12-02 **[verified]**: *"Save Garage also opens GTA VI
  story saves from an Xbox Series, VIctory and Whiplash... for Whiplash, your
  backup with the save in it, to put in place of the `7952987A` folder with
  the game closed (Whiplash has no published import; a build with F1, then
  IMPORT SAVE, takes [VIctory zips])."* This is corroborated by
  [Noamb15/gta6-ps5-to-victory](https://github.com/Noamb15/gta6-ps5-to-victory)
  being credited (same README) as the save-container code Save Garage reused
  for "saves from an Xbox, VIctory and Whiplash" — i.e. independent tooling
  treats VIctory and Whiplash as sibling-but-distinct save containers, the
  latter keyed to the game's own `7952987A` folder rather than VIctory's
  `%LOCALAPPDATA%\victory\data\<TITLE_ID>\saves`.
- **A community source snapshot exists, explicitly disclaiming official
  status.** [Ancient-Souzou/Whiplash-Contribution](https://github.com/Ancient-Souzou/Whiplash-Contribution)
  (GPL-3.0-or-later, with an optional trainer under LGPL), accessed
  2026-12-02 **[verified]**: *"An independent source snapshot of the
  VIctory/AvatarManz-based runtime and modified optional VIper trainer. This
  is not an official Whiplash release or a GitHub-linked upstream fork."*
  Its own `docs/UPSTREAM.md` is a historical, clearly-banner-marked copy of
  [avatarmanz/VIctory-7900XTX](https://github.com/avatarmanz/VIctory-7900XTX)'s
  README (that upstream repo itself now 404s; mirrors include
  `HrHd/VIctory-7900XTX`, `TimSeah/victory-7900xtx`, `alvarez190/VIctory-7900XTX`
  — not independently re-verified here). **This is the primary source for
  §2 below.**

**Reading for this repository:** Whiplash is downstream packaging/distribution
of the same VIctory lineage this repo already tracks (§3 of
[pc-port-landscape.md](pc-port-landscape.md)), not a separate technical
approach. Its research value here is the *renderer-port* work carried by the
`avatarmanz/VIctory-7900XTX` lineage it packages, covered next.

## 2. The VIctory renderer-port family (AMD/Windows origin)

Per `avatarmanz/VIctory-7900XTX`'s README (cached verbatim in
`Ancient-Souzou/Whiplash-Contribution:docs/UPSTREAM.md`, accessed 2026-12-02
**[verified]**), five numbered "renderer patches" — ports of console-only
memory/descriptor behavior onto a PC D3D12 pipeline, as opposed to emulating
it with per-frame copies — are its core contribution. Credited lineage:
**[Marvisak/VIctory](https://github.com/Marvisak/VIctory)** (loader/runtime/
D3D12 back end) → **[fxceless/victory-fork](https://github.com/fxceless/victory-fork)**
→ **avatarmanz/VIctory-7900XTX**, with ports **#1 and #5 specifically credited
to [Belobug/VIctory-Belobug-AMD](https://github.com/Belobug/VIctory-Belobug-AMD)**
("the ambient light idea, pipeline workers, and work by romainhedouin").

| # | Switch | Mechanism | Measured effect (i9-12900K / RX 7900 XTX, Windows, 2026-11-26) |
|---|---|---|---|
| 1 | `VICTORY_PORT_CONSTANTS=1` | The title's 174 MB constants heap opened in place (a second view of the same section) instead of copied every frame | no per-frame uploads/fills |
| 2 | `VICTORY_PORT_DESCRIPTORS=1` | Binary-patches the title's descriptor-table store instructions to report which slots they write, replacing a ~600,000-slot/frame scan | scan eliminated |
| 5 | `VICTORY_PORT_CBV=1` | Translated shaders read constant buffers as raw bytes in place | ~22,000 fills/frame → none; **-4.7 ms** |
| 6 | `VICTORY_PORT_GUARD=1` | Write-guard lock shared by faults and refreshes, claimed per 64 KiB block, submission planning runs beside it | title-thread lock waits 29 ms → ~2 ms/frame; **-2 ms** |
| 7 | `VICTORY_PORT_JOURNAL=1` | Heap-record asks at title submit; journal split into 64 independently-locked parts | submit-thread wait ~5-6 ms → ~0.3 ms; **-1 to -3 ms** |

With ports 1, 2, 5, 6, 7 all on, Series S / ray tracing off ran **~45 ms/frame
(~22 fps)** versus **57-75 ms (13-17 fps) on the same scene before the
ports**, on that one Windows/AMD test machine — **[self-reported]**, one
machine, not independently reproduced here. (Note for this repo's own
records: the port **numbering above — 1, 2, 5, 6, 7 — corrects an earlier,
wrong transcription in this project's working notes that had labeled GUARD
as "port #3"; it is #6, confirmed both in this README and independently in
`mandy`'s own source comments, §3.**)

## 3. The key finding: `mandy`/leonida already ships all five ports

This repository's actual target runtime — `ProjectLeonida/mandy`'s D3D12
layer (`leonida.exe`, local clone at `~/tools/mandy`, see
[pc-port-landscape.md §3.1](pc-port-landscape.md)) — **already contains
working implementations of all five renderer ports above**, ported from
Belobug/VIctory-Belobug-AMD with GPL attribution kept in the source, gated
behind off-by-default `LEONIDA_PORT_*` environment switches. Verified by
reading the source directly (2026-12-02):

| Port | leonida switch | Source | Attribution (in-file) |
|---|---|---|---|
| 1 — constants | `LEONIDA_PORT_CONSTANTS` | `leonida-gpu/src/port.rs` | "Ported from Belobug/VIctory-Belobug-AMD 86dc109 (renderer port 1, GPL-3.0)" |
| 2 — descriptors | `LEONIDA_PORT_DESCRIPTORS` | `leonida-gpu/src/port_descriptors.rs` + `leonida-loader/src/descriptor_sites.rs` | "Renderer port #2" |
| 5 — CBV | `LEONIDA_PORT_CBV` (+ `_PLACE`) | `leonida-gpu/src/port_cbv.rs` | "Ported from Belobug/VIctory-Belobug-AMD 3920dc2 (renderer port 5, GPL-3.0)" |
| 6 — guard | `LEONIDA_PORT_GUARD` (+ `_PLAN`) | `leonida-gpu/src/watch.rs` | "Renderer port #6" |
| 7 — journal | `LEONIDA_PORT_JOURNAL` | `leonida-gpu/src/port_journal.rs` | "Renderer port #7" |

This means the goal this repository has been pursuing — decompiling and
patching out unified-memory-emulation overhead for discrete RAM+GPU PCs — is,
for these five specific mechanisms, **already built and sitting unused** in
the runtime we launch through. The open question was never "build it,"
it is **"does it help on our hardware,"** and `mandy`'s own measurement log
(`docs/findings.md`, 1,805 lines, a six-core Ryzen 5 7600X / RTX 4060 Ti /
32 GB rig — a different vendor and class of hardware than the AMD 7900 XTX
machine in §2) answers that per-port, with real A/B numbers:

| Port | leonida verdict (NVIDIA, 2026-11-27/29) | Launcher default? |
|---|---|---|
| 1 — `PORT_CONSTANTS` | **Far worse: 290 ms/frame (3.4 fps)** — 31,000 CPU-side fills/frame read out of that memory, where the AMD card apparently did not pay this cost | **Off** everywhere |
| 2 — `PORT_DESCRIPTORS` | Small, consistent win: **-0.40 to -0.68 ms** (two runs, 2026-11-29) | **On** — `d3d12/scripts/play-nvidia.ps1:262` and `scripts/play-linux.sh:83` (`set_default`) both set it |
| 5 — `PORT_CBV` | **Never measured.** Zero mentions in `findings.md`; `docs/switches.md`'s auto-generated table shows it with no A/B run, no launcher assignment, and no findings entry (its "F" column is blank) | Off — untested gap, not a negative result |
| 6 — `PORT_GUARD` | First pass (22 phases, older build): no gain. Re-measured 2026-11-29 (147 phases): **-0.47 to -0.62 ms** median, submit-thread wait **-0.57 to -0.61 ms** | **On** in `play-nvidia.ps1:184` only — **not** set by `play-linux.sh` |
| 7 — `PORT_JOURNAL` | Measured once with `PORT_GUARD` (22 phases): no gain (83.7 ms neither, 91.4 ms journal alone) | Off everywhere |

Source: `~/tools/mandy/d3d12/docs/findings.md` lines 636-646 (initial A/B),
852-890 (constants-in-place cost restated), 1103-1113 (guard re-measurement),
1271-1274 (descriptors re-measurement); `~/tools/mandy/d3d12/docs/switches.md`
lines 80, 431-439; `~/tools/mandy/d3d12/scripts/play-nvidia.ps1` lines 166-262.
All read directly, 2026-12-02.

**Why port 1 flips from "no cost" on AMD to "3.4 fps" on NVIDIA** is stated
plainly in `findings.md` (line 884-887): what can safely stay resident on the
card "follows the console's own memory classes (write-combined garlic the CPU
rarely reads, coherent onion it reads), not a rule for all" — and the
32-bit graphics heap opened in place by port 1 gets re-read from the CPU side
31,000 times a frame on this rig, which the AMD test machine's driver/PCIe
path apparently absorbed far more cheaply. **This is the single most
important caution for anyone, including us, tempted to "just enable the
AMD fork's ports":** the mechanism is hardware/driver-dependent in a way the
source-level description does not warn about, and only A/B measurement on the
actual target card catches it.

## 4. What this means for our own launch configuration (updated 2026-12-02)

Our launch script (`~/leonida-tools/launch_tuned.sh`) calls
`~/tools/mandy/scripts/play-linux.sh`, which sets only **16** defaults of its
own (TEXTURE_NO_WAIT, RELAY=2, CARD_STEPS=2, DYNAMIC_SLOTS, PIPELINE_WAIT_MS,
RENDER_SCALE=0.5, OWN_UPSCALER, BVH_MISS, CARD_BUFFERS_MIN_MB=1,
CARD_BUFFERS_MB=1536, COMPOSE, NAN_SCRUB, AMBIENT_AIR=1.5, AMBIENT_MOST=2,
COPY_SCOPED=1, PORT_DESCRIPTORS=1). The Windows `play-nvidia.ps1` profile
(`d3d12/scripts/play-nvidia.ps1`, lines ~166–390) carries a **~45-switch
measured play-set** that our Linux path never sees. Our v7 script was missing
~30 of those, including the largest measured wins:
`INDEX_HEAP_SPANS=1` (−4.8 ms walking), `INDIRECT_BATCH=4` (−2.15 ms),
`FILL_TITLE=1` (kills 75 ms pipeline-emptying waits), `WC_NO_BACK=1`
(91→~81 ms), `CARD_BUFFERS_MIN_KB=64` (120.7→94.7 ms standing),
`SECTION_MB=16` (mapping 43.2→8.9 ms/frame), `STORE_BESIDE=1`
(−0.56/−2.36/−1.7 ms), `PORT_GUARD=1`, `TEXTURE_HASH_BACKOFF=1`,
`QUICK_FIND_WINDOWS=1`, plus the picture-correctness set (`PAIRED_FOR` 44
hashes, `EARLY_DEPTH`, `SHOW_AFTER`, `AMBIENT*`, `STATIC_SAMPLERS_LINEAR`).

**v8 (this session) closes that gap:** `launch_tuned.sh` now exports the full
play-set with per-switch measured-effect comments. Two corrections made along
the way:

- **`LEONIDA_SUBMIT_ASYNC=4` was a dead variable.** No such switch exists in
  source or `switches.md`. The real one is `LEONIDA_ASYNC_SUBMIT`, and its
  value must be exactly `"1"` (`leonida-gpu/src/queue/behind.rs:810`). It also
  turns on **automatically when `THIN=1`** (same line:
  `env ASYNC_SUBMIT==1 || thin::wanted()`), gated by `started()` which needs
  `late_free_present()` (= relay stage > 2) and `cuts()` (default on).
  Since `play-linux.sh` sets `LEONIDA_RELAY=2` → `relay()` true →
  `late_stage()=3`, **the async-submit prerequisites are already met in our
  launch path** — so `THIN=1` alone activates thin lists + async submit.
v8 exports both explicitly for clarity.
- **`PORT_GUARD` is now on for us.** v7 inherited it from nowhere (Linux
  path); v8 sets it explicitly per the §3 re-measurement (−0.47±0.18 ms).
- **`PORT_CBV` remains off** — genuinely untested territory (§6, item 2);
  flagged as the next A/B candidate.
- **`PORT_CONSTANTS` stays off** — catastrophic on NVIDIA (290 ms/frame,
  §3); hardware-dependent, do not enable without A/B on our 5060 Ti.

Pure-research mode is in effect: v8 is config-only, no game was launched this
session. User must test with the local AI model ejected (VRAM contention).

## 5. Other projects briefly touched this session

- **[arnoudstorm/VIctory-cycle-vi](https://github.com/arnoudstorm/VIctory-cycle-vi)**,
  accessed 2026-12-02 **[verified, README only]**: *"an experimental fork of
  VIctory and VIctory-NVIDIA, focused on improving graphics compatibility,
  memory efficiency, rendering correctness and performance across different
  hardware configurations,"* with the AMD Radeon **780M integrated GPU, 16 GB
  shared system memory**, as its primary target. Relevant to this repo's
  "smaller/integrated-GPU" tier interest, not re-verified beyond the README.
- **[eikkapine/jaxe](https://github.com/eikkapine/jaxe)**, accessed
  2026-12-02 **[verified, README only]**: "an Xbox Series compatibility layer
  for Windows PCs, NVIDIA build," with a separate AMD branch. The README
  fetched contains no mention of a `TEXTURE_DUE_CURSOR` switch or perf
  reports; a specific "jaxe perf report" claim carried in this project's
  prior working notes could not be re-confirmed this session and should be
  treated as **unverified** until a direct source is found (not repeated
  further in this document).
- **Trackers, re-checked live 2026-12-02:** the old community index
  [4lwayz/awesome-gta6-re](https://github.com/4lwayz/awesome-gta6-re), cited
  throughout `pc-port-landscape.md`, now returns **HTTP 404** — it is gone
  (takedown or rename, cause not determined). Live replacements confirmed
  working: **[portwatch-vi.xyz](https://portwatch-vi.xyz)** (community
  leaderboard scoring projects groundwork→playable, news of takedowns,
  explicitly "fan-made... not affiliated with... Rockstar Games, Take-Two or
  Microsoft") and **[vi.hails.app](https://vi.hails.app)** ("Port Tracker,"
  ~8,500 projects across ~2,400 games tracked, GTA VI featured, an 8-step
  playability ladder built from player-reported GitHub issue comments,
  updated every 10 minutes). `pc-port-landscape.md` §3's citation of
  `awesome_gta6_re.md` should be treated as dated/dead; see §6 for the
  follow-up edit made there.

## 6. Open questions / candidates for a future tuning pass

(Research only — nothing below has been attempted this session; v8 is pending
user test with AI model ejected.)

1. **`LEONIDA_PORT_CBV=1` (+ `_PLACE`) A/B** — the main open experiment.
   Genuinely untested territory per `findings.md`/`switches.md`; not a
   known-bad port the way `PORT_CONSTANTS` is. The AMD fork's own claim
   (−4.7 ms, ~22,000 fills/frame eliminated) is a different mechanism than
   port 1 (reads *constant buffers* in place, not the whole 32-bit graphics
   heap), so port 1's NVIDIA failure does not automatically predict its
   outcome. Use `LEONIDA_AB=PORT_CBV,<switch>` for runtime A/B toggling.
2. **v8 vs v7 A/B on our RTX 5060 Ti** — the full play-set is new to our
   launch path; confirm it doesn't regress anything and quantify the gain.
   `findings.md` gives every methodology detail (`LEONIDA_AB`, 4 s phases,
   medians over ~150 phases).
3. Do **not** enable `LEONIDA_PORT_CONSTANTS` without first checking whether
   our GPU class behaves like the 4060 Ti (catastrophic) or the 7900 XTX
   (free) — this is exactly the kind of hardware-dependent result that
   caused the 290 ms/frame regression on NVIDIA.
4. The Whiplash "virus" claim (§1) remains unverified either way; it should
   not be repeated as settled fact in any future doc, and no Whiplash
   binaries should be fetched or run (consistent with
   [CONTRIBUTING.md](../../CONTRIBUTING.md)'s no-game-content rule, which
   also covers not running untrusted third-party distributions).

## 7. Sources

Accessed 2026-12-02 unless noted:

1. [isaac-btw/AmericasLauncher issue #93](https://github.com/isaac-btw/AmericasLauncher/issues/93) — fetched full thread text (virus claim + dispute).
2. [NotHGM/save-garage](https://github.com/NotHGM/save-garage) README — fetched full text (Whiplash save format, `7952987A` folder, F1 IMPORT SAVE behavior).
3. [Ancient-Souzou/Whiplash-Contribution](https://github.com/Ancient-Souzou/Whiplash-Contribution) — repo description, license, README disclaimer; local shallow clone's `docs/UPSTREAM.md` read in full (the avatarmanz/VIctory-7900XTX historical README: renderer ports 1/2/5/6/7, measured table, credits).
4. `avatarmanz/VIctory-7900XTX` — original repo now 404; content read via the Whiplash-Contribution mirror above (item 3). Mirrors not independently checked: `HrHd/VIctory-7900XTX`, `TimSeah/victory-7900xtx`, `alvarez190/VIctory-7900XTX`.
5. `~/tools/mandy/d3d12/docs/findings.md` (local clone of `ProjectLeonida/mandy`) — read in full (1,805 lines) for this write-up; specific line citations in §3.
6. `~/tools/mandy/d3d12/docs/switches.md` — auto-generated switch reference, read for the Kind/A-B/Launcher/Findings columns of all five `LEONIDA_PORT_*` switches.
7. `~/tools/mandy/d3d12/scripts/play-nvidia.ps1`, `~/tools/mandy/scripts/play-linux.sh` — read for actual launcher defaults.
8. `~/tools/mandy/d3d12/crates/leonida-gpu/src/{port.rs, port_cbv.rs, port_descriptors.rs, port_journal.rs, watch.rs}` — read for in-source renderer-port numbering and GPL attribution.
9. [arnoudstorm/VIctory-cycle-vi](https://github.com/arnoudstorm/VIctory-cycle-vi) — README only.
10. [eikkapine/jaxe](https://github.com/eikkapine/jaxe) — README only; a specific "perf report"/`TEXTURE_DUE_CURSOR` claim from prior notes could not be reconfirmed and is flagged unverified, not asserted.
11. [portwatch-vi.xyz](https://portwatch-vi.xyz), [vi.hails.app](https://vi.hails.app) — confirmed live, summarized.
12. [4lwayz/awesome-gta6-re](https://github.com/4lwayz/awesome-gta6-re) — confirmed HTTP 404 (previously cited throughout `pc-port-landscape.md`).
