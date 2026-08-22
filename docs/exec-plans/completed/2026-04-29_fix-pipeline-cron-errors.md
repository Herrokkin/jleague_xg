# Exec Plans — fix-pipeline-cron-errors

**タスク名:** fix-pipeline-cron-errors
**作成日:** 2026-04-29
**ステータス:** ✅ 完了

---

## 🎯 概要

毎日実行される J-League 予測パイプライン (`run_pipeline.py`) が `Playwright` の実行ファイル未検出および `gws` コマンド未検出により継続して失敗していた問題を解決する。ブラウザバイナリの保持とパスの修正を行い、欠損していた試合結果データ（2026/04/20〜2026/04/29）を一括取得してシステムを最新状態に復旧した。

---

## 📋 変更理由

- 問題: 
  - 毎朝09:00に実行される `rm -rf ~/Library/Caches/*` によって Playwright のキャッシュが削除され、パイプラインのスクレイパー（Playwright）が起動できなくなっていた。
  - cron の `PATH` に `gws` がインストールされている `/opt/homebrew/bin` が含まれていなかったため、Google Spreadsheet への同期がエラーとなっていた。
- 影響範囲: 
  - 全ての試合データのスクレイピングおよび Spreadsheet への結果アップロード。
- 優先度の根拠: 
  - データの最新化が滞り、直近10日間の予測が不正確な状態であったため。

---

## 🔧 変更内容

| ファイル | 変更の種類 | 詳細 |
| :--- | :--- | :--- |
| `crontab` | 修正 | `run_pipeline.py` の cron エントリに `PATH` (`/opt/homebrew/bin`) と `PLAYWRIGHT_BROWSERS_PATH` (`.playwright-browsers`) を追加 |
| `.gitignore` | 追加 | `.playwright-browsers/` を Git 管理対象外に追加 |
| `.playwright-browsers/` | 追加 | キャッシュ削除を避けるため、Playwright Chromium をプロジェクト直下のディレクトリへインストール |
| `data/results.csv` | 更新 | `bulk_scrape.py` を使用して 2026/04/20〜2026/04/29 の結果を追記 |
| `output/*.csv` | 更新 | `run_pipeline.py` の実行により各種出力ファイルを最新化 |

---

## ✅ 検証方法

```bash
# パイプライン結合テスト
./venv/bin/python run_pipeline.py
```

受入条件:
- [x] `run_pipeline.py` がエラーなく完了し `[SUCCESS]` を出力すること。
- [x] Spreadsheet への反映時に `gws` のエラーが出ないこと。

---

## 🗓️ 完了記録

- **完了日:** 2026-04-29
- **実際の変更内容との差分:** 計画通り。コード修正はなく、環境設定（cron/gitignore）とデータ復旧のみで対応完了。
- **新たに発生した技術負債（あれば）:** なし。
