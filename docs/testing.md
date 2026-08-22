# Testing Guide

## Overview

| Test File | Target | Tests |
|-----------|--------|-------|
| `tests/test_lib.py` | `j_league_lib.py` | 53 |
| `tests/test_predict_standings.py` | `predict_standings.py` | 18 |
| `tests/test_evaluate_predictions.py` | `evaluate_predictions.py` | 18 |
| `tests/test_dashboard.py` | GAS dashboard (Playwright) | 4 |
| **Total** | | **93** |

## Running Tests

```bash
# 全テスト (フロントエンド除く)
python -m pytest tests/test_lib.py tests/test_predict_standings.py tests/test_evaluate_predictions.py -v

# 全テスト
python -m pytest tests/ -v

# 特定クラスのみ
python -m pytest tests/test_lib.py::TestPredictMatchScore -v

# 失敗時に即停止
python -m pytest tests/ -x
```

前提: `venv` 有効化済み (`source venv/bin/activate`)

## Test Coverage by File

### `test_lib.py` — j_league_lib.py

**`TestTauDc`** — Dixon-Coles τ補正関数
- ρ < 0 のとき τ(0,0) > 1, τ(1,0) < 1, τ(0,1) < 1, τ(1,1) > 1
- 高スコア (x+y ≥ 2, 除く上記4マス) → 1.0
- ρ=0 → 常に 1.0

**`TestCalculatePoints`** — 勝ち点
- ホーム勝ち/アウェイ勝ち/スコアドロー/スコアレスドロー

**`TestRankedProbabilityScore`** — RPS 評価指標
- 完璧な予測 → 0.0
- 無作為予測 (1/3, 1/3, 1/3) → ≈ 0.185 (= 5/27)
- 最悪な予測 → 2/3
- 良い予測 < 悪い予測

**`TestLoadConfig`** / **`TestGetSheetName`** — 設定読み込み
- 正常・欠損・旧フォーマット互換

**`TestCalculateHomeAdvantageFactor`** — 乗算型ホームアドバンテージ
- ホーム xG > アウェイ xG → factor > 1.0
- アウェイ xG = 0 → fallback 1.0

**`TestLoadAndPreprocessData`** — long→wide変換
- G/GA/xG/xGA 列の生成
- Match Date が datetime 型
- 旧カラム名 (Date/H\A/ResultType) の互換

**`TestCalculateTeamStrengths`** — 攻守強度 + 縮小推定
- 全チームの attack_rate/defense_rate が正値
- 1試合しかない外れ値チームは shrunk_xG < raw xG
- league_avg_xG は全チームで共通

**`TestPredictMatchScore`** — スコア確率行列
- 10×10 行列, 合計≈1.0, 全要素≥0
- H+D+A 確率の合計≈1.0
- 未登録チーム → None
- ホームアドバンテージ増 → ホーム勝率増
- DC補正有 → 0-0 確率が独立ポアソンより高い

**`TestReadFromCsv`** — CSV 読み込み
- 正常ファイル → DataFrame
- 列名の空白除去
- 不在ファイル → None

---

### `test_predict_standings.py` — predict_standings.py

**`TestDetermineRemainingSchedule`** — 残り試合特定
- 消化済み試合が含まれないこと
- 未消化試合が含まれること
- カウント正確性 (4チーム: 12 - 4消化 = 8残)
- 登録チームのみ含む
- 自己対戦なし

**`TestCalculateCurrentStandings`** — 現在の順位表
- 全チーム存在・必要列・GD=GF-GA
- Played カウント正確性

**`TestCalculateRankProbabilities`** — 順位確率
- 全チーム存在・パーセント形式
- 圧倒的強チームの優勝確率 > 90%
- current_standings オプション動作

**`TestCreateFinalTable`** — 最終予測テーブル
- xPoints 降順ソート
- 必要列存在・全チーム含む

---

### `test_evaluate_predictions.py` — evaluate_predictions.py

**`TestDetermineActualOutcome`** — 試合結果→RPS index
- 0=ホーム勝, 1=引き分け, 2=アウェイ勝

**`TestParsePct`** — パーセント文字列パース
- "62.3%" → 0.623
- None/空文字/不正文字列 → None
- 前後空白は無視

---

## Shared Fixtures (`tests/conftest.py`)

| Fixture | Scope | 内容 |
|---------|-------|------|
| `sample_long_df` | session | 4チーム×4試合 long format DataFrame |
| `sample_wide_df` | session | `load_and_preprocess_data` 適用済み wide format |
| `sample_strengths` | session | `calculate_team_strengths` の出力 |
| `sample_home_adv` | session | `calculate_home_advantage_factor` の出力 |

全フィクスチャは session スコープ (1セッションで1回のみ生成)。

## Not Covered (Intentional)

| Component | 理由 |
|-----------|------|
| `scraper.py` | Playwright + 外部サイト依存。ネットワークモック構築が複雑。 |
| `run_pipeline.py` | オーケストレーションのみ。個別モジュールは各テストファイルでカバー済み。 |
| `optimize_rho.py` | 手動実行の最適化スクリプト。Walk-forward validation に実際のデータが必要。 |
| `bulk_scrape.py` / `scrape_cards.py` | 外部依存・手動実行。 |
| `gas/code.gs` | GAS ランタイム依存。clasp + jest 等の別途セットアップが必要。 |
| Google Sheets I/O (`upload_to_spreadsheet` 等) | gws-cli + 認証依存。ユニットテストに不適。 |
