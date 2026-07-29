# Contributing

Hunyuan-mcp-webuiへのissue、documentation修正、互換性改善、test追加を歓迎します。

## 開発の流れ

1. issueまたはpull requestで変更目的と対象環境を説明する
2. 変更を小さく保ち、仕様変更時は`docs/`も更新する
3. model weight、生成GLB、入力画像、秘密情報をcommitしない
4. 次の軽量testを実行する

```bash
python3 -m unittest \
  tests.test_pipeline_contracts \
  tests.test_worker_registry \
  tests.test_paint_macos_compat
npm --prefix frontend ci
npm --prefix frontend test
```

実modelを使った検証では、Mac model、memory、profile、実行時間、成功/失敗をpull requestに記載してください。

## 権利とprovenance

- 新規ファイルが独自実装か、upstream由来かを明記してください。
- upstream由来の変更は元のlicense/noticeを維持し、変更表示を追加してください。
- third-partyのcode、asset、fixtureを追加する場合は、出典、version、license、再配布可否を記録してください。
- 権利が不明な画像、3D model、model weightは受け付けません。

参加により、独自contributionを`LICENSE-MCP-WEBUI`の条件で提供することに同意したものと扱います。Tencent由来部分やthird-party部分のlicenseは変更されません。
