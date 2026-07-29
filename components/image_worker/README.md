# Hunyuan3D Reference Image Worker

Web UIに依存せず、Codex app-server native Image GenでHunyuan3D用の参照画像を生成する独立Workerです。

## できること

- テキストから1枚の参照画像を生成
- 同じ対象物の `front` / `left` / `back` / `right` を生成
- 透明背景を優先し、非対応時は純白背景へフォールバックする指示を統一
- app-serverのbase64 `result` と `savedPath` を保存
- MCP正本v1の `job_request.json` / `job_result.json` を読み書き
- `health` / `health-check` によるCodex実行ファイルの確認

大容量モデルや生成画像はリポジトリへ保存しません。実行データは `jobs/` などのGit管理外ディレクトリへ出力してください。

## 前提

- macOSまたはCodex app-serverを実行できる環境
- ChatGPT認証済みの `codex` CLI
- Python 3.10以上

Codex CLIの場所がPATHにない場合は `HY3D_CODEX_BIN` を設定するか、CLIの `--codex-bin` を使います。

## 実行例

依存関係なしで、リポジトリ直下から実行できます。

```bash
PYTHONPATH=src python -m hunyuan3d_image_worker health
PYTHONPATH=src python -m hunyuan3d_image_worker run \
  --request examples/job_request.json
```

`run` は `job_request.json` を正規化してジョブディレクトリへ保存し、同じディレクトリへ `job_result.json` と画像を出力します。stdoutはJSONだけで、診断メッセージはstderrへ出力します。

従来の簡易生成コマンドも利用できます。内部ではv1形式のリクエストを作成して同じWorker処理を実行します。

```bash
PYTHONPATH=src python -m hunyuan3d_image_worker generate \
  --prompt "a stylized low-poly wooden treasure chest" \
  --output-dir ./jobs/chest
PYTHONPATH=src python -m hunyuan3d_image_worker generate \
  --prompt "a stylized low-poly wooden treasure chest" \
  --output-dir ./jobs/chest-multiview --multiview
```

camelCaseの旧形式リクエストも入力として受け付けますが、保存される `job_request.json` と `job_result.json` はv1 snake_caseです。契約の詳細は [`docs/spec.md`](docs/spec.md) を参照してください。

## テスト

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

テストはCodexを起動せず、画像結果のmaterialize処理、native JSON-RPCモック、v1正規化、単一画像、多方向の部分失敗を検証します。

## 関連計画

このWorkerは `Hunyuan-mcp-webui/docs/multi-project-roadmap.md` のPhase 1に対応します。MCP、Shape Worker、Web UIなどの別プロジェクトはこのリポジトリへimportせず、JSON/CLI/共通Workspaceを介して連携します。
