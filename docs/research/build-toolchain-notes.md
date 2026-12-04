# Leonida Build Toolchain Notes

**Date:** 2026-12-04  
**Status:** Cross-compilation from Linux blocked without proper toolchain setup

## Current Setup

The `.cargo/config.toml` in `~/tools/mandy/d3d12/` is configured for:
```toml
[target.x86_64-pc-windows-msvc]
linker = "lld-link"
rustflags = ["-C", "link-args=/winsysroot:/home/cj/.local/share/xwin-sdk"]
```

This requires:
- `lld-link` (LLVM's COFF linker) — ✅ available
- xwin SDK headers/libs at `~/.local/share/xwin-sdk` — ✅ present
- A C compiler that produces MSVC-compatible objects for build-script deps (Lua, blake3, etc.)

## What We Tried

1. **Native `cc` (GCC 16):** Fails — `_popen` not declared (Linux headers, not Windows)
2. **mingw64-gcc (extracted from RPM):** 
   - ✅ C compilation works (after symlinking `cc1plus` → `cc1`)
   - ❌ `x86_64-pc-windows-msvc` target rejects GNU compiler family
   - ❌ Missing `pthread_signal.h` in mingw sysroot
   - ❌ MSVC-style `ar` flags incompatible with GNU ar (worked around with wrapper)

## Solution Options

### Option A: Install full mingw + switch to GNU target (recommended)
```bash
sudo dnf install -y mingw64-gcc-c++ mingw64-headers mingw64-binutils
# Change .cargo/config.toml target to x86_64-pc-windows-gnu:
#   linker = "x86_64-w64-mingw32-gcc"  (or lld-link with -m i386pep)
#   Remove the /winsysroot flag (mingw has its own sysroot)
```

### Option B: Use WSL2 + MSVC
Build inside Windows/WSL with actual `cl.exe` and the MSVC toolchain.

### Option C: Build on a Windows machine
Cross-compile is not strictly necessary — build natively on Windows.

## For Now

The patch is applied to source at `~/tools/mandy/d3d12/crates/leonida-hle/src/modules/xmem.rs`.  
When the toolchain is sorted, the build command is:
```bash
cd ~/tools/mandy/d3d12
cargo build --release --target x86_64-pc-windows-msvc
# Output: target/x86_64-pc-windows-msvc/release/leonida.exe
```

Then deploy (back up existing first):
```bash
cp ~/.local/share/leonida/prefix/drive_c/windows/system32/leonida.exe \
   ~/tools/mandy/scripts/leonida.exe.bak-pre-cpunowatch-$(date +%Y%m%d)
cp target/x86_64-pc-windows-msvc/release/leonida.exe \
   ~/.local/share/leonida/prefix/drive_c/windows/system32/leonida.exe
```

A/B test:
```bash
LEONIDA_CPU_ONLY_NO_WATCH=1 bash ~/leonida-tools/launch_tuned.sh  # with patch active
# vs.
bash ~/leonida-tools/launch_tuned.sh  # without (env var unset)
```
