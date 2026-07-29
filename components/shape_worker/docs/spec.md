# Hunyuan3D Shape Worker仕様

## 目的と境界

`Hunyuan3D-shape-worker` は、MCPやWeb UIからファイル契約・CLI経由で呼び出す独立Workerです。Shape推論、入力画像の背景除去、Apple Siliconの実行デバイス選択、GLBと結果JSONの出力を担当します。工程契約の正本はMCPのv1（`schema_version=1.0.0`）です。

次は対象外です。

- MCP transport、Web UI、Texture/Paint、Blender、ゲーム統合
- モデルウェイト、生成画像、生成GLB、ジョブキャッシュ
- 任意形状のQA・リギング

## 実行経路

| operation | モデル既定値 | 入力 |
| --- | --- | --- |
| `generate_shape_single` | `tencent/Hunyuan3D-2.1` / `hunyuan3d-dit-v2-1` | `input.image_path` |
| `generate_shape_multiview` | `tencent/Hunyuan3D-2mv` / `hunyuan3d-dit-v2-mv` | `input.views` の `front` / `left` / `back` / `right` |

多方向は少なくとも1方向を受け付けます。2mvを通常品質で使う場合は4方向を指定してください。モデルとサブフォルダはv1では `options.model` または `options.model_path` / `options.subfolder`、旧形式では `model.model_path` / `model.subfolder`、さらに `HY3D_SHAPE_MODEL` / `HY3D_SHAPE_SUBFOLDER`、`HY3D_MV_MODEL` / `HY3D_MV_SUBFOLDER` で変更できます。

## job_request.json

正本v1の必須項目は `schema_version: "1.0.0"`、`job_id`、`worker: "shape"`、`operation`、`input` です。入力相対パスはリクエストJSONの親ディレクトリから解決します。

正本v1のコピーは [schemas/v1/job_request.schema.json](../schemas/v1/job_request.schema.json)、[schemas/v1/job_result.schema.json](../schemas/v1/job_result.schema.json)、[schemas/v1/asset_manifest.schema.json](../schemas/v1/asset_manifest.schema.json) に置いています。旧 `mode` / `profile` 入力は互換アダプタで受け付けます。実行時はファイル存在確認やプロファイル値など、Worker固有の追加検証も行います。

```json
{
  "schema_version": "1.0.0",
  "job_id": "example-001",
  "worker": "shape",
  "operation": "generate_shape_single",
  "input": {"image_path": "input.png"},
  "options": {
    "profile": "balanced",
    "device": "auto",
    "dtype": "float16",
    "guidance_scale": 7.5,
    "seed": 1234
  },
  "output": {
    "directory": "outputs/example-001",
    "glb_path": "outputs/example-001/model.glb",
    "result_path": "outputs/example-001/job_result.json"
  }
}
```

`profile` は `balanced`、`quality`、`preview` のいずれかです。プロファイル値は次の通りで、`options.steps`、`options.octree_resolution`、`options.num_chunks` による個別上書きを許可します。

| profile | steps | octree resolution | num chunks |
| --- | ---: | ---: | ---: |
| `balanced` | 30 | 256 | 20000 |
| `quality` | 50 | 384 | 20000 |
| `preview` | 15 | 192 | 20000 |

## job_result.json

成功時は `status: "succeeded"` とし、GLBを `artifacts` 配列の `kind: "mesh"`、`role: "primary"` artifactとして記録します。artifactの `path` はGLBの絶対パス、`media_type` は `model/gltf-binary` です。頂点数、面数、プロファイル、処理時間は `metrics` に記録します。失敗時は `status: "failed"` とし、`errors[]` に `code`、`message`、`retryable`、`details` を記録します。

## 背景除去

背景除去は既定で有効です。完全不透明な画像だけをrembg/U2Netへ渡し、既に透明なアルファを持つ入力は変更しません。macOSのpymatting/numbaキャッシュ問題を避けるため、rembg import前に `NUMBA_DISABLE_JIT=1` を設定します。`HY3D_REMOVE_BACKGROUND=0` などで無効化できます。

## Apple Silicon

`device: "auto"` はPyTorch MPSを優先し、MPSが組み込まれていない・利用不能な場合はCPUへフォールバックします。`device: "mps"` を明示して利用不能だった場合は失敗します。CPUでは安全のためdtypeを `float32` に解決します。`PYTORCH_ENABLE_MPS_FALLBACK=1` は実行時に設定されます。

## CLI

```bash
shape-worker health --pretty
shape-worker run --request job_request.json --pretty
shape-worker run --request job_request.json --mock --pretty
```

`health` はモデルウェイトをロードしません。`--mock` は契約検証用に有効な最小GLBを出力し、Hunyuan3D、モデルウェイト、rembgをロードしません。旧形式の `schema_version=1.0` / `mode` 入力も受け付けますが、出力はv1へ統一します。
