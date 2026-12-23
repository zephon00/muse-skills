#!/usr/bin/env bash
set -euo pipefail

if [ $# -lt 2 ]; then
  echo "Usage: $0 <input.psd> <output_dir> [MP4|PNG_SEQ|NONE] [samples]"
  exit 1
fi

PSD_PATH="$1"
OUT_DIR="$2"
RENDER_MODE="${3:-MP4}"
SAMPLES="${4:-2}"

PYTHON_BIN="${PYTHON_BIN:-python3}"
BLENDER_BIN="${BLENDER_BIN:-blender}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "[1/2] Extracting PSD (v6) -> PNG + layout.json ..."
"${PYTHON_BIN}" "${SCRIPT_DIR}/extract_psd.py"   --input "${PSD_PATH}"   --output "${OUT_DIR}"   --include-hidden

echo "[2/2] Building Blender rig, animation, .blend & preview (${RENDER_MODE}, samples=${SAMPLES}) ..."
"${BLENDER_BIN}" --background --python "${SCRIPT_DIR}/blender_import_rig_anim_v6.py" --   --input-dir "${OUT_DIR}"   --save-blend "${OUT_DIR}/character_rig_v6.blend"   --render-mode "${RENDER_MODE}"   --render-out "${OUT_DIR}/preview.mp4"   --samples "${SAMPLES}"

echo "Done! Output directory: ${OUT_DIR}"
