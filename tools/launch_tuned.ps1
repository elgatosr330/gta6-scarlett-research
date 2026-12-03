#Requires -Version 5.1
<#
Tuned launch for GTA VI (Scarlett) on a discrete-RAM/GPU PC — NATIVE WINDOWS.
v10 equivalent of tools/launch_tuned.sh (the Linux/Wine launcher). Same measured
switch set; see that file's comments and docs/research/perf-optimization-plan.md
for what each one does and why.

Layout (all four DLLs must sit next to leonida.exe — native Windows prefers the
application directory, which is how DXVK's dxgi.dll replaces the system one):

    <leonida dir>\
        leonida.exe          ProjectLeonida/mandy d3d12 runtime (+ our Port #8 patch,
                             patches/leonida-port8-and-instrumentation-20261203.patch)
        d3d12.dll            vkd3d-proton 3.2.x (NOT the system D3D12)
        d3d12core.dll        vkd3d-proton 3.2.x
        dxgi.dll             DXVK 3.2 x64 (the swapchain fix, run-pipeline doc §4)

Usage:
    .\launch_tuned.ps1 -GameExe "C:\games\gta6\game_scarlett_master.exe"
    .\launch_tuned.ps1 -GameExe "..." -Console series-s     # two-plane YUV; NVIDIA needs series-x
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$GameExe,

    # Folder holding leonida.exe + the three DLLs. Default: next to this script.
    [string]$LeonidaDir = $PSScriptRoot,

    # series-x (single-plane present; the one that works on NVIDIA Vulkan) or series-s.
    [ValidateSet("series-x", "series-s")]
    [string]$Console = "series-x",

    # A/B variant: v10 is the baseline set; each other value adds exactly ONE switch
    # (mirrors the Linux wrappers tools/v11a_port_journal.sh etc.). One variable per run.
    [ValidateSet("v10", "v11a", "v11b", "v11c", "v12a")]
    [string]$Variant = "v10"
)

$ErrorActionPreference = "Stop"

# --- Layout check -------------------------------------------------------------
foreach ($f in @("leonida.exe", "d3d12.dll", "d3d12core.dll", "dxgi.dll")) {
    $p = Join-Path $LeonidaDir $f
    if (-not (Test-Path $p)) {
        Write-Host "MISSING: $p" -ForegroundColor Red
        Write-Host "  leonida.exe : build from ProjectLeonida/mandy d3d12/ (+ our patch)"
        Write-Host "  d3d12*.dll  : vkd3d-proton 3.2.x (e.g. from a Proton 11 bundle)"
        Write-Host "  dxgi.dll    : DXVK 3.2 x64 release"
        exit 1
    }
}
if (-not (Test-Path $GameExe)) { Write-Host "MISSING game exe: $GameExe"; exit 1 }

# --- The tuned set (mirrors launch_tuned.sh v10; comments there) ---------------
$env:VKD3D_CONFIG            = "ignore_shared_fence"   # NVIDIA world-load workaround (xcl-dev/xcl#916, #2140)
$env:LEONIDA_D3D12           = "vulkan"                # explicit Vulkan backend
$env:LEONIDA_KEYBOARD_PAD    = "always"                # keyboard acts as Xbox controller (player 1)
$env:LEONIDA_RUMBLE          = "0"

# VRAM budget (Wine reports a small budget; native Windows sees the real one — keep the values,
# they cap what leonida places on the card and were tuned against that behaviour).
$env:LEONIDA_TEXTURE_BUDGET_MB = "10000"
$env:LEONIDA_TEXTURE_KEEP      = "1"
$env:LEONIDA_SPARE_CARD_MB     = "2048"
$env:LEONIDA_UPLOAD_AHEAD      = "1"
$env:LEONIDA_SCRATCH_CARD      = "1"

# Windows in VRAM (resizable BAR; 16 GB BAR1 on our card)
$env:LEONIDA_CARD_WINDOWS_MB   = "2048"
$env:LEONIDA_WINDOWS_BAR_MB    = "4096"

# NVIDIA device profile + present path
$env:LEONIDA_DEVICE_TYPE       = "6"                   # Series S internal resolution
$env:LEONIDA_MAP_READBACK      = "1"
$env:LEONIDA_FRAME_PACING      = "1"
$env:LEONIDA_PRESENT_NO_TEAR   = "1"
$env:LEONIDA_SERIAL_BIG_COMPILES = "0"

# Pipeline persistence (Layer 0: `leonida warm` precompiles the book)
$env:LEONIDA_PIPELINE_WORKERS  = "16"
$env:LEONIDA_PIPELINE_BOOK     = "1"

# Stability + shadow offload
$env:LEONIDA_STRAY_RO_HEAL     = "1"
$env:LEONIDA_SHADOW_GPU        = "1"
$env:LEONIDA_SHADOW_JOIN       = "1"
$env:LEONIDA_SHADOW_ALIAS_MS   = "5000"

# Ahead split + card reserve + texture no-wait + join copies + wide merge
$env:LEONIDA_AHEAD_SPLIT           = "1"
$env:LEONIDA_CARD_RESERVE_BUDGETS  = "1"
$env:LEONIDA_TEXTURE_NO_WAIT       = "1"
$env:LEONIDA_JOIN_COPIES           = "1"
$env:LEONIDA_WIDE_MERGE            = "1"

# Thin lists + async submission (the big structural one)
$env:LEONIDA_THIN          = "1"
$env:LEONIDA_THIN_THREADS  = "6"
$env:LEONIDA_JOIN_PARTS    = "8"

# Per-frame copy/refresh path
$env:LEONIDA_INDIRECT_BATCH        = "4"
$env:LEONIDA_INDEX_HEAP_SPANS      = "1"
$env:LEONIDA_COPY_SCOPED           = "1"
$env:LEONIDA_RELAY_COPY            = "1"
$env:LEONIDA_FETCH_CHECK           = "1"
$env:LEONIDA_FILL_TITLE            = "1"
$env:LEONIDA_WC_NO_BACK            = "1"
$env:LEONIDA_TEXTURE_HASH_BACKOFF  = "1"
$env:LEONIDA_SECTION_MB            = "16"
$env:LEONIDA_STORE_BESIDE          = "1"

# Renderer ports (measured wins; see plan doc for the DO-NOT-ENABLE list)
$env:LEONIDA_PORT_GUARD      = "1"                     # port #6
$env:LEONIDA_PORT_DESCRIPTORS = "1"                    # port #2
$env:LEONIDA_PUBLISH_ASKED   = "1"                     # port #8 (OUR patch): kernel asks publish clean blocks
# NOT enabled by default (measured verdicts, see launch_tuned.sh):
# PORT_CONSTANTS (290 ms/frame regression on NVIDIA — never enable).

# --- A/B variants: exactly one extra switch each (single-variable protocol) -------
switch ($Variant) {
    "v11a" { $env:LEONIDA_PORT_JOURNAL = "1" }   # port #7; upstream re-measured -1.4 ms/frame 2026-12-02
    "v11b" { $env:LEONIDA_WIDE_HALF     = "1" }  # double ask-helper threads (fallback if watches barely move)
    "v11c" { $env:LEONIDA_SUBMIT_SENDER = "1" }  # sender thread offloads the submitting thread; -0.8/-2.0 ms upstream
    "v12a" { $env:LEONIDA_PORT_CBV      = "1" }  # port #5; in-place CBVs; only port never measured on NVIDIA
}

$env:LEONIDA_CARD_AWAKE          = "0"
$env:LEONIDA_PLACED_TITLE        = "1"
$env:LEONIDA_QUICK_FIND_WINDOWS  = "1"
$env:LEONIDA_INDIRECT_WINDOW     = "1"
$env:LEONIDA_WIDE_BACK           = "1"
$env:LEONIDA_CARD_REHASH_RUNS    = "1"
$env:LEONIDA_MAP_THREADS         = "1"
$env:LEONIDA_TITLE_PRIORITIES    = "0"
$env:LEONIDA_MEMORY_MAP          = "0"
$env:LEONIDA_CARD_BUFFERS_MIN_KB = "64"

# Picture-correctness set
$env:LEONIDA_ALIAS_DIRECT           = "1"
$env:LEONIDA_EARLY_DEPTH            = "1"
$env:LEONIDA_SHOW_AFTER             = "1"
$env:LEONIDA_AMBIENT                = "0.8"
$env:LEONIDA_REFLECT_MOST           = "0.5"
$env:LEONIDA_AMBIENT_ALPHA          = "4"
$env:LEONIDA_STATIC_SAMPLERS_LINEAR = "PS_Composite"
$env:LEONIDA_PAIRED_FOR = "ae0deeafe219c15c,407eca669212d400,18d957e62926ed3e,5e3dd99e0f067aee,57f1b81de55c2842,02384a60fda6f2d0,339d476c267c03c7,39998898c90889b2,c042a10ed3428758,c85cb6bc1cd8e2ad,c80d02ddc38ef279,be6ce5d849d51127,922e1d0ee1e19a85,1f1fbd86759b3da2,0ffd3b911e35e7d0,71883e40620a567a,3c9d23fa83d63d43,4031c6c05fa7ec48,bc76c37f9fa3672b,0a5ecfee6b79e13b,d3e5b737ea7cc150,55d2bce91ec9abcc,f8f712930c606707,40bc5fd052acfdf4,294e7cdd91ebd1f1,b7953a05b189dfc1,a53a7977fe762268,be14e72d86362031,0a5d4f9047b3dce4,8dd8d739047fe557,12b0005a30bc18a9,2620618869072a85,eb9a057a81d18c42,89ed0b981f99573c,b2711644ca5566cc,0903802745985664,ce2378e5e8711aad,136986812880cead,3c196d81eca7ff15,acf14a70f37fb012,f79824724d8e2daf,f0aa2b1e79275592,c4183d3cbee28e8e,2e92491c2ae5472b"
$env:LEONIDA_D3D12_DRED       = "faults"

# Per-present refresh (primary FPS lever; stale-data tradeoff documented in the .sh)
$env:LEONIDA_REFRESH_PER_FRAME = "1"

# Ray tracing off (60-91 ms/frame). Optional file of pipeline hashes, next to leonida.exe.
$rtHashes = Join-Path $LeonidaDir "rt_off_hashes.txt"
if (Test-Path $rtHashes) {
    $env:LEONIDA_SKIP_PIPELINES = ((Get-Content $rtHashes -Raw).Trim())
}

# --- Launch --------------------------------------------------------------------
Write-Host "=== Tuned Launch $Variant (native Windows, $Console) ==="
Write-Host "leonida : $(Join-Path $LeonidaDir 'leonida.exe')"
Write-Host "game    : $GameExe"
Write-Host "RT off  : $([bool]$env:LEONIDA_SKIP_PIPELINES)"

# Per-variant log so A/B runs never overwrite each other.
$log = Join-Path $PSScriptRoot "game_run_$Variant.log"
& (Join-Path $LeonidaDir "leonida.exe") run $GameExe --execute --console $Console *>&1 |
    Tee-Object -FilePath $log
Write-Host "Log: $log"
