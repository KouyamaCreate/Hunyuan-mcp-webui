#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON_BIN="${ROOT_DIR}/.venv/bin/python"

if [[ ! -x "${PYTHON_BIN}" ]]; then
  echo "${PYTHON_BIN} was not found. Run ./setup_macos.sh first." >&2
  exit 1
fi

DEVICE="${HY3D_DEVICE:-mps}"
PORT="${HY3D_PORT:-8080}"

cd "${ROOT_DIR}"
export PYTORCH_ENABLE_MPS_FALLBACK="${PYTORCH_ENABLE_MPS_FALLBACK:-1}"
exec "${PYTHON_BIN}" gradio_app.py \
  --model_path "${HY3D_SHAPE_MODEL:-tencent/Hunyuan3D-2.1}" \
  --subfolder "${HY3D_SHAPE_SUBFOLDER:-hunyuan3d-dit-v2-1}" \
  --texgen_model_path "${HY3D_PAINT_MODEL:-tencent/Hunyuan3D-2.1}" \
  --device "${DEVICE}" \
  --port "${PORT}" \
  --low_vram_mode \
  "$@"
