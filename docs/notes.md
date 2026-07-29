# 調査・未決定メモ

- 公式READMEはPython 3.10とCUDA向けPyTorch 2.5.1を検証基準としているため、MacではPyPIの通常版PyTorch 2.5.1を使う。
- `cupy-cuda12x` と `deepspeed` はMac用依存から除外した。Shape／Paintの推論には不要。
- `bpy` はApple Silicon向けの安定したwheel提供を前提にできないため必須依存にせず、GLB変換の純Pythonフォールバックを使う。
- `pymeshlab==2022.2.post3` はApple Silicon用wheelがないため、Mac用依存ではAPI互換の `pymeshlab==2025.7.post1` を使う。
- PaintのCPUラスタライザはGPU版より遅い。M4 Proでも高解像度・高ポリゴンのテクスチャ生成は時間がかかる可能性がある。
- MPS未実装演算はCPUへフォールバックする。Shapeの5ステップ・解像度128でも、MPS拡散サンプリング約85秒、ボリュームデコード約2分23秒を要したため、解像度384の通常設定はさらに時間がかかる。
- Shapeのスモーク確認では1ステップ・解像度64は表面抽出に失敗した。動作確認には5ステップ・解像度128程度を使う。
- Gradioは起動時にrembgのU2Netモデル（約176MB）を取得する。セットアップスクリプトではこの追加モデルを取得せず、初回Gradio起動時の取得に任せる。
- MCPはstdio transportを採用した。外部プログラムごとに子プロセスとして起動でき、ネットワークポートを開けずにローカル画像パスまたはbase64画像を渡せるため。Shape以外のPaint操作は既存のGradio/API経路を変更せず、今回のMCPツール対象から外した。
- MCP SDKは`mcp==1.28.1`、`pydantic==2.11.10`、`starlette==0.46.2`、`sse-starlette==2.2.1`に固定した。既存Gradio/FastAPIの互換範囲を維持するため。
- 公式モデルの利用規約は本リポジトリの `LICENSE` と `Notice.txt` を確認すること。商用利用可否はこの環境構築の範囲では判断しない。
- 2.1の既定Shapeモデルは単一画像用のため、Web UIのテキスト→多方向→3D経路では公式の `tencent/Hunyuan3D-2mv` と `hunyuan3d-dit-v2-mv` を指定する。2mvモデルの重みは未取得の環境では初回実行時にダウンロードされる。
- Codex app-serverの現行JSON-RPCスキーマには `imageGeneration` itemがあり、native Image Genのbase64 `result`またはローカルの `savedPath` をWeb UIで受け取る。画像1枚は2.1、多方向4枚は2mvへ渡す。
- 多方向のCodex経路は、最初に正面画像を生成し、その画像を参照として左・背面・右を生成する。4枚で同一オブジェクトを保ちやすくするための実装上の判断であり、各視点が完全に一致することは保証しない。
- Codex app-server経路はCodexのログイン状態に依存する。ChatGPT認証のnative Image Genは実プロトコルで`imageGeneration` itemを返し、画像本体はbase64の`result`に入ることを確認した。`gpt-image-2`の明示指定はChatGPT認証では利用できないため、既定ではモデル指定をしない。
- ローカルHunyuanDiT経路はオフライン時のフォールバックとして残した。HunyuanDiTと2mvの実推論は重み未取得の環境では未確認。
- Web UIのCodex app-server接続は、従来の `initialize`、`thread/start`、`turn/start`、`turn/completed` に加えて、画像生成itemのbase64 `result` と `savedPath` を処理する実装にした。
- 実Web UIで `gpt-image-2` を指定したところ、Codex CLIの認証がChatGPTアカウントの場合は `model is not supported when using Codex with a ChatGPT account` で失敗した。モデル指定を外したnative Image Genへ切り替えて解消した。
- native Image Genは画像item完了後もturn完了通知が遅れる場合があるため、Web UIは画像itemのbase64結果を受け取った時点で保存して次工程へ進む。
- Web UIの直近ジョブを確認したところ、RGBの生成画像を背景除去せず低設定（5ステップ・解像度128）でShapeへ渡しており、床面のような平面メッシュが生成された。公式Gradio経路と同じrembg/U2Net前処理をWeb UI/MCP共通経路へ追加し、既定値を標準品質（50ステップ・解像度384・チャンク8000）へ変更した。
- macOSの現行依存組み合わせではpymatting/numbaのキャッシュ有効化がimport時に失敗するため、`hy3dshape/rembg.py`で`NUMBA_DISABLE_JIT=1`をrembg import前に設定する。背景除去はJIT速度より入力マスクの正しさを優先する前処理として扱う。
- Codex native Image Genの入力文にも透明背景優先、非対応時は純白背景、床・台・環境・影なしを明示する。ただしnative Image Genの実際の出力形式はRGBになる場合があるため、Shape前のrembgは省略しない。
- 50ステップ・解像度384・チャンク8000の実Web UIジョブは、Shape処理が1961.17秒（約32.7分）だった。Volume Decodingだけで約22分を占めたため、既定値は解像度256・30ステップ・チャンク20000のバランス設定へ変更する。高品質値はUIプロファイルに残す。

- 正式なcode境界は3役とする。Asset Generationは本repo、Asset Processingは `Hunyuan3D-blender-processor`、Game Integrationは `Hunyuan3D-game-integration`。旧技術別repoは移行確認用に残すが、今後の実装先にはしない。
- Blender 4.5.0の実GLB round-tripとheadless processorは成功した。現在のQA warnは簡易LODのopen boundary 40件であり、実LOD modifier改善の対象。
- Unity 2022.3.44f1はLicensing Client IPC channel不存在でEditor testを開始できない。manifest/consumer静的testは成功している。
- Paint 2.1のPBR attention processorに推論時の `.to("cuda:0")` が残っていたため、pipelineが選択した `hidden_states.device` を維持するようApple Silicon互換patchを適用した。

- 2mvの旧runtimeは4方向DINO tokenと3072 shape latentのAttentionを無分割で処理し、M4 Pro 48GBでも大量swapが発生して最初の1 stepが10分で完了しなかった。MPS query chunk 512では約57秒/stepへ改善し、15 stepを完走した。
- 2mv preview実E2EのShapeは約24分34秒、Paintは約14分50秒だった。単一画像より整合性を優先する重い経路としてUI/MCPで明示する。
- 2mv互換runtimeはHunyuan3D-2.0由来なので、2.1 LICENSEとは別に2.0 LICENSE/NOTICEを保持する。territorial restrictionを含むためpublic公開は法務確認前提。
- Blender実リギングは安全な単一manifold humanoid fixtureで成功した。任意の生成キャラクターへ100%成功を保証せず、非人型・weight失敗はregenerate/repair判断用の機械可読エラーとして扱う。
- Three.jsはGLB内のLOD0/1/2を`THREE.LOD`へ変換済み。距離未指定時はlevel × 10mを既定にする。Unity Editorはlicense IPC blockerが残るが、要件の「UnityまたはThree.js」のThree.js実経路は完了した。

- 各Workerの初期実装には `schemaVersion` / `schema_version`、`completed` / `succeeded`、単一アセット / 複数アセットなどの契約差がある。MCPの `schemas/v1/` を正本とし、各プロジェクトは互換アダプタを一時的に持ちながらv1へ移行する。
