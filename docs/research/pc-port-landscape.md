# GTA VI on PC: port landscape, enforcement actions, and unified memory

Research write-up compiled 2026-12-01 using the web-research skill. Every
external claim below carries a source URL and access date; claims verified
against fetched primary-source text are marked **[verified]**, self-reported
numbers from project READMEs/indexes are marked **[self-reported]**.

Raw copies of the fetched primary sources (DMCA notice texts, project
READMEs) were kept in the session scratchpad during research and are not part
of this repository; the URLs below let anyone re-fetch them.

---

## 1. Timeline

| Date | Event | Source / confidence |
|---|---|---|
| 2026-11-20 | Xbox Series build of GTA VI "publicly distributed" (leak) | Take-Two DMCA notice text, [verified] — see §2. The leaked package analyzed in this repo is v1.0.2.1 (`GTA6.Xbox.v1.0.2.1-CYBERLEEK`). |
| 2026-11-23 | Executable becomes the focus of porting work; community index notes translation layers "active since the executable leaked on 2026-11-23" | [portwatch-vi.xyz](https://portwatch-vi.xyz) (live tracker, `data/tracker.json`), accessed 2026-12-02. Original source `4lwayz/awesome-gta6-re` now 404. |
| 2026-11-24 | Take-Two DMCA vs `ItsNotRexed/Leonida` — entire network of **3,007 repositories** disabled by GitHub | [verified] from the notice text (fetched copy); GitHub's processing note states the takedown was applied to "the entire network of 3,007 repositories" |
| 2026-11-28/30 | `mandy` ("Leonida Continued") maintainer measures open-world playability: 16–18 fps (RTX 4060 Ti), 14–16 fps (RX 6800) | [verified] from mandy README, accessed 2026-12-01 — see §3.1 |
| 2026-12-01 | Take-Two DMCA wave: the github.com/dmca December listing shows **12 Take-Two notices** that day, including against `Marvisak/VIctory` and its fork network (one fetched notice targets `TaynanGT/Vice-Tay`, a 156-repo network) | [verified] for the Vice-Tay notice text; the VIctory-specific takedown is per the github.com/dmca listing checked 2026-12-01 |
| 2026-12-03 | **GitHub disables `github.com/ProjectLeonida/mandy` itself (HTTP 451)** — this repository's own primary upstream (see §3.1), under the same original Leonida DMCA notice (2026-11-24) despite having continued under a new name/org for over a week. Project relocates (same code/history) to a self-hosted Forgejo instance: **[git.leonida.now/leonida/mandy](https://git.leonida.now/leonida/mandy)**. | [verified]: `github.com/ProjectLeonida/mandy` returns HTTP 451 "Unavailable For Legal Reasons" as of 2026-12-04 (checked live); `git.leonida.now/leonida/mandy` confirmed live same date — same description ("A continuation of Leonida, the Xbox > PC port interface for GTA VI"), same GPLv3 license, same credits crediting "Leonida by NotRexed and contributors," 239 branches, 18,860 commits (ahead of this repo's local clone's base `f37c4a87d`, 2026-12-02). **Action needed**: this repo's local `~/tools/mandy` clone still has `origin` pointing at the dead GitHub URL — repoint before the next `git fetch`/rebase (see Layer 4d in [perf-optimization-plan.md](perf-optimization-plan.md)). |

## 2. Legal landscape (what Take-Two actually targets)

Both fetched DMCA notices are from Take-Two's IP Enforcement Team and cite
Rockstar Games ToS §2.3 ("…you may not … disassemble, decompile, decrypt, hack,
derive source code from, reverse engineer, modify, create derivative works…").
The two notices differ in legal theory:

- **Leonida notice (2026-11-24)** — frames the project as a *derivative work*
  that "reproduces copyrighted expression" and whose README "requires Xbox
  Series game files as input." It explicitly attacks the bring-your-own-files
  framing: *"The instruction to 'bring your own files' attempts to shift the
  responsibility for supplying files to the user … This is intentionally
  misleading — the timing of the project and its explicit focus on Grand Theft
  Auto establish that the 'files' the user must provide are the unauthorized
  GTA VI files."*
- **Vice-Tay notice (2026-12-01)** — broader statutory theory: 17 U.S.C.
  §106(1)–(3) (reproduction, derivative works, distribution) plus §1201
  (circumvention of technical protection measures), aimed at "decompiling,
  translating, and recompiling these leaked console binaries into an
  unauthorized, functioning PC build."

**Implications for this repository.** Take-Two's stated argument targets
projects that *require the leaked files as input to run the game* — i.e. port
runtimes. This repo is a different category: format documentation, analysis of
publicly observable structure, and tools that read key material **at runtime
from a user-supplied copy** (the same pattern used by the surviving tooling
ecosystem — per the community index, "several tools … also decrypt it using key
material read at runtime from your own copy of the executable; none ship a
key"). No game content, no keys, no runnable game. That said: enforcement is
active and expanding (12 notices in one day), so contributors should keep this
repo strictly in the docs+tools category — see [CONTRIBUTING.md](../../CONTRIBUTING.md).

## 3. The port ecosystem (state of play, 2026-12-01)

The community tracker [portwatch-vi.xyz](https://portwatch-vi.xyz)
(`data/tracker.json`, 45 efforts tracked) is the best single map (the original
`4lwayz/awesome-gta6-re` index now 404s); its summary line: *"surviving VIctory forks lead
at up to ~44 rendered fps at 1080p on Linux (VIctory-xmem with patched RADV
zero-copy memory) and 25–30+ fps on Windows … plus forks for 4 GB cards, Intel
Arc, 4-core CPUs, and Polaris GPUs; independent C# runtime five-star-recomp
reaches first prison control at ~4 fps."**

> **Update 2026-12-02**: the community index cited throughout this section
> (`4lwayz/awesome-gta6-re`) now returns HTTP 404 — confirmed dead, cause not
> determined. Live replacements: [portwatch-vi.xyz](https://portwatch-vi.xyz),
> [vi.hails.app](https://vi.hails.app). See
> [project-whiplash-and-similar.md](project-whiplash-and-similar.md) for
> that check and for "Whiplash" (a prebuilt VIctory-lineage distribution, not
> a repo) plus a deep dive on one specific finding: `mandy`'s own D3D12
> runtime already ships, off by default, all five "renderer port" patches
> the AMD `VIctory-7900XTX` fork is built around — and leonida's own
> measurement log shows one of them (`LEONIDA_PORT_CONSTANTS`) is actively
> harmful on NVIDIA (290 ms/frame) despite being free on the AMD rig it was
> built for.

### 3.1 mandy — "Leonida Continued" ([ProjectLeonida/mandy](https://git.leonida.now/leonida/mandy) (moved from GitHub 2026-12-03, DMCA'd — see §1 timeline), GPLv3)

The continuation of the DMCA'd Leonida project. Verified from its README
(accessed 2026-12-01):

- **Architecture**: the console CPU is x86-64, so *"the game's own code is
  loaded and run natively; the console's system software is reimplemented, and
  its graphics programs are translated for the PC's graphics card."* The
  playable path is a Direct3D 12 runtime (`leonida.exe`) that "grew from
  VIctory and its forks"; it builds itself on your machine and translates the
  game's shaders itself.
- **Ships no game, keys, or executable** — explicit BYO-copy stance (the same
  stance Take-Two attacked in Leonida; **this did not save it from the same
  fate** — see the 2026-12-03 takedown in §1 and the timeline row above. The
  project is up again at `git.leonida.now`, off GitHub.).
- **Status (maintainer-measured, 2026-11-28/30)**: open-world playable at
  **16–18 rendered fps** on RTX 4060 Ti 16 GB / Ryzen 5 7600X (Series X
  profile, ~10,500 draws/frame); **14–16 fps** walking downtown on RX 6800.
  Goal of a steady 30 fps *not reached*. Profiling: GPU busy ~92% of the frame;
  the submission thread takes ~56 ms — "both have to fall for 30."
- **Shader pipeline**: all **26,503** native RDNA2 shaders carved from
  `shaders.rpf`, disassembled with LLVM, translated to SPIR-V (2,236 vertex /
  12,101 pixel / 2,689 compute / 9,282 mesh / 195 geometry), all passing
  `spirv-val`. 23,841 are wave64: exact on AMD's 64-wide subgroups; on NVIDIA/
  Intel 32-wide subgroups, cross-half wave ops in vertex/pixel/geometry shaders
  remain approximate.
- **Asset export**: 382,781 models as OBJ (343,327 from `levels.rpf`); texture
  dictionaries + world pools as DDS with BCPack decoded for BC1–BC7 where the
  compression history is known; AWC audio banks exported (Opus/PCM/XMA2).
- Community: [discord.gg/GrandTheftPC](https://discord.gg/GrandTheftPC),
  Telegram `mandyport`.

### 3.2 VIctory and its forks ([Marvisak/VIctory](https://github.com/Marvisak/VIctory) — DMCA'd 2026-12-01)

The original loader/runtime that mandy's D3D12 path grew from; now taken down
with its fork network (per the github.com/dmca listing, checked 2026-12-01).
Surviving forks indexed by the community list include `foxhound`,
`VIctory-xmem`, `Broadside-RT` (native RTX-core ray tracing on Windows),
`VIctory-LITE`, `cool_fox`, and others.

### 3.3 VIctory-xmem — the zero-copy unified-memory port ([lobomfz/VIctory-xmem](https://github.com/lobomfz/VIctory-xmem), GPL-3.0)

**This is the single most relevant project to this repository's stated goal.**
Verified from its README (accessed 2026-12-01):

> "A patched RADV maps the title's memory straight into the GPU, the way the
> console shares it, so nothing is copied back and forth every frame."

- **~44 rendered fps at 1080p** (Series X profile, RT off) on RX 9070 XT +
  Ryzen 9 5950X, Arch Linux / Wine 11.22 — the fastest published result.
- Ships `patches/` for Mesa (RADV), vkd3d-proton, and Wine; builds everything
  from source via `setup.sh`.
- **Residency paging system** (the part worth studying in depth) — its knobs
  read like a spec for exactly the subsystem this repo wants to rebuild:
  - `VICTORY_PAGES=0` — "title memory stays where it starts, RAM or card"
    (i.e. the pager is opt-in; pages can live on either side).
  - `VICTORY_PAGE_PASS_MS` / `VICTORY_PAGE_MOVE_MB` — paging interval and per-
    pass migration budget, defaults **400 ms** and **32 MiB**.
  - `VICTORY_PAGE_ADAPTIVE=1` — "adjust the discretionary page budget using
    migration time and render-thread present intervals."
  - Residency log reports "the number of pages demoted after a CPU access
    within two seconds of promotion" (thrash detection).
  - `VICTORY_POOL_MOVE=1` — "drain occupied texture blocks under VRAM pressure."
  - `VICTORY_CARD_PULL=0` — "the CPU reads title memory on the card itself
    (~100 MB/s) instead of by the card's copies" (zero-copy CPU read path).
  - `KEEP_FREE=4096/8192` MiB — RAM left to the host; "the game gets what is
    available less this, and stutters under 12 GiB."

### 3.4 Other memory-model work (from the community index, [self-reported] unless noted)

| Project | What it does for the memory model |
|---|---|
| [OpenEra](https://github.com/PlutonusDev/OpenEra) (C++20, GPL-3.0) | Clean-room GDK compatibility layer: own PE loader, console system-module shims, "a D3D12.X → D3D12 mapping with **unified memory arenas** (v0.1.3)" and an RDNA2→DXIL path; per-function API coverage map. Not GTA-specific, early — no GTA VI result claimed yet. |
| [victory-memory-stack](https://github.com/skornuta/victory-memory-stack) | Patch series for any VIctory fork (each patch behind an off-by-default switch, with a porting guide). On RTX 5080 at Series X 4K: VRAM ~12.6 → **8.55 GB**, private commit ~26 → 20.5 GB at the same frame rate and picture (self-reported, one machine). |
| [cool_fox](https://github.com/DoubleGhosty/cool_fox) | "Defers texture work under memory pressure, allocates mip levels on demand (**up to 3 GB VRAM saved**)"; ships a 4 GB preset (`-SkipRayWork` cuts RTX 3050 4 GB GPU time from 128 → 67 ms). |
| [VIctory-LITE](https://github.com/vix0e0e/VIctory-LITE) | Targets **4 GB VRAM / 16 GB RAM** (GTX 1650): texture mip caps, half-resolution 3D with 1080p menus, WDDM shared-memory guards. Reports 6.9 fps avg on that hardware. |
| five-star-recomp | Independent C# runtime; first prison control at ~4 fps — useful as an architecture contrast, not a performance reference. (Original index link dead.) |

Trackers worth watching: [PortWatch VI](https://portwatch-vi.xyz)
(single ladder + DMCA log, `data/tracker.json`), [Port Tracker](https://vi.hails.app/)
(ranks ~8,500 ports across ~2,400 games every ten minutes from multi-user GitHub
issue confirmations), [Does Leonida Boot?](https://doesleonidaboot.com/race).

## 4. Unified memory on Scarlett — what the game actually assumes

### 4.1 The console model (public spec)

Xbox Series X: **16 GB GDDR6 unified memory** shared by CPU and GPU
(gfx103x, RDNA2), with roughly **10 GB at ~10 GB/s reserved for the title**
and the remainder for the system. There is one address space: the game's code
allocates a heap, the CPU dereferences pointers in it directly, and the GPU
reads/writes the same physical memory through descriptors — no staging copies,
no separate VRAM budget, no "does this fit on the card?" question at
allocation time. (Publicly reported hardware spec; treat exact split numbers as
medium-confidence.)

### 4.2 Local evidence from the leaked build (verified in this repo)

From [docs/findings.md](../findings.md):

- `game_scarlett_master.exe` imports **`xmem.dll`** (the console memory
  manager API — all title allocations go through it) and **`d3d12_xs.dll`**
  (DirectX 12 on Xbox, the D3D12.X surface that exposes the single address
  space). Full import table: [`data/inspect-pe-imports.json`](../../data/inspect-pe-imports.json).
- The shipped `MicrosoftGame.Config` sets VM config **`AnacondaTitleMemory =
  Advanced`** — Microsoft's "advanced" title-memory mode, i.e. the game is
  built against the full xmem allocation model rather than a simple linear
  heap.
- The asset inventory (§4 of findings) shows why this matters: ~249 GB stored
  across 1,037,182 entries streamed from RPF9 archives into that one heap —
  texture pools (`.ttpf`/BCPack), BVH4 collision stores, AWC audio banks. The
  game streams everything through xmem-managed memory and lets the GPU consume
  it in place.

### 4.3 Why this breaks on discrete-RAM/GPU PCs

1. **Two address spaces.** CPU pointers are not GPU-visible and vice versa.
   Every allocation the game makes "in unified memory" must be backed by
   *something* the GPU can see, or mirrored with copies — which is exactly the
   per-frame copy traffic that kills naive ports.
2. **VRAM budget.** The title expects ~10 GB of addressable memory at 10 GB/s.
   A "simple gaming PC" may have 8–16 GB VRAM total, shared with the desktop
   compositor (WDDM) or other allocations. You cannot just commit everything.
3. **Allocation semantics.** xmem gives alignment/granularity/zeroing
   guarantees and a single VA range; D3D12 committed resources and Vulkan
   device memory have different rules, and descriptor sets must be rebuilt
   when backing storage moves.
4. **Bandwidth is not the main problem** — PCIe Gen4 x16 (~32 GB/s) beats the
   console's 10 GB/s. The real costs are (a) copy *traffic* from a wrong
   residency decision, (b) page faults / migration stalls on the render path,
   and (c) descriptor churn. This is why the best results come from
   **residency management**, not faster copies.

## 5. Rebuild blueprint: unified-memory behavior on discrete GPUs

Goal (per repo owner): decompile/analyze the game's UMA-utilizing systems and
rebuild them so the title performs well on PCs with separate RAM and GPU
memory — including modest cards.

**Recommendation: do not build from scratch.** VIctory-xmem already implements
the hard part (zero-copy mapping + residency paging) and publishes its Mesa/
RADV patches; OpenEra is building the clean-room D3D12.X→D3D12 arena layer.
The highest-leverage work this repo can contribute:

### Phase 0 — Instrument & document (this repo's home turf)

- Enumerate every `XMem*` import in `game_scarlett_master.exe` and classify
  call sites (allocation size distribution, alignment requirements, zeroing,
  CPU-vs-GPU access flags). The import table is already checked in
  (`data/inspect-pe-imports.json`); the next step is disassembling the call
  graph around them. This produces the *spec* of what a replacement xmem must
  honor — and it's pure analysis, publishable here.
- Map `d3d12_xs.dll` (D3D12.X) vtable usage: which resource states / heap
  types / descriptor patterns the game actually uses. (GTA6-BootTest's
  `REPORT.md`, cited in the community index, documents D3D12.X vtable slots and
  xmem semantics it found — cross-check against our own disassembly.)
- Document the streaming pipeline: how RPF9 entries land in the title heap
  (we already have every archive's full entry catalog; payload decryption for
  member-level extraction is the open item noted in findings §3).

### Phase 1 — Memory manager replacement (the core rebuild)

Model it on what xmem-xmem proves works:

1. **Backing store**: one large GPU-visible pool. On AMD/Linux, follow
   VIctory-xmem's patched-RADV approach (map title memory straight into the
   GPU). On Windows/D3D12, use a committed buffer pool + `VMA`-style allocator;
   on constrained cards, back cold regions with system RAM and only map hot
   pages (OpenEra's "unified memory arenas" is the reference design for this
   split).
2. **Residency manager**: page-granular promotion/demotion with a per-pass
   migration budget (xmem-xmem defaults: 400 ms pass, 32 MiB/pass), adaptive
   budgeting from measured migration time and present intervals, and thrash
   detection (demote pages the CPU re-touches within ~2 s of promotion).
3. **Zero-copy fast path** for hot pages (CPU reads directly from card memory;
   xmem-xmem measures ~100 MB/s for this), copy-based fallback for cold ones.
4. **VRAM-pressure policy**: on-demand mip allocation and texture-block
   draining under pressure are the techniques cool_fox / victory-memory-stack /
   VIctory-LITE use to make 4–8 GB cards viable — adopt their knobs as a
   starting point rather than inventing new ones.

### Phase 2 — Graphics & shader path

- D3D12.X → D3D12 (Windows) or vkd3d-proton/Vulkan (Linux), with descriptor
  translation that survives page moves (rebuild descriptor sets on promotion).
- RDNA2 → DXIL/SPIR-V: mandy has already translated all 26,503 shaders and
  published the pipeline; this repo's [RDNA2→DXIL lifter design](../shaders/rdna2-dxil-lifter-design.md)
  documents an independent lifter approach. wave64 cross-half ops on 32-wide
  subgroups remain the known approximation gap (mandy README).

### Phase 3 — Measure like the maintainers do

Report: rendered fps at a fixed save/spot, GPU busy % of frame, submission-
thread ms, VRAM high-water mark, page-migration MB/s. mandy's status table and
xmem-xmem's residency log are the templates; without these numbers a "UMA
rebuild" claim is unverifiable.

### What this repo ships today toward that goal

| Artifact | Role in the blueprint |
|---|---|
| [docs/findings.md](../findings.md) | Verified build identity, import surface (xmem/d3d12_xs), VM config, full asset inventory — the ground truth for Phase 0. |
| [docs/formats/rpf9-crypto-scarlett-1.0.2.1.md](formats/rpf9-crypto-scarlett-1.0.2.1.md) + `tools/rpf9_decrypt.py` | Decrypt any selector-9 archive header from a user-supplied exe — needed to study streaming payloads (Phase 0). |
| [docs/formats/](formats/) name-hash specs + `tools/make_name_dict.py` | Resolve every entry hash to names; the inventory in findings §4 is built on this. |
| [data/inspect-pe-*.json](../../data/) | Checked-in PE analysis (imports, certs, load config) — no game binary needed to read them. |

## 6. Sources

Accessed 2026-12-01 unless noted:

1. Take-Two DMCA notice vs `ItsNotRexed/Leonida`, 2026-11-24 (fetched full text;
   GitHub processed it against the 3,007-repo network). Reference copy of the
   project before takedown: [avivetech/Leonida](https://github.com/avivetech/Leonida)
   (final commit `de4c373`, 2026-11-23).
2. Take-Two DMCA notice vs `TaynanGT/Vice-Tay` + fork network, 2026-12-01
   (fetched full text; 156-repo network). The github.com/dmca December listing
   shows 12 Take-Two notices that day including the VIctory network.
3. [ProjectLeonida/mandy](https://git.leonida.now/leonida/mandy) (moved from GitHub 2026-12-03, DMCA'd — see §1 timeline) README —
   fetched full text (architecture, status numbers, shader pipeline, asset
   export). GPLv3.
4. [lobomfz/VIctory-xmem](https://github.com/lobomfz/VIctory-xmem) README —
   fetched full text (zero-copy RADV mapping, residency paging knobs, 44 fps
   result). GPL-3.0-or-later.
5. [portwatch-vi.xyz](https://portwatch-vi.xyz) community tracker
   (`data/tracker.json`, 45 efforts; verified live 2026-12-02) — ecosystem map,
   fork FPS numbers, OpenEra / victory-memory-stack / cool_fox / VIctory-LITE
   entries. Original `4lwayz/awesome-gta6-re` index now HTTP 404 (confirmed
   2026-12-02). Self-reported project numbers are attributed as such above.
6. Local analysis: [docs/findings.md](../findings.md), `data/inspect-pe-*.json`
   (this repository).
