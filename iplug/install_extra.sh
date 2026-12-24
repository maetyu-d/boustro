#!/bin/bash
set -eu
# Build-time opt-in only. No plug-in binaries are loaded from a score.
plugin_folder="$1/Contents/Helpers/boustroAudio.app/Contents/Resources/plugins"
if [[ -n "${BOUSTRO_EXTRA_SCX:-}" ]]; then
  [[ -d "$BOUSTRO_EXTRA_SCX" ]] || { echo "Missing BOUSTRO_EXTRA_SCX directory" >&2; exit 1; }
  for src in "$BOUSTRO_EXTRA_SCX"/*.scx; do
    [[ -f "$src" && ! -L "$src" ]] || { echo "Expected regular .scx files" >&2; exit 1; }
    [[ "$src" != *$'\n'* ]] || exit 1
    dest="$plugin_folder/${src##*/}"
    [[ ! -e "$dest" ]] || { echo "Refusing to replace ${src##*/}" >&2; exit 1; }
    lipo "$src" -verify_arch arm64
    cp "$src" "$dest"
    codesign --force --sign - "$dest"
    printf '%s\n' "${src##*/}" >> "$plugin_folder/../boustro-extra-modules.txt"
  done
fi
