# Security Policy

## Supported version

Security fixは原則として既定branchの最新版に適用します。

## Reporting a vulnerability

認証情報の漏えい、任意command実行、path traversal、悪意あるGLB/画像による問題など、公開前の調整が必要な脆弱性はpublic issueへ詳細を書き込まないでください。GitHub repositoryの **Security → Report a vulnerability** からprivate reportを送ってください。

次を含めてください。

- 影響するcommitまたはversion
- 再現手順と最小入力
- 想定される影響
- 既知の回避策

modelの品質、生成失敗、Apple Silicon性能の相談はsecurity issueではなく通常のissueを利用してください。

## Local execution warning

本projectはローカルprocessの起動、model fileの読込、画像/meshの変換を行います。信頼できないMCP client、入力file、worker pathを使わず、外部公開する場合は認証、sandbox、upload上限、job隔離を別途実装してください。
