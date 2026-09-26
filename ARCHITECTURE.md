# ARCHITECTURE.md

J.League xG Analysis & Prediction System のアーキテクチャ概要。
エージェントはコード変更前に必ずこのファイルを読むこと。

---

## 🏗️ システム全体図

```mermaid
graph TD
    subgraph "Data Ingestion"
        A[scraper.py<br/>Playwright] -->|Raw xG + Score| B[(data/results.csv<br/>★ Source of Truth)]
        A2[bulk_scrape.py] -->|Bulk Re-fetch| B
    end

    subgraph "Model Engine"
        B -->|read_from_csv| C[j_league_lib.py<br/>Dixon-Coles / Time-Decay / Shrinkage]
    end

    subgraph "Prediction"
        C -->|Core Logic| D[predict_standings.py<br/>Monte Carlo 10,000 sim]
        C -->|Core Logic| E[predict_match_probs.py<br/>Score Matrix]
    end

    subgraph "Evaluation"
        F[evaluate_predictions.py] -->|Compare Probs vs Actual| B
        F -->|RPS Score| G[(Google Spreadsheet<br/>ModelEvaluation Sheet)]
    end

    subgraph "Output"
        D -->|Expected Standings| H[(Google Spreadsheet<br/>2026-27_&lt;League&gt;_ExpectedStandings)]
        E -->|Match Probs| I[(Google Spreadsheet<br/>2026-27_&lt;League&gt;_MatchProbs)]
        A -->|Raw Data Sync| J[(Google Spreadsheet<br/>2026-27_&lt;League&gt;_Result)]
    end

    subgraph "Visualization"
        H --> K[gas/index.html<br/>GAS Dashboard]
        I --> K
    end

    subgraph "Orchestration"
        L[run_pipeline.py] -->|Step 1| A
        L -->|Step 2| F
        L -->|Step 3| D
        L -->|Step 4| E
    end
```

---

> **マルチリーグ対応 (2026-09-26〜):** `config.json` は `leagues.{j1,j2,j3}` にネスト化されており、各リーグは同一スプレッドシート内の別シート・別ローカルCSV（`data/results.csv` / `data/results_j2.csv` / `data/results_j3.csv`）に書き込む。**J1のシート名は後方互換のため無印**（`2026-27_Result` 等）、J2/J3のみ `J2_`/`J3_` prefix が付く（`2026-27_J2_Result` 等）。詳細は [`docs/generated/db-schema.md`](docs/generated/db-schema.md) の「マルチリーグ対応」節を参照。

## 📦 コンポーネント詳細

| コンポーネント | ファイル | 役割 | 依存 |
| :--- | :--- | :--- | :--- |
| **Orchestrator** | `run_pipeline.py` | 全スクリプトの実行順序制御・エラーハンドリング | 全モジュール |
| **Data Ingestion** | `scraper.py` | J.League 公式から xG・スコア・統計を逐次取得。Playwright 使用 | Playwright, j_league_lib |
| **Card Ingestion** | `scrape_cards.py` | SFPR02 からカード累積・出場停止データを取得（月次手動） | Playwright |
| **Bulk Ingestion** | `bulk_scrape.py` | 指定期間のデータを一括再取得（リカバリ用） | scraper.py |
| **Model Engine** | `j_league_lib.py` | Dixon-Coles, 指数減衰, ベイズ縮小推定の数学的実装。**変更は慎重に** | pandas, numpy, scipy |
| **Simulation** | `predict_standings.py` | 残試合を 10,000 回モンテカルロ・シミュレート (DC 補正・タイブレーカー対応) | j_league_lib |
| **Match Predictor** | `predict_match_probs.py` | 次節全カードのスコア確率行列と最頻スコアを算出 | j_league_lib |
| **Evaluator** | `evaluate_predictions.py` | 予測 vs 実績を照合し RPS を計算・記録 | j_league_lib |
| **Optimizer** | `optimize_rho.py` | 過去データで対数尤度を最大化し最適 ρ を探索 | j_league_lib |
| **Backtester** | `backtest_compare.py` | Walk-forward CV でモデル改善効果を定量検証 | j_league_lib |
| **Dashboard** | `gas/index.html` | GAS (Google Apps Script) で予測結果を視覚化 | Spreadsheet API |

---

## 🔄 データフロー（実行順序）

```
[毎日自動実行 or 手動]

1. scraper.py
   └─ J.League 公式サイト → data/results.csv に追記 + Spreadsheet 同期

2. evaluate_predictions.py
   └─ 前日のMatchProbs予測 vs results.csv の実績 → RPS 計算 → Spreadsheet 記録

3. predict_standings.py
   └─ results.csv → チーム強度推定 → 残試合シミュレート → ExpectedStandings 更新

4. predict_match_probs.py
   └─ results.csv + input/match_list.txt → スコア確率行列 → MatchProbs 更新
```

---

## 📂 ファイル・ディレクトリ構造

```
jleague_xg/
├── AGENTS.md                  # ← エージェント行動指針 (最重要)
├── ARCHITECTURE.md            # ← このファイル
├── DESIGN.md                  # 設計原則
├── PLANS.md                   # ロードマップ
├── PRODUCT_SENSE.md           # プロダクト価値・KPI
├── QUALITY_SCORE.md           # 品質基準
├── RELIABILITY.md             # 信頼性・運用
├── SECURITY.md                # セキュリティ方針
│
├── j_league_lib.py            # ★ コアモデルエンジン (Dixon-Coles 等)
├── run_pipeline.py            # パイプライン全体オーケストレーター
├── scraper.py                 # データ収集 (Playwright) + 統計データ分離保存
├── scrape_cards.py            # カード累積取得 (SFPR02, 月次手動)
├── bulk_scrape.py             # 一括データ再取得
├── predict_standings.py       # 順位シミュレーション (DC 補正・タイブレーカー対応)
├── predict_match_probs.py     # 試合確率予測
├── evaluate_predictions.py    # RPS 評価
├── optimize_rho.py            # ρ 最適化
├── backtest_compare.py        # モデル改善効果の Walk-forward バックテスト
│
├── config.json                # 設定ファイル (認証情報は含まない)
├── requirements.txt           # Python 依存パッケージ
│
├── data/
│   ├── results.csv            # ★ Source of Truth — 目的変数 (G/GA/xG/xGA, 8行/試合固定)
│   ├── stats.csv              # 説明変数 (Shots/Corners/Fouls, ワイド形式, 1行/試合)
│   └── cards.csv              # カード累積・出場停止 (scrape_cards.py が生成)
├── input/
│   └── match_list.txt         # 次節の試合リスト
├── output/                    # 予測結果 CSV（git 管理外）
│
├── gas/                       # Google Apps Script ダッシュボード
│   └── index.html
│
└── docs/                      # ドキュメント群
    ├── design-docs/           # 詳細設計ドキュメント
    ├── exec-plans/            # 実行計画 (active / completed)
    ├── generated/             # 自動生成ドキュメント
    ├── product-specs/         # プロダクト仕様
    └── references/            # 外部ライブラリ参照
```

---

## 🛠️ 技術スタック

| カテゴリ | 技術 | バージョン | 用途 |
| :--- | :--- | :--- | :--- |
| Language | Python | 3.12 | 全てのバックエンド処理 |
| Data | pandas | latest | データ操作・変換 |
| Numerics | numpy | latest | ベクトル化演算・シミュレーション |
| Statistics | scipy | latest | ポアソン分布計算 |
| Scraping | Playwright | latest | ブラウザ自動操作・xG 取得 |
| Spreadsheet | gws-cli | latest | Google Sheets API ラッパー |
| Dashboard | HTML/CSS/JS | - | GAS ホスト Web UI |

---

## ⚠️ アーキテクチャ上の制約

1. **data/results.csv は Source of Truth** — Spreadsheet はミラー。予測計算は必ず CSV から行う。
2. **results.csv は 12 行/試合固定** — G/GA/xG/xGA/PK/PKA × 2 チームのみ。説明変数（Shots 等）を混入しない。GAS の `getMatchResultsForTeam` が `RECORDS_PER_TEAM=6`（1試合あたり12行）で固定歩進しているため。
3. **j_league_lib.py は単一責任** — データ処理 + 数学モデルが混在しているが、意図的な設計（依存関係の単純化）。分割する場合は計画を立てること。
4. **Spreadsheet API はレート制限あり** — バッチ更新（gws-cli）を使い、ループ内での都度書き込みを避ける。
5. **predict_standings.py の乱数シード** — 再現性のためシード固定を検討中（現在は非固定）。
6. **finishing_factor は使用禁止** — G/xG のチームレベル持続性は統計的に低い（主として運）。`j_league_lib.calculate_team_strengths()` ではリーグ全体の `avg_finishing` のみ使用し、per-team 乗算は行わない。
