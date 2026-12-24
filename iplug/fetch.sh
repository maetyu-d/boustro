#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
revision=55a2d53b5dcccbafa6ec93f3ddf6e5f8a38c65b8
sdk=build/iplug2
if [ ! -d "$sdk" ]; then
  git init "$sdk"
  git -C "$sdk" remote add origin https://github.com/iplug2/iplug2.git
  git -C "$sdk" sparse-checkout init --cone
  git -C "$sdk" fetch --filter=blob:none --depth 1 origin "$revision"
  git -C "$sdk" checkout --detach FETCH_HEAD
fi
test "$(git -C "$sdk" rev-parse HEAD)" = "$revision" || { echo "Expected iPlug2 $revision in $sdk"; exit 1; }
git -C "$sdk" sparse-checkout add IPlug IGraphics WDL Dependencies/IGraphics/{NanoVG,NanoSVG,MetalNanoVG,STB} Dependencies/IPlug
