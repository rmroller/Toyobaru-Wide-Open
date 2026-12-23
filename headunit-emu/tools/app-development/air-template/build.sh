#!/usr/bin/env bash
# Compila la plantilla AIR offline (AIR SDK 32 compiler + JDK >= 11).
#   bash build.sh            -> hello.swf y synthviewer.swf (SWF v21 como los VIEW_MODE de la HU)
#   AMXMLC=/ruta/bin/amxmlc bash build.sh
set -euo pipefail
cd "$(dirname "$0")"
AMXMLC="${AMXMLC:-}"
if [ -z "$AMXMLC" ]; then
  for c in amxmlc /opt/adobe/air_sdk/bin/amxmlc; do
    if command -v "$c" >/dev/null 2>&1 || [ -x "$c" ]; then AMXMLC="$c"; break; fi
  done
fi
[ -n "$AMXMLC" ] || { echo "ERROR: exporta AMXMLC=/ruta/bin/amxmlc (AIR SDK 32 compiler)" >&2; exit 1; }

"$AMXMLC" -swf-version=21 -o hello.swf        src/HelloHU.as
"$AMXMLC" -swf-version=21 -o synthviewer.swf  src/SynthViewer.as
echo "OK: hello.swf, synthviewer.swf"
