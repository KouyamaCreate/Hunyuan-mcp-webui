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
- Codex app-serverの現行JSON-RPCスキーマには `imageGeneration` itemとローカルの `savedPath` があるため、`gpt-image-2` を画像生成バックエンドとしてWeb UIから利用する実装に更新した。画像1枚は2.1、多方向4枚は2mvへ渡す。
- 多方向のCodex経路は、最初に正面画像を生成し、その画像を参照として左・背面・右を生成する。4枚で同一オブジェクトを保ちやすくするための実装上の判断であり、各視点が完全に一致することは保証しない。
- Codex app-server経路はCodexのログイン状態とモデル利用権限に依存する。実アカウントでの有料画像生成は、テスト費用とアカウント権限の確認が必要なため未実行。JSON-RPCのモック検証では `savedPath` の受け渡しを確認する。
- ローカルHunyuanDiT経路はオフライン時のフォールバックとして残した。HunyuanDiTと2mvの実推論は重み未取得の環境では未確認。
- Web UIのCodex app-server接続は、従来の `initialize`、`thread/start`、`turn/start`、`turn/completed` に加えて、画像生成itemの `savedPath` を確認する実装にした。
- 実Web UIで `gpt-image-2` を指定したところ、Codex CLIの認証がChatGPTアカウントの場合は `model is not supported when using Codex with a ChatGPT account` で失敗した。ChatGPT認証のままでは解消できないため、APIキー認証またはローカルHunyuanDiTを利用する。
