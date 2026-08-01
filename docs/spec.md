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

Shapeの通常運用はバランス設定（30ステップ、解像度256、チャンク20000）を使用する。高品質設定は50ステップ・解像度384・チャンク20000、短時間のプレビュー設定は15ステップ・解像度192・チャンク20000である。低設定の動作確認では、例えば `--steps 5 --octree-resolution 128 --num-chunks 512` を指定できるが、本番生成には使わない。解像度とステップ数を上げるほどApple Siliconでは処理時間が増える。

画像入力は既定でrembg/U2Netによる背景除去を行い、透明なRGBA画像をShapeモデルへ渡す。入力に既に透明なアルファがある場合はそのアルファを保持する。無効化する場合は `HY3D_REMOVE_BACKGROUND=0` を指定する。rembgのU2Netモデルは初回だけ約176MB取得される。

### MCPサーバ

外部プログラムからstdioで呼び出す場合:

```bash
./run_mcp_server.sh
```

MCPツールとして `health_check`、`model_info`、`generate_shape`、`generate_shape_multiview`、`generate_asset_pack`、`asset_pack_status`、`resume_asset_pack` を公開する。`generate_shape` は画像1枚、`generate_shape_multiview` は front / left / back / right の画像4枚を受け取り、GLBの絶対パスを返す。モデルはプロセス内で遅延ロード・再利用する。

`generate_asset_pack` は公開stdio MCP tool callを起点に、Codex native Image Gen（またはcallerが提供したpack内concept画像）、Shape（単一画像ならHunyuan3D-2.1、多方向ならHunyuan3D-2mv）、必須のHunyuan3D-Paint-2.1、外部Blender Processorを順に実行し、処理済みGLBとhandoff manifestを返す。`asset_pack_status`は永続state、`resume_asset_pack`は失敗stageを再実行し、`extend_asset_pack`は既存packへ新しいassetを追加して追加分だけをImage→Shape→Paint→Blenderで処理する。`resume_asset_pack(asset_ids=[...], restart_stage=...)`は指定assetのstageと全下流stageだけをpendingへ戻し、高価な上流成果物を保持したままworker更新後の再処理を行う。誤ったpack全体再生成を避けるため`restart_stage`指定時は`asset_ids`を必須とする。real実行でmockへ自動fallbackしない。

asset-packのPaint requestは、MPS/Mac向けの既定値として `max_num_view=6`、最終 `resolution=512`、内部 `multiview_resolution=256` を明示する。これによりPaint adapterの自動320pxへ戻らず、品質を維持しながらattentionのメモリ使用量と処理時間を抑える。world specの `generation.texture_options` があれば適用し、より具体的な `processing.texture_options` があればそちらを優先する。指定がない場合だけこのMac既定値を使う。mockでも同じ契約値をrequestへ入れるが、mock backendの意味と性能評価の扱いは変わらない。

`execution_mode=mock` は公開MCPの配線確認専用で、Image workerにも`options.backend=mock`を伝播する。Image workerはCodex app-serverを起動せず、決定的な有効PNGを生成する。mock成果物と所要時間は正式なmodel性能・release assetの証跡に含めない。

各stageはworker起動前に`status=running`と開始時刻相当の`updated_at`をasset pack stateへ保存する。長時間のImage/Shape/Paint中も`asset_pack_status`で現在stageを判別できる。

world specの`category`は`character`、`creature`、`environment`、`prop`を受け付ける。`creature`は非人型enemy用で、`processing.rigging=none`かつBlender operation=`process_static_asset`となる。`role`、`tags`、`metadata`はasset-pack state、正本asset manifest、handoff manifestへ保持する。
成功済みPaint side-effectの回収では、job ID末尾のattempt番号だけを無視し、pack・asset・stage identity、worker、operation、backend、内部/最終resolutionが一致する場合に限り再利用する。これによりJSON応答解析だけが失敗したretryで高価なPaint推論を繰り返さない。


`processing.lod_ratios`はBlender Processor契約と同じ3値を必須とする。workerがJSONを返さず異常終了した場合、MCP registryはstderrとexit codeを呼び出しerrorへ保持し、`empty stdout`へ原因を置き換えない。

Blender workerの正式manifest/GLB入力は通常PythonではなくBlender headless binaryと`Hunyuan3D-blender-processor/scripts/process_asset.py`で起動する。binaryは`HY3D_BLENDER_BINARY`で上書きでき、macOS既定値は`/Applications/Blender.app/Contents/MacOS/Blender`である。JSON fixtureだけは軽量契約test用に通常Pythonを使う。workerが非zero終了でも正本`job_result.json`を返した場合は、exit codeだけでなく先頭の機械可読error code/messageをasset-pack stage errorへ保持する。

Paint 2.1のRealESRGAN checkpointは `${HY3DPAINT_SOURCE}/ckpt/RealESRGAN_x4plus.pth` を正本とし、MCP起動時の既定環境変数も `hy3dpaint/ckpt/RealESRGAN_x4plus.pth` を指す。Paint21実行時はworker registryが存在を検証する。repo直下の `ckpt/` やsymlinkには依存しない。mock実行ではcheckpointを要求しない。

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

互換用の`generate_shape` / `generate_shape_multiview`はShapeだけを返す。versioned asset packを作る場合は`generate_asset_pack`がImage、Shape、Paint 2.1、Blender Processorを公開MCP tool内で一括orchestrationする。

### ローカルWeb UI

ブラウザでファイル選択、テキスト入力、生成途中の多方向画像、GLBプレビューを扱う場合:

```bash
./run_web_ui.sh
```

既定URLは `http://127.0.0.1:8090`。`HY3D_WEB_HOST`、`HY3D_WEB_PORT`、`HY3D_WEB_JOBS` で変更できる。

Web UIには次の3経路がある。

- `画像 → 3D`: アップロードした画像を `tencent/Hunyuan3D-2.1` に渡す。
- `テキスト → 1枚画像 → 3D`: Codex app-serverのnative Image Genで1枚の画像を生成し、`tencent/Hunyuan3D-2.1` に渡す。画像生成プロンプトでは透明背景を優先し、対応できない場合は純白背景、床・台・環境・影なしを指定する。
- `テキスト → 4方向画像 → 3D`: Codex app-serverのnative Image Genで正面画像を生成し、それを参照画像として左・背面・右を生成してから、公式の `tencent/Hunyuan3D-2mv` に直結する。各画像に透明または純白の背景、床・台・環境・影なしを指定する。UIには生成途中の画像4枚と完了後のGLBを表示する。

テキスト経路のプロバイダはUIで `Codex app-server native Image Gen` と `ローカルHunyuanDiTのみ` を切り替えられる。Codex経路はstdio JSON-RPCでapp-serverを起動し、`imageGeneration` itemのbase64 `result` または `savedPath` をジョブディレクトリへ保存する。Codex CLIの場所がPATHにない場合は `HY3D_CODEX_BIN` を指定する。CodexのChatGPTログイン状態をそのまま利用でき、OpenAI APIキーは不要である。`HY3D_CODEX_IMAGE_MODEL` を設定した場合だけ明示的なモデル指定を行うため、通常は未設定のまま使う。

Codex認証状態は次で確認できる。

```bash
codex login status
```

`Logged in using ChatGPT` でもnative Image Genは利用できる。`gpt-image-2` を `HY3D_CODEX_IMAGE_MODEL` に明示指定すると、ChatGPT認証では利用できないためエラーになる。

初回のテキスト経路では、選択したバックエンドの画像生成モデル、背景除去用U2Net、対応するShapeモデルの重みが取得される。Codex経路では画像生成の実行はCodex app-server側で行われる。Web UIはバランス設定を既定値とし、UIのプロファイル選択から高品質・プレビューへ切り替えられる。

主な環境変数は次の通り。

- `HY3D_CODEX_BIN`: `codex` 実行ファイルのパス。
- `HY3D_CODEX_IMAGE_MODEL`: Codex app-serverへ画像モデルを明示指定する上級者向け設定。既定値は未設定で、native Image Genを使う。
- `HY3D_SHAPE_MODEL` / `HY3D_SHAPE_SUBFOLDER`: 1枚画像経路のShapeモデル。既定値は `tencent/Hunyuan3D-2.1` / `hunyuan3d-dit-v2-1`。
- `HY3D_MV_MODEL` / `HY3D_MV_SUBFOLDER`: 多方向経路のShapeモデル。既定値は `tencent/Hunyuan3D-2mv` / `hunyuan3d-dit-v2-mv`。
- `HY3D_REMOVE_BACKGROUND`: Shape入力の背景除去。既定値は有効。`0`、`false`、`no`、`off` で無効化できる。

Web APIの主なエンドポイントは `GET /api/health`、`POST /api/jobs`、`GET /api/jobs/{job_id}`、`GET /api/jobs/{job_id}/views/{view}`、`GET /api/jobs/{job_id}/file`。ジョブは1件ずつ実行し、生成データとジョブメタデータを `web_jobs/` に保存する。Web UIを再起動しても、完了済みの `model.glb` と `job.json` は復元され、同じダウンロードURLを使える。


## クロスプロジェクト契約

MCPプロジェクトは `schemas/v1/` にある次のJSON Schemaを正本として管理する。

- `job_request.schema.json`: Workerへ渡す工程要求
- `job_result.schema.json`: Workerの状態、成果物、警告、エラー
- `asset_manifest.schema.json`: エンジン非依存の3Dアセット情報
- `world_spec.schema.json`: worldとasset群のversioned生成仕様
- `asset_pack.schema.json`: resumable orchestration state
- `handoff_manifest.schema.json`: Blender Processorへ渡した処理済みasset群

正本の `schema_version` は `1.0.0` とする。Worker固有設定は `options`、UnityやThree.js固有設定は `consumer_overrides` に格納し、正本へエンジン固有パスを必須項目として追加しない。アセットマニフェスト内の成果物パスはArtifact Workspaceからの相対パスとする。

MCPは `pipeline_contract_info` と `validate_pipeline_contract` を公開する。前者はスキーマ名・バージョン・ローカルパスを返し、後者は `job_request`、`job_result`、`asset_manifest` のJSON文字列またはファイルを検証する。`worker_registry` は `components/image_worker`、`components/shape_worker`、`components/texture_worker` を優先し、移行中のみ旧兄弟Workerへfallbackする。`worker_health` はモデルをロードせず指定Workerのhealthコマンドを実行する。`execute_worker_job` は正本v1 requestを事前検証し、`run --request` を同期実行してresultも正本v1として検証する。Workerの場所とPythonは `HY3D_<NAME>_WORKER_ROOT` / `HY3D_<NAME>_WORKER_PYTHON` で上書きできる。Blender Processorは役割境界が異なるため外部repoとして接続する。既存のShape生成ツールは互換性維持のため継続して公開する。
