# Texture Worker仕様

## 目的と境界

Texture Workerは、Shape Workerが出力したGLBと1枚の参照画像を受け取り、PBRテクスチャを埋め込んだGLBと `job_result.json` を返す。Web UIやMCP、Blenderのコードは含めない。モデルウェイト、キャッシュ、生成物は実行時のArtifact Workspaceへ置き、Gitへ入れない。

実装済みbackendは次の2つ。

- `mock`: モデルなし。元GLBのgeometry bufferを変更せず、決定的なalbedo／metallic-roughness／normal PNGをGLBへ埋め込む。契約テスト用。
- `paint21`: `HY3DPAINT_SOURCE` またはrequestの `options.paint_source` にある外部Paint実装を呼ぶ。推論前に依存、Paintファイル、RealESRGAN重みを検査する。

`auto` は環境変数 `HY3D_TEXTURE_BACKEND` が `mock` または `paint21` の場合だけその値を使い、それ以外は安全側で `mock` を選ぶ。

## job_request.json

```json
{
  "schema_version": "1.0.0",
  "job_id": "texture-001",
  "worker": "texture",
  "operation": "generate_texture",
  "input": {
    "mesh_glb": "/absolute/path/to/shape.glb",
    "reference_image": "/absolute/path/to/reference.png"
  },
  "output": {
    "directory": "/absolute/path/to/Hunyuan3D-workspace/jobs/texture-001",
    "glb_name": "textured_mesh.glb"
  },
  "options": {
    "backend": "paint21",
    "device": "mps",
    "render_device": "cpu",
    "low_memory": true,
    "max_num_view": 6,
    "multiview_resolution": 256,
    "resolution": 512,
    "remesh": true,
    "allow_model_download": false
  }
}
```

`schema_version`はMCP正本の `1.0.0`、`worker`は `texture`、`operation`は `generate_texture` 固定。旧 `texture-worker/v1` requestは互換アダプタで受け付け、保存するrequestとresultは正本v1へ正規化する。`max_num_view` は6〜12、最終出力設定の`resolution`は512または768。内部Diffusionの`multiview_resolution`は256、320、384、512を選べる。`low_memory` は既定値true。Paint実装のソース、モデルID、RealESRGAN重みは環境変数または `options` で指定する。

## job_result.json

成功時の主要項目は次の通り。

- `status`: `succeeded` または `failed`。
- `worker`/`operation`: `texture`/`generate_texture`。
- `artifacts`: textured GLBは`kind=mesh`、各PBR mapは`kind=texture`として、絶対パス、MIME、サイズ、SHA-256を記録する。
- `metrics`: backend、model ID、デバイス、low-memory、preflight、PBR、色空間、処理時間を記録する。
- `metrics.geometry_sha256_before/after` と `metrics.geometry_preserved`: 入出力のPOSITION／index buffer viewを比較した結果。
- `metrics.reference_preprocessing`: Paint入力の背景検査・緑スクリーン検出率・除去ピクセル数・準備済み画像のパス。通常の参照画像は不要な再書き出しをせず、そのまま使います。
- `warnings`、`errors`: 機械可読な警告と失敗理由。

PBRの色空間はalbedoが`sRGB`、metallic-roughnessとnormalが`linear`。GLBのglTF materialにはbaseColorTexture、metallicRoughnessTextureを必須とし、normalTextureは出力に存在する場合に記録する。mockは3枚すべてを埋め込む。

## デバイス分離

`device=auto` はMPS、CUDA、CPUの順で利用可能なデバイスを選ぶ。MPS時は次の固定方針を使う。

```text
Paint diffusion / DINO: MPS
mesh projection / custom rasterizer / bake / inpaint: CPU
```

`render_device=mps` は拒否する。`low_memory=true` はrender_size=1024、texture_size=2048を使う。MPSの既定内部viewはモデルnativeの320px。実用プリセットは6 view・256px、高品質プリセットは6 view・320pxとする。MPS Attentionはqueryをchunk化し、48GB M4 Proの既定chunkは4096。`HY3D_MPS_ATTENTION_CHUNK_SIZE`で小容量Mac向けに上書きできる。

## CLI

```text
python3 -m texture_worker health [--backend auto|mock|paint21]
python3 -m texture_worker preflight --backend paint21 [device options]
python3 -m texture_worker validate --request job_request.json
python3 -m texture_worker run --request job_request.json
python3 -m texture_worker generate [input/output/backend options]
```

`health` はモデルをロードせず、`preflight` はモデル初期化前に前提条件を検査する。`generate` と `run` は失敗時も出力ディレクトリに `job_result.json` を残す。

## 未実装・非保証

- HTTP serverやMCP transportは未実装。MCPからはこのCLIを子プロセスとして呼ぶ前提。
- normal mapはPaint 2.1の現行出力に含まれない。albedoとmetallic-roughnessによるPBR GLBを必須とする。
- 入力GLBのUV再生成や形状修復はWorkerの責務ではない。Paint21のremesh設定を使った場合、geometry保持検査が失敗する可能性がある。
- Three.js／Unityでの実モデル最終表示はGame Integration工程で確認する。
