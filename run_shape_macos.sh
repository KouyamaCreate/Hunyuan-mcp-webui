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
exec "${PYTHON_BIN}" hy3dshape/macos_shape_demo.py "$@"
