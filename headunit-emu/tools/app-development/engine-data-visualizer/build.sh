#!/usr/bin/env bash
# Build of the VIEW_MODE_ENGINEDATA example view (vehicle parameter visualizer).
# Verified toolchain (2026-12): AIR SDK 32 compiler (free) + JDK>=11
#   (also tested with Java 25 — only a benign Guava warning about inheritableThreadLocals).
#   amxmlc -swf-version=21 produces a ZWS v21 (LZMA) SWF — same format as the HU stock
#   VIEW_MODE_*.swf views. The HU ships its own runtime (AIRPlayer 3.8 bespoke); only the
#   compiler is needed here to produce the SWF.
#   Compiler: https://airdownload.adobe.com/air/win/download/32.0/AIRSDK_Compiler.zip (~465 MB)
#
# Required environment (CONTRIBUTING §5: no local paths hardcoded — tools take paths as arguments):
#   AMXMLC          path to the amxmlc binary (AIR SDK 32 compiler)
#   ANE             path to the stock ServiceContainer.ane UNPACKED directory
#                   (from the HU firmware: usr/etc/hmi_contents/extdir/ServiceContainer.ane)
#   FRAMEWORK_SWC   path to director_fw.swc — the Director framework (Starling/Feathers/
#                   robotlegs/BaseScreen) extracted once with FFDec:
#                     java -jar ffdec.jar -swf2swc director_fw.swc /path/to/Director20FHI.swf
#
# Usage:
#   AMXMLC=... ANE=... FRAMEWORK_SWC=... ./build.sh
#
# Notes:
# - An unpacked ANE directory is NOT indexed by amxmlc, and pointing only at library.swf
#   resolves part of the classes; repackaging catalog.xml + library.swf as a .swc (ZIP)
#   resolves ALL of them. build.sh does that repackage into .build/ automatically.
# - -compiler.external-library-path = types resolved WITHOUT embedding; at runtime the
#   Director's ApplicationDomain resolves them (that is why stock views are ~17 KB).
# - swf-version=21 == AIR 3.8 == FP 11.8 (what the HU runs). Output flag is -output (not -out).
set -euo pipefail
cd "$(dirname "$0")"

: "${AMXMLC:?ERROR: set AMXMLC=/path/to/amxmlc (AIR SDK 32 compiler)}"
: "${ANE:?ERROR: set ANE=/path/to/ServiceContainer.ane (unpacked directory, from the HU firmware)}"
: "${FRAMEWORK_SWC:?ERROR: set FRAMEWORK_SWC=/path/to/director_fw.swc (FFDec -swf2swc from Director20FHI.swf)}"

if [ ! -x "$AMXMLC" ]; then echo "ERROR: AMXMLC not executable: $AMXMLC" >&2; exit 1; fi
if [ ! -d "$ANE" ]; then echo "ERROR: ANE must be the UNPACKED directory: $ANE" >&2; exit 1; fi
if [ ! -f "$FRAMEWORK_SWC" ]; then echo "ERROR: FRAMEWORK_SWC not found: $FRAMEWORK_SWC" >&2; exit 1; fi
echo "amxmlc:     $AMXMLC"
echo "ANE:        $ANE"
echo "framework:  $FRAMEWORK_SWC"

# --- ServiceContainer ANE (AS3 proxy) -> repackage as .swc for type-checking ---
SWC="$(pwd)/.build/ServiceContainer.swc"
mkdir -p "$(dirname "$SWC")"
python3 - "$ANE" "$SWC" <<'PY'
import zipfile, sys
ane, swc = sys.argv[1], sys.argv[2]
with zipfile.ZipFile(swc, 'w', zipfile.ZIP_DEFLATED) as z:
    z.write(ane + '/catalog.xml', 'catalog.xml')
    z.write(ane + '/library.swf', 'library.swf')
PY

# --- compile ---
"$AMXMLC" \
  -swf-version=21 \
  -source-path src \
  -compiler.external-library-path+="$FRAMEWORK_SWC" \
  -compiler.external-library-path+="$SWC" \
  -output VIEW_MODE_ENGINEDATA.swf \
  src/VIEW_MODE_ENGINEDATA.as

echo "OK -> VIEW_MODE_ENGINEDATA.swf (ZWS v21)"
