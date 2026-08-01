#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON_BIN="${ROOT_DIR}/.venv/bin/python"

if [[ ! -x "${PYTHON_BIN}" ]]; then
  echo "${PYTHON_BIN} was not found. Run ./setup_macos.sh first." >&2
  exit 1
fi

cd "${ROOT_DIR}"
export PYTORCH_ENABLE_MPS_FALLBACK="${PYTORCH_ENABLE_MPS_FALLBACK:-1}"
export HY3DPAINT_SOURCE="${HY3DPAINT_SOURCE:-${ROOT_DIR}/hy3dpaint}"
export HY3D_TEXTURE_BACKEND="${HY3D_TEXTURE_BACKEND:-paint21}"
export HY3D_TEXTURE_REALESRGAN_CKPT="${HY3D_TEXTURE_REALESRGAN_CKPT:-${ROOT_DIR}/hy3dpaint/ckpt/RealESRGAN_x4plus.pth}"
exec "${PYTHON_BIN}" "${ROOT_DIR}/mcp_server.py" "$@"
