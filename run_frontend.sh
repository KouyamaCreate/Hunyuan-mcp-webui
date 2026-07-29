#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "$0")" && pwd)"
export HUNYUAN3D_BACKEND="${HUNYUAN3D_BACKEND:-real_mcp}"
export HUNYUAN3D_MCP_ROOT="${HUNYUAN3D_MCP_ROOT:-$PROJECT_ROOT}"
export HUNYUAN3D_MCP_COMMAND="${HUNYUAN3D_MCP_COMMAND:-$PROJECT_ROOT/run_mcp_server.sh}"

cd "$PROJECT_ROOT/frontend"
exec npm run dev
