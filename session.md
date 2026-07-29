# Hunyuan-mcp-webui Mac環境構築セッション

- 日付: 2026-07-28
- 対象: Apple M4 Pro / macOS 26.4.1 / 48GB RAM
- 目的: Hunyuan3D-2.1をMPS中心で動かし、PaintのレンダリングだけCPUへ分離する。
- 現在: Mac用依存のインストール、CPU拡張ビルド、Shapeモデル取得、MPS実推論、GLB読み戻し、Gradio importを確認済み。MCP stdioサーバを追加し、外部クライアントからhealth/model_info/Shape生成を確認済み。Gradio実起動はrembg/U2Netの初回取得前で停止したため、Paintを含むフルテクスチャ生成は未確認。
- 2026-07-29追加: ローカルWeb UIを追加。画像→Hunyuan3D-2.1、テキスト→Codex app-serverの`gpt-image-2`で1枚生成→Hunyuan3D-2.1、または正面を参照した4方向生成→Hunyuan3D-2mv→GLBプレビューの3経路を実装した。ローカルHunyuanDiTフォールバックも残した。JSON-RPCの画像生成item／`savedPath`受け渡しはモック検証対象、実アカウントでのgpt-image-2生成とHunyuanDiT/2mv重みを使ったWeb経路全体は未確認。
- 2026-07-29追記: 実ジョブで、ChatGPTアカウント認証のCodex app-serverでは`gpt-image-2`が利用できないことを確認した。UIのエラー表示を具体化し、APIキー認証またはローカルHunyuanDiTを案内する。
