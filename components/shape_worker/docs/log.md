# 作業履歴

## 2026-07-29

### 変更

- マスター計画書を全文確認し、Shape Workerを独立リポジトリとして作成した。
- 元リポジトリの未コミット変更を保持したまま、Shape推論コアとHunyuanライセンス告知をコピーした。
- Hunyuan3D-2.1単一画像、Hunyuan3D-2mv多方向画像、rembg背景除去、MPS/CPUデバイス選択、3プロファイルをWorker契約へ抽出した。
- `job_request.json` → GLB + `job_result.json` のCLI、`health`、モデル不要のモックGLBバックエンドを追加した。
- 相対入力パス、結果ステータス、メトリクス、失敗エラーをJSON仕様として文書化した。

### 理由

- MCP/Web UIからShape推論実装を分離し、共通JSONファイル契約だけで呼び出せるようにするため。
- 実モデルの初回ダウンロードやApple Silicon依存を必要とせず、MCP側の契約テストを先行できるようにするため。

### 確認

- `python -m unittest discover -s tests -v` で単一画像・多方向・profile・healthのモック契約テストを確認する。
- `shape-worker health` と `shape-worker run --mock` のCLI動作を確認する。

### 残り

- 実モデルウェイトを使った2.1/2mvの推論E2Eは、モデルキャッシュと長時間のApple Silicon実行が必要なため未確認。
- MCP側からのWorker呼び出し接続はMCPプロジェクト側の作業であり、このリポジトリでは未実装。

## 2026-07-29（MCP正本v1対応）

### 変更

- MCPの正本スキーマ3種を全文確認し、`schemas/v1/` にWorker側の契約コピーを追加した。
- 正規requestを `schema_version=1.0.0`、`worker=shape`、`generate_shape_single` / `generate_shape_multiview` とした。
- resultを `succeeded` / `failed`、snake_case、共通`artifacts`配列へ変更し、GLBを`kind=mesh` artifactとして出力するようにした。
- 旧 `mode` / `profile` / `schema_version=1.0` requestは互換アダプタで受け付け、resultはv1へ正規化するようにした。
- 単一画像、4方向画像、失敗result、旧形式互換を含むモデル不要の契約テストを追加した。

### 確認

- Workerテスト11件が成功。
- 実モデル・ウェイトなしでv1のsucceeded/failed resultとmesh artifactを確認。

### 残り

- MCPから実Workerを起動する統合接続はMCP側の責務として未確認。
