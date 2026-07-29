# Hunyuan3D-webui

Hunyuan3D MCPを操作するための独立Web UIです。現段階では、ローカルのモックMCP HTTPサーバーを使って、画像入力・テキストからの1枚生成・多方向生成の画面とジョブ操作を確認できます。

## 方針

- Web UIからPython推論コードを直接importしない
- MCP/HTTP契約を境界にして、モック実装と実MCP接続を切り替える
- 白基調の shadcn/ui inspired なデザイントークンとアクセシブルなUI部品を使う
- 画像・GLB・モデルウェイトなどの生成物はGit管理しない

## 起動

```bash
HUNYUAN3D_BACKEND=mock npm run dev
```

ブラウザで http://127.0.0.1:4173 を開きます。デフォルトは `mock-mcp` バックエンドです。ポートは `PORT=4174 npm run dev` のように変更できます。

実MCPのcontract/worker bridgeへ切り替える場合は、明示的に次を指定します。

```bash
HUNYUAN3D_BACKEND=real_mcp npm run dev
```

実MCPが起動できない場合もmockへは自動fallbackしません。

## テスト

```bash
npm test
npm run test:e2e
HUNYUAN3D_RUN_REAL_MCP=1 npm test
```

API契約テストはNode標準の `node:test` で実行できます。ブラウザE2EはPlaywright依存をインストールした環境で実行します。最後のコマンドはモデル推論を呼ばず、参照MCPのstdio contract/healthだけを検証します。

## 仕様と契約

- [docs/README.md](docs/README.md)
- [docs/spec.md](docs/spec.md)
- [docs/log.md](docs/log.md)
- [docs/notes.md](docs/notes.md)

MCP本体は `/Users/koseiyamamoto/Documents/GitHub/Hunyuan-mcp-webui` が正本です。このリポジトリはその公開APIを利用するUIだけを持ちます。
