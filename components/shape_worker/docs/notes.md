# 棚卸し・未決定メモ

## 元リポジトリからの移植対象

参照元は `/Users/koseiyamamoto/Documents/GitHub/Hunyuan-mcp-webui` です。作業開始時に `git status --short` で未コミット変更を確認し、参照元へ書き込みませんでした。

| 対象 | 移植先 | 判断 |
| --- | --- | --- |
| `hy3dshape/hy3dshape` | `hy3dshape/hy3dshape` | Hunyuan3DのShapeモデル、前処理、surface extractionに必要なコアコードをコピー |
| `hy3dshape/hy3dshape/rembg.py` のmacOS修正 | `shape_worker/preprocess.py` | `NUMBA_DISABLE_JIT=1` とopaque画像のみrembg実行をWorker側へ抽出 |
| `hy3dshape/macos_shape_demo.py` | `shape_worker/runtime.py` / `inference.py` / `config.py` | MPS選択、dtype解決、2.1既定値をCLI内部へ分割 |
| `mcp_server.py` のShape経路 | `shape_worker/inference.py` / `job_runner.py` | pipeline cache、推論mutex、単一/多方向、GLBメトリクスをファイル契約へ移植 |
| Web UI、MCP、Paint、Codex Image Gen | 移植しない | 別プロジェクトの責務。Workerは画像ファイルを入力にする |
| 学習データ、生成物、キャッシュ、モデルウェイト | 移植しない | 大容量データをGitへ入れないため |

## 依存関係

- コア推論: PyTorch、Diffusers、Transformers、Accelerate、NumPy、OpenCV、Einops、PyYAML、Trimesh。
- 画像前処理: Pillow、rembg、onnxruntime。rembg/U2Netは遅延ロードする。
- Apple Silicon: CUDA専用CuPy、DeepSpeed、bpyは依存から除外し、MPSまたはCPUへ分岐する。
- 契約テスト: Python標準ライブラリの`unittest`だけで実行できる。`--mock`はtorch、rembg、モデルウェイトを要求しない。

## 保留

- 2mv入力を1〜3方向でも許可するかは、公式モデルの実測契約が確定した時点でMCP共通スキーマと揃える。現状は元実装の「任意の供給ビュー」を保持し、4方向を推奨する。
- 実モデルE2E、モデルキャッシュ位置、処理時間の再計測は実行環境のウェイト取得後に行う。

## MCP正本v1移行メモ

- 正本はMCPの `schemas/v1/` にある `schema_version=1.0.0`。Workerには参照用コピーを置くが、正本の所有者はMCPのままとする。
- v1 requestの正規operationは `generate_shape_single` / `generate_shape_multiview`。旧 `mode=single_image` / `multiview` は入力互換のみ維持する。
- `profile` はv1では `options.profile` を推奨し、旧形式のトップレベル`profile`も読み込む。
- v1 resultに旧形式の`mode`、`output`、`input`、`options`は出力しない。GLBの絶対パスとsha256はmesh artifactへ、推論情報は`metrics`へ入れる。
- asset manifestの生成はShape Workerの責務ではないため、正本スキーマのコピーと契約確認だけを行う。
