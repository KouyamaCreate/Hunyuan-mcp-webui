#!/usr/bin/env bash
set -euo pipefail

: "${HY3DPAINT_SOURCE:?Set HY3DPAINT_SOURCE to the external Hunyuan-mcp-webui/hy3dpaint tree}"
: "${MESH_GLB:?Set MESH_GLB to a shape-worker output GLB}"
: "${REFERENCE_IMAGE:?Set REFERENCE_IMAGE to a PNG/JPEG/WebP reference image}"

OUT_DIR="${OUT_DIR:-${PWD}/texture-smoke-output}"
WORKER_PYTHON="${WORKER_PYTHON:-python3}"

"$WORKER_PYTHON" -m texture_worker health --backend paint21
"$WORKER_PYTHON" -m texture_worker preflight \
  --backend paint21 \
  --device "${DEVICE:-mps}" \
  --render-device "${RENDER_DEVICE:-cpu}" \
  --low-memory

"$WORKER_PYTHON" -m texture_worker generate \
  --mesh-glb "$MESH_GLB" \
  --reference-image "$REFERENCE_IMAGE" \
  --output-dir "$OUT_DIR" \
  --backend paint21 \
  --device "${DEVICE:-mps}" \
  --render-device "${RENDER_DEVICE:-cpu}" \
  --low-memory \
  --max-num-view "${MAX_NUM_VIEW:-6}" \
  --multiview-resolution "${MULTIVIEW_RESOLUTION:-256}" \
  --resolution "${RESOLUTION:-512}"
