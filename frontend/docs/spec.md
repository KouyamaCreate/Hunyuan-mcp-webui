# Hunyuan3D Web UI 仕様

## 現在の到達点

Phase 3 の初期 scaffold。白基調のUIから、モックMCP HTTPサーバーへジョブを投入し、工程別進捗・再試行・キャンセル・成果物プレビュー・ダウンロードを確認できる。

## 対象の生成経路

| UIモード | `mode` | 入力 | モック成果物 |
| --- | --- | --- | --- |
| 画像から3D | `image_to_3d` | 画像ファイル、任意の補足プロンプト | 参照画像、GLB |
| テキスト → 1枚 | `text_to_image` | プロンプト | 正面画像、GLB |
| テキスト → 多方向 | `text_to_multiview` | プロンプト | front / left / back / right、GLB |

実MCP接続時もUIが期待するJSON形状は同じにする。推論処理やPythonモジュールはUIへ含めない。

## 画面

- 左サイドバー: 生成経路の選択、入力、生成開始
- 中央: 選択中ジョブの工程別進捗、再試行・キャンセル
- 下部: 生成画像のサムネイルとGLBプレビュー用の軽量ビュー
- 右サイドバー: ジョブ履歴と接続状態

主な操作には `data-testid` を付け、PlaywrightでUI契約を確認できるようにしている。

## クロスプロジェクト契約

MCPリポジトリの `schemas/v1/` が正本。Web UIはJSON Schemaを複製せず、`pipeline_contract_info` で `schema_version=1.0.0` を検出し、`validate_pipeline_contract`へJSONを渡して検証する。v1のcanonical documentはsnake_caseで、成果物は`job_result.artifacts`と`asset_manifest.artifacts`の共通配列に入る。

### `GET /pipeline_contract_info`

実MCPでは `pipeline_contract_info` MCP tool、モックでは同じ形のHTTP adapterを返す。`schemas`には正本のschema ID、`tools`には検証エンドポイントを含む。

### `POST /validate_pipeline_contract`

```json
{
  "schema_name": "job_result",
  "payload_json": "{...}"
}
```

実MCPでは`validate_pipeline_contract` MCP toolへそのまま橋渡しし、モックは同じ境界を提供する。

### `POST /jobs`

推奨入力はv1 `job_request`そのもの。

```json
{
  "schema_version": "1.0.0",
  "job_id": "ui-contract-001",
  "worker": "image",
  "operation": "generate_reference_multiview",
  "input": {"prompt": "small red robot", "views": ["front", "left", "back", "right"]},
  "options": {"profile": "balanced"},
  "output": {"format": "glb"},
  "metadata": {"source": "hunyuan3d-webui"}
}
```

レスポンスの`job`は既存UIとの互換 façadeとして残し、次のv1文書を同じレスポンスへ併載する。

- `job_request`: v1 request
- `job_result`: v1 result。完了時のcanonical statusは`succeeded`、失敗時は`failed`
- `asset_manifest`: v1 manifest

旧形式の`mode` / `prompt` / `inputImage`入力もモックでは互換アダプタで受け付けるが、新規クライアントはv1 requestを送る。

### MCP tool bridge

`real_mcp`ではNodeサーバーが`run_mcp_server.sh`をstdio MCP clientとして起動し、次のHTTPへ橋渡しする。

- `GET /pipeline_contract_info` → `pipeline_contract_info`
- `POST /validate_pipeline_contract` → `validate_pipeline_contract`
- `GET /worker_registry` → `worker_registry`
- `GET /worker_health?worker=shape` → `worker_health`
- `POST /execute_worker_job` → `execute_worker_job`

実MCPの`/jobs`パイプライン実行は未接続で、`501 real_pipeline_not_implemented`を返す。モックへ暗黙fallbackしない。

### `GET /jobs/:id` / retry / cancel / artifacts

モックの既存ジョブ操作は維持する。`GET /jobs/:id`はv1文書を含む。`retry`と`cancel`後もv1 `job_result`を更新し、成果物配列はcanonical artifact形状で返す。

`GET /jobs/:id/artifacts/:artifactId`は`Content-Disposition: attachment`と`Content-Length`を設定し、UIのfetch→Blob→`<a download>`経路で確実に保存する。

## 設定

- `PORT`: Nodeサーバーのポート。既定値 `4173`
- `HUNYUAN3D_BACKEND`: `mock`（既定）または`real_mcp`。値は明示的に選択し、real MCP失敗時に切り替えない
- `HUNYUAN3D_MCP_COMMAND`: real MCP起動コマンド。既定値 `/Users/koseiyamamoto/Documents/GitHub/Hunyuan-mcp-webui/run_mcp_server.sh`
- `HUNYUAN3D_MCP_ROOT`: real MCPのcwd。既定値 `/Users/koseiyamamoto/Documents/GitHub/Hunyuan-mcp-webui`
- `window.__APP_CONFIG__.backend`: 初期表示値。起動後の`/health`レスポンスで実バックエンド名に更新
- `window.__APP_CONFIG__.apiBaseUrl`: MCP/HTTP adapterのAPIベースURL

## エラー時の挙動

- ジョブ作成失敗: フォーム上部にエラーを表示し、入力値を保持
- ポーリング失敗: 接続状態をエラー表示し、再取得ボタンを表示
- キャンセル後: 完了済み成果物はダウンロード可能なまま、再試行ボタンを表示
- v1検証失敗: contract panelを`INVALID`にし、MCPから返ったエラーを表示
- real MCP起動失敗: `503 real_mcp_unavailable`を表示し、mockへfallbackしない
- モックのGLBは実モデルではないため、プレビューは形状確認用の簡易ビューと明示する

## 未実装

- 実MCPの認証・接続設定画面
- 実GLBをThree.jsで読み込む3Dビューワー
- 大容量ファイルのチャンクアップロードと再開
- ジョブをMCP再起動後にサーバー側永続ストアから復元する処理
- real_mcpモードでのUIパイプライン全体（現段階はworker job bridgeまで）
