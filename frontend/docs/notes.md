# notes

## モック採用理由

最初のscaffoldではNode標準HTTPだけでモックMCPを実装した。UI開発と契約テストに不要なフロントエンド依存を増やさず、後から実MCPのHTTP adapterへ差し替えられる形を優先した。

## 保留

- shadcn/uiの実パッケージ導入は、実MCP接続と画面構成が安定してから判断する。現段階は同じCSS変数・カード・ボタン・バッジの設計語彙をCSSで再現している。
- モックGLBは本物のメッシュではない。Three.js依存とアセットサイズを初期scaffoldへ持ち込まず、簡易ビューで「GLBが生成された」状態を確認する。
- サーバー再起動後のジョブ永続化は未決定。共通Artifact Workspaceの配置規約が決まり次第、MCP側の正本へ委譲する。

## MCP v1 adapter

- JSON Schemaの正本はMCP側に残し、Web UIはcontract discoveryとvalidation toolをHTTP経由で利用する。対象プロジェクトにschema JSONを複製しない。
- `job`のcamelCase façadeは旧UI互換のため残し、canonicalなv1 documentは`job_request`、`job_result`、`asset_manifest`で併載する。
- real MCPはstdio子プロセスの起動失敗をそのままエラーにし、mockへ自動fallbackしない。実パイプライン全体のUI接続は、worker request pathとArtifact Workspaceの運用が決まるまで保留する。
