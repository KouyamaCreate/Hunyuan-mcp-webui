# 調査・未決定メモ

- マスター計画書のPhase 4は、Shape GLBと参照画像からPBRテクスチャ付きGLBを生成し、テクスチャマップ、解像度、色空間、処理時間を結果へ記録することを完了条件としている。
- 参照元の現行実装は `hy3dpaint/textureGenPipeline.py`。MPSを拡散モデルのdeviceにし、MPS時の`render_device`をCPUへ切り替える変更が既に入っている。
- 参照元の`custom_rasterizer`はCPU版を使えるが、MPS版ではない。したがって本Workerでも`render_device=mps`を許可しない。
- 参照元の`imageSuperNet.__init__`は`self.config`を設定する前に参照する。参照元を変更せず、Workerのruntime subclassで補う。
- 参照元PaintパイプラインはOBJを戻り値にし、OBJからGLBを作る経路は副作用で出力する。Workerは要求した最終GLBを検査して結果へ記録する。
- RealESRGAN重みは参照元READMEが`ckpt/RealESRGAN_x4plus.pth`への手動配置を要求している。Workerは自動取得しない。
- `allow_model_download=false`（既定）では、実推論中に`HF_HUB_OFFLINE=1`を設定する。未キャッシュのHunyuan3D／DINO重みはエラーにして、ネットワーク取得を隠れて開始しない。
- Apple Siliconでは `PYTORCH_ENABLE_MPS_FALLBACK=1` をtorch import前に設定する。Paint 2.1のbicubic upsampleなどMPS未実装演算だけCPUへfallbackする。
- `basicsr`が参照する `pkg_resources` のため、macOS環境は `setuptools<81` を使用する。
- Diffusersのlocal custom pipelineはMac互換patch専用のversioned `HF_MODULES_CACHE` を使う。現行は`modules-hunyuan3d-macos-v5`。既存の汎用cacheを削除せず、古いCUDA固定copyの再利用を防ぐ。
- Paint model snapshot内のdynamic moduleにもCUDA固定codeがあるため、weightsをsymlinkし `unet/attn_processor.py` だけMac修正版へ置換する `~/.cache/hy3dgen/paint21-macos-v1` overlayを自動生成する。公式Hugging Face cacheは変更しない。
- mockのtexture resolutionはテスト速度のため既定4。Paint21は最終設定`resolution`と内部`multiview_resolution`を分離する。M4 Pro実測では6 view・256pxの15 stepsが約2分、GLB完成まで265.11秒。6 view・320pxは平均約125秒/stepで約30分級だった。
- `remesh=true`は参照元Paintの処理を維持するが、入力geometryが変わり得る。geometry保持を必須とする工程では`remesh=false`を選び、UV前提を別途確認する必要がある。
- ライセンスの法的判断はしていない。モデルと参照元コードを使う場合は、それぞれのライセンスと利用地域・用途を利用者が確認する。

- MCP正本v1移行後、Workerは新resultだけを出力する。旧 `texture-worker/v1` は入力互換に限定し、下流は `metrics` と共通 `artifacts` を参照する。
- Paintのmesh-aware UV inpaintはpybind11 C++拡張が必須。`setup_macos.sh`がApple Silicon/Python 3.10用に自動ビルドする。
