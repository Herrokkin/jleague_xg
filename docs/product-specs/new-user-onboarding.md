# New User Onboarding — 初回セットアップガイド

**ステータス:** ✅ 管理中
**対象ユーザー:** このプロジェクトを初めてローカル環境でセットアップする開発者

---

## 📋 前提条件

| 要件 | バージョン | 確認コマンド |
| :--- | :--- | :--- |
| Python | 3.12 以上 | `python --version` |
| pip | 最新推奨 | `pip --version` |
| Google Chrome / Chromium | 最新 | Playwright が自動インストール |
| gws-cli | 最新 | `gws --version` |
| インターネット接続 | — | 初回スクレイピングに必要 |

---

## 🚀 セットアップ手順

### Step 1: リポジトリのクローン
```bash
git clone <REPO_URL>
cd jleague_xg
```

### Step 2: 仮想環境の作成と有効化
```bash
python -m venv venv
source venv/bin/activate   # macOS / Linux
# venv\Scripts\activate    # Windows
```

### Step 3: 依存パッケージのインストール
```bash
pip install -r requirements.txt
playwright install chromium
```

### Step 4: gws-cli の認証設定
```bash
# gws-cli をインストール（未インストールの場合）
pip install gws-cli

# Google アカウントで認証
gws auth login
# → ブラウザが開くので対象の Google アカウントでログイン
```

### Step 5: config.json の作成
```bash
# テンプレートをコピー（テンプレートが存在する場合）
cp config.json.example config.json

# エディタで開き、spreadsheet_id を記入する
# （オーナーから共有された Spreadsheet の ID を設定）
```

`config.json` の構造:
```json
{
  "spreadsheet_id": "YOUR_SPREADSHEET_ID_HERE",
  "sheets": {
    "results":              "2026_Result",
    "expected_standings":   "2026_ExpectedStandings",
    "match_probs":          "2026_MatchProbs",
    "model_evaluation":     "2026_ModelEvaluation"
  }
}
```

### Step 6: 動作確認
```bash
# data/ ディレクトリと results.csv が存在することを確認
ls data/results.csv

# もし存在しない場合は Spreadsheet から初期データを取得
# （オーナーに data/results.csv を共有してもらうか、bulk_scrape.py を実行）
python bulk_scrape.py --start 2026-01-01 --end $(date +%Y-%m-%d)

# パイプラインのテスト実行
python run_pipeline.py
```

---

## ✅ セットアップ成功の確認ポイント

- [ ] `python run_pipeline.py` がエラーなく完了する
- [ ] `output/` ディレクトリに CSV が生成される
- [ ] Google Spreadsheet の各シートが更新される
- [ ] `pipeline.log` に `ERROR` ログが含まれない

---

## ❓ よくある問題と解決策

### `gws-cli: command not found`
```bash
pip install gws-cli
# または PATH に ~/Library/Python/3.x/bin を追加
```

### `Authentication failed` (gws-cli)
```bash
gws auth revoke
gws auth login
```

### `Playwright: Executable doesn't exist`
```bash
playwright install chromium
```

### `data/results.csv` の `Match Date` が解析できない
- CSV の日付フォーマットを確認する (`YYYY/MM/DD` または `YYYY-MM-DD`)。
- `j_league_lib.py` の `load_and_preprocess_data()` は `format="mixed"` で自動判定するため、通常は不要。

---

## 🔗 関連ドキュメント

- アーキテクチャの全体像 → `../../ARCHITECTURE.md`
- セキュリティ・認証情報の管理 → `../../SECURITY.md`
- 障害発生時のリカバリ手順 → `../../RELIABILITY.md`
