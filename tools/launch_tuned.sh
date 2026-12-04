#!/bin/bash
# Tuned launch for GTA 6 on discrete GPU (RTX 5060 Ti, 16 GB VRAM)
# Key optimization: increase texture budget so more textures stay in fast VRAM
# instead of being streamed from system RAM over PCIe.
#
# Based on mandy/ProjectLeonida play-nvidia.ps1 "speed set" + our Wine DXGI fixes.

export PATH="$HOME/leonida-tools/binwrap:$PATH"
# d3dcompiler_47=n: use MICROSOFT's real HLSL compiler, not Wine's builtin.
# Wine/Proton ship a vkd3d-derived d3dcompiler_47 that is INCOMPLETE. It rejects
# constructs leonida's own runtime-compiled shaders use, and a failed compile is
# not fatal -- it just drops work. Measured from a real run (2026-12-04):
#   E5005: Method 'InterlockedOr' is not defined on type 'RWByteAddressBuffer'
#     -> "no argument clamp: indirect execution dropped"  == the black world
#   E5005: Method 'Load' is not defined on type 'RWByteAddressBuffer'
#     -> "no batched argument clamp: records are clamped one at a time"
#   E5005: Method 'GetDimensions' is not defined on type 'RWTexture2D<float3>'
#     -> "no stand-in for the indirect light"
# All three compile clean against Microsoft's d3dcompiler_47.dll (verified with
# the unmodified shader sources). The native DLL must be present in the prefix:
#   ~/.local/share/leonida/prefix/drive_c/windows/system32/d3dcompiler_47.dll
# (Wine's builtin is ~217-370 KB; Microsoft's is ~4 MB. Backup of the builtin is
# kept beside it as d3dcompiler_47.dll.wine-builtin-bak.)
export WINEDLLOVERRIDES="dxgi=n;d3dcompiler_47=n"

_d3dc="${LEONIDA_WINEPREFIX:-$HOME/.local/share/leonida/prefix}/drive_c/windows/system32/d3dcompiler_47.dll"
if [ ! -f "$_d3dc" ] || [ "$(stat -c%s "$_d3dc" 2>/dev/null || echo 0)" -lt 1000000 ]; then
    echo "WARNING: $_d3dc is missing or looks like Wine's incomplete builtin (<1 MB)." >&2
    echo "         The world will render black: the indirect argument clamp will not compile." >&2
    echo "         Install Microsoft's d3dcompiler_47.dll (~4 MB) there." >&2
fi

# === vkd3d-proton 3.2.x (from Proton 11.0 bundle; v3.1 crashed in vkCreateComputePipelines on NVIDIA at world load) ===
export VKD3D_CONFIG=ignore_shared_fence  # NVIDIA world-load workaround (xcl-dev/xcl#916, #2140)

# === Display + Input (critical for NVIDIA) ===
# INERT (verified 2026-12-04): read only by mandy's separate C++ runtime/ tree,
# not by the Rust d3d12/ crates that scripts/leonida.exe is built from. No effect.
#export LEONIDA_D3D12=vulkan              # Explicit Vulkan backend
# INERT (verified 2026-12-04): read only by mandy's separate C++ runtime/ tree,
# not by the Rust d3d12/ crates that scripts/leonida.exe is built from. No effect.
#export LEONIDA_KEYBOARD_PAD=always       # Keyboard acts as Xbox controller (player 1)
# INERT (verified 2026-12-04): read only by mandy's separate C++ runtime/ tree,
# not by the Rust d3d12/ crates that scripts/leonida.exe is built from. No effect.
#export LEONIDA_RUMBLE=0                  # No rumble overhead

# === VRAM Budget Tuning (Wine reports ~1.6 GB budget; GPU has 16 GB) ===
export LEONIDA_TEXTURE_BUDGET_MB=10000   # Allow up to 10 GB of textures in VRAM
export LEONIDA_TEXTURE_KEEP=1            # Keep textures: 600s idle timeout when < 88% used
export LEONIDA_SPARE_CARD_MB=2048        # 2 GB spare for staging/upload buffers

# === Upload-ahead + scratch (Wine budget tier-downgrade fixes) ===
export LEONIDA_UPLOAD_AHEAD=1            # Pre-upload textures on copy queue before frame needs them
export LEONIDA_SCRATCH_CARD=1            # Per-frame constant buffers in VRAM via resizable BAR

# NOTE: LEONIDA_CARD_BUFFERS_MIN_MB defaults to 1 in play-linux.sh (do NOT override with 4)
# NOTE: LEONIDA_CARD_BUFFERS_MB defaults to 1536 in play-linux.sh

# === Windows in VRAM: two complementary mechanisms ===
# CARD_WINDOWS_MB: GPU reads vertex/index/constant data from VRAM (saves per-draw PCIe fetch)
#   Default 0 = every draw fetches over bus. Windows are ~2/3 of shared PC memory.
#   CPU side stays in RAM; only changed dwords upload before each submission.
export LEONIDA_CARD_WINDOWS_MB=2048

# WINDOWS_BAR_MB: CPU writes title memory directly into VRAM via resizable BAR (no copy)
# Requires BAR1 fully mapped (ours is 16 GB). Measured: 36→32 ms/frame by mandy team.
export LEONIDA_WINDOWS_BAR_MB=4096

# === Async submission: leonida's worker threads do replay + vkQueueSubmit, not the game's thread ===
# v8 CORRECTION (2026-12-03, verified in source): LEONIDA_SUBMIT_ASYNC was a DEAD var — no such
# switch exists. The real one is LEONIDA_ASYNC_SUBMIT=1 (queue/behind.rs:810), and it turns on
# AUTOMATICALLY when LEONIDA_THIN=1, provided the relay is at stage > 2 (play-linux.sh sets
# RELAY=2 → late_stage()=3 ✓) and list cuts are on (default ✓). So THIN below enables both.
# It was silently off in v4-v7; that is why our submit thread never left the title's thread.

# === NVIDIA device profile (from mandy docs: Linux/Wine/NVIDIA + Proton/NVIDIA reports) ===
# DEVICE_TYPE=6 = Series S: game renders at lower internal resolution than Series X default (7).
# Independent of --series-x presentation mode (that one fixes the two-plane YUV black screen).
# INERT (verified 2026-12-04): read only by mandy's separate C++ runtime/ tree,
# not by the Rust d3d12/ crates that scripts/leonida.exe is built from. No effect.
#export LEONIDA_DEVICE_TYPE=6
# INERT (verified 2026-12-04): read only by mandy's separate C++ runtime/ tree,
# not by the Rust d3d12/ crates that scripts/leonida.exe is built from. No effect.
#export LEONIDA_MAP_READBACK=1        # CPU reads of GPU targets see rendered texels (exposure stats)
# INERT (verified 2026-12-04): read only by mandy's separate C++ runtime/ tree,
# not by the Rust d3d12/ crates that scripts/leonida.exe is built from. No effect.
#export LEONIDA_FRAME_PACING=1        # device-owned frame interval slots 78-81 after first PresentX
# INERT (verified 2026-12-04): read only by mandy's separate C++ runtime/ tree,
# not by the Rust d3d12/ crates that scripts/leonida.exe is built from. No effect.
#export LEONIDA_PRESENT_NO_TEAR=1     # no-tear present path
# INERT (verified 2026-12-04): read only by mandy's separate C++ runtime/ tree,
# not by the Rust d3d12/ crates that scripts/leonida.exe is built from. No effect.
#export LEONIDA_SERIAL_BIG_COMPILES=0 # big pipelines compile side by side within budget, not serialized

# === Host-pipeline compilation (v9: REAL switches; the old COMPILE_THREADS/COMPILE_HEAVY_MAX were no-ops) ===
# PIPELINE_WORKERS = how many workers make pipelines. Default is already all logical cores
#   (make.rs:1051), so we are at max by default; set explicitly for clarity.
export LEONIDA_PIPELINE_WORKERS=16
# PIPELINE_BOOK=1 records every pipeline the title creates into cache/pipelines/known-pipelines.bin,
#   which `leonida warm` then precompiles ahead of a run. KEEP ON: it is what makes Layer 0 possible.
#   Cost is negligible (a bookkeeping list); the win is that `warm` has a complete pipeline list.
export LEONIDA_PIPELINE_BOOK=1
# WARM_LIBRARY=1 (default on): `leonida warm` stores what it made into the pipeline library so
#   later runs load it in a fraction of the time. Kept at default; noted here for completeness.
# export LEONIDA_WARM_LIBRARY=1

# === Stability: heal stray read-only title pages instead of crashing after 32 hits ===
# INERT (verified 2026-12-04): read only by mandy's separate C++ runtime/ tree,
# not by the Rust d3d12/ crates that scripts/leonida.exe is built from. No effect.
#export LEONIDA_STRAY_RO_HEAL=1

# === Shadow copy offload: CPU spends ~2 GB/frame comparing buffer writes; move to GPU ===
# SHADOW_GPU: aliased slot-133 shadow pages copied on GPU via VK_EXT_external_memory_host
#   (NVIDIA supports it; unimportable pages fall back to CPU automatically)
# SHADOW_JOIN: contiguous copy pieces merge into one GPU region
# SHADOW_ALIAS_MS=5000: from the AMD profile in mandy docs — bounds alias re-copy frequency
# INERT (verified 2026-12-04): read only by mandy's separate C++ runtime/ tree,
# not by the Rust d3d12/ crates that scripts/leonida.exe is built from. No effect.
#export LEONIDA_SHADOW_GPU=1
# INERT (verified 2026-12-04): read only by mandy's separate C++ runtime/ tree,
# not by the Rust d3d12/ crates that scripts/leonida.exe is built from. No effect.
#export LEONIDA_SHADOW_JOIN=1
# INERT (verified 2026-12-04): read only by mandy's separate C++ runtime/ tree,
# not by the Rust d3d12/ crates that scripts/leonida.exe is built from. No effect.
#export LEONIDA_SHADOW_ALIAS_MS=5000

# === Pipeline persistence (v9 CORRECTION) ===
# v5-v8 set LEONIDA_STARTUP_CACHE_CHECKPOINTS=1 — that switch DOES NOT EXIST in leonida
# (confirmed against the full 716-switch source list), so it was a no-op and no cache ever
# persisted. The REAL persistence is: (a) `leonida warm` precompiling known pipelines into the
# driver's per-name on-disk cache (see Layer 0 in docs/research/perf-optimization-plan.md), and
# (b) save_pipeline_cache() at clean teardown, which is blocked IN-PLAY when the library exceeds
# LEONIDA_LIBRARY_PLAY_SAVE_MB (default 256 MB) to avoid an 8.9 s frame stall while writing.
# We rely on `warm` for persistence; no fake checkpoint var.

# === Ahead split: record buffer views + textures in parallel threads ===
# Saves 8-13 ms/frame by not doing them sequentially.
export LEONIDA_AHEAD_SPLIT=1

# === Card reserve budgets: keep full buffer+window VRAM reservations ===
# Without this, CARD_WINDOWS_MB gets zeroed when textures fill the card.
export LEONIDA_CARD_RESERVE_BUDGETS=1

# === Texture no-wait: don't block texture reads on runtime remapping ===
# CRITICAL for gameplay: 150-360 refreshes/frame each waited for the mapping
# lock, causing 300-3708 ms frame stalls during world streaming.
export LEONIDA_TEXTURE_NO_WAIT=1

# === Join copies: merge consecutive buffer copies into one kernel call ===
# Saves ~19 ms/frame: 14,042 kernel calls/frame become far fewer.
export LEONIDA_JOIN_COPIES=1

# === Wide merge: 8-thread parallel buffer comparison/merge ===
# Speeds up CPU-side buffer landing with parallel threads.
export LEONIDA_WIDE_MERGE=1

# === v8: leonida's measured NVIDIA play-set, ported from d3d12/scripts/play-nvidia.ps1 (2026-12-03) ===
# play-linux.sh only sets 16 of the ~45 switches in that profile; the rest were missing from our
# launch entirely. Each line below is a maintainer-measured win (A/B, RTX 4060 Ti / RX 6800,
# Series X) with its effect noted. Values are leonida's own launcher defaults.

# --- Thin lists + async submission (the big structural one) ---
# THIN=1: list calls recorded not executed; worker threads translate beside the title's.
#   Measured: THIN=0 is WORSE (117.1 ms vs 95-104). Also auto-enables ASYNC_SUBMIT (relay on).
export LEONIDA_THIN=1
# 6 translating threads, not 8: the two idle ones cost 3.2 ms/frame of "woken, not running yet".
#   Measured: -0.83/-0.94 ms median standing (RTX 4060 Ti).
export LEONIDA_THIN_THREADS=6
export LEONIDA_JOIN_PARTS=8

# --- Per-frame copy/refresh path (submit-thread waits) ---
# INDIRECT_BATCH=4: indirect batch stays open past a program when safe.
#   Measured: -2.15 ms standing, -3.77 at setting 2 (RTX 4060 Ti, waterside save).
export LEONIDA_INDIRECT_BATCH=4
# INDEX_HEAP_SPANS: keep the buffer range of each host copy up to date as heap slots change.
#   Measured: -4.8 ms median walking (RX 6800) — largest single win in the play set.
export LEONIDA_INDEX_HEAP_SPANS=1
# COPY_SCOPED: a title copy forgets only the ahead-refreshed copies it touches, not all.
#   Measured: -2.2 ms median walking (RX 6800). (play-linux.sh already sets this; kept explicit.)
export LEONIDA_COPY_SCOPED=1
# RELAY_COPY: relay fetches come over the card's copy queue, not the draw queue.
export LEONIDA_RELAY_COPY=1
# FETCH_CHECK: copy-backs caught half-written are fetched again (torn.rs).
export LEONIDA_FETCH_CHECK=1
# FILL_TITLE: a small fill of upload memory the title wrote goes on without waiting for flights.
#   Measured: 75 ms pipeline-emptying waits every few frames → gone; -9 to -12 ms over moves.
export LEONIDA_FILL_TITLE=1
# WC_NO_BACK: what shaders write into host copies of write-combined memory (>=1 MiB) is not
#   copied back — the title never reads such memory on the CPU. Measured: 91.0 → ~81 ms median.
export LEONIDA_WC_NO_BACK=1
# TEXTURE_HASH_BACKOFF: a texture hashed the same four turns running is hashed one turn in 16.
#   Measured: -1.67/-0.76 ms median standing (RTX 4060 Ti).
export LEONIDA_TEXTURE_HASH_BACKOFF=1
# SECTION_MB=16: title pages in 16 MiB sections, not one section per gigabyte allocation.
#   Measured: mapping-change holds 43.2 → 8.9 ms/frame; frame mean 111.6 → 94.4 walking.
export LEONIDA_SECTION_MB=16
# STORE_BESIDE=1: a faulting store of the title's is done beside the guard, block stays read-only.
#   Measured: -0.56 standing @1440p, -2.36 @1080p, -1.7 walking (RTX 4060 Ti).
export LEONIDA_STORE_BESIDE=1
# PORT_GUARD=1 (renderer port #6): the write guards' one lock no longer serializes faults and
#   refreshes; claim per 64 KiB block, planning runs beside it.
#   Measured: -0.47 ± 0.18 ms median, submit thread -0.58 (RTX 4060 Ti, 147 phases).
export LEONIDA_PORT_GUARD=1
# PUBLISH_ASKED=1 (renderer port #8, OUR patch 2026-12-03): a successful kernel asking
#   (GetWriteWatch) now publishes its clean blocks, so the next frame's asks of memory that
#   nothing wrote are answered by the journal without going to the kernel again.
#   Why: steady-world log showed 658 kernel askings/frame scanning ~4.7 GB = ~340 ms on the
#   submit thread (99.2% of it unchanged); presents waited ~226 ms behind them → 5.4 fps cap.
#   Baseline A/B: game_run_tuned.log (v9, switch off) = 5.4 fps / median 183 ms steady world.
export LEONIDA_PUBLISH_ASKED=1
# PORT_DESCRIPTORS=1 (renderer port #2): title's descriptor stores report the slots they write;
#   no per-frame scan of ~600,000 slots. Measured: -3.4 ms median walking (RX 6800).
#   (play-linux.sh already sets this; kept explicit.)
export LEONIDA_PORT_DESCRIPTORS=1
# CARD_AWAKE=0: do NOT keep the card's clocks up between submissions — the card is 86-99% busy,
#   there is no idle to wake, and the loop costs +2.1 ms standing (RTX 4060 Ti).
export LEONIDA_CARD_AWAKE=0
# PLACED_TITLE: a copy at its place into bytes no shader wrote lately is the title's own;
#   what reads it in the same submission does not wait for every flight to land.
export LEONIDA_PLACED_TITLE=1
# QUICK_FIND_WINDOWS: asks for memory outside buffers remembered per thread (shadow.rs).
#   Measured: -2.4/-0.9 ms median over world phases (RX 6800, two sessions).
export LEONIDA_QUICK_FIND_WINDOWS=1
# INDIRECT_WINDOW + WIDE_BACK + CARD_REHASH_RUNS: play-set companions (indirect window views,
#   wide back copies, per-run card rehash). No standalone A/B in findings; part of the measured set.
export LEONIDA_INDIRECT_WINDOW=1
export LEONIDA_WIDE_BACK=1
export LEONIDA_CARD_REHASH_RUNS=1
# MAP_THREADS=1: mapping on one thread (the play-set value).
export LEONIDA_MAP_THREADS=1
# TITLE_PRIORITIES=0: do not raise the title's thread priorities (play-set value).
export LEONIDA_TITLE_PRIORITIES=0
# MEMORY_MAP=0: skip the diag build's 285,000-region address-space walk (1.06 s per 30 s).
export LEONIDA_MEMORY_MAP=0
# CARD_BUFFERS_MIN_KB=64: every title buffer >= 64 KiB gets its copy in card memory.
#   Measured: 120.7 → 94.7 ms standing, card time 64.1 → 33.9 (RTX 4060 Ti).
export LEONIDA_CARD_BUFFERS_MIN_KB=64

# --- Picture-correctness switches from the same measured set (cheap; keep the picture right) ---
export LEONIDA_ALIAS_DIRECT=1        # aliased-view copy goes texture→texture, not via buffer: -2.6 ms
export LEONIDA_EARLY_DEPTH=1         # console early depth test kept in pixel programs
export LEONIDA_SHOW_AFTER=1          # light stand-in stays on while rays are off (else shade black)
export LEONIDA_AMBIENT=0.8           # what the title left is kept up to 2x the estimate
export LEONIDA_REFLECT_MOST=0.5      # reflections no brighter than half the room's light
export LEONIDA_AMBIENT_ALPHA=4       # glass/particle/dust light capped at 4x ambient
export LEONIDA_STATIC_SAMPLERS_LINEAR='PS_Composite'  # tonemap grading tables read filtered (no banding)
# PAIRED_FOR: the ~30 shader hashes leonida translates in the paired (32-lane) form — shadows,
#   temporal resolves, decal defrag, particle emitters. Without it several passes are approximate
#   on 32-wide subgroups (cap came out black; white blotches in defrag). Play-set value.
export LEONIDA_PAIRED_FOR='ae0deeafe219c15c,407eca669212d400,18d957e62926ed3e,5e3dd99e0f067aee,57f1b81de55c2842,02384a60fda6f2d0,339d476c267c03c7,39998898c90889b2,c042a10ed3428758,c85cb6bc1cd8e2ad,c80d02ddc38ef279,be6ce5d849d51127,922e1d0ee1e19a85,1f1fbd86759b3da2,0ffd3b911e35e7d0,71883e40620a567a,3c9d23fa83d63d43,4031c6c05fa7ec48,bc76c37f9fa3672b,0a5ecfee6b79e13b,d3e5b737ea7cc150,55d2bce91ec9abcc,f8f712930c606707,40bc5fd052acfdf4,294e7cdd91ebd1f1,b7953a05b189dfc1,a53a7977fe762268,be14e72d86362031,0a5d4f9047b3dce4,8dd8d739047fe557,12b0005a30bc18a9,2620618869072a85,eb9a057a81d18c42,89ed0b981f99573c,b2711644ca5566cc,0903802745985664,ce2378e5e8711aad,136986812880cead,3c196d81eca7ff15,acf14a70f37fb012,f79824724d8e2daf,f0aa2b1e79275592,c4183d3cbee28e8e,2e92491c2ae5472b'
# DRED=faults: device-removed data keeps only the faulting address (less bookkeeping).
export LEONIDA_D3D12_DRED=faults

# === Renderer ports NOT enabled (measured verdicts, findings.md 2026-11-27/29) ===
# LEONIDA_PORT_CONSTANTS=1 — DO NOT ENABLE: 290 ms/frame (3.4 fps) on RTX 4060 Ti; 31,000
#   CPU-side fills/frame read out of the in-place heap. Won on the AMD 7900 XTX box instead.
# LEONIDA_PORT_JOURNAL=1 — no gain in leonida's A/B (83.7 vs 91.4 ms); off there, untested here.
# LEONIDA_PORT_CBV=1 (+_PLACE) — NEVER MEASURED by leonida; AMD fork claims -4.7 ms (~22k fills).
#   Next A/B candidate after the v8 set is validated (LEONIDA_AB=<s>,LEONIDA_PORT_CBV).

# === Copy-back elision: DISABLED for now (testing without it) ===
# export LEONIDA_COPYBACK_ELIDE=1

# === v7: per-present refresh (PRIMARY FPS lever, from leonida source d3d12_vulkan_device.cpp:22832) ===
# Default 0 = full refresh pass (writeback+mirror+shadows+flush+textures) on EVERY one of the
# ~24 submissions per frame. =1 brings slot-133 shadows, title windows and geometry copies up to
# date only on the first submission after each present. Tradeoff (per source comment): GPU reads
# of those regions are up to a frame behind — "wrong pixels, nothing the title waits for".
# INERT (verified 2026-12-04): read only by mandy's separate C++ runtime/ tree,
# not by the Rust d3d12/ crates that scripts/leonida.exe is built from. No effect.
#export LEONIDA_REFRESH_PER_FRAME=1
# Second-round options if FPS is still low (stale-data tradeoffs, test one at a time):
# export LEONIDA_REFRESH_MAPPED_TEXTURES=0   # skip mapped-texture page refresh on read
# export LEONIDA_TEXTURE_PAGE_CHECK=0        # skip page-validity check before texture reads

# === Wine page-probe off (verified on this machine, 2026-12-04) ===
# watch.rs asks Windows about a single page before the region around it. On Wine
# that question is almost never answerable: our own run logged 25 answered against
# 4,027 unanswered (0.6%) in one interval, and the region query it exists to avoid
# runs anyway -- so it is pure loss. Upstream defaults it ON because on real
# Windows it pays for itself.
export LEONIDA_PAGE_ASK=0

# === Ray tracing off (saves 60-91 ms/frame per mandy measurements) ===
RT_HASHES_FILE="$HOME/tools/mandy/d3d12/scripts/rt_off_hashes.txt"
if [ -f "$RT_HASHES_FILE" ]; then
    export LEONIDA_SKIP_PIPELINES=$(cat "$RT_HASHES_FILE")
fi

echo "=== Tuned Launch (v10: + port #8 PUBLISH_ASKED — kernel asks publish their clean blocks) ==="
echo "GPU: RTX 5060 Ti (16 GB VRAM)"
echo "Texture budget: ${LEONIDA_TEXTURE_BUDGET_MB} MB in VRAM"
echo "Spare card: ${LEONIDA_SPARE_CARD_MB} MB"
echo "Upload ahead: ${LEONIDA_UPLOAD_AHEAD}"
echo "Scratch card: ${LEONIDA_SCRATCH_CARD}"
echo "Card windows: ${LEONIDA_CARD_WINDOWS_MB} MB | Windows BAR: ${LEONIDA_WINDOWS_BAR_MB} MB"
echo "RT off: $([ -n "$LEONIDA_SKIP_PIPELINES" ] && echo 'YES ('$(echo "$LEONIDA_SKIP_PIPELINES" | tr ',' '\n' | wc -l)' shaders)' || echo 'NO')"
echo "========================="

cd "$HOME/tools/mandy/scripts"
GAME="${1:-$HOME/Documents/Grand Theft Auto VI/GTA6.Xbox.v1.0.2.1-CYBERLEEK/game_scarlett_patched.exe}"
# LOG overridable so A/B variants (v11a/b) each get their own file.
LOG="${LEONIDA_LOG:-$HOME/leonida-tools/game_run_tuned.log}"

# --series-x: Series S mode uses two-plane YUV presentation that fails on NVIDIA Vulkan.
# Series X uses standard single-plane path that works on all GPUs.
nohup ./play-linux.sh "$GAME" --series-x > "$LOG" 2>&1 </dev/null &
echo "Launched: $GAME (pid: $!)"
echo "Log: $LOG"
