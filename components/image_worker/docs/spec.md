# Reference Image Worker 仕様

## 目的

`Hunyuan3D-image-worker` は、Web UIを起動せずにCodex app-server native Image Genを呼び出し、Hunyuan3Dへ渡す参照画像を作る独立Workerである。

入出力の正本はMCPのJSON Schema v1（`schema_version: "1.0.0"`）である。WorkerはMCPリポジトリへimportせず、JSONファイルとCLIで連携する。

## `job_request.json`

正規形はsnake_caseで、Worker用の最小入力は次のとおり。

```json
{
  "schema_version": "1.0.0",
  "job_id": "example-001",
  "worker": "image",
  "operation": "generate_reference_single",
  "input": {
    "prompt": "a stylized low-poly wooden treasure chest"
  },
  "options": {
    "model": "optional-model-override",
    "timeout_seconds": 300
  },
  "output": {
    "directory": "./jobs/example-001"
  },
  "metadata": {}
}
```

多方向の場合は `operation` を `generate_reference_multiview` にする。

- `job_id`: `^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$`
- `worker`: このWorkerでは `image` 固定
- `input.prompt`: 必須の非空文字列
- `options.model`: 任意のCodexモデル上書き
- `options.timeout_seconds`: 画像1枚ごとの正の秒数。既定値は300
- `output.directory`: リクエストファイルからの相対パス。省略時は `HY3D_IMAGE_WORKSPACE/<job_id>`

前バージョンのcamelCase形式（`schemaVersion`、`jobId`、root-level `prompt`、`outputDir`、`timeoutSeconds`、`generate_image` / `generate_multiview`）も入力時だけ受け付ける。Workerはジョブディレクトリ内の `job_request.json` を常にv1 snake_caseで書き出すため、既存の入力ファイルを上書きしない。

## 生成経路

### 単一画像

`generate_reference_single` は `image.png` を1枚生成する。成果物の `view` は `single` である。

### 多方向画像

`generate_reference_multiview` は次の順で4枚を生成する。

1. `front.png`
2. `left.png`（frontを参照画像にする）
3. `back.png`（frontを参照画像にする）
4. `right.png`（frontを参照画像にする）

すべての画像に、透明背景優先、非対応時は純白背景、床・台・環境・影なし、対象物1個という指示を付加する。方向画像は同一対象物を維持し、カメラ方向だけを変更するよう指示する。

## `job_result.json`

Workerは成功・失敗のどちらでも結果を書き出す。実行時の結果ステータスは `succeeded` または `failed` である。多方向処理の途中で失敗した場合、完了済み画像を `artifacts` に残す。

```json
{
  "schema_version": "1.0.0",
  "job_id": "example-001",
  "worker": "image",
  "operation": "generate_reference_single",
  "status": "succeeded",
  "started_at": "2026-07-29T00:00:00Z",
  "finished_at": "2026-07-29T00:01:00Z",
  "artifacts": [
    {
      "id": "reference_image_single",
      "kind": "image",
      "role": "reference_image",
      "path": "image.png",
      "media_type": "image/png",
      "sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
      "view": "single",
      "metadata": {
        "source": "savedPath",
        "size_bytes": 123456
      }
    }
  ],
  "metrics": {
    "provider": "codex_app_server_native_image_gen",
    "background_policy": "transparent_preferred_white_fallback"
  },
  "warnings": [],
  "errors": []
}
```

各artifactはMCP正本の共通形式（`id`、`kind`、`role`、`path`）を使用する。画像固有情報は `media_type`、`sha256`、`view`、`metadata` に記録する。`path` は `job_result.json` があるジョブディレクトリからの相対パスで、絶対パスや親ディレクトリ参照を保存しない。

## CLI

標準の実行経路は `run --request` である。`run` と `health` はstdoutへJSONのみを出力し、診断メッセージはstderrへ出力する。

```bash
PYTHONPATH=src python -m hunyuan3d_image_worker health
PYTHONPATH=src python -m hunyuan3d_image_worker health-check
PYTHONPATH=src python -m hunyuan3d_image_worker run \
  --request examples/job_request.json
```

`health-check` は後方互換の既存コマンドで、`health` のaliasとして同じJSON形式を返す。`--json` オプションも互換のため受け付けるが、出力は常にJSONである。

`generate` は既存の簡易入力を残した互換用コマンドであり、内部ではv1形式の `job_request.json` を作って `run` 相当の処理を行う。新しい呼び出し元はv1 JSONを作成して `run` を使う。

終了コードは、成功0、Worker処理失敗1、入力JSON不正などのCLI入力エラー2である。

`HY3D_CODEX_BIN` または `--codex-bin` でCodex CLIの場所を指定できる。`HY3D_IMAGE_WORKSPACE` または `--workspace` は `output.directory` 省略時の既定ジョブ置き場である。health checkは画像生成を行わず、Codex実行ファイルと `codex --version` の実行だけを確認する。

## 未実装

- HTTP transport
- MCP tool定義そのもの（MCP側がWorker CLIを呼ぶ）
- 背景除去、Shape推論、GLB生成
- 画像の再利用判定用入力ハッシュとキャンセルAPI
- `asset_manifest.json` の生成（後続の共通Manifest工程で扱う）

これらはマスター計画書の別PhaseまたはMCP側の責務である。
