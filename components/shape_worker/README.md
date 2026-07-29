# Hunyuan3D Shape Worker

独立したCLI Workerです。MCP正本契約v1（`schema_version=1.0.0`）の `job_request.json` を読み、Hunyuan3D-2.1（単一画像）または Hunyuan3D-2mv（多方向画像）でGLBを生成し、共通`artifacts`配列を持つ `job_result.json` を保存します。

## セットアップ

Apple Silicon macOSでは、Python 3.10系の仮想環境を作成してから実行依存を入れます。

```bash
python3.10 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-macos.txt
python -m pip install -e .
```

モデルウェイトとrembg/U2Netウェイトは初回実行時に取得されます。`HY3DGEN_MODELS` などでGit管理外のキャッシュを指定してください。

## Health check

モデルをロードせず、MPS、依存、プロファイル、モデル設定をJSONで確認できます。

```bash
shape-worker health --pretty
# または python -m shape_worker health
```

## Job request

### 単一画像（Hunyuan3D-2.1）

```json
{
  "schema_version": "1.0.0",
  "job_id": "shape-single-001",
  "worker": "shape",
  "operation": "generate_shape_single",
  "input": {"image_path": "../input/chair.png"},
  "options": {"profile": "balanced", "device": "auto", "seed": 1234},
  "output": {"directory": "../outputs/shape-single-001"}
}
```

### 多方向画像（Hunyuan3D-2mv）

```json
{
  "schema_version": "1.0.0",
  "job_id": "shape-mv-001",
  "worker": "shape",
  "operation": "generate_shape_multiview",
  "input": {
    "views": {
      "front": "../input/front.png",
      "left": "../input/left.png",
      "back": "../input/back.png",
      "right": "../input/right.png"
    }
  },
  "output": {"directory": "../outputs/shape-mv-001"}
}
```

`front` / `left` / `back` / `right` のうち少なくとも1方向を受け付けますが、2mvの通常利用では4方向を推奨します。相対パスは `job_request.json` のあるディレクトリから解決されます。

## 実行

```bash
shape-worker run --request job_request.json --pretty
```

成功時は `status: "succeeded"` と `artifacts[0].kind: "mesh"` のGLB成果物を返します。失敗時は `status: "failed"` と `errors[]` を `job_result.json` に残します。GLBの絶対パスはmesh artifactの `path` に入ります。

依存やモデルを使わず契約だけ確認する場合:

```bash
shape-worker run --request job_request.json --mock --pretty
python -m unittest discover -s tests -v
```

## 旧形式との互換性

既存の `schema_version: "1.0"`、`mode: "single_image" | "multiview"`、トップレベルまたは`options`内の`profile`も入力として受け付けます。Worker内部で正規operationへ変換し、結果は常にv1形式で出力します。旧形式のschemaファイルは削除していません。

## プロファイル

| profile | steps | octree resolution | num chunks |
| --- | ---: | ---: | ---: |
| `balanced` | 30 | 256 | 20000 |
| `quality` | 50 | 384 | 20000 |
| `preview` | 15 | 192 | 20000 |

`options` の `profile`、`steps`、`octree_resolution`、`num_chunks` で指定・個別上書きできます。Apple Siliconでは `device: "auto"` がMPSを優先し、利用できない場合はCPUへフォールバックします。MPSの未実装演算には `PYTORCH_ENABLE_MPS_FALLBACK=1` を既定設定します。

2mvの4方向入力ではMPS Attentionを既定512 query単位で分割し、48GB unified memoryでのswap枯渇を防ぎます。`HY3D_MV_MPS_ATTENTION_CHUNK_SIZE`で上書きできます。M4 Pro 48GBの実測では、4方向・15 steps・resolution 192が約24分34秒（拡散14分19秒、Volume Decoding約9分35秒）でした。

背景除去は既定で有効です。入力に完全なアルファがある場合は既存アルファを保持し、完全不透明画像だけrembg/U2Netへ渡します。無効化は `HY3D_REMOVE_BACKGROUND=0` です。

## リポジトリ境界

このcomponentにはShape推論に必要なHunyuan3DコアコードとWorker契約だけを置きます。Web UI、MCPサーバー、Texture/Paintは同じAsset Generation repo内の別component、Blender処理は別のAsset Processing repoの責務です。モデルウェイト、画像、GLB、ジョブ出力、キャッシュはGitへ入れません。

2mv互換の`hy3dgen/shapegen`は公式Hunyuan3D-2のrevision `f8db63096c8282cb27354314d896feba5ba6ff8a`由来です。出典は`hy3dgen/UPSTREAM.md`、配布条件はrepo rootの`LICENSE-HUNYUAN3D-2.0`と`NOTICE-HUNYUAN3D-2.0`を参照してください。

正本v1のコピーは [schemas/v1](schemas/v1) に置き、旧契約は [schemas](schemas) へ互換用として残しています。
