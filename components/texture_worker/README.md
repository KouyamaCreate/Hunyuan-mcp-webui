# Hunyuan3D Texture Worker

`Hunyuan3D-Paint-2.1` を、Shape WorkerのGLBと参照画像から呼び出すAsset Generation内のWorkerです。入力・出力はバージョン付きJSON契約で受け渡し、出力GLBと `job_result.json` は指定された実行データディレクトリに保存します。

モデルウェイト、生成GLB、テクスチャはGitへ含めません。Paint sourceは本repoの`hy3dpaint`または`HY3DPAINT_SOURCE`で指定した互換ツリーを利用します。

## 最小確認

モックはモデルをロードせず、元GLBのgeometry bufferを保持したPBR GLBを生成します。

```bash
cd /Users/koseiyamamoto/Documents/GitHub/Hunyuan-mcp-webui
PYTHONPATH=components/texture_worker python3 -m pytest components/texture_worker/tests
PYTHONPATH=components/texture_worker ./.venv/bin/python -m texture_worker health --backend mock
```

CLIでモックジョブを実行する例です。

```bash
python3 -m texture_worker generate \
  --mesh-glb /path/to/shape.glb \
  --reference-image /path/to/reference.png \
  --output-dir /path/to/Hunyuan3D-workspace/jobs/texture-example \
  --backend mock
```

契約ファイルを使う場合は `examples/job_request.mock.json` をコピーして、`input` と `output` のパスを設定します。

```bash
python3 -m texture_worker run --request /path/to/job_request.json
```

## 契約

正本は [`docs/spec.md`](docs/spec.md) と [`schemas/`](schemas/) です。

- `job_request.json`: `input.mesh_glb`、`input.reference_image`、出力ディレクトリ、backend/device設定。
- `job_result.json`: `status`、PBRテクスチャの解像度・色空間・保存先・SHA-256、処理時間、MPS/CPU分離、geometry保持検査、警告・エラー。
- 中間形式はglTF 2.0バイナリ（GLB）、単位は入力Shapeの単位を維持します。
- `job_result.json` はGLBと同じ出力ディレクトリに必ず書きます。大容量の実行データはGit管理しません。
- 実Paint21では、Paintへ渡す直前に参照画像を検査し、画像端に連続する緑スクリーンだけを接続領域として透明化し、RGBを白へ置換した `reference_prepared.png` を使います。処理結果は `metrics.reference_preprocessing` に記録され、mock backendには適用しません。

## Mac実行方針

`device=mps` のとき、Paint拡散モデルはMPS、メッシュ投影・ラスタライズ・ベイクはCPUです。`render_device=mps` は契約上拒否します。`low_memory=true`（既定値）ではCPU側 `render_size=1024`、`texture_size=2048` を使用します。Mac実用プリセットは6 view・`multiview_resolution=256`、高品質は6 view・320です。最終設定の`resolution`は512または768のまま分離して記録します。

モックとhealthはPyTorchなしでも動作します。実Paintだけ次の依存を用意します。

```bash
python3 -m pip install -r requirements-macos.txt
```

## 実推論スモーク

重いモデル取得や長時間推論の前に、healthとpreflightを実行してください。

```bash
export HY3DPAINT_SOURCE=/Users/koseiyamamoto/Documents/GitHub/Hunyuan-mcp-webui/hy3dpaint
export HY3D_TEXTURE_REALESRGAN_CKPT="$HY3DPAINT_SOURCE/../ckpt/RealESRGAN_x4plus.pth"

python3 -m texture_worker health --backend paint21
python3 -m texture_worker preflight --backend paint21 --device mps --render-device cpu --low-memory
```

preflightが成功し、Hunyuan3D-2.1／DINO／RealESRGANのキャッシュまたは重みを準備済みであることを確認した後に、実推論を開始します。ネットワーク取得を明示的に許可する場合だけ `--allow-model-download` を付けます。

```bash
python3 -m texture_worker generate \
  --mesh-glb /path/to/shape.glb \
  --reference-image /path/to/reference.png \
  --output-dir /path/to/Hunyuan3D-workspace/jobs/texture-paint21-smoke \
  --backend paint21 \
  --device mps \
  --render-device cpu \
  --low-memory \
  --max-num-view 6 \
  --multiview-resolution 256 \
  --resolution 512
```

同じ手順は [`scripts/smoke_paint21.sh`](scripts/smoke_paint21.sh) にまとめています。M4 Pro 48GBで6 view・256pxの15-step推論は約2分、GLB完成まで265.11秒を実測しています。

## 調査済みの互換性事項

参照元の現行Paint実装は `hy3dpaint/textureGenPipeline.py` にあり、MPSとCPUのデバイス分離、CPUカスタムラスタライザ、BlenderなしのGLB変換フォールバックが既に入っています。このWorkerでは、それらを相対パスimportで複製せず、外部ソースを設定値で参照します。

調査時点で確認した実装上の注意点は次の通りです。

- `imageSuperNet` が `__init__` 内で `self.config` を参照する前に代入していないため、Workerは外部ソースを変更せず、import後に限定的なruntime patchを適用します。
- PaintパイプラインはOBJを戻り値にする一方、変換後GLBを副作用で生成する経路があるため、Workerは最終GLBの存在とPBR内容を検査します。
- `torchvision.transforms.functional_tensor` の互換性パッチは、Paint import前に外部ソースの `utils/torchvision_fix.py` を適用します。
- モデル取得を許可しない既定では `HF_HUB_OFFLINE=1` を設定し、未キャッシュの重みでネットワークへフォールバックしないようにします。

## ライセンス

Worker本体はモデルウェイトを配布しません。Hunyuan3D-Paint-2.1と関連する外部コード・モデルを使う場合は、参照元のライセンスおよび各依存のライセンスを確認してください。
