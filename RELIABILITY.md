# RELIABILITY.md

システムの信頼性・可用性を確保するための運用方針とリカバリ手順。

---

## 🛡️ 障害シナリオと対応方針

### シナリオ別 対応表

| シナリオ | 症状 | 自動リトライ | 手動対応 |
| :--- | :--- | :--- | :--- |
| **スクレイピング失敗** | `scraper.py` がタイムアウト | 最大 3 回リトライ | `bulk_scrape.py` で対象日を再取得 |
| **Spreadsheet API エラー** | `gws-cli` が 429/503 を返す | 指数バックオフで再試行 | 数時間後に `run_pipeline.py` を再実行 |
| **J.League サイト構造変更** | xG が 0 または None で取得される | なし | `scraper.py` のセレクタを修正 |
| **CSV データ破損** | `results.csv` が空またはヘッダー異常 | なし | バックアップから復元 → `bulk_scrape.py` |
| **モデル計算エラー** | `predict_standings.py` が例外終了 | なし | `pipeline.log` を確認 → バグ修正 |
| **gws-cli 認証切れ** | `Authentication failed` エラー | なし | `gws auth login` を再実行 |

---

## 🔄 リカバリ手順

### ケース A: 特定日のデータが欠損している
```bash
# 対象日（例: 2026-04-15〜2026-04-18）を一括再取得
python bulk_scrape.py --start 2026-04-15 --end 2026-04-18

# 再取得後、パイプライン全体を再実行
python run_pipeline.py
```

### ケース B: 予測が更新されなかった（0:00 以降に発覚）
```bash
# 手動で予測スクリプトを実行
python predict_standings.py
python predict_match_probs.py

# RPS 評価も更新
python evaluate_predictions.py
```

### ケース C: results.csv が破損または誤データが混入
```bash
# 1. CSV をバックアップ
cp data/results.csv data/results.csv.bak_$(date +%Y%m%d)

# 2. 問題の行を特定・削除（手動 or スクリプト）

# 3. 全期間を再スクレイピングして再構築
python bulk_scrape.py --start 2026-01-01 --end $(date +%Y-%m-%d)
```

### ケース D: gws-cli 認証エラー
```bash
# gws-cli の認証を更新
gws auth login

# または設定ファイルのパスを確認
ls ~/.config/gws/
```

---

## 📊 モニタリング

### パイプラインログの確認
```bash
# エラー・警告のみ抽出
grep -E "ERROR|WARNING|CRITICAL" pipeline.log | tail -50

# 最後の実行時刻を確認
tail -5 pipeline.log
```

### データ鮮度チェック
```bash
# results.csv の最終更新日時
ls -la data/results.csv

# 最新試合日を確認
python -c "import pandas as pd; df=pd.read_csv('data/results.csv'); print(df['Match Date'].max())"
```

---

## 📋 SLA（Service Level Agreement）

| 項目 | 目標 |
| :--- | :--- |
| **予測更新完了** | 試合翌日 02:00 JST まで |
| **データ鮮度** | 試合終了後 24 時間以内に CSV 反映 |
| **パイプライン成功率** | 月次 99% 以上（約 30 日中 29 日以上） |
| **障害復旧時間 (MTTR)** | 検知から 4 時間以内に手動対応完了 |

---

## 🔗 関連ドキュメント

- セキュリティ・認証情報の管理 → `SECURITY.md`
- パイプライン実行手順 → `ARCHITECTURE.md`
- 品質アラート基準 → `QUALITY_SCORE.md`
