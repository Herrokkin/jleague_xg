# SECURITY.md

セキュリティと秘密情報の管理方針。
エージェントはこのファイルに記載された制約を最優先で遵守すること。

---

## 🔑 秘密情報の管理原則

### 絶対禁止事項
- **`config.json` の `spreadsheet_id` や認証トークンをログに出力しない**
- **認証情報をコード内にハードコードしない**
- **認証情報を外部 API・LLM・チャットツールに送信しない**

### 情報分類

| 情報種別 | 保存場所 | git 管理 |
| :--- | :--- | :--- |
| Spreadsheet ID | `config.json` | ✅（ID のみ。認証情報ではない） |
| gws-cli 認証トークン | `~/.config/gws/` (OS 側) | 🚫 絶対に含めない |
| Google Service Account キー | `~/.config/gcloud/` | 🚫 絶対に含めない |
| CSV データ（`results.csv`） | `data/` | ✅（公開情報のため許容） |
| 予測結果 CSV (`output/`) | `output/` | 🚫 `.gitignore` で除外 |

---

## 🛡️ システム保護

### .gitignore 必須項目
```gitignore
# 認証・環境
.env
*.env
venv/
.venv/

# キャッシュ
__pycache__/
*.pyc
*.pyo

# 出力ファイル（再生成可能）
output/

# ログ（機密情報が含まれる可能性）
pipeline.log
bulk_scrape.log

# OS
.DS_Store
```

### Playwright セキュリティ
- スクレイピング対象は J.League 公式サイトのみ。外部 URL への自動遷移を実装しない。
- Chromium プロセスは `with async_playwright()` のコンテキストマネージャーで必ずクローズする。
- ユーザーデータ（ブラウザ Cookie 等）はリポジトリに含めない。

### 依存パッケージ管理
```bash
# 脆弱性チェック（月次実行推奨）
pip install pip-audit
pip-audit -r requirements.txt
```

---

## 🔐 Google Spreadsheet アクセス制御

- アクセス権限は **当該 Spreadsheet のみ** に限定したサービスアカウントを使用する（広範なドライブ権限を付与しない）。
- `gws-cli` の認証情報は OS キーチェーンまたは `~/.config/gws/` で管理し、リポジトリには含めない。
- Spreadsheet は **特定のユーザーのみ共有** し、一般公開 (`Anyone with the link`) にしない。

---

## 🚨 インシデント対応

### 認証情報が漏洩した可能性がある場合
1. **即座に** Google Cloud Console でサービスアカウントのキーを失効させる。
2. gws-cli のトークンを無効化し、再認証する (`gws auth revoke && gws auth login`)。
3. Spreadsheet の共有設定を確認し、不審なアクセスがないか確認する。
4. `pipeline.log` にエラーのトレースや機密情報が含まれていた場合、ファイルをローカルで削除する。
5. ユーザーに報告し、必要であれば Spreadsheet ID を変更して `config.json` を更新する。
