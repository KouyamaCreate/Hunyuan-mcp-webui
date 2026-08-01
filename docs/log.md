## 2026-08-01 incremental asset pack extension

### 変更

- 公開stdio MCP tool `extend_asset_pack` を追加した。JSON配列でworld-spec assetを渡すと、既存packのrevisionを上げ、追加assetだけをImage→Shape/2mv→Paint21→Blender Processorへ通す。
- 完了済みassetのstageとartifactは保持し、追加分のhandoff provenanceにはextendのMCP call IDを保存する。

### 検証

- 一時packで初期asset 1件を生成後、追加asset 1件だけをextendし、revision=2・両asset readyを確認した。

## 2026-08-01 public MCP targeted stage restart

- `resume_asset_pack`へ`asset_ids`と`restart_stage`を追加し、指定stage以降だけを正式に再処理できるようにした。
- 成功済みImage/Shape/Paintを保持したままBlender Processor更新後のhandoffだけを再実行できる。
- `restart_stage`だけの指定、未知asset、未知stageは副作用前に拒否する回帰テストを追加した。

## 2026-08-01 Paint retry cache identity修正

### 変更

- 成功済みPaint job resultの回収条件を、完全一致job IDからattempt suffixを除いたlogical job ID一致へ変更した。
- asset/stage、worker、operation、backend、resolutionの一致条件は維持した。

### 理由

- retryごとにjob ID末尾が増えるため、成功済みside-effectが存在しても従来条件では再利用不能になり、同じPaint推論を再実行していたため。

## 2026-07-30 worker失敗詳細の保持

### 変更

- workerが非zero終了かつ正本job resultを返した場合、generic exit codeより先にjob resultのerror code/messageをasset-pack stageへ保存するようにした。
- Blender QA failが`worker blender exited with code 1`へ潰れない回帰testを追加した。

### 理由

- 実character handoffでリギング自体は成功していたにもかかわらず、collider QAの具体的原因をMCP stateだけから判別できなかったため。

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

## 2026-07-29（Shape入力前処理の修正）

### 原因

- Web UIはアップロード画像・Codex生成画像をRGBAへ変換するだけで、RGB画像の背景除去を実行していなかった。白背景、床、影がShape入力のマスクに残っていた。
- Web UIの初期値が動作確認用の5ステップ・解像度128・チャンク512のままで、通常品質の設定より低かった。
- このジョブでは41,919頂点・83,706面が出力されたが、境界は約`1.99 x 0.50 x 1.98`で、レンズではなく薄い平面に近い形状だった。

### 修正

- MCP/Web UI共通のShape入力前処理で、全不透明画像だけrembg/U2Netを実行し、物体のアルファだけを残すようにした。既存の透明アルファは保持する。
- Web UIでは背景除去済みの`shape_input.png`をプレビューへ追加し、実際にShapeへ渡した入力を確認できるようにした。
- Web UIとMCPの通常既定値を50ステップ・解像度384・チャンク8000へ変更した。低設定は明示指定時だけ使う。
- macOSのpymatting/numba import問題を`NUMBA_DISABLE_JIT=1`で回避した。U2Net重みは初回に取得する。

### 確認

- Codex生成画像はRGB・1536x1024・アルファなしであることを確認した。
- rembg後はRGBAとなり、アルファの非空領域が生成されたことを確認した。
- Python構文チェックを実施した。Shapeの再生成は重いため、修正後の標準品質によるWeb UI E2Eは未完了。

### 追加対応

- Codex native Image Genの1枚・4方向プロンプトに、透明背景優先、非対応時の純白背景、床・台・環境・影なしを追加した。
- 生成結果がRGBの場合もあるため、画像生成側の指示だけに依存せず、Shape入力前の背景除去を必須の保険として維持する。

## 2026-07-29（Shape速度プロファイル）

### 変更

- 実測で50ステップ・解像度384・チャンク8000が約32.7分だったため、Web UI/MCP/CLIの既定値を30ステップ・解像度256・チャンク20000へ変更した。
- Web UIに`バランス`、`高品質`、`プレビュー`の3プロファイルを追加した。既定はバランスで、高品質値は50ステップ・解像度384・チャンク20000、プレビュー値は15ステップ・解像度192・チャンク20000とする。
- ジョブ開始時にstatusを`running`、テキスト→1枚経路のShape推論開始時にstageを`3d_generation`へ更新するようにした。

### 理由

- 今回の実ジョブではVolume Decodingが約22分を占め、解像度384のコストが支配的だった。解像度256へ下げ、拡散ステップを30へすることで、形状品質を大きく落とさず待ち時間を短縮する判断とした。

### 未確認

- バランス設定の同一入力によるフルE2E時間と品質差は未計測。必要なら同じ入力で高品質と比較する。

## 2026-07-29（GLBダウンロード復旧）

### 原因

- Web UIのジョブ状態をプロセス内の`_jobs`辞書だけで管理していたため、速度設定反映時のサーバー再起動後に、既存ジョブIDが404 JSONを返していた。ブラウザではGLBの代わりに`file.json`として扱われた。

### 修正

- ジョブ更新時に`web_jobs/{job_id}/job.json`へメタデータを保存するようにした。
- 起動時に完了済みの`model.glb`と`job.json`を復元するようにした。
- 旧ジョブに`job.json`がない場合も、`model.glb`と画像ファイルから完了ジョブを推測して復元する。

### 確認

- サーバー再起動相当の新規import後、ジョブ`96eb2821a407`をAPIから取得できることを確認した。
- `/api/jobs/96eb2821a407/file`がHTTP 200、`model/gltf-binary`、GLB magic bytes `glTF`、約6.8MBを返すことを確認した。


## 2026-07-29（マルチプロジェクト正本契約）

### 変更

- `schemas/v1/` にjob request、job result、asset manifestの正本JSON Schemaを追加した。
- `pipeline_contract_info` と `validate_pipeline_contract` MCPツールを追加した。
- `worker_registry` と `worker_health` を追加し、兄弟Workerの自動検出とモデル非ロードのhealth checkを実装した。
- `execute_worker_job` を追加し、正本v1 request/resultの事前・事後検証を伴う同期Worker実行を実装した。
- Worker registryとパス上書きの単体テスト4件を追加した。
- Worker間で不一致だった命名、状態、成果物表現を、snake_case、`schema_version=1.0.0`、共通artifact配列へ統一する基準を定義した。
- `pipeline_contracts.py` と単体テストを追加した。

### 確認

- 正本スキーマ3件をDraft 2020-12として読み込めることを確認した。
- 有効なjob requestと、絶対成果物パスを含む不正manifestの検証を確認した。
- MCP tool discoveryに契約2ツールとWorker registry 2ツールが含まれることを確認した。
- 実stdioクライアントからinitialize、list_tools、pipeline_contract_info、worker_registry、Shape worker_healthを確認した。
- 実stdio MCPの `execute_worker_job` からTexture Worker mockを呼び、PBR付きGLB、albedo、metallic-roughness、normal、geometry保持を縦断確認した。
- Image、Shape、Texture、Blenderの4 Workerすべてについてregistry経由のhealth成功を確認した。
- 既存Shape生成ツールは削除・変更していない。

## 2026-07-29（3役プロジェクトへの統合）

### 変更

- 正式repoをAsset Generation、Asset Processing、Game Integrationの3役へ整理した。
- Image、Shape、Texture Workerを `components/`、MCP bridge対応Web UIを `frontend/` へ統合した。
- Worker registryは統合componentを優先し、移行中のみ旧兄弟repoへfallbackする。
- Shape requestの `options.backend=mock` をMCP経由で明示選択できるようにした。
- Three.jsとUnityを `Hunyuan3D-game-integration` へ統合した。
- 技術別の旧Codexタスク7件をarchiveし、3役のCodexタスクへ整理した。
- 旧repoは削除せず、移行元として保持した。

### 確認

- MCP単体11件、Image 10件、Shape 12件、Texture 4件、Blender 8件、Unity静的8件が成功した。
- Web UI API/実MCP bridge 5件、Playwright E2E 3件が成功した。
- Three.js unit 5件、Vite build、Playwright E2E 2件が成功した。
- Image → Shape(mock) → Texture(mock) → Blender(mock fixture)をMCP registry経由で実行し、canonical resultとasset manifestを検証した。
- Game IntegrationでMCP schema snapshot一致2件と、同一manifestをThree.js/Unityへ渡す共有fixture testが成功した。
- Blender 4.5.0でGLB import/export round-tripとheadless processor再投入が成功した。QAはLODのopen boundary 40件によりwarnだった。

### 未確認

- 統合componentからHunyuan3D-2.1/2mv/Paint-2.1を連続実行する実推論。
- 実Blender armature/autoweight/pose deformation。
- Unity Editor/PlayMode/batch build。Unity Licensing Client IPC channel不存在を再現している。

## 2026-07-29（実Image→Shape→Paint→Blender E2E）

### 変更

- Paint 2.1のCUDA固定attentionをMPS device維持へ修正し、query chunkingを追加した。
- MPSで内部multi-view解像度と最終texture設定を分離した。実用値は6 view・256px、最終bake 2048px。
- Paint modelのMac overlay、専用Diffusers module cache、MPS CPU fallback、ローカルmodel path読込を追加した。
- mesh-aware UV inpaint C++拡張を`setup_macos.sh`で自動ビルドするようにした。

### 実測

- Codex native Image Gen: 約54秒、透明優先・白背景fallbackの参照画像を生成。
- Hunyuan3D-2.1 Shape: 15 steps・192で501.15秒、113,602 vertices / 227,204 faces。
- Hunyuan3D-Paint-2.1: MPS 6 view・256px / CPU bake 2048pxで265.11秒。PBR GLB 7.98MB、albedoとmetallic-roughnessを確認。
- Blender 4.5 Headless: PBRを保持したLOD0/1/2、collider、QA、manifestを生成。正本schema検証成功。
- Paint upstreamの`temp.glb`とcombined map副作用をjob出力ディレクトリ内へ限定した。

### 残課題

- 人型armature/autoweight、Unity Editor実行は未完了。

## 2026-07-29（4方向2mv実E2E）

### 変更

- Hunyuan3D-2mvが参照する旧`hy3dgen.shapegen` runtimeを公式Hunyuan3D-2 revision `f8db63096c8282cb27354314d896feba5ba6ff8a`からvendoringした。
- single imageは`hy3dshape`、multiviewは`hy3dgen.shapegen`を選ぶmode別pipeline loaderへ変更した。
- 4方向Attentionで48GB unified memoryが枯渇したため、MPSではqueryを既定512単位へ分割する実装を追加した。
- 公式Hunyuan3D-2.0のLICENSE/NOTICEとupstream provenanceを追加した。

### 実測

- Codex native Image Gen 4方向: 223.46秒。front/left/back/rightの1536x1024 RGBを生成し、全画像をrembg処理した。
- Hunyuan3D-2mv: 15 steps・resolution 192・MPS fp16で1474.0秒、112,986 vertices / 225,968 faces。
- Hunyuan3D-Paint-2.1: 6 view・256px、CPU bakeで890.32秒。7.70MBのPBR GLB、albedoとmetallic-roughnessを生成した。
- Blender 4.5 Headless: LOD0/1/2、box collider、PBR/UV保持QA pass。open boundary 90,472辺はwarn。
- Three.js実ブラウザ: WebGL ready、manifest valid、texture 2、QA healthy、error 0。

## 2026-07-29（実リギング・runtime LOD）

- Asset Processingで実Blender 4.5 headless humanoid riggingを実装した。
- 18骨armature、ARMATURE_AUTO 14,946/14,946頂点（100%）、arm_raise/squat deformation QA、849,284 bytesのrigged GLB exportと再importに成功した。
- 非人型入力は`non_humanoid_asset`、automatic weights失敗は専用error codeとして機械可読にした。
- Game Integrationでmanifest `mesh.lods`のLOD0/1/2を1つの`THREE.LOD`へmappingし、重複描画を解消した。
- 実2mv GLB Playwright E2Eで3 levels、`duplicateRenderNodes: 0`、page error 0を確認した。

## 2026-07-30（public release・Signal Run）

- Three.js縦切りを小規模ゲーム`Signal Run`へ拡張した。開始、WASD移動、3個のsignal core、60秒timer、sentinel、300点score、勝敗、結果overlay、restartを実装した。
- 実2mv PBR GLBを外部workspaceから読み込み、LOD0/1/2、3/3回収、`WON`、勝利screenshot、再起動までPlaywright 4件で確認した。
- Asset Generation、Asset Processing、Game IntegrationをGitHub public repositoryへ公開した。
- 全repoでREADME、license/notice、third-party notice、SECURITY、CONTRIBUTING、CI、生成物・weights・secret除外を整備した。
- 認証helperを無効化したfresh cloneで、MCP軽量test、Processing公開監査/test、Game contract/Unity静的/Three.js unit/build/browser E2Eを再実行した。
- 旧6repoはsource path照合後、復元可能な`~/.Trash/Hunyuan3D-pre-consolidation-20260730-0138/`へ移動した。
- 公開後CIのfresh Pythonに`jsonschema`がなかったため、軽量test dependencyのinstall stepを追加した。

## 2026-07-30（versioned asset-pack MCP orchestration）

### 変更

- `generate_asset_pack`、`asset_pack_status`、`resume_asset_pack`を公開stdio MCP toolsとして追加した。
- asset-packのhandoff stageでBlender Processorを実行し、処理済みGLB、collider、QA、asset manifestをstateへ記録するようにした。
- texture結果から`source.producer.kind=mcp_tool_call`を持つ正本asset manifestを作り、Blenderのformal manifest入口へ渡すようにした。
- stage metricsへbackend、model、device、duration、retry/cache、input/output SHA-256、tool/call provenanceを追加した。
- concept画像をasset packの`concepts/`へコピーし、保存world specから外部絶対パス依存を除去した。
- `creature`カテゴリと`process_static_asset`、`role`、`tags`、`metadata`の正本schema対応を追加した。環境assetは`process_environment_kit`へ接続した。

### 制約

- real asset generationは公開MCP stdio toolからのみ開始できる。
- Paint stageは`HY3DPAINT_SOURCE`を既定sourceとして`paint21`を必須とし、mockへ自動fallbackしない。

### mock image backend修正

- `execution_mode=mock`がImage workerへ伝播せず実Codex Image Genを起動してtimeoutする不具合を修正した。
- Image workerに依存なしの決定的PNG mock backendを追加し、mock MCP配線確認ではCodex app-serverを呼ばないようにした。
- MCP world schemaがLOD比率1個以上を許していた一方、Blender Processorは3個必須だった契約差を解消した。
- worker非zero終了時にstdoutが空でもstderrの原因をMCP errorへ返すようにした。
- MCP registryの正式Blender manifest/GLB jobをBlender headless binaryへ接続し、通常Pythonで`bpy`が見つからない問題を解消した。
- stage状態をworker終了時だけ保存していたため長時間処理が`pending`に見える問題を修正し、起動直前に`running`を永続化した。

## 2026-07-30（MPS Paint asset-pack設定とcheckpoint経路の恒久化）

### 根本原因

- asset-pack orchestratorのtexture requestが`multiview_resolution`を省略していたため、Paint adapterのMPS用自動値320pxへフォールバックしていた。max view 6・resolution 512でも、48GB unified memory環境ではattentionのfootprintが約51GB級になり、過去に実績のある256px設定より遅く不安定になった。
- Paint preflightの既定checkpoint計算がrepo直下の`ckpt/RealESRGAN_x4plus.pth`を見ていた。実体は`hy3dpaint/ckpt/RealESRGAN_x4plus.pth`であり、repo直下symlinkがないfresh環境では実行前に失敗した。

### 修正

- asset-packのtexture requestへ`max_num_view=6`、`resolution=512`、`multiview_resolution=256`を明示。`generation.texture_options`、次いで`processing.texture_options`の明示値は保持し、既定値だけを補完する。
- worker registryと`run_mcp_server.sh`のPaint環境を`hy3dpaint/ckpt/RealESRGAN_x4plus.pth`へ固定し、Paint21時だけ実体を検証する。mockはcheckpoint不要のままにした。
- 正本world schema、MCP仕様、軽量unit testsを更新した。現行ジョブやworkerは起動していない。
