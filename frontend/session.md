# Session

## 2026-07-29

- Phase 3の初期Web UI scaffoldを作成。
- 参照元 `/Users/koseiyamamoto/Documents/GitHub/Hunyuan-mcp-webui` は未コミット変更があるため読み取りのみ。
- 次の作業は実MCP adapter、Three.js GLB preview、永続ジョブ復元。
- MCP v1 adapterを追加。`HUNYUAN3D_BACKEND=real_mcp`でstdio bridgeを使い、未指定時はmock。
- 実MCP統合テストは`HUNYUAN3D_RUN_REAL_MCP=1 npm test`でcontract/healthのみ検証。
