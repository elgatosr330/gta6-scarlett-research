# Run pipeline: GTA VI (Scarlett) on Linux and Windows via leonida

Status: **verified working on Linux** (2026-12-03): game boots, presents real
frames with real draw calls, stable at 60 fps in the title scene. Windows path
is documented from the same components; not exercised here.

This is the *run track* companion to [../research/uma-patch-plan.md](../research/uma-patch-plan.md).
It documents the exact recipe that makes `game_scarlett_master.exe` present on
a discrete-RAM/GPU PC, including the one non-obvious fix (DXVK's `dxgi.dll`).

## 1. What runs what

```
game_scarlett_master.exe   (the title; Xbox D3D12.X + xmem.dll APIs)
        │  hosted by
leonida.exe                (ProjectLeonida/mandy "d3d12/" runtime, Windows PE)
        │  translates D3D12.X → Vulkan via
vkd3d-proton 3.1           (bundled d3d12.dll + d3d12core.dll in the prefix)
        │  presents through
dxgi.dll                   ← DXVK 3.2's dxgi, NOT wine's builtin (the fix, §4)
        │  on top of
Wine 11 (flatpak org.winehq.Wine) + NVIDIA Vulkan ICD (or Mesa/lavapipe)
```

leonida keeps its own prefix (`~/.local/share/leonida/prefix`); the bundled
vkd3d-proton DLLs are copied in by `scripts/play-linux.sh` on each start and
preferred via `WINEDLLOVERRIDES=d3d12,d3d12core=n`.

## 2. Linux (verified)

Prereqs: Wine (flatpak build used here), a Vulkan ICD, the msvc/xwin cross
toolchain to build `leonida.exe` once (see repo README for toolchain notes).

```sh
# 0) one-time: build leonida.exe (cross-compiled PE32+) and stage it + vkd3d-proton
#    into scripts/ (play-linux.sh expects scripts/leonida.exe and
#    scripts/vkd3d-proton/{d3d12.dll,d3d12core.dll}).

# 1) one-time: install DXVK 3.2's dxgi.dll into leonida's prefix (§4 explains why)
PREFIX=~/.local/share/leonida/prefix/drive_c/windows/system32
mv $PREFIX/dxgi.dll $PREFIX/dxgi.wine.bak        # keep wine's original
cp /path/to/DXVK-3.2/x64/dxgi.dll $PREFIX/

# 2) run (series-s console profile is the default; --series-x for Series X)
cd <mandy>/scripts
WINEDLLOVERRIDES=dxgi=n ./play-linux.sh /path/to/game_scarlett_master.exe
```

First launch precompiles ~25.7k shaders (~45 s on our machine); the cache lives
in `~/.local/share/leonida/cache` (~1 GB) and makes later boots fast.

Useful env knobs (all read by leonida; defaults set by `play-linux.sh`):

| Var | Default | Effect |
|---|---|---|
| `LEONIDA_RENDER_SCALE` | 0.5 | internal render scale — the single biggest fps lever for a first run |
| `LEONIDA_CARD_BUFFERS_MB` | 1536 | VRAM budget for host textures/staging (the UMA→discrete throttle) |
| `LEONIDA_TEXTURE_NO_WAIT` | 1 | don't block on texture uploads |
| `LEONIDA_RELAY` / `LEONIDA_CARD_STEPS` | 2 / 2 | async fetch/copy lanes |
| `WINEDEBUG=+dxgi,+loaddll` | off | only when debugging the swapchain path |

## 3. Windows (native; documented, not yet exercised on this machine)

Same components, no Wine. Native Windows searches the application directory
before System32, so the three DLLs simply sit next to `leonida.exe` — that is
how DXVK's `dxgi.dll` replaces the system one (no `WINEDLLOVERRIDES` needed):

```
<leonida dir>\
    leonida.exe          d3d12 runtime; build from ProjectLeonida/mandy `d3d12/`
                         (+ this repo's patches/leonida-port8-and-instrumentation-20261203.patch
                          for the Port #8 write-watch publish + measurement hooks)
    d3d12.dll            vkd3d-proton 3.2.x (NOT the system D3D12)
    d3d12core.dll        vkd3d-proton 3.2.x
    dxgi.dll             DXVK 3.2 x64 (the swapchain fix, §4)
```

Launch (same CLI `play-linux.sh` uses under Wine):

```powershell
<leonida dir>\leonida.exe run C:\path\to\game_scarlett_master.exe --execute --console series-x
```

`--console series-x` is the one that works on NVIDIA Vulkan (single-plane present);
`series-s` uses two-plane YUV and black-screens there. Expect the same first-run
shader precompile (~25.7k shaders); the cache lives in `%LOCALAPPDATA%\leonida`
(override with `LEONIDA_CACHE_DIR`).

The tuned switch set from §2's Linux launcher is ported 1:1 to
`tools/launch_tuned.ps1` (this repo): it checks the DLL layout, exports every
measured `LEONIDA_*` value, and runs the same command with logging:

```powershell
.\tools\launch_tuned.ps1 -GameExe "C:\games\gta6\game_scarlett_master.exe"
```

Known differences to expect vs Linux: Wine's small reported VRAM budget does not
apply (the card reports its real 16 GB), so the `LEONIDA_TEXTURE_BUDGET_MB`-class
caps behave as plain limits; and the write-watch path is the native Windows
`GetWriteWatch` (no userfaultfd layer) — Port #8's ask-volume reduction matters at
least as much here.

## 4. The swapchain fix (why DXVK's dxgi.dll)

Symptom without it: crash at boot, `unhandled exception 0xc0000005` in
`wined3d.dll`, stack through wine's `dxgi!CreateSwapChainForHwnd`.

Root cause (disassembly-verified): leonida passes its **command queue** to
`CreateSwapChainForHwnd`. Wine's builtin dxgi QIs it as an `ID3D12CommandQueue`
(succeeds) and routes into wine's wined3d-based swapchain init, which calls
`vkd3d_instance_get_vk_instance(vkd3d_instance_from_device(device))` — and that
returns NULL for a device created by the *external* vkd3d-proton, not by wine's
own D3D12. NULL deref → crash at swapchain **creation**.

Fix: DXVK 3.2's `dxgi.dll` handles D3D12 presentation by QI'ing
`IDXGIVkSwapChainFactory` (GUID `e7d6c3ca-23a0-4e08-9f2f-ea5231df6633`) on the
passed object; vkd3d-proton 3.1 command queues implement it, so the swapchain is
created entirely outside wine's wined3d path. Wine prefers its builtin dxgi over
a prefix copy by default, hence `WINEDLLOVERRIDES=dxgi=n` (verified with
`+loaddll`: "builtin" without, "native" with).

Do **not** remove the vkd3d-proton DLLs and do **not** try wine's builtin D3D12:
leonida is designed around external vkd3d-proton + a DXGI that speaks
`IDXGIVkSwapChainFactory`.

## 5. Known-benign log noise

- `two-plane composer not made; showing base plane only (0x80004005)` — cosmetic
  path unavailable under this stack; the base plane still presents.
- `vkd3d-proton.cache: Failed to map read-only cache` — first-run cache creation.
- `OpenVR: Failed to locate module` — no VR, expected.
- `method not implemented object="command queue"` at shutdown — clean-exit path.

## 6. Observed performance (RTX 5060 Ti 16 GB, series-s profile)

- Title scene: **60 fps**, ~19 draws/frame, GPU ~11–12% busy → CPU/logic bound
  in that scene; the real test is an open-world spot.
- Texture state at title: card 961 MB used of ~1.6 GB budget; 481 textures
  placed in VRAM, 1179 (1.6 GB) still host-only — see the patch plan §5 for why
  that budget is the next lever.
