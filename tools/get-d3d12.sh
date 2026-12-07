#!/bin/bash
# Fetch Microsoft's D3D12 Agility SDK (D3D12Core.dll) for leonida, on Linux.
#
# WHY: leonida's translated shaders need shader model 6.6. The Direct3D 12 that
# Wine/vkd3d presents stops at 6.5, and without a newer runtime beside
# leonida.exe the log says:
#
#   Direct3D 12 here stops at shader model 6.5, and the translated shaders need
#   6.6. Without .../D3D12/D3D12Core.dll the game's pipelines are refused.
#
# "the game's pipelines are refused" -- i.e. this is not a tuning knob, it
# gates whether pipelines can be created at all.
#
# Upstream ships Get-D3D12.cmd / scripts/get-d3d12.ps1, which are Windows-only.
# This is the same fetch, same version, same hashes, on Linux.
#
# The DLL is a Microsoft redistributable from nuget.org. It is NOT committed to
# this repository -- same rule as d3dcompiler_47.dll: document the method, ship
# no binaries.
set -euo pipefail

VERSION="${1:-1.614.1}"
DEST="${D3D12_DEST:-$HOME/tools/mandy/scripts/D3D12}"

# Hashes of the copies upstream tested (scripts/get-d3d12.ps1:19-23).
PKG_SHA="9880AA91602DD51DD6CF7911A2BCA7A2323513B15338573CDE014B3356EEAFF2"
DLL_SHA="8A23D826B25B4329522FF451CB52B7F2B34D7F2913CFEB878371CE8BD765FE2D"

URL="https://api.nuget.org/v3-flatcontainer/microsoft.direct3d.d3d12/${VERSION}/microsoft.direct3d.d3d12.${VERSION}.nupkg"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

if [ -f "$DEST/D3D12Core.dll" ]; then
    have=$(sha256sum "$DEST/D3D12Core.dll" | cut -d' ' -f1 | tr 'a-f' 'A-F')
    if [ "$have" = "$DLL_SHA" ]; then
        echo "  D3D12Core.dll $VERSION already in $DEST (hash verified)"
        exit 0
    fi
    echo "  a different D3D12Core.dll is in $DEST; replacing"
fi

echo "  fetching Microsoft.Direct3D.D3D12 $VERSION from nuget.org (~22 MB) ..."
curl -sL --fail -o "$TMP/pkg.nupkg" "$URL"

got=$(sha256sum "$TMP/pkg.nupkg" | cut -d' ' -f1 | tr 'a-f' 'A-F')
[ "$got" = "$PKG_SHA" ] || { echo "  PACKAGE HASH MISMATCH"; echo "    got      $got"; echo "    expected $PKG_SHA"; exit 1; }

unzip -o -q "$TMP/pkg.nupkg" "build/native/bin/x64/D3D12Core.dll" -d "$TMP/x"
got=$(sha256sum "$TMP/x/build/native/bin/x64/D3D12Core.dll" | cut -d' ' -f1 | tr 'a-f' 'A-F')
[ "$got" = "$DLL_SHA" ] || { echo "  DLL HASH MISMATCH"; echo "    got      $got"; echo "    expected $DLL_SHA"; exit 1; }

mkdir -p "$DEST"
install -m 0644 "$TMP/x/build/native/bin/x64/D3D12Core.dll" "$DEST/D3D12Core.dll"
echo "  installed $DEST/D3D12Core.dll (sha256 verified)"
echo "  restart the game for it to take effect"
