# Technical Debt Tracker

既知の技術負債と改善優先度。
エージェントは新しい技術負債が発生した場合、このファイルに追記すること。

**最終更新:** 2026-09-26

---

## 🔴 High Priority — 即対応が必要

| ID | 負債内容 | 影響範囲 | 追加日 |
| :- | :--- | :--- | :--- |
| TD-001 | **スクレイパーの変更検知なし:** J.League 公式サイトの HTML 構造変更を自動検知する仕組みがない。発覚が遅れると xG が `None` または 0 のまま蓄積される。 | `scraper.py` | 2025-11 |
| TD-002 | **定数の config 未連携:** `DIXON_COLES_RHO`, `SHRINKAGE_PRIOR_GAMES`, `HALF_LIFE_DAYS` が `j_league_lib.py` のハードコードであり、`config.json` から変更できない。 | `j_league_lib.py` | 2025-11 |
| TD-014 | **J3 に xG データが存在しない:** J.League公式サイトの試合詳細ページ(試合速報タブの「スタッツ」ウィジェット)に、J1/J2では表示される「ゴール期待値」の記載がJ3には無いことを実データで確認(2026-09-26、約70試合で検証)。`_XG_TEXT_RE` がマッチせず全試合がスキップされ、G/GAすら記録されない。本システムはxGをモデルの中核とするため、J3は現状「シート/タブは存在するがデータ無し」状態で保留とし、`run_pipeline.py` の日次実行対象(`LEAGUES`)からも一時除外した。G/GAのみのモデル化を行う場合は別タスクで再設計が必要。 | `scraper.py`, `run_pipeline.py`, J3全般 | 2026-09 |

---

## 🟡 Medium Priority — 計画的に対応

| ID | 負債内容 | 影響範囲 | 追加日 |
| :- | :--- | :--- | :--- |
| TD-003 | **シングルスレッドシミュレーション:** モンテカルロを 10,000 回シングルスレッドで実行。チーム数増加・試合数増加でボトルネックになる可能性。 | `predict_standings.py` | 2025-11 |
| TD-004 | **過去データ不足:** 2024 年以前のデータが `results.csv` に含まれておらず、長期的なバックテストが困難。 | `data/`, `evaluate_predictions.py` | 2025-11 |
| TD-005 | **`j_league_lib.py` の責任過多:** データ処理ロジック（pivot_table, CSV IO）と数学モデルが混在。単体テストが書きにくい構造。 | `j_league_lib.py` | 2025-11 |
| TD-006 | **乱数シード未固定:** `predict_standings.py` のモンテカルロにシード指定がなく、実行ごとに結果が微妙に変わる。再現性に影響。 | `predict_standings.py` | 2026-04 |
| TD-011 | **J2/J3 の過去データ不足:** `bulk_scrape.py` が J1 専用のため、J2/J3 導入(2026-09-26)以降の試合しか `results_j2.csv`/`results_j3.csv` に蓄積されない。シーズン開幕〜導入日までの既消化試合の予測・評価ができない。バックフィルが必要なら `bulk_scrape.py` の J2/J3 対応を別タスクで検討。 | `bulk_scrape.py`, `data/` | 2026-09 |
| TD-012 | **`load_config()` の重複実装:** `j_league_lib.py` と `scraper.py` に同一ロジックの `load_config()` が別々に存在する（TD-005 の一種）。J2/J3 対応で両方に league 展開ロジックを追加したため重複がさらに拡大。将来的に `scraper.py` 側を `j_league_lib.load_config` の呼び出しに統一すべき。 | `scraper.py`, `j_league_lib.py` | 2026-09 |

---

## 🟢 Low Priority — 余裕があれば対応

| ID | 負債内容 | 影響範囲 | 追加日 |
| :- | :--- | :--- | :--- |
| TD-007 | **Docstring カバレッジ不足:** ヘルパー関数（`get_dynamic_recent_weight` 等）にドキュメントがない。 | `j_league_lib.py` | 2025-11 |
| TD-008 | **型安全性の不足:** DataFrame 操作でカラム名の存在チェックが行われていない箇所がある。KeyError リスク。 | 全スクリプト | 2025-11 |
| TD-010 | **`optimize_rho.py` の手動実行:** ρ 最適化が手動トリガーのみ。月次自動実行の仕組みがない。 | `optimize_rho.py` | 2025-11 |
| TD-013 | **team_mapping のエイリアスキー保守:** J2/J3 の `team_mapping` は初回スクレイピング結果を見て地域略称キーを後追い追加した（例: `"仙台"` と `"ベガルタ仙台"` の両方が同じ値を指す）。J.League公式サイトの表記が変わった場合、同様に未マッピングチームが raw 名のまま Result シートに記録される可能性がある。定期的な突合が望ましい。 | `config.json` | 2026-09 |

---

## ✅ 解決済み

| ID | 内容 | 解決日 | 解決方法 |
| :- | :--- | :--- | :--- |
| TD-R01 | Dixon-Coles の ρ 符号が正（誤り） | 2025-11 | `DIXON_COLES_RHO = -0.07` に修正 |
| TD-R02 | ホームアドバンテージが加算型（理論的に不適切） | 2025-11 | `calculate_home_advantage_factor()` (乗算型) を導入 |
| TD-R03 | Spreadsheet が Source of Truth | 2026-04 | `data/results.csv` を Source of Truth とするアーキテクチャに移行 |
| TD-R04 (旧TD-009) | テスト未整備という記載が実態と乖離（`tests/` は既に整備済み、120件PASS） | 2026-09 | ドキュメント記載を修正。`tests/test_lib.py`, `test_predict_standings.py`, `test_evaluate_predictions.py`, `test_scraper.py`, `test_dashboard.py` が存在し全てPASSしていることを確認 |

---

## 📝 技術負債追加のルール

1. 新しい技術負債は `TD-XXX` の ID を採番する（連番）
2. 解決した場合は「解決済み」セクションに移動し、日付と解決方法を記録する
3. 優先度の変更がある場合はコメントをつけて移動する
