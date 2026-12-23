#!/usr/bin/env bash
set -euo pipefail
SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DIR="$HOME/workspace/custom-skills/live2d_blender_psd"
mkdir -p "$DIR/scripts"
for f in SKILL.md skill.yaml NOTICE.md README.md; do
  if [ -f "$DIR/$f" ]; then cp "$DIR/$f" "$DIR/$f.bak"; echo "backed up $f -> $f.bak"; fi
  cp "$SRC_DIR/$f" "$DIR/$f"
done
for f in extract_psd.py blender_import_rig_anim_v6.py run_pipeline.sh requirements.txt; do
  if [ -f "$DIR/scripts/$f" ]; then cp "$DIR/scripts/$f" "$DIR/scripts/$f.bak"; echo "backed up scripts/$f -> scripts/$f.bak"; fi
  cp "$SRC_DIR/scripts/$f" "$DIR/scripts/$f"
done
chmod +x "$DIR/scripts/run_pipeline.sh"
echo "installed live2d_blender_psd to $DIR"
