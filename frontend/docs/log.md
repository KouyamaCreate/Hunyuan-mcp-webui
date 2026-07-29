# 作業履歴

## 2026-07-29

### 変更

- 独立GitリポジトリとしてWeb UI scaffoldを新規作成
- 画像入力、テキスト→1枚、テキスト→多方向の3経路を追加
- モックMCP HTTP API、工程別進捗、再試行、キャンセル、成果物ダウンロードを追加
- 画像サムネイルと簡易GLBプレビューを追加
- Node標準のAPI契約テストとPlaywrightブラウザE2Eを追加

### 理由

- Phase 3の初期到達点として、実WorkerなしでUIとMCP契約を検証するため
- UIとPython推論を分離し、後続Workerを設定切替で接続できる境界を作るため

### 影響

- 新規プロジェクト `/Users/koseiyamamoto/Documents/GitHub/Hunyuan3D-webui` のみ
- 生成物・モデルファイルは `.gitignore` で除外

### 残り

- 実MCP adapterの接続
- 実GLBのThree.jsプレビュー
- MCP再起動後の永続ジョブ復元

## 2026-07-29（MCP v1 adapter）

### 変更

- MCP正本v1の`job_request` / `job_result` / `asset_manifest`をモックレスポンスへ併載
- `pipeline_contract_info` / `validate_pipeline_contract`によるUI側検証表示を追加
- `HUNYUAN3D_BACKEND=mock|real_mcp`の明示切替を追加
- Node stdio MCP clientで`pipeline_contract_info`、`worker_registry`、`worker_health`、`execute_worker_job`をHTTP bridge化
- 実MCP未接続時の暗黙mock fallbackを禁止
- 実MCPのcontract/healthだけを使う統合テストを追加

### 影響

- Web UIプロジェクト内のみ。MCPリポジトリは変更していない。
- 既存の`job` façade、モックE2E、旧mode入力は互換維持。

### 確認

- APIテスト4件（実MCP統合を有効化した場合も全件）
- Playwright E2E 3件
