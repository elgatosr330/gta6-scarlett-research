# XMem / UMA call-site inventory — game_scarlett_master.exe v1.0.2.1

## 0. Analysis (what the 74 sites mean)

Calling convention used below: `XMemVirtualAlloc(base=RCX, size=RDX, kind=R8, flags=R9, protect=[rsp+28])`.
`kind` carries Windows-style allocation bits (`0x2000`=RESERVE, `0x1000`=COMMIT) plus console bits
(`0x40000`=64 KiB pages, `0x20000000`=GPU-reachable pool); `flags` carries the address-space field
(bit 2 = 32-bit addresses; bits 12–14 = address width, per leonida's `address_range`).

### The game's unified-memory architecture in one picture

```
D3D12XboxCreateDevice (1 site) ──► D3D12ConfigureVirtualMemoryX (1 site @ 0x141e1cfe0,
                                          in FUN_141e1cf60 — the VM setup function)
                                          │
        23 × XMemVirtualAlloc             ▼   reserves the title's "virtual memory"
        (big pools; mostly RESERVE +      as one address space CPU and GPU both index
         64 KiB pages)                    — the UMA assumption. 13 of the 23 sites live in
                                          FUN_141e86440 (the big pool allocator)
                                          │
        residency engine:                ▼
          12 × XMemMapPhysicalPages     physical pages mapped/unmapped into the reserved
           2 × XMemMapPhysicalPagesScatter regions per frame as content streams in/out —
           4 × XMemAllocatePhysicalPages the per-frame traffic a discrete port pays for.
           3 × XMemFreePhysicalPages   (init cluster: FUN_141e1cf60)
                                          │
        APU offload:                     ▼
          4 × XApuEnqueueCommand         texture-compression work queued to the Series X APU
          4 × XGCreateTextureComputer    (command types seen: 1, 2, 5); emulated on PC —
          2 × XGSuggestSwizzleMode       a patch target for GPU compute
```

### Caller-function clusters (38 distinct functions hold the 74 sites)

| Caller function | Sites | What it is (from site mix) |
|---|---|---|
| `FUN_141e86440` | 13 | big pool allocator — 13× XMemVirtualAlloc incl. the five same-shape `0x20406000` loop sites + the only 32-bit-address request (`flags=0x7`) → likely the streamed-texture arena |
| `FUN_141e1cf60` | 7 | VM setup — D3D12ConfigureVirtualMemoryX + XMemAllocatePhysicalPages init cluster (7 sites) |
| `FUN_141e6c110` | 7 | second pool group — 7× XMemVirtualAlloc, all `kind=0x20402000` RESERVE+64K |
| `FUN_142473090` | 5 | allocator helper — 5 sites (XMemAlloc/XMemFree pairs) |
| `FUN_142215fd0` | 4 | physical-page mapper — 4× XMemMapPhysicalPages |
| `FUN_142474500` | 3 | — |
| `FUN_142478440` | 2 | — |
| `FUN_144eaa840` | 2 | — |
| `FUN_141d6e620` | 2 | — |
| `FUN_1455ac630` | 1 | — |
| `FUN_14247fc40` | 1 | — |
| `FUN_1443aee50` | 1 | — |
| `FUN_1443ae920` | 1 | — |
| `FUN_140048390` | 1 | — |
| `FUN_144ee9920` | 1 | — |
| `FUN_144f20900` | 1 | — |
| `FUN_144f20ad0` | 1 | — |
| `FUN_145121980` | 1 | — |
| `FUN_1416f7100` | 1 | — |
| `FUN_140979c40` | 1 | — |
| `FUN_1403441f0` | 1 | — |
| `FUN_144ecc940` | 1 | — |
| `FUN_140c4b030` | 1 | — |
| `FUN_141d6bdf0` | 1 | — |
| `FUN_145b52510` | 1 | — |
| `FUN_1422163d0` | 1 | — |
| `FUN_145eb2780` | 1 | — |
| `FUN_1443ae950` | 1 | — |
| `FUN_1443ae9e0` | 1 | — |
| `UNRESOLVED` | 1 | — |
| `FUN_142216940` | 1 | — |
| `FUN_142474660` | 1 | — |
| `FUN_140b18dc0` | 1 | — |
| `FUN_140f2c470` | 1 | — |
| `FUN_14193de10` | 1 | — |
| `FUN_142216390` | 1 | — |
| `FUN_145eb1fa0` | 1 | — |
| `FUN_145ba6c10` | 1 | — |

### Findings per patch category (see [uma-patch-plan.md](uma-patch-plan.md))

- **3.1 Allocation flags.** All 23 `XMemVirtualAlloc` sites use the GPU-reachable pool bit
  (`0x20000000`) — on a discrete machine only the *sampled* subsets need it. The five
  `0x20406000` sites (RESERVE|COMMIT|0x4000 + 64K) at `0x141e8659e…0x141e8666c` are a tight
  loop inside one function (`FUN_141e86440`): one pool, likely the streamed-texture arena.
  The single `flags=0x7` site (`0x141e8649a`) is the only **32-bit-address** request in the set —
  it must stay low (BVH/ray-tracing constraint).
- **3.2 Transfer traffic.** The physical-page path (21 sites total) *is* the game's residency
  engine; on Xbox it moves pages between pools, under leonida it becomes placeholder
  replacement in host RAM. Patching these in-binary is high-risk/low-value — the better lever
  is the runtime layer (leonida), which already detiles+stages textures into VRAM with a card
  budget (§5 of the patch plan). `XMemTransferMemory` has exactly **1** call site — cheap to gate.
- **3.3 VM configuration.** Single site at `0x141e1cfe0` in `FUN_141e1cf60`; its descriptor is
  filled just above (window shows the store). Redirecting this one call into a
  discrete-appropriate configuration is the highest-leverage single in-binary patch.
- **3.4 APU paths.** Four enqueue sites all load the same global handle `DAT_149ae8960`
  (one variant uses `DAT_149ae98a8`) and build a small command struct on the stack
  (`[RDX]=type`, `[RDX+4]=field from [RCX+0x5b58]`). Command types 1/2/5 map to the
  texture-computer work `XGCreateTextureComputer` sets up. Emulating these as GPU compute
  (or skipping lossless ones) is a leonida-side change, not an in-binary one.

### Caveats

- Caller functions are Ghidra auto-names (`FUN_*`); the extractor records name + entry point
  per site. Renaming them (e.g. `pool_alloc_big`, `vm_setup`) is a follow-up once behavior is confirmed.
- The 24-instruction windows stop at control flow, so some argument loads (sizes) are outside
  the window; sizes noted where visible (64 KiB @ `0x1424786b9`, 20 MiB @ `0x145ba6c30`).
- `XboxBvhBuilder.dll` imports have **zero** call sites in this exe: the BVH builder is used
  through a DLL boundary (or lazily) — its 7 imports are listed for completeness.

---

## 1. Import summary

| DLL | Function | Stubs | Refs | Call sites |
|---|---|---|---|---|
| XboxBvhBuilder.dll | `??0XboxBvhBuilder@@QEAA@PEAUID3D12Device11@@_N@Z` | 0 | 0 | 0 |
| XboxBvhBuilder.dll | `??1XboxBvhBuilder@@QEAA@XZ` | 0 | 0 | 0 |
| XboxBvhBuilder.dll | `?BuildRaytracingAccelerationStructureBatched2X@XboxBvhBuilder@@QEAAXPEAUID3D12GraphicsCommandList6@@IPEBUD3D12XBOX_BUILD_RAYTRACING_ACCELERATION_STRUCTURE_BATCHED_DESC2@@@Z` | 0 | 0 | 0 |
| XboxBvhBuilder.dll | `?CopyRaytracingAccelerationStructure@XboxBvhBuilder@@QEAAXPEAUID3D12GraphicsCommandList4@@_K1W4D3D12_RAYTRACING_ACCELERATION_STRUCTURE_COPY_MODE@@@Z` | 0 | 0 | 0 |
| XboxBvhBuilder.dll | `?GetRaytracingAccelerationStructurePrebuildInfo@XboxBvhBuilder@@QEAAXPEBUD3D12_BUILD_RAYTRACING_ACCELERATION_STRUCTURE_INPUTS@@PEBUD3D12XBOX_XDXR_STREAM_DESC@@PEAUD3D12_RAYTRACING_ACCELERATION_STRUCTURE_PREBUILD_INFO@@@Z` | 0 | 0 | 0 |
| XboxBvhBuilder.dll | `?RehydrateRaytracingAccelerationStructureBatched2X@XboxBvhBuilder@@QEAAJPEAUID3D12GraphicsCommandList8@@IPEBUD3D12_BUILD_RAYTRACING_ACCELERATION_STRUCTURE_DESC@@PEB_K@Z` | 0 | 0 | 0 |
| XboxBvhBuilder.dll | `?Set64BitMortonCodes@XboxBvhBuilder@@QEAAX_N@Z` | 0 | 0 | 0 |
| d3d12_xs.dll | `D3D12ConfigureVirtualMemoryX` | 1 | 1 | 1 |
| d3d12_xs.dll | `D3D12SerializeVersionedRootSignature` | 1 | 2 | 2 |
| d3d12_xs.dll | `D3D12XboxCreateDevice` | 1 | 1 | 1 |
| xapu.dll | `XApuConnect` | 1 | 1 | 1 |
| xapu.dll | `XApuDequeueResult` | 1 | 1 | 1 |
| xapu.dll | `XApuDisconnect` | 1 | 1 | 1 |
| xapu.dll | `XApuEnqueueCommand` | 1 | 4 | 4 |
| xapu.dll | `XApuGetResultCount` | 1 | 1 | 1 |
| xg_xs.dll | `XGCreateTextureComputer` | 1 | 4 | 4 |
| xg_xs.dll | `XGSuggestSwizzleMode` | 1 | 2 | 2 |
| xmem.dll | `XMemAlloc` | 1 | 3 | 3 |
| xmem.dll | `XMemAllocDefault` | 0 | 0 | 0 |
| xmem.dll | `XMemAllocatePhysicalPages` | 1 | 4 | 4 |
| xmem.dll | `XMemFree` | 1 | 3 | 3 |
| xmem.dll | `XMemFreeDefault` | 1 | 1 | 1 |
| xmem.dll | `XMemFreePhysicalPages` | 1 | 3 | 3 |
| xmem.dll | `XMemGetWorkingSetStatistics` | 1 | 3 | 3 |
| xmem.dll | `XMemIsToolsMemAvailable` | 1 | 1 | 1 |
| xmem.dll | `XMemMapPhysicalPages` | 1 | 12 | 12 |
| xmem.dll | `XMemMapPhysicalPagesScatter` | 1 | 2 | 2 |
| xmem.dll | `XMemTransferMemory` | 1 | 1 | 1 |
| xmem.dll | `XMemVirtualAlloc` | 1 | 23 | 23 |
| **total** | | | | **74** |

## 2. Call sites with disassembly windows

### `xmem.dll!XMemVirtualAlloc` — 23 site(s)

Import stub at RVA `0x145f3fcc0`.

- **site @ `0x00014193e220`** in `FUN_14193de10` (entry `0x00014193de10`)
  - `0x00014193e204` MOV R9D,0x283
  - `0x00014193e20a` XOR ECX,ECX
  - `0x00014193e20c` MOV RDX,R8
  - `0x00014193e20f` MOV R15,R8
  - `0x00014193e212` MOV R8D,0x20003000
  - `0x00014193e218` MOV dword ptr [RSP + 0x20],0x2004

- **site @ `0x0001422163ad`** in `FUN_142216390` (entry `0x000142216390`)
  - `0x000142216390` SUB RSP,0x28
  - `0x000142216394` MOV RDX,RCX
  - `0x000142216397` MOV R9D,0x21
  - `0x00014221639d` XOR ECX,ECX
  - `0x00014221639f` MOV R8D,0x20402000
  - `0x0001422163a5` MOV dword ptr [RSP + 0x20],0x4

- **site @ `0x0001424786b9`** in `FUN_142478440` (entry `0x000142478440`)
  - `0x00014247869e` MOV EDX,0x10000
  - `0x0001424786a3` MOV R9D,0x283
  - `0x0001424786a9` XOR ECX,ECX
  - `0x0001424786ab` MOV R8D,0x20401000
  - `0x0001424786b1` MOV dword ptr [RSP + 0x20],0x42404

- **site @ `0x000141e6c1a6`** in `FUN_141e6c110` (entry `0x000141e6c110`)
  - `0x000141e6c18d` MOV R9D,0x21
  - `0x000141e6c193` XOR ECX,ECX
  - `0x000141e6c195` MOV RDX,RDI
  - `0x000141e6c198` MOV R8D,0x20402000
  - `0x000141e6c19e` MOV dword ptr [RSP + 0x20],0x4

- **site @ `0x000141e6c1cb`** in `FUN_141e6c110` (entry `0x000141e6c110`)
  - `0x000141e6c1ab` MOV R9D,0x3
  - `0x000141e6c1b1` XOR ECX,ECX
  - `0x000141e6c1b3` MOV RDX,RDI
  - `0x000141e6c1b6` MOV R8D,0x20402000
  - `0x000141e6c1bc` MOV qword ptr [0x149e1dac0],RAX  → DAT_149e1dac0
  - `0x000141e6c1c3` MOV dword ptr [RSP + 0x20],0x801

- **site @ `0x000141e6c273`** in `FUN_141e6c110` (entry `0x000141e6c110`)
  - `0x000141e6c256` MOV RDX,qword ptr [0x1471bfac8]  → DAT_1471bfac8
  - `0x000141e6c25d` MOV R9D,0x23
  - `0x000141e6c263` XOR ECX,ECX
  - `0x000141e6c265` MOV R8D,0x20402000
  - `0x000141e6c26b` MOV dword ptr [RSP + 0x20],0x2004

- **site @ `0x000141e6c451`** in `FUN_141e6c110` (entry `0x000141e6c110`)
  - `0x000141e6c434` MOV RDX,qword ptr [0x149e1dac8]  → DAT_149e1dac8
  - `0x000141e6c43b` MOV R9D,0x23
  - `0x000141e6c441` XOR ECX,ECX
  - `0x000141e6c443` MOV R8D,0x20402000
  - `0x000141e6c449` MOV dword ptr [RSP + 0x20],0x2004

- **site @ `0x000141e8649a`** in `FUN_141e86440` (entry `0x000141e86440`)
  - `0x000141e86441` PUSH R15
  - `0x000141e86443` PUSH R14
  - `0x000141e86445` PUSH R13
  - `0x000141e86447` PUSH R12
  - `0x000141e86449` PUSH RSI
  - `0x000141e8644a` PUSH RDI
  - `0x000141e8644b` PUSH RBX
  - `0x000141e8644c` SUB RSP,0x98
  - `0x000141e86453` LEA RBP,[RSP + 0x80]
  - `0x000141e8645b` LEA RDI,[RDX + RCX*0x1]
  - `0x000141e8645f` LEA RSI,[R8 + R9*0x1]
  - `0x000141e86463` MOV R13,R9
  - `0x000141e86466` MOV R12,R8
  - `0x000141e86469` MOV R14,RCX
  - `0x000141e8646c` MOV qword ptr [RBP + 0x10],RDX
  - `0x000141e86470` ADD RSI,RDI
  - `0x000141e86473` ADD RSI,qword ptr [RBP + 0x80]
  - `0x000141e8647a` SUB RSP,0x30
  - `0x000141e8647e` MOV R9D,0x7
  - `0x000141e86484` XOR ECX,ECX
  - `0x000141e86486` MOV RDX,RSI
  - `0x000141e86489` MOV R8D,0x42000
  - `0x000141e8648f` MOV dword ptr [RSP + 0x20],0x1
  - `0x000141e86497` XOR R15D,R15D

- **site @ `0x000141e8659e`** in `FUN_141e86440` (entry `0x000141e86440`)
  - `0x000141e86570` LEA RAX,[RBX + R13*0x1]
  - `0x000141e86574` MOV qword ptr [RBP + 0x8],RAX
  - `0x000141e86578` MOV qword ptr [0x1475df150],RAX  → DAT_1475df150
  - `0x000141e8657f` SUB RSP,0x30
  - `0x000141e86583` MOV RCX,qword ptr [RBP + -0x8]
  - `0x000141e86587` MOV R9D,0x27
  - `0x000141e8658d` MOV RDX,R14
  - `0x000141e86590` MOV R8D,0x20406000
  - `0x000141e86596` MOV dword ptr [RSP + 0x20],0x1004

- **site @ `0x000141e865d0`** in `FUN_141e86440` (entry `0x000141e86440`)
  - `0x000141e865b0` SUB RSP,0x30
  - `0x000141e865b4` MOV RCX,qword ptr [RBP]
  - `0x000141e865b8` MOV RDX,qword ptr [RBP + 0x10]
  - `0x000141e865bc` MOV R9D,0x27
  - `0x000141e865c2` MOV R8D,0x20406000
  - `0x000141e865c8` MOV dword ptr [RSP + 0x20],0x1404

- **site @ `0x000141e86600`** in `FUN_141e86440` (entry `0x000141e86440`)
  - `0x000141e865e2` SUB RSP,0x30
  - `0x000141e865e6` MOV R9D,0x27
  - `0x000141e865ec` MOV RCX,R15
  - `0x000141e865ef` MOV RDX,R12
  - `0x000141e865f2` MOV R8D,0x20406000
  - `0x000141e865f8` MOV dword ptr [RSP + 0x20],0x8404

- **site @ `0x000141e86630`** in `FUN_141e86440` (entry `0x000141e86440`)
  - `0x000141e86612` SUB RSP,0x30
  - `0x000141e86616` MOV R9D,0x27
  - `0x000141e8661c` MOV RCX,RBX
  - `0x000141e8661f` MOV RDX,R13
  - `0x000141e86622` MOV R8D,0x20406000
  - `0x000141e86628` MOV dword ptr [RSP + 0x20],0x2404

- **site @ `0x000141e8666c`** in `FUN_141e86440` (entry `0x000141e86440`)
  - `0x000141e86642` MOV qword ptr [RBP + -0x30],RBX
  - `0x000141e86646` SUB RSP,0x30
  - `0x000141e8664a` MOV RBX,qword ptr [RBP + 0x80]
  - `0x000141e86651` MOV RCX,qword ptr [RBP + 0x8]
  - `0x000141e86655` MOV R9D,0x27
  - `0x000141e8665b` MOV R8D,0x20406000
  - `0x000141e86661` MOV dword ptr [RSP + 0x20],0x2004
  - `0x000141e86669` MOV RDX,RBX

- **site @ `0x000141d6e64f`** in `FUN_141d6e620` (entry `0x000141d6e620`)
  - `0x000141d6e620` PUSH RSI
  - `0x000141d6e621` PUSH RBX
  - `0x000141d6e622` SUB RSP,0x28
  - `0x000141d6e626` MOV RSI,R8
  - `0x000141d6e629` MOV EBX,EDX
  - `0x000141d6e62b` MOV RDX,RCX
  - `0x000141d6e62e` MOV R9D,0x181
  - `0x000141d6e634` XOR ECX,ECX
  - `0x000141d6e636` MOV R8D,0x20403000
  - `0x000141d6e63c` MOV qword ptr [0x14abce1c0],0x0  → DAT_14abce1c0
  - `0x000141d6e647` MOV dword ptr [RSP + 0x20],0x4

- **site @ `0x000141d6e67a`** in `FUN_141d6e620` (entry `0x000141d6e620`)
  - `0x000141d6e65e` MOV RDX,RSI
  - `0x000141d6e661` MOV R9D,0x181
  - `0x000141d6e667` XOR ECX,ECX
  - `0x000141d6e669` MOV R8D,0x20403000
  - `0x000141d6e66f` MOV dword ptr [RSP + 0x20],0x4
  - `0x000141d6e677` MOV RSI,RAX

- **site @ `0x000141e1d00a`** in `FUN_141e1cf60` (entry `0x000141e1cf60`)
  - `0x000141e1cfe9` INT3
  - `0x000141e1cfea` MOV R9D,0x21
  - `0x000141e1cff0` XOR ECX,ECX
  - `0x000141e1cff2` MOV RDX,RSI
  - `0x000141e1cff5` MOV R8D,0x20402000
  - `0x000141e1cffb` MOV qword ptr [0x1471bf980],RSI  → DAT_1471bf980
  - `0x000141e1d002` MOV dword ptr [RSP + 0x20],0x4

- **site @ `0x000141e1d039`** in `FUN_141e1cf60` (entry `0x000141e1cf60`)
  - `0x000141e1d01b` INT3
  - `0x000141e1d01c` MOV RDX,qword ptr [0x1471bf980]  → DAT_1471bf980
  - `0x000141e1d023` MOV R9D,0x3
  - `0x000141e1d029` XOR ECX,ECX
  - `0x000141e1d02b` MOV R8D,0x20402000
  - `0x000141e1d031` MOV dword ptr [RSP + 0x20],0x801

- **site @ `0x000145eb1fbd`** in `FUN_145eb1fa0` (entry `0x000145eb1fa0`)
  - `0x000145eb1fa0` SUB RSP,0x28
  - `0x000145eb1fa4` MOV RDX,RCX
  - `0x000145eb1fa7` MOV R9D,0x23
  - `0x000145eb1fad` XOR ECX,ECX
  - `0x000145eb1faf` MOV R8D,0x20402000
  - `0x000145eb1fb5` MOV dword ptr [RSP + 0x20],0x2404

- **site @ `0x000145ba6c30`** in `FUN_145ba6c10` (entry `0x000145ba6c10`)
  - `0x000145ba6c10` PUSH RSI
  - `0x000145ba6c11` SUB RSP,0x30
  - `0x000145ba6c15` MOV EDX,0x1400000
  - `0x000145ba6c1a` MOV R9D,0x181
  - `0x000145ba6c20` XOR ECX,ECX
  - `0x000145ba6c22` MOV R8D,0x20403000
  - `0x000145ba6c28` MOV dword ptr [RSP + 0x20],0x4

- **site @ `0x000141e1d181`** in `FUN_141e1cf60` (entry `0x000141e1cf60`)
  - `0x000141e1d160` INT3
  - `0x000141e1d168` MOV R9D,0x183
  - `0x000141e1d16e` XOR ECX,ECX
  - `0x000141e1d170` MOV RDX,R15
  - `0x000141e1d173` MOV R8D,0x20003000
  - `0x000141e1d179` MOV dword ptr [RSP + 0x20],0x22004

- **site @ `0x000141e1d288`** in `FUN_141e1cf60` (entry `0x000141e1cf60`)
  - `0x000141e1d267` INT3
  - `0x000141e1d26f` MOV R9D,0x183
  - `0x000141e1d275` XOR ECX,ECX
  - `0x000141e1d277` MOV RDX,R15
  - `0x000141e1d27a` MOV R8D,0x20003000
  - `0x000141e1d280` MOV dword ptr [RSP + 0x20],0x22004

- **site @ `0x000141e1d369`** in `FUN_141e1cf60` (entry `0x000141e1cf60`)
  - `0x000141e1d348` INT3
  - `0x000141e1d350` MOV R9D,0x183
  - `0x000141e1d356` XOR ECX,ECX
  - `0x000141e1d358` MOV RDX,R15
  - `0x000141e1d35b` MOV R8D,0x20003000
  - `0x000141e1d361` MOV dword ptr [RSP + 0x20],0x22004

- **site @ `0x000141e1d4d6`** in `FUN_141e1cf60` (entry `0x000141e1cf60`)
  - `0x000141e1d4b5` INT3
  - `0x000141e1d4bd` MOV R9D,0x283
  - `0x000141e1d4c3` XOR ECX,ECX
  - `0x000141e1d4c5` MOV RDX,R15
  - `0x000141e1d4c8` MOV R8D,0x20003000
  - `0x000141e1d4ce` MOV dword ptr [RSP + 0x20],0x2404

### `xmem.dll!XMemMapPhysicalPages` — 12 site(s)

Import stub at RVA `0x145f3fce0`.

- **site @ `0x000142216a1d`** in `FUN_142216940` (entry `0x000142216940`)
  - `0x0001422169e7` MOVZX EAX,word ptr [0x1471b6408]  → DAT_1471b6408
  - `0x0001422169ee` ADD R14,0x8
  - `0x0001422169f2` LEA R8,[RSP + 0x20]
  - `0x0001422169f7` MOV EDX,0x1
  - `0x0001422169fc` MOV qword ptr [0x1471b63f8],R14  → DAT_1471b63f8
  - `0x000142216a03` MOV RCX,RAX
  - `0x000142216a06` OR RCX,RSI
  - `0x000142216a09` MOV qword ptr [RDI],RCX
  - `0x000142216a0c` MOV RCX,qword ptr [0x1471b63e8]  → DAT_1471b63e8
  - `0x000142216a13` MOV RAX,qword ptr [RCX + RAX*0x8]
  - `0x000142216a17` MOV RCX,RSI
  - `0x000142216a1a` MOV qword ptr [R8],RAX

- **site @ `0x000141e6c295`** in `FUN_141e6c110` (entry `0x000141e6c110`)
  - `0x000141e6c284` INT3
  - `0x000141e6c28c` MOV RCX,RAX
  - `0x000141e6c28f` MOV RDX,RSI
  - `0x000141e6c292` MOV R8,RDI

- **site @ `0x000141e86738`** in `FUN_141e86440` (entry `0x000141e86440`)
  - `0x000141e8672e` MOV RCX,qword ptr [RBP + -0x30]
  - `0x000141e86732` MOV RDX,R13
  - `0x000141e86735` MOV R8,R12

- **site @ `0x000141e86760`** in `FUN_141e86440` (entry `0x000141e86440`)
  - `0x000141e8674a` LEA RDI,[R12 + R13*0x8]
  - `0x000141e8674e` SUB RSP,0x20
  - `0x000141e86752` MOV RBX,qword ptr [RBP + -0x28]
  - `0x000141e86756` MOV RCX,qword ptr [RBP + 0x8]
  - `0x000141e8675a` MOV R8,RDI
  - `0x000141e8675d` MOV RDX,RBX

- **site @ `0x000141e86784`** in `FUN_141e86440` (entry `0x000141e86440`)
  - `0x000141e86772` LEA RDI,[RDI + RBX*0x8]
  - `0x000141e86776` SUB RSP,0x20
  - `0x000141e8677a` MOV RCX,qword ptr [RBP + -0x8]
  - `0x000141e8677e` MOV RDX,R14
  - `0x000141e86781` MOV R8,RDI

- **site @ `0x000141e867ac`** in `FUN_141e86440` (entry `0x000141e86440`)
  - `0x000141e86796` LEA RDI,[RDI + R14*0x8]
  - `0x000141e8679a` SUB RSP,0x20
  - `0x000141e8679e` MOV RBX,qword ptr [RBP + 0x10]
  - `0x000141e867a2` MOV RCX,qword ptr [RBP]
  - `0x000141e867a6` MOV R8,RDI
  - `0x000141e867a9` MOV RDX,RBX

- **site @ `0x000141e867d1`** in `FUN_141e86440` (entry `0x000141e86440`)
  - `0x000141e867be` LEA R8,[RDI + RBX*0x8]
  - `0x000141e867c2` SUB RSP,0x20
  - `0x000141e867c6` MOV RDI,qword ptr [RBP + -0x18]
  - `0x000141e867ca` MOV RDX,qword ptr [RBP + -0x20]
  - `0x000141e867ce` MOV RCX,RDI

- **site @ `0x0001424730e9`** in `FUN_142473090` (entry `0x000142473090`)
  - `0x0001424730b0` MOV R14,qword ptr [0x1475df178]  → DAT_1475df178
  - `0x0001424730b7` MOV RBX,qword ptr [0x1475df190]  → DAT_1475df190
  - `0x0001424730be` MOV RDI,qword ptr [0x1475df168]  → DAT_1475df168
  - `0x0001424730c5` MOV R15,qword ptr [0x1475df170]  → DAT_1475df170
  - `0x0001424730cc` MOV RCX,qword ptr [0x1475df150]  → DAT_1475df150
  - `0x0001424730d3` XOR R8D,R8D
  - `0x0001424730d6` SHR R14,0x10
  - `0x0001424730da` SHR RBX,0x10
  - `0x0001424730de` SHR RDI,0x10
  - `0x0001424730e2` SHR R15,0x10
  - `0x0001424730e6` MOV RDX,R14

- **site @ `0x0001424730fb`** in `FUN_142473090` (entry `0x000142473090`)
  - `0x0001424730ee` MOV RCX,qword ptr [0x1475df148]  → DAT_1475df148
  - `0x0001424730f5` MOV RDX,R15
  - `0x0001424730f8` XOR R8D,R8D

- **site @ `0x00014247310d`** in `FUN_142473090` (entry `0x000142473090`)
  - `0x000142473100` MOV RCX,qword ptr [0x1475df140]  → DAT_1475df140
  - `0x000142473107` MOV RDX,RDI
  - `0x00014247310a` XOR R8D,R8D

- **site @ `0x00014247311f`** in `FUN_142473090` (entry `0x000142473090`)
  - `0x000142473112` MOV RCX,qword ptr [0x1475df188]  → DAT_1475df188
  - `0x000142473119` MOV RDX,RBX
  - `0x00014247311c` XOR R8D,R8D

- **site @ `0x000142474671`** in `FUN_142474660` (entry `0x000142474660`)
  - `0x000142474660` SUB RSP,0x28
  - `0x000142474664` LEA R8,[RSP + 0x20]
  - `0x000142474669` MOV qword ptr [R8],RDX
  - `0x00014247466c` MOV EDX,0x1

### `xapu.dll!XApuEnqueueCommand` — 4 site(s)

Import stub at RVA `0x145f40140`.

- **site @ `0x0001400483d5`** in `FUN_140048390` (entry `0x000140048390`)
  - `0x000140048390` PUSH RSI
  - `0x000140048391` SUB RSP,0x60
  - `0x000140048395` VXORPS XMM0,XMM0,XMM0
  - `0x000140048399` LEA RDX,[RSP + 0x20]
  - `0x00014004839e` MOV RSI,RCX
  - `0x0001400483a1` XOR R8D,R8D
  - `0x0001400483a4` VMOVUPS ymmword ptr [RDX + 0x20],YMM0
  - `0x0001400483a9` VMOVUPS ymmword ptr [RDX + 0x10],YMM0
  - `0x0001400483ae` MOV dword ptr [RDX],0x5
  - `0x0001400483b4` MOV EAX,dword ptr [RCX + 0x5b58]
  - `0x0001400483ba` MOV RCX,qword ptr [0x149ae8960]  → DAT_149ae8960
  - `0x0001400483c1` MOV dword ptr [RDX + 0x4],EAX
  - `0x0001400483c4` MOV RAX,0x400000000
  - `0x0001400483ce` MOV qword ptr [RDX + 0x8],RAX
  - `0x0001400483d2` VZEROUPPER

- **site @ `0x000144ee9978`** in `FUN_144ee9920` (entry `0x000144ee9920`)
  - `0x000144ee9945` MOV RCX,qword ptr [0x149ae8960]  → DAT_149ae8960
  - `0x000144ee994c` VXORPS XMM0,XMM0,XMM0
  - `0x000144ee9950` LEA RDX,[RSP + 0x30]
  - `0x000144ee9955` XOR R8D,R8D
  - `0x000144ee9958` VMOVUPS ymmword ptr [RDX + 0x18],YMM0
  - `0x000144ee995d` VMOVUPS ymmword ptr [RDX + 0xc],YMM0
  - `0x000144ee9962` MOV dword ptr [RDX],0x1
  - `0x000144ee9968` MOV dword ptr [RDX + 0x4],EAX
  - `0x000144ee996b` MOV dword ptr [RDX + 0x8],0x0
  - `0x000144ee9972` MOV dword ptr [RDX + 0x18],ESI
  - `0x000144ee9975` VZEROUPPER

- **site @ `0x000144f2092d`** in `FUN_144f20900` (entry `0x000144f20900`)
  - `0x000144f20900` PUSH RSI
  - `0x000144f20901` SUB RSP,0x40
  - `0x000144f20905` LEA RDX,[RSP + 0x28]
  - `0x000144f2090a` MOV RSI,RCX
  - `0x000144f2090d` XOR R8D,R8D
  - `0x000144f20910` MOV dword ptr [RDX],0x2
  - `0x000144f20916` MOV EAX,dword ptr [RCX + 0x5b58]
  - `0x000144f2091c` MOV RCX,qword ptr [0x149ae8960]  → DAT_149ae8960
  - `0x000144f20923` MOV dword ptr [RDX + 0x4],EAX
  - `0x000144f20926` MOV dword ptr [RDX + 0x8],0x0

- **site @ `0x000144f20bb8`** in `FUN_144f20ad0` (entry `0x000144f20ad0`)
  - `0x000144f20b64` MOV RCX,qword ptr [0x149ae98a8]  → DAT_149ae98a8
  - `0x000144f20b6b` IMUL EAX,EAX,0x1e00
  - `0x000144f20b71` LEA RAX,[RCX + RAX*0x1 + 0x14000]
  - `0x000144f20b79` MOV qword ptr [RSP + 0x58],RAX
  - `0x000144f20b7e` MOV RCX,qword ptr [0x149ae8960]  → DAT_149ae8960
  - `0x000144f20b85` LEA RDX,[RSP + 0x20]
  - `0x000144f20b8a` XOR R8D,R8D
  - `0x000144f20b8d` MOVZX EAX,byte ptr [RSI + 0x24]
  - `0x000144f20b91` IMUL EAX,EAX,0xf00
  - `0x000144f20b97` MOV dword ptr [RSP + 0x54],EAX
  - `0x000144f20b9b` MOV EAX,dword ptr [RSI + 0x18]
  - `0x000144f20b9e` VCVTSI2SS XMM0,XMM0,RAX
  - `0x000144f20ba3` VMOVSS dword ptr [RSP + 0x3c],XMM0
  - `0x000144f20ba9` MOV dword ptr [RSP + 0x38],0x0
  - `0x000144f20bb1` MOV EAX,dword ptr [RSI + 0x20]
  - `0x000144f20bb4` MOV dword ptr [RSP + 0x40],EAX

### `xg_xs.dll!XGCreateTextureComputer` — 4 site(s)

Import stub at RVA `0x145f3ff40`.

- **site @ `0x000145121a5e`** in `FUN_145121980` (entry `0x000145121980`)
  - `0x000145121a56` LEA RDX,[RSP + 0x20]
  - `0x000145121a5b` MOV RCX,R15

- **site @ `0x0001416f7141`** in `FUN_1416f7100` (entry `0x0001416f7100`)
  - `0x0001416f7100` PUSH R15
  - `0x0001416f7102` PUSH R14
  - `0x0001416f7104` PUSH R13
  - `0x0001416f7106` PUSH R12
  - `0x0001416f7108` PUSH RSI
  - `0x0001416f7109` PUSH RDI
  - `0x0001416f710a` PUSH RBP
  - `0x0001416f710b` PUSH RBX
  - `0x0001416f710c` SUB RSP,0x88
  - `0x0001416f7113` VMOVUPS YMM0,ymmword ptr [R9]
  - `0x0001416f7118` VMOVUPS YMM1,ymmword ptr [R9 + 0x18]
  - `0x0001416f711e` MOV qword ptr [RSP + 0x48],RDX
  - `0x0001416f7123` MOV qword ptr [RSP + 0x40],RCX
  - `0x0001416f7128` LEA RCX,[RSP + 0x50]
  - `0x0001416f712d` LEA RDX,[RSP + 0x38]
  - `0x0001416f7132` MOV RSI,R8
  - `0x0001416f7135` VMOVUPS ymmword ptr [RCX + 0x18],YMM1
  - `0x0001416f713a` VMOVUPS ymmword ptr [RCX],YMM0
  - `0x0001416f713e` VZEROUPPER

- **site @ `0x000140979c75`** in `FUN_140979c40` (entry `0x000140979c40`)
  - `0x000140979c6e` LEA RDX,[RSI + 0x8]
  - `0x000140979c72` MOV RCX,RDI

- **site @ `0x000140344235`** in `FUN_1403441f0` (entry `0x0001403441f0`)
  - `0x00014034422a` LEA R15,[RSP + 0x40]
  - `0x00014034422f` MOV RCX,R14
  - `0x000140344232` MOV RDX,R15

### `xmem.dll!XMemAllocatePhysicalPages` — 4 site(s)

Import stub at RVA `0x145f3fcd0`.

- **site @ `0x000142216493`** in `FUN_1422163d0` (entry `0x0001422163d0`)
  - `0x00014221645f` LEA RCX,[RAX + RDI*0x8]
  - `0x000142216463` LEA RDX,[RSP + 0x28]
  - `0x000142216468` MOV R8,RAX
  - `0x00014221646b` MOV qword ptr [0x1471b63e8],RAX  → DAT_1471b63e8
  - `0x000142216472` MOV qword ptr [0x1471b63f0],RCX  → DAT_1471b63f0
  - `0x000142216479` MOV qword ptr [0x1471b63f8],RCX  → DAT_1471b63f8
  - `0x000142216480` LEA RCX,[RCX + RDI*0x8]
  - `0x000142216484` MOV qword ptr [RDX],RDI
  - `0x000142216487` MOV qword ptr [0x1471b6400],RCX  → DAT_1471b6400
  - `0x00014221648e` MOV ECX,0x180

- **site @ `0x000141e6c22d`** in `FUN_141e6c110` (entry `0x000141e6c110`)
  - `0x000141e6c21f` MOV ECX,0x380
  - `0x000141e6c224` MOV RDX,RBX
  - `0x000141e6c227` MOV R8,RAX
  - `0x000141e6c22a` MOV RDI,RAX

- **site @ `0x000141e866e4`** in `FUN_141e86440` (entry `0x000141e86440`)
  - `0x000141e866c8` SUB RSP,RAX
  - `0x000141e866cb` MOV R12,RSP
  - `0x000141e866ce` LEA R15,[RBP + -0x40]
  - `0x000141e866d2` MOV qword ptr [R15],RDI
  - `0x000141e866d5` SUB RSP,0x20
  - `0x000141e866d9` MOV ECX,0x280
  - `0x000141e866de` MOV RDX,R15
  - `0x000141e866e1` MOV R8,R12

- **site @ `0x000145eb27a7`** in `FUN_145eb2780` (entry `0x000145eb2780`)
  - `0x000145eb2780` PUSH RSI
  - `0x000145eb2781` SUB RSP,0x30
  - `0x000145eb2785` MOV RSI,RCX
  - `0x000145eb2788` LEA RDX,[RSP + 0x28]
  - `0x000145eb278d` LEA R8,[0x1475eaee0]  → DAT_1475eaee0
  - `0x000145eb2794` MOV ECX,0x280
  - `0x000145eb2799` ADD RSI,0xffff
  - `0x000145eb27a0` SHR RSI,0x10
  - `0x000145eb27a4` MOV qword ptr [RDX],RSI

### `xmem.dll!XMemAlloc` — 3 site(s)

Import stub at RVA `0x145f3fd90`.

- **site @ `0x000142474572`** in `FUN_142474500` (entry `0x000142474500`)
  - `0x000142474566` MOV RDX,qword ptr [0x1475e7a08]  → DAT_1475e7a08
  - `0x00014247456d` MOV ECX,0x80

- **site @ `0x000141d6be29`** in `FUN_141d6bdf0` (entry `0x000141d6bdf0`)
  - `0x000141d6be05` MOV dword ptr [RCX + 0x498],0x60000
  - `0x000141d6be0f` XOR EBX,EBX
  - `0x000141d6be11` MOV EDX,0xf0814000
  - `0x000141d6be16` MOV RSI,RCX
  - `0x000141d6be19` MOV ECX,0x60000
  - `0x000141d6be1e` CMP byte ptr [0x149aea508],0x0  → DAT_149aea508
  - `0x000141d6be25` CMOVZ RDX,RBX

- **site @ `0x000145b52570`** in `FUN_145b52510` (entry `0x000145b52510`)
  - `0x000145b52558` XOR EAX,EAX
  - `0x000145b5255a` CMP byte ptr [0x149aea508],0x0  → DAT_149aea508
  - `0x000145b52561` MOV ECX,dword ptr [0x149aea510]  → DAT_149aea510
  - `0x000145b52567` MOV EDX,0xf0814000
  - `0x000145b5256c` CMOVZ RDX,RAX

### `xmem.dll!XMemFree` — 3 site(s)

Import stub at RVA `0x145f3fda0`.

- **site @ `0x0001424745f8`** in `FUN_142474500` (entry `0x000142474500`)
  - `0x0001424745ea` MOV RDX,qword ptr [0x1475e7a08]  → DAT_1475e7a08
  - `0x0001424745f1` MOV RCX,qword ptr [0x1475e7a00]  → DAT_1475e7a00

- **site @ `0x0001443ae9a1`** in `FUN_1443ae950` (entry `0x0001443ae950`)
  - `0x0001443ae988` XOR EAX,EAX
  - `0x0001443ae98a` CMP byte ptr [0x149aea508],0x0  → DAT_149aea508
  - `0x0001443ae991` MOV RCX,qword ptr [0x149aea500]  → DAT_149aea500
  - `0x0001443ae998` MOV EDX,0xf0814000
  - `0x0001443ae99d` CMOVZ RDX,RAX

- **site @ `0x0001443ae9f7`** in `FUN_1443ae9e0` (entry `0x0001443ae9e0`)
  - `0x0001443ae9e5` XOR EAX,EAX
  - `0x0001443ae9e7` CMP byte ptr [0x149aea508],0x0  → DAT_149aea508
  - `0x0001443ae9ee` MOV EDX,0xf0814000
  - `0x0001443ae9f3` CMOVZ RDX,RAX

### `xmem.dll!XMemFreePhysicalPages` — 3 site(s)

Import stub at RVA `0x145f3fd10`.

- **site @ `0x000141e6c32d`** in `FUN_141e6c110` (entry `0x000141e6c110`)
  - `0x000141e6c32a` MOV RDX,RDI

- **site @ `0x000141e868e2`** in `FUN_141e86440` (entry `0x000141e86440`)
  - `0x000141e868db` SUB RSP,0x20
  - `0x000141e868df` MOV RDX,R12

- **site @ `0x000142473133`** in `FUN_142473090` (entry `0x000142473090`)
  - `0x000142473124` ADD RDI,RBX
  - `0x000142473127` ADD R14,R15
  - `0x00014247312a` MOV RDX,RSI
  - `0x00014247312d` ADD R14,RDI
  - `0x000142473130` MOV RCX,R14

### `xmem.dll!XMemGetWorkingSetStatistics` — 3 site(s)

Import stub at RVA `0x145f3fcf0`.

- **site @ `0x000142216008`** in `FUN_142215fd0` (entry `0x000142215fd0`)
  - `0x000142215fe0` INT3
  - `0x000142215fe1` VXORPS XMM0,XMM0,XMM0
  - `0x000142215fe5` LEA RDX,[RSP + 0xa0]
  - `0x000142215fed` MOV ECX,0x2000000a
  - `0x000142215ff2` VMOVUPS ymmword ptr [RDX + 0x58],YMM0
  - `0x000142215ff7` VMOVUPS ymmword ptr [RDX + 0x40],YMM0
  - `0x000142215ffc` VMOVUPS ymmword ptr [RDX + 0x20],YMM0
  - `0x000142216001` VMOVUPS ymmword ptr [RDX],YMM0
  - `0x000142216005` VZEROUPPER

- **site @ `0x000142216042`** in `FUN_142215fd0` (entry `0x000142215fd0`)
  - `0x00014221601e` LEA RDX,[RSP + 0x20]
  - `0x000142216023` VXORPS XMM0,XMM0,XMM0
  - `0x000142216027` MOV ECX,0x2000000a
  - `0x00014221602c` VMOVUPS ymmword ptr [RDX + 0x58],YMM0
  - `0x000142216031` VMOVUPS ymmword ptr [RDX + 0x40],YMM0
  - `0x000142216036` VMOVUPS ymmword ptr [RDX + 0x20],YMM0
  - `0x00014221603b` VMOVUPS ymmword ptr [RDX],YMM0
  - `0x00014221603f` VZEROUPPER

- **site @ `0x00014247454e`** in `FUN_142474500` (entry `0x000142474500`)
  - `0x000142474541` LEA RDI,[RSP + 0x20]
  - `0x000142474546` MOV ECX,0x20000001
  - `0x00014247454b` MOV RDX,RDI

### `d3d12_xs.dll!D3D12SerializeVersionedRootSignature` — 2 site(s)

Import stub at RVA `0x145f3fdb0`.

- **site @ `0x0001455ac80a`** in `FUN_1455ac630` (entry `0x0001455ac630`)
  - `0x0001455ac7f0` LEA RSI,[RBP + -0x60]
  - `0x0001455ac7f4` MOV qword ptr [RSI],0x0
  - `0x0001455ac7fb` SUB RSP,0x20
  - `0x0001455ac7ff` MOV RDX,qword ptr [RBP + -0x28]
  - `0x0001455ac803` LEA RCX,[RBP + -0x58]
  - `0x0001455ac807` MOV R8,RSI

- **site @ `0x00014247fc80`** in `FUN_14247fc40` (entry `0x00014247fc40`)
  - `0x00014247fc40` PUSH RSI
  - `0x00014247fc41` PUSH RDI
  - `0x00014247fc42` SUB RSP,0x68
  - `0x00014247fc46` MOV RSI,RCX
  - `0x00014247fc49` XOR EAX,EAX
  - `0x00014247fc4b` LEA RCX,[RSP + 0x38]
  - `0x00014247fc50` LEA RDX,[RSP + 0x20]
  - `0x00014247fc55` LEA R8,[RSP + 0x28]
  - `0x00014247fc5a` MOV dword ptr [RCX],0x2
  - `0x00014247fc60` MOV dword ptr [RCX + 0x8],EAX
  - `0x00014247fc63` MOV qword ptr [RCX + 0x10],RAX
  - `0x00014247fc67` MOV dword ptr [RCX + 0x18],EAX
  - `0x00014247fc6a` MOV qword ptr [RCX + 0x20],RAX
  - `0x00014247fc6e` MOV qword ptr [RSP + 0x30],RAX
  - `0x00014247fc73` MOV dword ptr [RCX + 0x28],0x80
  - `0x00014247fc7a` MOV qword ptr [RDX],RAX
  - `0x00014247fc7d` MOV qword ptr [R8],RAX

### `xg_xs.dll!XGSuggestSwizzleMode` — 2 site(s)

Import stub at RVA `0x145f3ff50`.

- **site @ `0x000144eccca2`** in `FUN_144ecc940` (entry `0x000144ecc940`)
  - `0x000144eccc9d` XOR EDX,EDX
  - `0x000144eccc9f` MOV R8,RAX

- **site @ `0x000140c4b3ce`** in `FUN_140c4b030` (entry `0x000140c4b030`)
  - `0x000140c4b3cc` XOR EDX,EDX

### `xmem.dll!XMemMapPhysicalPagesScatter` — 2 site(s)

Import stub at RVA `0x145f3fd20`.

- **site @ `0x000140b18dde`** in `FUN_140b18dc0` (entry `0x000140b18dc0`)
  - `0x000140b18dd4` LEA RCX,[0x1471bff00]  → DAT_1471bff00
  - `0x000140b18ddb` XOR R8D,R8D

- **site @ `0x000140f2cc3e`** in `FUN_140f2c470` (entry `0x000140f2c470`)
  - `0x000140f2cc32` MOV EDX,EAX
  - `0x000140f2cc34` SUB RSP,0x20
  - `0x000140f2cc38` MOV RCX,R15
  - `0x000140f2cc3b` MOV R8,RBX

### `d3d12_xs.dll!D3D12ConfigureVirtualMemoryX` — 1 site(s)

Import stub at RVA `0x145f3fd60`.

- **site @ `0x000141e1cfe0`** in `FUN_141e1cf60` (entry `0x000141e1cf60`)
  - `0x000141e1cfd7` ADD EAX,0x2
  - `0x000141e1cfda` MOV RCX,RDI
  - `0x000141e1cfdd` MOV dword ptr [RDI + 0x4],EAX

### `d3d12_xs.dll!D3D12XboxCreateDevice` — 1 site(s)

Import stub at RVA `0x145f3fd80`.

- **site @ `0x0001424785b7`** in `FUN_142478440` (entry `0x000142478440`)
  - `0x000142478559` MOVZX EAX,byte ptr [0x14a943957]  → DAT_14a943957
  - `0x000142478560` VXORPS XMM0,XMM0,XMM0
  - `0x000142478564` LEA RDX,[RSP + 0x1b0]
  - `0x00014247856c` LEA R8,[0x1461e0638]  → DAT_1461e0638
  - `0x000142478573` LEA R9,[0x1475df048]  → DAT_1475df048
  - `0x00014247857a` XOR ECX,ECX
  - `0x00014247857c` XOR ESI,ESI
  - `0x00014247857e` VMOVUPS ymmword ptr [RDX],YMM0
  - `0x000142478582` VMOVUPS ymmword ptr [RDX + 0x20],YMM0
  - `0x000142478587` VMOVUPS ymmword ptr [RDX + 0x30],YMM0
  - `0x00014247858c` MOV dword ptr [RDX],0x20004
  - `0x000142478592` MOV dword ptr [RDX + 0x8],0x100000
  - `0x000142478599` MOV dword ptr [RDX + 0x20],EAX
  - `0x00014247859c` MOVZX EAX,byte ptr [0x14a943958]  → DAT_14a943958
  - `0x0001424785a3` MOV dword ptr [RDX + 0x24],EAX
  - `0x0001424785a6` MOV dword ptr [RDX + 0x3c],0x20
  - `0x0001424785ad` MOV dword ptr [RDX + 0x28],0x1
  - `0x0001424785b4` VZEROUPPER

### `xapu.dll!XApuConnect` — 1 site(s)

Import stub at RVA `0x145f40110`.

- **site @ `0x0001443aee69`** in `FUN_1443aee50` (entry `0x0001443aee50`)
  - `0x0001443aee50` SUB RSP,0x28
  - `0x0001443aee54` LEA RCX,[0x149ae9890]  → DAT_149ae9890
  - `0x0001443aee5b` LEA RDX,[0x149ae98a8]  → DAT_149ae98a8
  - `0x0001443aee62` LEA R8,[0x149ae8960]  → DAT_149ae8960

### `xapu.dll!XApuDequeueResult` — 1 site(s)

Import stub at RVA `0x145f40120`.

- **site @ `0x000144eaa89a`** in `FUN_144eaa840` (entry `0x000144eaa840`)
  - `0x000144eaa878` MOV ESI,EAX
  - `0x000144eaa87a` LEA RDI,[RSP + 0x20]
  - `0x000144eaa87f` LEA R14,[0x149ae8960]  → DAT_149ae8960
  - `0x000144eaa886` NOP word ptr CS:[RAX + RAX*0x1]
  - `0x000144eaa890` MOV RCX,qword ptr [0x149ae8960]  → DAT_149ae8960
  - `0x000144eaa897` MOV RDX,RDI

### `xapu.dll!XApuDisconnect` — 1 site(s)

Import stub at RVA `0x145f40130`.

- **site @ `0x0001443ae930`** in `FUN_1443ae920` (entry `0x0001443ae920`)

### `xapu.dll!XApuGetResultCount` — 1 site(s)

Import stub at RVA `0x145f40150`.

- **site @ `0x000144eaa86b`** in `FUN_144eaa840` (entry `0x000144eaa840`)
  - `0x000144eaa840` PUSH R14
  - `0x000144eaa842` PUSH RSI
  - `0x000144eaa843` PUSH RDI
  - `0x000144eaa844` PUSH RBX
  - `0x000144eaa845` SUB RSP,0x78
  - `0x000144eaa849` MOV RCX,qword ptr [0x149ae8960]  → DAT_149ae8960
  - `0x000144eaa850` VXORPS XMM0,XMM0,XMM0
  - `0x000144eaa854` XOR EDX,EDX
  - `0x000144eaa856` VMOVUPS ymmword ptr [RSP + 0x50],YMM0
  - `0x000144eaa85c` VMOVUPS ymmword ptr [RSP + 0x40],YMM0
  - `0x000144eaa862` VMOVUPS ymmword ptr [RSP + 0x20],YMM0
  - `0x000144eaa868` VZEROUPPER

### `xmem.dll!XMemFreeDefault` — 1 site(s)

Import stub at RVA `0x145f3fd50`.

- **site @ `0x000144e38fa0`** in `UNRESOLVED` (entry `0x?`)

### `xmem.dll!XMemIsToolsMemAvailable` — 1 site(s)

Import stub at RVA `0x145f3fd00`.

- **site @ `0x000142215fd7`** in `FUN_142215fd0` (entry `0x000142215fd0`)
  - `0x000142215fd0` SUB RSP,0x118

### `xmem.dll!XMemTransferMemory` — 1 site(s)

Import stub at RVA `0x145f3fd70`.

- **site @ `0x00014221608e`** in `FUN_142215fd0` (entry `0x000142215fd0`)
  - `0x000142216064` MOV RAX,qword ptr [RSP + 0x30]
  - `0x000142216069` SUB RAX,qword ptr [RSP + 0x38]
  - `0x00014221606e` MOV EDX,0x1000000
  - `0x000142216073` MOV ECX,0x1
  - `0x000142216078` ADD RAX,0x1fffff
  - `0x00014221607e` AND RAX,-0x200000
  - `0x000142216084` CMP RAX,0x1000000
  - `0x00014221608a` CMOVC RDX,RAX
