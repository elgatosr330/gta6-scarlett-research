# Binary Structure Analysis — game_scarlett_master.exe

**Date:** 2026-12-04  
**Method:** pefile + capstone 5.0.7 static analysis  
**Binary size:** 120 MB total

## PE Section Layout

| Section | VA Start | VA End | Virtual Size | Raw Size | Purpose |
|---------|----------|--------|--------------|----------|---------|
| `.text` | `0x140001000` | `0x145F40966` | 95.2 MB | 95.2 MB | Executable code |
| `.rdata` | `0x145F41000` | `0x1467E1C0C` | 8.6 MB | 8.6 MB | Read-only data, thunks |
| `.data` | `0x1467E2000` | `0x14ABCE398` | 67.9 MB | 6.1 MB | Writable globals |
| `.pdata` | `0x14ABCF000` | `0x14AF3BBAC` | 3.4 MB | 3.4 MB | Exception data (Xbox fmt) |
| `.retplne` | `0x14AF3C000` | `0x14AF3C0E4` | 228 B | — | Return addr prediction |
| `.tls` | `0x14AF3D000` | `0x14AF3E481` | 5.6 KB | — | Thread-local storage |
| `.voltbl` | `0x14AF3F000` | `0x14AF3F724` | 1.8 KB | — | Volatile table (Xbox) |
| `.xbld` | `0x14AF40000` | `0x14AF406B9` | 1.7 KB | — | Xbox build metadata |
| `.reloc` | `0x14AF41000` | `0x14B06B350` | 1.2 MB | 1.2 MB | Relocations |

**Image base:** `0x140000000`  
**Entry point:** `0x1456A1EC8`

## Notable Xbox-Specific Sections

- **`.retplne`** — Return address prediction hints (Xbox Scylla CPU feature)
- **`.voltbl`** — Volatile data table; survives Xbox hibernate/resume cycles
- **`.xbld`** — Build metadata (version, region, build ID, content rating)

The `.data` section has a 67.9 MB virtual size but only 6.1 MB raw — the remaining ~62 MB is zero-filled BSS (uninitialized globals). This is where runtime-allocated data structures live.

## Import Table Summary (68 DLLs)

### Game-Critical Imports

| DLL | # Funcs | Role |
|-----|---------|------|
| `xmem.dll` | 12 | Xbox unified memory allocator |
| `d3d12_xs.dll` | 3 | D3D12 Xbox device/virtual-memory config |
| `XboxBvhBuilder.dll` | 7 | Ray tracing BVH (batched build/rehydrate) |
| `Bink2Scarlett.dll` | 23 | Video playback (cutscenes) |
| `GameInput.dll` | 1 | Xbox controller input |
| `chad.dll` | 5 | DSP audio streaming |
| `xapu.dll` | 5 | APU command queue |
| `AcpHal.dll` | 9 | Audio processing HAL |
| `amd_fidelityfx_loader_xbox.dll` | 4 | FSR upscaling |
| `xg_xs.dll` | 2 | GPU texture operations |
| `libHttpClient.GDK.dll` | 38 | Network/HTTP |

### Key Observation

Only **3** functions are imported from `d3d12_xs.dll`:
- `D3D12ConfigureVirtualMemoryX` — configures the unified virtual memory scheme
- `D3D12SerializeVersionedRootSignature` — root signature serialization
- `D3D12XboxCreateDevice` — device creation

The entire D3D12 runtime (device, command queues, resources, pipelines) is provided by the **leonida** translation layer loaded dynamically. The game binary only touches the Xbox-specific D3D12 extension surface directly.
