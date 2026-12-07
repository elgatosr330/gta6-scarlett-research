#!/usr/bin/env bash
set -euo pipefail
cd "$HOME/tools/CNF-larp"
BW="$HOME/leonida-tools/binwrap"
export PATH="$BW:$HOME/leonida-tools/mamba/envs/leonida/bin:$PATH"
# The binwrap clang-cl already carries --target and /winsysroot.
export CC_x86_64_pc_windows_msvc="$BW/clang-cl"
export CXX_x86_64_pc_windows_msvc="$BW/clang-cl"
export AR_x86_64_pc_windows_msvc="$BW/lib.exe"
export DXC="$HOME/leonida-tools/dxc/bin/dxc"
export LD_LIBRARY_PATH="$HOME/leonida-tools/dxc/lib:${LD_LIBRARY_PATH:-}"
export CARGO_TARGET_X86_64_PC_WINDOWS_MSVC_LINKER="lld-link"
export CARGO_TARGET_X86_64_PC_WINDOWS_MSVC_RUSTFLAGS="-C link-args=/winsysroot:$HOME/.local/share/xwin-sdk"
cargo build --release --target x86_64-pc-windows-msvc -p larp
