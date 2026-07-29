# 変更履歴

## 2026-07-29

### 変更

- Reference Image Workerを独立Gitリポジトリとして新規作成した。
- Codex app-server native Image Genの単一画像・front/left/back/right生成を実装した。
- `savedPath` とbase64 `result` の画像保存、ジョブJSON、CLI、health check、モックテストを追加した。

### 理由

- マスター計画書 Phase 1 のWeb UI非依存Worker分離を開始するため。

### 影響

- Web UIやMCPリポジトリのソースは変更していない。
- 生成画像・ジョブ出力はGit管理対象外にした。

### 残り

- MCP側のWorker呼び出し契約との接続は別タスクで行う。
- 実Codex app-serverを使う実画像スモークテストはCodex認証・実行環境で別途確認する。

## 2026-07-29 — MCP v1契約対応

### 変更

- `schema_version: "1.0.0"` のsnake_case request/resultへ正規化した。
- 旧camelCase requestを入力時だけ受け付ける互換アダプタを追加した。
- resultを `succeeded` / `failed`、`started_at` / `finished_at`、`errors` 配列へ変更した。
- 単一画像・多方向画像のartifactをMCP正本の共通形式へ変換した。
- `health` aliasを追加し、`health`、`health-check`、`run` のJSON出力を統一した。

### 理由

- MCP側で正本契約v1が確定したため。

### 影響

- legacy入力は動作するが、保存される `job_request.json` / `job_result.json` はv1形式になる。
- 多方向生成が途中で失敗しても、完了済み画像とartifact情報を保持する。

### 残り

- MCP側の実Worker呼び出しでv1 JSON Schema検証を行う統合テストは別タスクで実施する。


## 2026-07-29（app-server連続通知の読み取り修正）

- `select` とTextIOバッファの組み合わせを、stdout/stderr専用reader threadとqueueへ変更した。
- app-serverがresponse、imageGeneration、turn completionを連続出力した場合も、Python側バッファに残った通知を取りこぼさない。
- native app-server mockを含む全10テストが成功した。
