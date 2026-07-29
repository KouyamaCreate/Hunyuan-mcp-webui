## 2026-07-28

### 変更

- Tencent公式Hunyuan3D-2.1を取得した。
- Apple Silicon向け `requirements-macos.txt`、セットアップ、Shape実行、Gradio起動スクリプトを追加した。
- MPSをShape／Paint拡散モデルの実行デバイスとして扱えるようにした。
- CUDAカスタムラスタライザを、macOSではCPU版としてビルドできるようにした。
- Paintのメッシュ投影・ベイクをCPUデバイスへ分離した。
- Blenderがない環境でのTrimesh／Pygltflib GLB変換フォールバックを追加した。

### 理由

- 公式依存にはCUDA専用パッケージが含まれ、Apple SiliconのPyTorch MPSではそのままインストールできないため。
- 公式PaintレンダラのCUDA拡張はMPSテンソルを処理できないため。
- MPS未実装演算（例: anti-aliased bilinear resize）はPyTorchのCPUフォールバックを有効にして継続実行するため。

### 検証結果

- Python 3.10.17、PyTorch 2.5.1、MPS行列演算の動作を確認した。
- CPUカスタムラスタライザをビルドし、8×8三角形のラスタライズを確認した。
- Shapeモデルを取得し、MPSで5ステップ・解像度128の推論からGLBを生成した。
- 生成GLBをTrimeshで読み戻し、ジオメトリ1件を確認した。
- GradioアプリのimportとMPS既定値を確認した。実起動は画像背景除去用のrembg/U2Netモデル（約176MB）の初回自動取得で停止したため、UIのURL表示とPaintを含むフル実行は未確認。
- MCP stdioサーバを追加し、health/model discovery/Shape生成を外部ツールとして公開した。
- 外部MCPクライアントからinitialize、tool一覧、health/model_infoを確認した。
- 外部MCPクライアントからMPS Shape生成を実行し、GLB（頂点5,617、面11,274）を生成した。
- 低すぎる設定（1ステップ・解像度64）では表面抽出対象がなくなるため、推論確認には5ステップ以上を使用する。

### 残り

- Gradioの実起動には初回だけrembg/U2Netモデルの追加取得が必要。取得後にPaintを含むフルテクスチャ生成を別途確認する。

## 2026-07-29

### 変更

- `web_ui.py` と `web/index.html` を追加し、画像アップロード→3D生成→GLBプレビュー/ダウンロードをローカルWeb UI化した。
- テキスト経路を追加し、Codex app-serverで1つの説明を4方向プロンプトへ整理してから、HunyuanDiTでfront / left / back / rightを生成するようにした。
- 多方向画像を公式 `tencent/Hunyuan3D-2mv` Shapeモデルへ直結する `generate_shape_from_views` とMCP `generate_shape_multiview` を追加した。
- `hy3dgen/text2image.py` にApple Silicon対応のHunyuanDiTアダプタを追加した。
- `run_web_ui.sh`、Webジョブ保存先のgitignore、multipart依存を追加した。

### 検証結果

- `web_ui` import、`GET /api/health`、トップページ配信を確認した。
- Codex app-serverを実環境で起動し、実際の4方向プロンプトJSONの生成を確認した。
- HunyuanDiTと2mvモデルは未キャッシュのため、画像生成から2mv Shapeまでの実推論は未確認。

### 追加変更

- Codex app-serverの `imageGeneration` itemから `savedPath` を受け取り、`gpt-image-2` の生成画像をWeb UIジョブへ取り込む経路を追加した。
- テキスト→1枚画像→Hunyuan3D-2.1と、テキスト→正面参照の4方向画像→Hunyuan3D-2mvをWeb UIで選択できるようにした。ローカルHunyuanDiTフォールバックは維持した。
- Web UIを白基調・薄いボーダー・角丸のshadcn風デザインへ変更した。

### 検証結果

- 偽app-serverによる `savedPath` のモックE2Eで、1枚生成と4方向生成のファイル受け渡しを確認した。
- Python AST 96ファイル、インラインJavaScript、FastAPI health/index、3モードの表示マーカーを確認した。
- 更新版Web UIを `http://127.0.0.1:8090` で起動し、`codex_image_model: gpt-image-2` と3モード表示を確認した。
- 実アカウントでのgpt-image-2生成、およびHunyuanDiT／2mv重みを使ったWeb経路全体は未確認。

## 2026-07-29（Codex native Image Gen対応）

### 変更

- ChatGPTアカウント認証時に `gpt-image-2` を明示指定していたため失敗していた経路を、モデル指定なしのCodex native Image Genへ変更した。
- native Image Genのbase64 `result` をPNGとして保存し、1枚／多方向のHunyuan経路へ渡せるようにした。
- UIと仕様docsからAPIキー前提の案内を外し、ChatGPT認証のCodex app-serverを使う構成に修正した。

### 残り

- native Image Gen単体の実プロトコルと画像生成itemは確認済み。Web UIからShape生成までの実推論は、重いモデル処理を伴うため未確認。
- 画像生成itemが完了した時点でbase64画像を保存してturn完了を待たないようにし、native Image Genの実クライアント保存を確認した。
