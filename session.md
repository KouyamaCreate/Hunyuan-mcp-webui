# Hunyuan-mcp-webui Mac環境構築セッション

- 日付: 2026-07-28
- 対象: Apple M4 Pro / macOS 26.4.1 / 48GB RAM
- 目的: Hunyuan3D-2.1をMPS中心で動かし、PaintのレンダリングだけCPUへ分離する。
- 現在: Mac用依存のインストール、CPU拡張ビルド、Shapeモデル取得、MPS実推論、GLB読み戻し、Gradio importを確認済み。MCP stdioサーバを追加し、外部クライアントからhealth/model_info/Shape生成を確認済み。Gradio実起動はrembg/U2Netの初回取得前で停止したため、Paintを含むフルテクスチャ生成は未確認。
- 2026-07-29追加: ローカルWeb UIを追加。画像→Hunyuan3D-2.1、テキスト→Codex app-server native Image Genで1枚生成→Hunyuan3D-2.1、または正面を参照した4方向生成→Hunyuan3D-2mv→GLBプレビューの3経路を実装した。ローカルHunyuanDiTフォールバックも残した。
- 2026-07-29追記: 実ジョブで、ChatGPTアカウント認証のCodex app-serverに`gpt-image-2`を明示指定すると利用できないことを確認した。UIのエラー表示を具体化し、native Image Genへ切り替えた。
- 2026-07-29追記: APIキーを使わずCodex native Image Genを使うため、app-serverへの明示的なモデル指定を外し、`imageGeneration` itemのbase64 `result`を保存する実装へ変更した。ChatGPT認証でのnative Image Gen item生成を実プロトコルで確認済み。
- 2026-07-29追記: Web UIの実ジョブで背景・床を含む低設定入力が平面メッシュ化したため、MCP/Web UI共通でrembg/U2Netによる背景除去を追加し、通常既定値を50ステップ・解像度384・チャンク8000へ変更した。背景除去済みShape入力をWeb UIでプレビューできるようにした。
- 2026-07-29追記: Codex native Image Genの1枚・多方向プロンプトに、透明背景優先、非対応時は純白、床・台・環境・影なしを明示した。RGB出力時もrembgで切り抜く二重化を維持する。
- 2026-07-29追記: 実ジョブの50ステップ・解像度384・チャンク8000が約32.7分だったため、既定値を30ステップ・解像度256・チャンク20000のバランス設定へ変更し、Web UIに高品質・プレビューの選択肢を追加した。ジョブstatus/stageの表示も修正した。
- 2026-07-29追記: Web UI再起動後に既存GLBのダウンロードが404 JSON（file.json）になったため、job.json保存と完了ジョブ復元を追加した。旧ジョブはmodel.glbと画像ファイルからも復元する。
- 2026-07-29追記: 技術別8repo案を、Asset Generation（本repo）、Asset Processing（Blender）、Game Integration（Three.js/Unity）の3役へ統合した。Image/Shape/Texture/Web UIは本repo内へ移し、旧repoは削除せず保持している。
- 2026-07-29追記: 統合後のPython/Node/browser test、Image→Shape→Texture→Blender mock E2E、Game共有manifest testが成功した。Blender 4.5.0の実GLB round-trip/headless processorも成功。未完了は全工程実推論、実rigging、Unity Licensing Client IPC解消後のEditor/PlayMode/build。
- 2026-07-29追記: Codex native Image Gen→Hunyuan3D-2.1 Shape→Paint-2.1→Blender Headlessの単一画像実E2Eが成功した。PaintはMPS 6 view・256px、CPU 2048px bakeで265.11秒。出力PBRとBlender後のLOD0/1/2・collider・canonical manifestを検証済み。未完了は2mv、人型rigging、Unity Editor実行。
- 2026-07-29追記: Codex native Image Genのfront/left/back/right→Hunyuan3D-2mv→Paint-2.1→Blender→Three.js WebGLの実E2Eが成功した。2mvはMPS query chunk 512で24分34秒、112,986 vertices / 225,968 faces。Paintは14分50秒、Three.jsはPBR texture 2・QA healthy・error 0。未完了は人型rigging、Unity Editor実行、runtime LOD切替。
- 2026-07-29追記: Blender 4.5実リギング（18骨、weight 100%、2 pose QA、GLB再import）と、Three.jsの実2mv `THREE.LOD` 3段・重複描画0が成功した。Unity EditorだけはLicensing Client IPC解消待ちだが、Three.js実ゲーム統合経路は完了した。
- 2026-07-30追記: 3役repoをpublic公開し、認証なしfresh cloneから再検証した。実2mv PBR heroを使うSignal Runで3/3収集、300点、勝利、restartまでE2E成功。旧6repoは照合後に専用Trash folderへ移動済み。
- 2026-08-01追記: public MCP `generate_asset_pack`/`resume_asset_pack`で5種類の実world packを生成し、Image/Shape/Paintの成功stageを保持したままNyraのBlender handoffだけをtargeted restartできるようにした。worker error保持、Paint retry cache identity、real/mock境界を回帰テスト化し、MCP tests 26件が成功した。
