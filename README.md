# J.League xG Analysis & Prediction System

J1リーグの各試合のゴール期待値 (xG) をスクレイピングし、ポアソン分布（Dixon-Coles補正）を用いた 10,000 回のモンテカルロ・シミュレーションによって、シーズンの最終順位・昇降格確率・次節のスコア確率を予測する自動化システムです。

---

## 📂 ディレクトリ構成

```
jleague_xg/
├── config.json              # 設定 (Spreadsheet ID, シート名, チーム名マッピング)
├── run_pipeline.py          # 日次自動実行オーケストレーター
│
├── scraper.py               # xG データ取得 (Playwright) + Shots/Corners/Fouls
├── scrape_cards.py          # カード累積データ取得 (SFPR02, 手動/月次実行)
├── j_league_lib.py          # モデルコアライブラリ (Dixon-Coles, RPS, etc.)
├── predict_standings.py     # シーズン最終順位・昇降格確率予測
├── predict_match_probs.py   # 次節スコア確率予測
├── evaluate_predictions.py  # 予測精度 RPS 評価
├── optimize_rho.py          # Dixon-Coles ρ 最適化 (手動実行)
├── bulk_scrape.py           # 過去分一括スクレイピング (手動実行)
├── backtest_compare.py      # モデル改善効果の Walk-forward バックテスト
│
├── gas/                     # Google Apps Script (ダッシュボード)
│   ├── code.gs              # GAS バックエンドロジック
│   └── index.html           # ダッシュボード UI (HTML/JavaScript)
│
├── input/
│   └── match_list.txt       # 次節の対戦カード (scraper.py が自動更新)
├── data/
│   ├── results.csv          # ★ Source of Truth — 目的変数 (G/GA/xG/xGA)
│   ├── stats.csv            # 説明変数 (Shots/Corners/Fouls) — results.csv とは分離
│   └── cards.csv            # カード累積・出場停止データ (scrape_cards.py が生成)
├── output/                  # 予測結果 CSV (自動生成)
│
├── requirements.txt
└── venv/                    # Python 仮想環境
```

---

## 📊 ダッシュボード (Google Apps Script)

予測結果を視覚的に確認するための Web ダッシュボードです。

### 特徴

- **統合された視点**: 実績サマリー、直近 5 試合（Form）、次節予測、モンテカルロ予測を 1 画面で網羅。
- **SP 最適化**: モバイル表示時に重要な情報（実績→Form→予測→シミュレーション）が順に並ぶレスポンシブ設計。
- **ドリルダウン**: チーム名をクリックすると、そのコンテキスト（通算成績 vs 直近 5 試合）に応じた詳細順位と全試合の xG 推移を表示。
- **爆速表示**: CacheService を利用したデータキャッシュ機能。

### セットアップ

1. スプレッドシートのメニューから「拡張機能」>「Apps Script」を選択。
2. `gas/code.gs` と `gas/index.html` の内容をコピー＆ペースト。
3. デプロイ > 新しいデプロイ > ウェブアプリ として公開。

---

## ⚙️ システム構成

| スクリプト                | 役割                                       | 出力先                          |
| ------------------------- | ------------------------------------------ | ------------------------------- |
| `scraper.py`              | xG・スコアをスクレイピング                 | `2026_Result` シート            |
| `evaluate_predictions.py` | 前節の予測と実績を照合し RPS を記録        | `2026_ModelEvaluation` シート   |
| `predict_standings.py`    | 最終順位・昇降格確率を統合して予測         | `2026_ExpectedStandings` シート |
| `predict_match_probs.py`  | 次節スコア確率と Most Likely Scores を予測 | `2026_MatchProbs` シート        |

### モデルの特徴

- **Dixon-Coles 補正** (ρ < 0): 0-0・1-1 など低スコア試合の過剰発生を正確に捉える
- **指数時間減衰** (半減期 90 日): 直近試合ほど高い重みを付与
- **ベイズ縮小推定**: シーズン序盤の試合数が少ない時期でも安定した strength 推定
- **乗算型ホームアドバンテージ**: スケール不変で理論的に正しい補正
- **RPS 評価** (Ranked Probability Score): 予測精度を定量的に追跡

### データ設計ポリシー（2026-05-15 確立）

`data/` ディレクトリ内のファイルは役割ごとに分離する。

| ファイル | 種別 | 内容 |
| :--- | :--- | :--- |
| `results.csv` | **目的変数** | G / GA / xG / xGA — モデルの入出力・GAS 参照 |
| `stats.csv` | **説明変数** | Shots / Corners / Fouls — Phase 2.5 以降で活用 |
| `cards.csv` | **文脈変数** | カード累積・出場停止 — Phase 2.2 で活用 |

`results.csv` は常に 8 行/試合 (4 指標 × 2 チーム) を維持する。
説明変数・文脈変数を混入しない。

---

## 🚀 セットアップ

### 1. 仮想環境の構築 (Python 3.12 推奨)

```bash
python3.12 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
playwright install chromium
```

### 2. Google Spreadsheet 連携

Google Spreadsheet への入出力に `gws-cli` を使用しています。  
[gws-cli のインストールと認証](https://github.com/google/gemini-cli) が完了していることを確認してください。

Spreadsheet の設定は `config.json` で管理されています。

```json
{
  "spreadsheet_id": "YOUR_SPREADSHEET_ID",
  "sheets": {
    "results":            "2026_Result",
    "expected_standings": "2026_ExpectedStandings",
    "match_probs":        "2026_MatchProbs",
    "model_evaluation":   "2026_ModelEvaluation"
  },
  "team_mapping": { ... }
}
```

---

## ▶️ 実行方法

### 日次パイプライン（手動）

```bash
cd /path/to/jleague_xg && ./run_pipeline.sh
# または直接 python 実行
cd /path/to/jleague_xg && ./venv/bin/python run_pipeline.py 2>&1 | tee -a pipeline.log
```

> **注意:** `run_pipeline.py` および `scraper.py` は自動的にプロジェクト直下の `.playwright-browsers` を参照するよう設定されています。`tee -a` によりターミナルにもリアルタイム表示されます。

パイプラインは以下の順序で実行されます：

1. `scraper.py` — 昨日の試合結果・xG をスクレイピング
2. `evaluate_predictions.py` — 前回予測の RPS を `2026-27_ModelEvaluation` に記録
3. `scraper.py --upcoming` — 次節の対戦カードを `input/match_list.txt` に保存
4. `predict_standings.py` — シーズン順位をシミュレーション
5. `predict_match_probs.py` — 次節スコア確率を予測

### 自動実行 (cron)

`run_pipeline.sh` 内で `PATH` や `PLAYWRIGHT_BROWSERS_PATH` が適切に設定されているため、cron には以下のように登録します。

```cron
00 02 * * * /path/to/jleague_xg/run_pipeline.sh
```

### 個別スクリプトの実行

```bash
# 特定の日付をスクレイピング
./venv/bin/python scraper.py 2026/04/11

# 次節カードのみ更新
./venv/bin/python scraper.py --upcoming

# 過去期間の一括スクレイピング
./venv/bin/python bulk_scrape.py 2026/03/01 2026/04/11

# ρ の再最適化 (バックテスト、手動実行)
./venv/bin/python optimize_rho.py
```

---

## 📊 モデル精度のモニタリング

`2026_ModelEvaluation` シートで RPS (Ranked Probability Score) の推移を確認できます。

| RPS     | 意味                           |
| ------- | ------------------------------ |
| 0.000   | 完璧な予測                     |
| < 0.15  | 優秀                           |
| ≈ 0.185 | 無作為予測（コイントス）と同等 |
| 0.667   | 最悪の予測                     |

---

## 🧪 テスト

コードベースを変更した場合は、必ず以下のテストを実行してください。

```bash
source venv/bin/activate

# 全ユニットテスト (89テスト、約1秒)
python -m pytest tests/test_lib.py tests/test_predict_standings.py tests/test_evaluate_predictions.py -v

# フロントエンドテスト含む全テスト (Playwright必須)
python -m pytest tests/ -v
```

| テストファイル | 対象モジュール | テスト数 |
|---|---|---|
| `tests/test_lib.py` | `j_league_lib.py` (Dixon-Coles, RPS, 縮小推定 等) | 53 |
| `tests/test_predict_standings.py` | `predict_standings.py` (残り日程・順位表・シミュレーション) | 18 |
| `tests/test_evaluate_predictions.py` | `evaluate_predictions.py` (結果判定・パーセントパース) | 18 |
| `tests/test_dashboard.py` | GAS ダッシュボード (Playwright) | 4 |

詳細なカバレッジとテスト設計の意図は [`docs/testing.md`](docs/testing.md) を参照。

---

## 📝 注意事項

- **勝ち点計算:** 90 分終了時の結果に基づき、勝利=3・引き分け=1・敗北=0 の標準ルールで計算します。
- **データソース:** 予測スクリプトは実行のたびに Google Spreadsheet から最新の実績データを読み込みます。
- **名寄せ:** チーム名のマッピングは `config.json` の `team_mapping` で一元管理されています。
- **冪等性:** `scraper.py` は同日に複数回実行しても重複データが入りません。
- **ρ の最適化:** データが蓄積されたら `optimize_rho.py` を実行し、`j_league_lib.py` の `DIXON_COLES_RHO` を更新してください（理論上は負の値になります）。
