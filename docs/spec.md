# Hunyuan-mcp-webui Mac仕様

## 対象環境

- Apple Silicon macOS（現環境はApple M4 Pro、48GB RAM）
- Python 3.10.17（`.venv`）
- PyTorch 2.5.1 + Apple MPS backend
- CUDA専用依存はMac環境ではインストールしない

## 実行モード

### Shape生成

```bash
./run_shape_macos.sh assets/demo.png --output shape_macos.glb
```

デバイスは `HY3D_DEVICE` または `--device` で変更できる。既定値はMPSで、MPSが利用できない場合はCPUにフォールバックする。

モデルは初回実行時にHugging Faceから `~/.cache/hy3dgen` へ取得される。`HY3DGEN_MODELS` で保存先を変更できる。

### Gradioアプリ

```bash
./run_macos.sh
```

既定では `http://127.0.0.1:8080` を使用する。`HY3D_PORT`、`HY3D_DEVICE`、`HY3D_SHAPE_MODEL`、`HY3D_PAINT_MODEL` で変更できる。

テクスチャ生成を無効にしてShapeだけ使う場合:

```bash
./run_macos.sh --disable_tex
```

初回のGradio起動時は、テクスチャ無効でも背景除去用のrembg/U2Netモデル（約176MB）が必要になる。

## Apple Silicon向け実装

- Shapeのニューラル推論はMPSで実行する。
- MPS未実装演算は `PYTORCH_ENABLE_MPS_FALLBACK=1` でCPUへフォールバックする。
- PaintのカスタムラスタライザはCUDAまたはCPUのみのため、MPS時はCPU版をビルドして使用する。
- Paintの拡散モデルはMPS、メッシュ投影・ベイクはCPUに分離する。
- BlenderのPythonモジュールがない場合は、Pygltflib／TrimeshによるGLB変換へフォールバックする。

## セットアップ

```bash
./setup_macos.sh
```

このスクリプトはPython 3.10.17、Mac用依存、CPUカスタムラスタライザ、任意のReal-ESRGANチェックポイントを準備する。Shape／Paintモデル本体は初回実行時に取得する。

Shapeの通常運用は既定値（50ステップ、解像度384）を使用する。低設定の動作確認では、例えば `--steps 5 --octree-resolution 128 --num-chunks 512` を指定できる。解像度を上げるほどApple Siliconではボリュームデコード時間が増える。

### MCPサーバ

外部プログラムからstdioで呼び出す場合:

```bash
./run_mcp_server.sh
```

MCPツールとして `health_check`、`model_info`、`generate_shape`、`generate_shape_multiview` を公開する。`generate_shape` は画像1枚、`generate_shape_multiview` は front / left / back / right の画像4枚を受け取り、GLBの絶対パスを返す。モデルはプロセス内で遅延ロード・再利用する。

Claude Desktopなどのstdio対応クライアントでは、MCP設定に次を追加する:

```json
{
  "mcpServers": {
    "hunyuan3d": {
      "command": "/Users/koseiyamamoto/Documents/GitHub/Hunyuan-mcp-webui/run_mcp_server.sh"
    }
  }
}
```

MCPサーバはShape生成を担当する。テクスチャ生成は現時点では既存のGradio/API経路を使用する。

### ローカルWeb UI

ブラウザでファイル選択、テキスト入力、生成途中の多方向画像、GLBプレビューを扱う場合:

```bash
./run_web_ui.sh
```

既定URLは `http://127.0.0.1:8090`。`HY3D_WEB_HOST`、`HY3D_WEB_PORT`、`HY3D_WEB_JOBS` で変更できる。

Web UIには次の3経路がある。

- `画像 → 3D`: アップロードした画像を `tencent/Hunyuan3D-2.1` に渡す。
- `テキスト → 1枚画像 → 3D`: Codex app-serverの `gpt-image-2` で1枚の画像を生成し、`tencent/Hunyuan3D-2.1` に渡す。
- `テキスト → 4方向画像 → 3D`: Codex app-serverの `gpt-image-2` で正面画像を生成し、それを参照画像として左・背面・右を生成してから、公式の `tencent/Hunyuan3D-2mv` に直結する。UIには生成途中の画像4枚と完了後のGLBを表示する。

テキスト経路のプロバイダはUIで `Codex app-server + GPT Image 2` と `ローカルHunyuanDiTのみ` を切り替えられる。Codex経路はstdio JSON-RPCでapp-serverを起動し、`imageGeneration` itemの `savedPath` をジョブディレクトリへコピーする。Codex CLIの場所がPATHにない場合は `HY3D_CODEX_BIN` を指定する。Codexのログイン状態と `gpt-image-2` の利用権限は別途必要で、プロジェクトからOpenAI APIキーを直接扱わない。現在のCodexをChatGPTアカウント認証で使う場合、app-serverから `gpt-image-2` を指定できないため、APIキー認証へ切り替えるか、UIのローカルHunyuanDiTを選択する。

Codex認証状態は次で確認できる。

```bash
codex login status
```

APIキー認証へ切り替える場合は、キーをリポジトリへ保存せず、環境変数からCodexへ渡す。

```bash
printenv OPENAI_API_KEY | codex login --with-api-key
codex login status
```

切り替え後はWeb UIを再起動する。APIキー側でも `gpt-image-2` の利用権限と課金設定が必要になる。

初回のテキスト経路では、選択したバックエンドの画像生成モデルと、対応するShapeモデルの重みが取得される。Codex経路では画像生成の実行はCodex app-server側で行われる。M4 Proでの動作確認はまず `3D steps=5`、`octree resolution=128`、`num chunks=512` を使う。

主な環境変数は次の通り。

- `HY3D_CODEX_BIN`: `codex` 実行ファイルのパス。
- `HY3D_CODEX_IMAGE_MODEL`: Codex app-serverで使う画像モデル。既定値は `gpt-image-2`。
- `HY3D_SHAPE_MODEL` / `HY3D_SHAPE_SUBFOLDER`: 1枚画像経路のShapeモデル。既定値は `tencent/Hunyuan3D-2.1` / `hunyuan3d-dit-v2-1`。
- `HY3D_MV_MODEL` / `HY3D_MV_SUBFOLDER`: 多方向経路のShapeモデル。既定値は `tencent/Hunyuan3D-2mv` / `hunyuan3d-dit-v2-mv`。

Web APIの主なエンドポイントは `GET /api/health`、`POST /api/jobs`、`GET /api/jobs/{job_id}`、`GET /api/jobs/{job_id}/views/{view}`、`GET /api/jobs/{job_id}/file`。ジョブは1件ずつ実行し、生成データは `web_jobs/` に保存する。
