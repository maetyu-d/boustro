#!/bin/bash
set -eu
root="$(cd "$(dirname "$0")/.." && pwd)"
here="$(cd "$(dirname "$0")" && pwd)"
cd "$root/build/iplug2"
out="$root/build/boustro-ip"
mkdir -p "$out"
flags=(-mmacosx-version-min=12.0 -arch arm64 -O1 -DNDEBUG -DIGRAPHICS_NANOVG -DIGRAPHICS_METAL -DIGRAPHICS_VIEW=BoustroMetalView -DAPP_API -DIGRAPHICS_NO_CONTEXT_MENU -I. -IIPlug -IIPlug/Extras -IIGraphics/Extras -IWDL -IIGraphics -IIGraphics/Platforms -IIGraphics/Drawing -IIGraphics/Controls -IDependencies/IGraphics/{NanoSVG/src,NanoVG/src,STB,MetalNanoVG/src})
objects=()
for src in IGraphics/Drawing/IGraphicsNanoVG_src.m IGraphics/{IControl,IGraphics,IGraphicsEditorDelegate,Controls/IControls,Controls/IPopupMenuControl,Controls/ITextEntryControl}.cpp IGraphics/Platforms/{IGraphicsMac,IGraphicsMac_view,IGraphicsCoreText}.mm IPlug/IPlugPaths.mm IPlug/{IPlugParameter,IPlugTimer}.cpp "$here/Studio.mm"; do
  obj="$out/$(basename "$src").o"
  objects+=("$obj")
  if [[ ! -f $obj || $src -nt $obj || $here/compile.sh -nt $obj ]]; then
    echo "$src"
    case $src in
      *.m) clang -fobjc-arc "${flags[@]}" -c "$src" -o "$obj";;
      *) clang++ -std=c++17 "${flags[@]}" -c "$src" -o "$obj";;
    esac
  fi
done
clang++ -dynamiclib -mmacosx-version-min=12.0 -arch arm64 "${objects[@]}" -framework Cocoa -framework CoreText -framework QuartzCore -framework Metal -framework CoreVideo -framework CoreGraphics -framework Carbon -o "$out/Studio.dylib"
