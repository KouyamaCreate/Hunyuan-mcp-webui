# 調査・未決定メモ

- 参照元の `codex_app_server_client.py` が使う `initialize` → `thread/start` → `turn/start` と `item/completed` / `turn/completed` を基に、Worker内へ独立実装した。
- app-serverの画像結果はバージョン差を考慮し、`savedPath` / `saved_path` とbase64 `result`の両方を処理する。
- 実機のnative Image Genが返す画像形式は本タスクでは未確認であるため、PNG、JPEG、GIF、WebP、BMPのシグネチャを受け付ける。
- 生成済みfront画像をleft/back/rightの共通参照画像にする。各方向を直前の画像へ連鎖参照する案は、対象物のドリフトを避けるため採用していない。
- MCP正本のartifact `path` は相対パス必須のため、Workerのartifactには元のapp-server保存先を出さず、受け取った形式を `metadata.source` に記録する。
- MCP正本のjob resultに任意metadataフィールドはないため、生成条件・プロバイダ・処理時間は `metrics` に記録する。
- `health-check` は旧コマンド名を残し、`health` と同じJSON専用出力にした。人間向け表示は診断ログとして追加していない。

- app-server stdioは短時間に複数JSON行を返すため、OS fdのready状態だけを監視してTextIOWrapperを1行ずつ読む方式は使わない。reader threadで全行をqueueへ送る。
