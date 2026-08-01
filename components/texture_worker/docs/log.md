# 実装ログ

## 2026-08-01

### 変更

- Paint21直前の参照画像クリーンアップを追加した。画像端の接続緑スクリーンだけを透明化し、RGBを白へ置換する。
- クリーンアップの有効状態、検出率、除去ピクセル数、使用した準備済み画像を `metrics.reference_preprocessing` へ記録する。mock backendでは既存の契約テスト入力を変更しない。

### 理由

- Shape Workerの背景除去済み画像と、Paint Workerへ渡る参照画像が別経路だったため、緑背景がPBRテクスチャへ混入するケースを防ぐため。

### 検証

- Texture Worker契約テスト7件が成功した。

## 2026-07-29

### 変更

- Texture Workerを独立Gitリポジトリとして新規作成した。
- `texture-worker/v1` のjob request／job result契約、JSON Schema、CLIを追加した。
- モデルなしmock backendでPBR PNGをGLBへ埋め込み、geometry保持ハッシュを記録する経路を追加した。
- health checkとPaint21 preflightを追加した。
- MPSモデル／CPUラスタライズ・ベイク方針、low-memory設定、外部Paintソース接続を実装した。
- model weightsと生成物をGit除外した。

### 理由

- Phase 4のWorker境界をMCP／Web UIから分離し、実モデルなしで契約を先に検証できる状態にするため。
- Apple Siliconでは現行PaintのカスタムラスタライザがMPSテンソルを扱えないため、推論デバイスとレンダーデバイスを別設定にするため。
- 参照元に未コミット変更があるため、ソース移動や直接修正をせず、runtime adapterで互換性を吸収するため。

### 検証

- マスター計画書を全文確認した。
- 参照元のPaint実装、CPUラスタライザ、torchvision互換パッチ、BlenderなしGLB変換、Mac依存を読み取り、未コミット変更を確認した。
- `python3 -B -m unittest discover -s tests -v` で4件成功した。
- `health --backend mock` とmock preflightを確認した。
- 実ソースを設定したPaint21 preflightは、外部ソースの存在を確認したうえで、RealESRGAN重み、diffusers/trimesh/realesrgan/basicsr、Hugging FaceのPaint/DINOキャッシュ不足を機械可読に返して終了した。モデル取得と推論は実行していない。

### 残り

- 実Paint依存・重みキャッシュを準備したMacでpreflightと短い実推論スモークを実行する。
- MCP側の`generate_texture`呼び出しをこのCLI契約へ接続する。


## 2026-07-29（MCP正本v1移行）

### 変更

- request/resultをMCP正本 `schema_version=1.0.0`、snake_case、共通artifactsへ移行した。
- 旧 `texture-worker/v1` requestの互換アダプタを残した。
- geometry保持、PBR情報、処理時間をresultの `metrics` へ移した。
- GLBとalbedo/metallic-roughness/normalを共通artifactとして出力する。
- v1移行途中で残っていた旧result参照テストを更新し、4件すべて成功した。
