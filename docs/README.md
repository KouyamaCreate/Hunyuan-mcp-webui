# Hunyuan-mcp-webui Mac運用docs

- [spec.md](spec.md): Apple Silicon向けの現在の実行仕様と操作方法
- [log.md](log.md): 環境構築・互換修正の履歴
- [notes.md](notes.md): 未確認事項と採用しなかった案
- [multi-project-roadmap.md](multi-project-roadmap.md): MCP、各Worker、Web UI、Blender、ゲームを別プロジェクトで進める全体計画
- 公開・再配布時の権利境界はルートの [RIGHTS_AND_LICENSES.md](../RIGHTS_AND_LICENSES.md) と [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) を確認する。
- MCP設定: [spec.md](spec.md#MCPサーバ) の `run_mcp_server.sh` を外部MCPクライアントのstdio commandに指定する。
- Web UI: [spec.md](spec.md#ローカルWeb-UI) の `run_web_ui.sh` で起動する。画像1枚、テキスト→1枚画像→2.1、テキスト→4方向画像→2mvの3D生成とGLBプレビューに対応する。
