# Hunyuan-mcp-webui Mac環境構築セッション

- 日付: 2026-07-28
- 対象: Apple M4 Pro / macOS 26.4.1 / 48GB RAM
- 目的: Hunyuan3D-2.1をMPS中心で動かし、PaintのレンダリングだけCPUへ分離する。
- 現在: Mac用依存のインストール、CPU拡張ビルド、Shapeモデル取得、MPS実推論、GLB読み戻し、Gradio importを確認済み。MCP stdioサーバを追加し、外部クライアントからhealth/model_info/Shape生成を確認済み。Gradio実起動はrembg/U2Netの初回取得前で停止したため、Paintを含むフルテクスチャ生成は未確認。
- 2026-07-29追加: ローカルWeb UIを追加。画像→3D、テキスト→Codex app-serverで4方向プロンプト整理→HunyuanDiT画像生成→Hunyuan3D-2mv Shape→GLBプレビューの経路を実装した。Web APIの起動とCodex app-serverの4方向JSON生成は確認済み。HunyuanDiT/2mv重みは未取得のためWebのテキスト経路全体は未確認。
