# Shape Worker セッションメモ

## 現在の状態

- 独立Gitリポジトリを作成し、初期実装をコミット済み。
- `shape_worker` CLI は `health` と `run --request ...` を提供する。
- requestはMCP正本v1（`schema_version=1.0.0`）を正規形式とし、旧`mode`/`profile`入力を互換受け付けする。
- resultは`status=succeeded/failed`と共通`artifacts`配列を使い、GLBを`kind=mesh`で返す。
- `--mock` でモデル・ウェイトなしの最小GLB契約確認ができる。
- `single_image` はHunyuan3D-2.1、`multiview` はHunyuan3D-2mvを既定値にする。
- rembgは遅延ロードし、既存アルファを保持する。MPSは自動選択し、CPUへフォールバックする。

## 確認済み

```bash
PYTHONDONTWRITEBYTECODE=1 python -m unittest discover -s tests -v
python -m shape_worker health --pretty
python -m shape_worker run --request job_request.json --mock --pretty
```

11テストが通過している。実モデルの推論E2Eは未実施。

## 次に見る場所

- WorkerからMCPへ接続するクライアント実装と共通schemaの整合
- Hunyuan3D-2.1単一画像の実ウェイトを使ったApple Siliconスモーク
- Hunyuan3D-2mvの4方向入力と実ウェイトを使ったスモーク
- rembg/U2Net初回取得を含む背景除去の実環境確認
