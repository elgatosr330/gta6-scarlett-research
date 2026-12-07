# Full capture: run of 2026-12-07 22:23-22:38 UTC

A complete, crash-free run captured while the machine was otherwise free.
Log preserved (3,030 lines) before the next launch truncates it.

Host: Ryzen 7 7700X (8C/16T), RTX 5060 Ti 16 GB (driver 610.57.04),
larp under Proton/umu, RT on, DLSS balanced, frame generation off,
Reflex boost. Output **3840x2160**, DLSS internal render **2224x1248**,
preset M.

## Health: this run did not crash

Seven distinct warnings, each firing exactly once. **No stall, no Xid, no
access violation.** For contrast the previous run died at Xid 109 after ~35
minutes; this one ran 15 minutes clean. No frequency baseline yet.

    settings.ini line 63: unknown key `antilag2`, ignored
    host DLL: outside the host policy, refused dll="rpcrt4.dll"
    no controls.ini found (default keybinds in use)
    host pads: from XInput ... SDL3.dll not loaded
    LARP_WINE_NO_SPARSE: no reserved buffers ...
    unordered buffer view: the host would refuse it, left null ...
    host view heap: title slots past N read a null slot ...

`a title slot past its end, not made` again fired **zero** times, confirming
the view-heap null slots are never actually read (see
`square-lighting-artifacts.md`).

## Timeline

    22:23-22:30   loading screen     13 draws    ~70 fps
    22:30:47      transition          6 draws     60 fps
    22:31-22:34   open world      1474-4504 draws  15-27 fps
    22:34+        cutscene          139 draws     60.0 fps (capped)

## The artifact appears in a trivially light scene

The clearest screenshot of the square/block artifact is from the **cutscene:
139 draws, locked 60.0 fps, 16.7 ms**. The GPU has headroom to spare there.

That rules out VRAM pressure, frame-time pressure and draw load as causes.
**It is a correctness bug, not a resource or timing one.**

### Morphology points at wave size

At close range the artifact is not tile-shaped patches but **short horizontal
blocks, roughly 8 px by 4 px, in rows** - displaced bright copies of
neighbouring pixels, on faces, clothing and distant foliage alike.

8 x 4 = 32 = one NVIDIA warp. The console is AMD RDNA (wave64); NVIDIA runs
wave32, and larp bridges that explicitly:

    emit/mod.rs:272   "A console wave64 compute program run as two host waves
                       of 32 that meet at a group barrier"
    emit/lower.rs:585 "...two host waves of 32 that exchange through LDS"
    emit/lower.rs:1556 wave_local(): whether each host wave may stand alone
    emit/bitcode/opt.rs:65 "...skips the exchange that asks which..."

`wave_local` is deliberately conservative - it refuses local waves when a
wave-wide value is used as anything but the allocation idiom - but it carries
a documented approximation:

> shortcut: `v_readfirstlane` of a value that differs between lanes is taken
> as it is (this host wave's first lane)

On the console "first lane" is lane 0 of 64. Split into two wave32s, the
upper half takes **lane 32's** value instead of lane 0's. A program relying on
that broadcast gets a different value across half its lanes - wrong results in
exactly 32-lane blocks.

**This is a hypothesis, not a measured cause.** No control has tested it.

There is no runtime knob: `host.rs:3121` sets the wave width from the
device's own `WaveLaneCountMax`, and `LARP_HOST_MAX_WAVE` is read only by the
offline `translate` subcommand (`apps/larp/src/translate.rs:182`). A
per-hash rule table exists (`emit/by_hash/whole.rs`) but holds only 30
entries - 9 `WaveWide`, 7 `WaveWideMade`, 7 `LanePairs`, 6 `ConsoleBranches`,
1 `LocalWaves` - so the general path is the analysis, not the table.

Testing it needs either `LARP_SHADER_REPLACE=0` (discriminates a replacement
fault from a translation fault: replacements bypass translation, so if the
artifact is in the wave lowering, disabling them should make it *no better
and possibly worse*) or a local build with `with_local_waves` forced off.

## Performance: the GPU is not the bottleneck

Heaviest open-world sample, 66 ms frames at 4,504 draws, 15 fps:

    graphics queue   12.62 ms  in 1283 kinds
    compute queue     0.00 ms  in 0 kinds
    between lists     9.876 ms   (longest single stretch 54.5 ms)
      a submission not yet sent          7.771 ms
      a submission sent and not begun    1.508 ms
    layer: DLSS upscaling  0.500 ms  (longest 5.85 ms)
    the card about 66% busy
    dropped per frame: 0 without a host pipeline (0 being made)

**The card does ~12.6 ms of work inside a 66 ms frame.** The rest is waiting,
most of it for a submission the CPU has not sent. Shader-level optimisation
cannot help a GPU that is already starved.

Two further points:

- **Async compute is entirely unused**: `compute queue 0.00 ms in 0 kinds` in
  every sample. Compute dispatches appear in the graphics queue's list, so
  all compute - the RT shadow programs included - is serialised behind
  graphics rather than overlapped.
- **Pipeline precompile is working**: `0 without a host pipeline (0 being
  made)` during play; only 8 `waited for its pipeline` events all run.

### Frame pacing is bimodal, not uniformly slow

    times between presents: shortest 10.4, median 16.7, 95th 65.2,
                            99th 68.6, longest 71.7 ms
    change frame to frame:  median 0.2, 95th 3.3, largest 55.5 ms

A clean 60 fps median punctuated by hitches to ~65-70 ms, with single
frame-to-frame jumps of 55 ms. The felt problem is the spikes, not the
average.

## The 7-minute loading screen is pipeline work

    22:23:42   84,710 pipelines queued ("being made")
    22:23-22:28  84,710 -> 82,823   (slow, ~6/s)
    22:28:46 -> 22:29:46  82,823 -> 31,691   (a cliff: ~51,000 in one minute)
    22:30:22   8
    22:30:27   0

The slow phase then the cliff suggests bulk cache resolution rather than
compilation throughout. Cost in CPU:

    14 larp-pipelines- threads x ~355 CPU-s each  ~= 4,970 CPU-s
    total process CPU over the run                 =  7,069 CPU-s
    => ~70% of all CPU this process spent went to pipelines

Process thread mix: 61 `title-main`, 16 `larp-pipelines-`, 4
`larp-card-clock`, 3 `vkd3d_queue`, 3 `vkd3d_fence`, plus `Bink` (video) and
`cuda-EvtHandlr`.

**The cache is already warm**, so this is the good case, not the cold one:

    ~/.cache/larp/blobs-84ffcd775d4e74cf:  94,013 files, 11 GB

`pipeline/blobs.rs` notes each blob is named by a hash that includes "the
translated shaders' code, **which changes when a translation does**" - so
upgrading larp (or changing its translation) invalidates this 11 GB cache and
buys another cold load.

### Correction worth recording

`ps` reported 843% CPU for the process, which is a **lifetime average**
inflated by the precompile phase. A 3-second delta during actual play gives
**247% - 2.5 cores of 16**. The process is not CPU-saturated while playing;
it was during loading.

## Memory: the plateau reproduced exactly

    22:29:46   proc  7,643 MB   copies     3    175 MB
    22:30:47   proc  8,605 MB   copies     4    175 MB
    22:31:48   proc 11,498 MB   copies 5,913  1,054 MB   <- world entry
    22:33:52   proc 11,231 MB   copies 5,745  1,066 MB
    22:36:53   proc 11,154 MB   copies 5,751  1,066 MB

Identical in shape to the crashed run: flat at 175 MB while loading, one step
at world entry, then flat with the count oscillating as copies are released
and remade. **Deterministic, not a leak** - the previous run's reading is
confirmed by reproduction.

VRAM held steady at 12,120 MB of a ~13,300 MB budget (**91%**) for the whole
play session. `nvidia-smi` at the same moment: 14,618 / 16,311 MiB total,
60% GPU utilisation, 88.9 W of 180 W, 48 C, SM 2820 MHz, P1. **Neither power
nor thermally limited.**

## Ray tracing

    host ray tracing: the device's ray-tracing tier tier=1.1
    host ray tracing: on, the triangles' positions are copied into a pool mb=512
    ray-tracing structure builder: the title's calls into it are hooked
      (prebuild, build, rehydrate, copy)
    bound xboxbvhbuilder.dll: 9 hle, 48 host, 0 title, 0 missing

Census from our patched binary: only **5** programs reported NOT LISTED this
run (4, 8 and 2 node tests), far fewer than the 18 seen earlier - host ray
query coverage is close to complete.

## Two levers found, neither yet pulled

1. **`LARP_WINE_NO_SPARSE`** is on by default under Wine ("NVIDIA GPU VA
   mapping crash"). Its cost, in its own words: "ray tracing's structure
   memory, positions' pool and streamed geometry's buffers are **made
   whole**" - i.e. fully committed rather than sparse, paid in VRAM, which is
   sitting at 91%. `LARP_WINE_NO_SPARSE=0` undoes it and risks the crash it
   exists to avoid.

2. **A second GPU is idle.** `nvidia-smi` shows an **RTX 2080 Ti at 15 MiB of
   11,264, 0% utilisation, 6 W** alongside the 5060 Ti. Anything else the
   machine needs to do with a GPU (video editing, encoding) can be pointed at
   it instead of contending with the game.

## The null UAV, in full

    unordered buffer view: the host would refuse it, left null
      format=39 first=10891040 count=0 stride=0 raw=true width=182452224

`format=39` is `DXGI_FORMAT_R32_TYPELESS`, raw, over a 174 MB range, with
`count=0` - a zero-element view, which is why the host refuses it. Fired once,
at 22:31:01, on entering the world. Still unexplained; low priority while it
stays at one occurrence.

# Part 2: full module review (game still running, 22:43)

Every module that logged, reviewed. Volumes: `host` 1762, `heapfeed` 1096,
`framewaits` 660, `cardzones` 440, `tablefill` 220, `descriptor::stage::ways`
220, `reflex` 136, `shader_replace` 88, `shadow` 57, then small ones.

## The stutter has a measured cause: CPU<->GPU serialisation

`framewaits` (which `LARP_CARD_TIMES` also switched on) measures the title's
own frame chain. Three scenes, same figures - a proper control:

| scene | fps | fence avg | fence max | blocking wait on frame event |
| --- | --- | --- | --- | --- |
| loading 22:27 | ~70 | 1.21 ms | 4.50 ms | 8.89 ms |
| cutscene 22:36 | 60 capped | 5.08 ms | 10.71 ms | 15.97 ms |
| heavy world 22:33 | 15-44 | 12.23 ms | **71.96 ms** | 13.83 ms |

"from the title's signal of a fence to the fence's value" peaking at **71.96
ms** matches the longest present interval (71.7 ms) and the largest
frame-to-frame jump (55.5 ms). In the cutscene the 15.97 ms wait **is** the
60 fps cap - the title is ahead, which is healthy. In the heavy scene it is
not a cap: the card is idle ~80% of the frame while the CPU waits up to 72 ms
for a fence.

Both sides idle, each waiting on the other. The draw histogram shows the
shape directly - draws recorded per millisecond after present:

    0 0 11 40 46 21 1 0 0 0 ... 0 1 513
        |__119 draws in 7 ms__|          |__513 draws "later" (>47 ms)__|
    ExecuteCommandLists begun: 2.6 in ms 0, then 0.8 in the last bucket

A burst of work, a ~40 ms gap, then the bulk. With only **3.5
`ExecuteCommandLists` per frame for 4,504 draws**, the frame round-trips
instead of pipelining.

## Where the CPU time goes per frame

`heapfeed` - the title's graphics heap mirrored into one card buffer. Its own
docs: the bytes "are taken from title memory into upload memory **at once, on
the caller's thread**", and ahead of every submission the queued copies go to
the copy queue and "the submission's queue **waits for them**".

    8.8 sends of 5,248.9 copies per frame
    coalesced: 830 begin before, 85 at it, 1,007 within 64 bytes,
               3,212 within 4096, 105 further -> 114.0 blocks

`tablefill` - descriptor tables from the title's fills:

    5,896 fills noted per frame; 5,358 transient tables built, 73 persistent
    52,462 entries, 14,094 views named by their bytes' place in the heap view
    3,613 binds made 17,919 entries readable

So each frame costs roughly **5,200 synchronous memcpys plus 5,400 descriptor
tables totalling 52,000 entries**, before the card can proceed. That is the
translation layer's structural cost and the reason the GPU starves. It also
explains `between lists: a submission sent and not begun, behind a wait for
the copy queue 1.166 ms` in the card-time report.

## Async compute is switched off deliberately, and that is probably right

`larp::subrender` at startup: "recording threads: 8 ... **async compute off**".
It is not conditional - `apps/larp/src/subrender.rs:794`:

    patch("async compute's switch", s.async_compute.rva, s.async_compute.old,
          &with_last(&s.async_compute, &[0]))?;

larp rewrites the title's `g_rdev_async_compute_enabled_q` from 1 to 0 every
run. The line above it assigns the context slot mask as `(1 << threads) - 1`,
so the added recording threads take the slots async compute would need: it is
a trade, 3 extra recording threads for the title's async compute.

Given the measured bottleneck is CPU-side submission, not GPU throughput,
trading async compute away for recording threads is likely the better side of
that trade here. The idle `compute queue 0.00 ms in 0 kinds` is a symptom of a
deliberate choice, **not an unexploited lever**.

### And the recording threads are already maxed

`LARP_SUBRENDER_WORKERS` looked like a lever - the CPU runs at only 2.5 of 16
cores during play - but `apps/larp/src/subrender.rs` caps it:

    // Eight at most: a recording thread's context takes a bit of a byte.
    let Some(threads) = asked((BUILT + s.added.len().min(MAX_ADDED)).min(8))

The log confirms 8 are already running (the build's 5 plus 3 added, index
bytes 21/22/23). **No headroom.**

## All six perf fast-paths are already on

    LARP_OPT_LIST_REUSE            command-list reset/recycle fast path
    LARP_OPT_COPY_BATCH            copy-upload batching & coalescing
    LARP_OPT_VIEW_MIRROR           descriptor view mirror fast path
    LARP_FAST_HEAP_TABLES          fast heap table cache
    LARP_OPT_RELEASE_HELD          non-blocking release_held + bounded COM reaper
    LARP_OPT_SKIP_UNTOUCHED_LISTS  skip submitting untouched title command lists

Nothing left switched off on that front.

## Audio is healthy - the original quest looks resolved under larp

The whole reason this project started was audio cutouts and an Opus stall
under mandy/leonida. This run:

    audio decoder connected streams=256 memory=1064960 options=1
    audio memory for the title from our allocator mb=401 at=0xd85f0000
    audio decoder: first packet decoded process=1 frames=648 bytes=160
    XMA decoder: thread (LARP_XMA_PRIORITY) priority=1
    first coprocessor command of this kind: 2, 5, 18, 7

No stall, no cutout, no error, in 20 minutes. Worth confirming by ear rather
than by log, but nothing in the layer is complaining.

## Smaller facts worth keeping

- `frame interval: asked by the title interval=16.667ms` - the title asks for
  60 fps; the cutscene hitting exactly 60.0 is the title's own pacing.
- `xmem: reserved low-4GiB cushion for 32-bit title allocations
  at=0x41be0000 size_mb=512`
- `LARP_TITLE_MEMORY=title|process` is set to `title=false`.
- `larp::hooks` installs three range-allocator fixes: the free-node check
  rejecting the -1 link ("the merge's wild write is unreachable from there"),
  the slot ensure running under the allocator's lock ("the race between
  workers is gone"), and a nodes/watermark report (capacity 5,603, watermark
  2,800).
- `larp_hle::vehicle`: keyboard driving on (W/S gas/brake), camera
  auto-center hook installed, F8 cycles auto/off/on.
- `larp_game::prompts::hook`: key caps drawn into the icon movie (26,769
  bytes) so prompts show keyboard keys.
- DLSS: NGX core from `C:\Windows\System32\_nvngx.dll`, preset M, flags
  0x4b, hdr=true, depth_inverted=true, auto_exposure=true. Frame generation
  available at 2x (DLSS/FSR) and up to 6x (MVFG) but off as configured.

## What this review changes about priorities

1. **The artifact is unaffected by any of this.** It appears in a 139-draw
   cutscene at a locked 60 fps. Still a correctness question, still pointing
   at the wave64 -> 2x wave32 lowering (Part 1).
2. **Performance work should target submission latency, not shaders.** The
   card does 12.6 ms of work in a 66 ms frame; fence round-trips reach 72 ms;
   the per-frame cost is ~5,200 copies and ~5,400 descriptor tables. Nothing
   in the shader path can recover a frame that is spent waiting.
3. **The obvious knobs are already pulled** - all six perf flags on,
   recording threads at the cap of 8, async compute traded away on purpose.
   Remaining gains would need changes inside the layer (fewer round-trips per
   frame, or copies moved off the caller's thread), not configuration.
