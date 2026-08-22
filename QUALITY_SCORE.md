# QUALITY_SCORE.md

コード・データ・モデルの品質評価基準と測定プロセス。

---

## 📏 品質評価マトリクス

### 1. コード品質 (Code Quality)

| チェック項目 | ツール | 合格基準 |
| :--- | :--- | :--- |
| Linting | `ruff check .` | エラーゼロ |
| 型ヒント網羅 | `mypy --strict`（将来対応） | 新規関数は全て付与 |
| Cyclomatic Complexity | 目視レビュー | 関数あたり分岐 10 未満 |
| テストカバレッジ | `pytest --cov` | 純粋関数は 80% 以上 |

```bash
# 品質チェック実行コマンド
ruff check .
python -m pytest tests/ -v --cov=j_league_lib
```

### 2. データ品質 (Data Integrity)

| チェック項目 | 判断基準 | 対応 |
| :--- | :--- | :--- |
| **重複なし** | MatchID（または日付+チーム）で一意 | `bulk_scrape.py` で上書き |
| **欠損なし** | xG / G / Date の全カラムに値あり | スクレイパーのバリデーション追加 |
| **整合性** | CSV と Spreadsheet の行数・最新日付が一致 | `run_pipeline.py` 実行後に確認 |
| **チーム名の統一** | チーム名が正規化辞書と一致する | `j_league_lib.py` の名寄せ辞書を参照 |

### 3. モデル精度 (Model Accuracy) — 最重要

| 指標 | 算出方法 | 閾値 |
| :--- | :--- | :--- |
| **RPS（週次平均）** | `evaluate_predictions.py` | **0.165 以下が目標。0.25 以上は要調査** |
| **的中率** | H/D/A 最高確率 = 実結果の割合 | > 50% |
| **確率の収束** | 10,000 回シミュレーション後の分散 | 優勝確率の標準偏差 < 1% |

```python
# RPS 判定の目安
# 0.000  : 完璧な予測（あり得ない）
# 0.147  : 2026/05/15 時点のバックテスト実績 (finishing_factor 除去後)
# 0.160  : 本システムの目標 (North Star KPI)
# 0.170  : ブックメーカーオッズ相当
# 0.185  : 無作為予測 (1/3, 1/3, 1/3)
# 0.250+ : 🚨 モデル劣化の疑い → 調査が必要
```

### モデル精度ベースライン履歴

| 日付 | 変更内容 | Walk-forward RPS | 改善幅 |
| :--- | :--- | :--- | :--- |
| 〜2026-05-14 | 旧モデル (finishing_factor あり) | 0.1693 | — |
| 2026-05-15 | finishing_factor 除去 + DC 補正整合 + タイブレーカー | **0.1472** | **+13.1%** |

> バックテスト条件: 2026/02/06〜05/13 全 151 試合、Walk-forward CV (`backtest_compare.py`)

---

## 📈 測定プロセス

### 日次チェック（パイプライン実行後）
```bash
# 1. ログにエラーがないか確認
grep -E "ERROR|CRITICAL" pipeline.log | tail -20

# 2. 最新の RPS 確認
python evaluate_predictions.py --report
```

### 週次チェック（毎週月曜日）
1. `output/rps_history.csv`（存在する場合）の直近 5 節の平均 RPS を確認
2. 0.165 を超えている場合は `optimize_rho.py` を実行して ρ を再調整
3. `docs/exec-plans/tech-debt-tracker.md` を更新

### 月次チェック
1. `optimize_rho.py` を全データで実行し、最適 ρ を検証
2. コードの変更が `DESIGN.md` の原則に沿っているか見直す
3. `requirements.txt` のパッケージに脆弱性がないか確認 (`pip-audit`)

---

## 🔴 品質アラート基準

以下のいずれかが発生した場合、**即座にユーザーに報告し、パイプラインを停止すること**:

1. `pipeline.log` に `CRITICAL` ログが記録された
2. 直近節の RPS が **0.25 を超えた**
3. `data/results.csv` の行数が前日より **減少** した
4. Spreadsheet への書き込みが **連続 2 日以上失敗** した
