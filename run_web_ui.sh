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
export HY3D_WEB_HOST="${HY3D_WEB_HOST:-127.0.0.1}"
export HY3D_WEB_PORT="${HY3D_WEB_PORT:-8090}"

exec "${PYTHON_BIN}" -m uvicorn web_ui:app --host "${HY3D_WEB_HOST}" --port "${HY3D_WEB_PORT}" "$@"
