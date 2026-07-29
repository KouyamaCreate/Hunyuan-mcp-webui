#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON_VERSION="3.10.17"
VENV_DIR="${ROOT_DIR}/.venv"
UV_CACHE_DIR_VALUE="${HY3D_UV_CACHE_DIR:-${ROOT_DIR}/.uv-cache-macos}"

if [[ "$(uname -s)" != "Darwin" || "$(uname -m)" != "arm64" ]]; then
  echo "This setup script targets Apple Silicon macOS (Darwin arm64)." >&2
  exit 1
fi

if ! command -v uv >/dev/null 2>&1; then
  echo "uv is required. Install it with Homebrew: brew install uv" >&2
  exit 1
fi

export UV_CACHE_DIR="${UV_CACHE_DIR_VALUE}"
export CMAKE_POLICY_VERSION_MINIMUM="${CMAKE_POLICY_VERSION_MINIMUM:-3.5}"
export CMAKE_GENERATOR="${CMAKE_GENERATOR:-Unix Makefiles}"

echo "[1/7] Installing Python ${PYTHON_VERSION}..."
uv python install "${PYTHON_VERSION}"

echo "[2/7] Creating ${VENV_DIR}..."
uv venv --python "${PYTHON_VERSION}" "${VENV_DIR}"

echo "[3/7] Installing Python dependencies..."
uv pip install --python "${VENV_DIR}/bin/python" --upgrade pip setuptools wheel
uv pip install --python "${VENV_DIR}/bin/python" -r "${ROOT_DIR}/requirements-macos.txt"

echo "[4/7] Building xatlas for Apple Silicon..."
export PATH="${VENV_DIR}/bin:${PATH}"
uv pip install --python "${VENV_DIR}/bin/python" --no-build-isolation xatlas==0.0.9

echo "[5/7] Building the CPU custom rasterizer..."
export MAX_JOBS="${MAX_JOBS:-4}"
uv pip install --python "${VENV_DIR}/bin/python" --no-build-isolation -e "${ROOT_DIR}/hy3dpaint/custom_rasterizer"

echo "[6/7] Building the mesh-aware UV inpaint extension..."
(
  cd "${ROOT_DIR}/hy3dpaint/DifferentiableRenderer"
  PYTHON_BIN="${VENV_DIR}/bin/python" bash ./compile_mesh_painter.sh
)

echo "[7/7] Preparing the optional Real-ESRGAN checkpoint..."
mkdir -p "${ROOT_DIR}/hy3dpaint/ckpt"
if [[ ! -f "${ROOT_DIR}/hy3dpaint/ckpt/RealESRGAN_x4plus.pth" ]]; then
  curl -fL --retry 3 \
    "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth" \
    -o "${ROOT_DIR}/hy3dpaint/ckpt/RealESRGAN_x4plus.pth"
fi

echo
echo "Setup complete. Run:"
echo "  ./run_macos.sh"
echo "  ./run_shape_macos.sh assets/demo.png"
echo "  ./run_web_ui.sh"
