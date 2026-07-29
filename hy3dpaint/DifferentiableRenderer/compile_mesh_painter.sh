#!/usr/bin/env bash
# Modified by Hunyuan-mcp-webui contributors in 2026 for Apple Silicon:
# use the active Python/pybind11 toolchain and macOS dynamic lookup linking.
set -euo pipefail

PYTHON_BIN="${PYTHON_BIN:-python3}"
CXX_BIN="${CXX:-c++}"
EXT_SUFFIX="$(${PYTHON_BIN} -c 'import sysconfig; print(sysconfig.get_config_var("EXT_SUFFIX"))')"
read -r -a PYTHON_INCLUDES <<< "$(${PYTHON_BIN} -m pybind11 --includes)"

EXTRA_LINKER_FLAGS=()
if [[ "$(uname -s)" == "Darwin" ]]; then
  EXTRA_LINKER_FLAGS=(-undefined dynamic_lookup)
fi

"${CXX_BIN}" -O3 -Wall -shared -std=c++11 -fPIC \
  "${EXTRA_LINKER_FLAGS[@]}" \
  "${PYTHON_INCLUDES[@]}" \
  mesh_inpaint_processor.cpp \
  -o "mesh_inpaint_processor${EXT_SUFFIX}"
