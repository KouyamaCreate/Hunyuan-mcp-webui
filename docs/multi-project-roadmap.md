# Hunyuan3D 自動アセット制作基盤：3役プロジェクト計画書

## 1. 目的

Hunyuan3Dを使った3Dアセット生成をMCPとして提供し、Blender後処理を経てThree.jsまたはUnityへ取り込める自動パイプラインを構築する。

コードは技術要素ごとではなく役割ごとの3プロジェクトへ集約する。モデルウェイト、生成画像、GLB、テクスチャ、Blender中間ファイル、ゲームビルドはGitへ入れず、共通ワークスペースへ保存する。

## 2. 正式なプロジェクト構成

| 役割 | プロジェクト | パス | 含むもの |
| --- | --- | --- | --- |
| Asset Generation | `Hunyuan-mcp-webui` | `/Users/koseiyamamoto/Documents/GitHub/Hunyuan-mcp-webui` | MCP、Web UI、Codex native Image Gen、Hunyuan3D-2.1/2mv Shape、Paint-2.1 Texture、共通契約、ジョブ制御 |
| Asset Processing | `Hunyuan3D-blender-processor` | `/Users/koseiyamamoto/Documents/GitHub/Hunyuan3D-blender-processor` | Blender Headless後処理、LOD、Collider、リトポロジー、リギング、QA |
| Game Integration | `Hunyuan3D-game-integration` | `/Users/koseiyamamoto/Documents/GitHub/Hunyuan3D-game-integration` | Three.jsとUnityのadapter、import、縦切りゲーム、自動QA、ビルド |
| Artifact Workspace | `Hunyuan3D-workspace` | `/Users/koseiyamamoto/Documents/GitHub/Hunyuan3D-workspace` | Git管理外のジョブ、画像、モデル、GLB、ログ、キャッシュ |

各役割を別のCodexタスクで担当し、その内部で必要に応じてサブエージェントを使う。技術要素ごとにCodexタスクを増やさない。

## 3. Asset Generation

```text
Hunyuan-mcp-webui/
├── mcp_server.py
├── pipeline_contracts.py
├── worker_registry.py
├── schemas/v1/
├── components/
│   ├── image_worker/
│   ├── shape_worker/
│   └── texture_worker/
├── frontend/
└── tests/
```

責務:

- MCP stdio/HTTP transport、外部公開tool、canonical schema、job制御
- Codex app-server native Image Genによる単一画像・多方向画像生成
- Hunyuan3D-2.1単一画像ShapeとHunyuan3D-2mv多方向Shape
- Hunyuan3D-Paint-2.1によるPBR Texture
- 白基調Web UI、進捗、retry、cancel、画像/GLB preview、download
- Worker能力検出、health、実行、成果物管理

Web UIはPython推論を直接importせず、Node adapterからMCP stdioへ接続する。`mock`と`real_mcp`は明示的に切り替え、暗黙fallbackを行わない。

## 4. Asset Processing

- `blender --background`での無人処理
- transform、axis、unit、normal、孤立要素、非多様体の検査・修復
- UV、material slot、LOD0/1/2、Collider生成
- 人型向けtemplate skeleton、自動weight、T-pose、変形test
- 処理済みGLB、`asset_manifest.json`、`qa_report.json`
- rig不適合時の機械可読な失敗理由

任意形状の完全自動riggingは保証しない。静的、人型、非人型を分類し、適用可能な処理だけを実行する。

## 5. Game Integration

```text
Hunyuan3D-game-integration/
├── threejs/
├── unity/
├── schemas/
├── scripts/
└── docs/
```

- 単一の`asset_manifest`をThree.jsとUnityで共有
- engine固有値は`consumer_overrides.threejs` / `consumer_overrides.unity`
- GLB、PBR、skeleton、animation、Colliderのimport
- Three.jsのブラウザ縦切りとPlaywright E2E
- UnityのPrefab、Material、Collider、Animator、scene、batch build
- import警告、異常scale、texture/animation欠損の自動QA

## 6. 共通契約

正本はAsset Generationの`schemas/v1`、schema versionは`1.0.0`。

- `job_request.json`: 1工程の入力
- `job_result.json`: 状態、成果物、計測値、警告、エラー
- `asset_manifest.json`: engine非依存の3D asset仕様
- `qa_report.json`: Blender/engine検証結果

共通規約:

- JSON fieldはsnake_case
- 状態は`queued`、`running`、`succeeded`、`failed`、`cancelled`
- 中間形式はGLB/glTF 2.0、単位はmeter
- manifest pathは相対path、実行時resultは絶対pathを許可
- prompt、参照画像、model、設定、生成元、licenseを記録
- 入力hashが同一なら成果物を再利用可能にする

## 7. 実装フェーズ

### Phase A: 3役へ統合

- Image/Shape/Texture WorkerとWeb UIをAsset Generationへ移す
- Worker registryは統合先を優先し、移行中のみ旧repoへfallback
- Three.js/UnityをGame Integrationへ移す
- 旧repoは統合版の検証完了まで削除しない

完了条件: 3つの正式repoから全testを実行でき、旧repoを直接指定せずmock pipelineが動く。

### Phase B: 役割横断mock E2E

Reference Image → Shape → Texture → Blender → Three.js/Unity importをcanonical contractで接続し、失敗工程だけのretryとcheckpoint再開を確認する。

### Phase C: Mac実推論

- Image Gen: Codex app-server native Image Gen、透明背景優先、不可なら純白
- Shape: Hunyuan3D-2.1 single / Hunyuan3D-2mv multiview
- Texture: Hunyuan3D-Paint-2.1 low-memory
- MPS優先、未対応演算のみCPU fallback
- quality維持profileと短時間preview profileを実測調整

### Phase D: Blender実処理

実GLBのheadless import/export、静的assetのLOD/Collider、人型assetのriggingとpose QA、geometry/material/skeletonの自動判定を行う。

### Phase E: Game縦切り

Three.jsで1 character、1 enemy、3〜5 props、1 roomを作り、同一manifestからUnityにも同等sceneを生成する。

### Phase F: フルオートループ

ゲーム仕様からasset一覧を生成し、MCP経由で生成・加工・importを実行する。QA失敗時はrepair/regenerate/profile変更を選び、checkpointから最終buildまで再開可能にする。主人公、重要asset、license不明素材だけapproval gateを残す。

## 8. 現在の実装状況（2026-07-30）

| 項目 | 状態 |
| --- | --- |
| canonical v1 schemas | 完了 |
| MCP worker registry / health / execute | 完了 |
| Image Worker mock/canonical contract | 完了 |
| Shape Worker 2.1/2mv adapter | 完了、2.1単一画像・2mv 4方向のMPS実推論成功 |
| Texture Worker mock/canonical contract | 完了、Paint 2.1 MPS実推論成功 |
| Web UI mock API / E2E / real MCP bridge | 完了 |
| Blender canonical processor / 実Blender 4.5 round-trip | 完了、PBR保持LOD export・18骨humanoid rigging実検証成功 |
| Three.js manifest/import/E2E | 完了、任意asset選択・THREE.LOD実2mv E2E成功 |
| Three.js小規模ゲーム | 完了、Signal Runの開始・移動・3個収集・score・timer・勝敗・restartを実2mv PBR assetでE2E成功 |
| Unity manifest/import static validation | 完了、Unity license IPC解消待ち |
| 3役repoへの物理統合 | 完了 |
| 役割横断mock E2E | 完了 |
| Macでの単一画像アセット実工程 | Image→Shape→Paint→Blender成功 |
| Macでの多方向アセット実工程 | Image Gen 4方向→2mv→Paint→Blender→Three.js成功 |
| 人型rigging実工程 | Blender実fixtureで完了 |
| Unity Editor実工程 | Licensing Client IPC解消待ち（Three.js経路は完了） |
| public repository公開 | 3役すべてGitHub public化・認証helperなしfresh clone検証完了 |

## 9. 移行元repoの整理

以下の統合元は、相対source path照合、3役全test、public repository、fresh clone、実2mvゲームE2Eの完了後、2026-07-30にGitHub作業folderから削除した。

- `Hunyuan3D-image-worker`
- `Hunyuan3D-shape-worker`
- `Hunyuan3D-texture-worker`
- `Hunyuan3D-webui`
- `Hunyuan3D-game-threejs`
- `Hunyuan3D-game-unity`

旧Three.jsにのみ残っていた差分はhash付き`dist` JavaScript 1件で、sourceから再生成可能なbuild成果物だった。旧6folderは完全消去せず、復元可能な`~/.Trash/Hunyuan3D-pre-consolidation-20260730-0138/`へ移動した。今後の実装は3つの正式repoだけで行う。

## 10. ライセンスと公開

- Tencent由来code、model、weightsのlicenseとNOTICEを維持
- Codex生成codeと独自adapterは別licenseを明記
- model weight、生成物、第三者assetをrepoへ含めない
- public化前にdependency/model/商用利用条件/NOTICE/sample asset権利を監査
- 権利が不明な素材はpublic releaseへ含めない

公開先:

- <https://github.com/KouyamaCreate/Hunyuan-mcp-webui>
- <https://github.com/KouyamaCreate/Hunyuan3D-blender-processor>
- <https://github.com/KouyamaCreate/Hunyuan3D-game-integration>

各repoはREADME、LICENSE/NOTICE、third-party notice、SECURITY、CONTRIBUTING、CI、生成物除外を備える。Tencent由来codeを含むAsset Generationは原license/noticeを維持し、独自integrationのMIT licenseと分離する。ProcessingとGame IntegrationはTencent source/weights/outputを同梱しない独自projectとして、それぞれApache-2.0、MITで公開する。
