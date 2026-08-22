# Data Schema — データスキーマ定義

本システムで扱う全データの論理構造と制約。
**自動生成ではなく手動管理中。** データ構造を変更した場合は必ずこのファイルを更新すること。

**最終更新:** 2026-04-19

---

## 1. results.csv — 試合結果（Source of Truth）

**パス:** `data/results.csv`
**フォーマット:** Long format（1行 = 1チーム × 1試合 × 1指標）
**エンコーディング:** UTF-8 BOM付き (`utf-8-sig`)

| カラム名 | 型 | 必須 | 説明 | 例 |
| :--- | :--- | :--- | :--- | :--- |
| `MatchID` | String | ✅ | 試合の一意識別子 | `"2026-04-15_urawa_sanfrecce"` |
| `Match Date` | Date (YYYY/MM/DD) | ✅ | 試合開催日 | `"2026/04/15"` |
| `Team` | String | ✅ | チーム名（正規化済み） | `"浦和レッズ"` |
| `Home or Away` | Enum("H","A") | ✅ | ホーム/アウェイ区分 | `"H"` |
| `Result Type` | Enum("G","GA","xG","xGA") | ✅ | 指標の種類 | `"xG"` |
| `Value` | Float | ✅ | 指標値 | `1.35` |

**制約:**
- `MatchID` + `Team` + `Result Type` の組み合わせでユニーク
- `Value` は非負数（`xG >= 0`, `G >= 0`）
- `Result Type` は `G`（実得点）, `GA`（失点）, `xG`（期待得点）, `xGA`（期待失点）の4種類のみ

**Wide format への変換:**
`j_league_lib.load_and_preprocess_data()` が pivot_table で幅広変換し、以下の形式に変換する:

| `Match Date` | `Team` | `Home or Away` | `G` | `GA` | `xG` | `xGA` |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 2026-04-15 | 浦和レッズ | H | 2 | 1 | 1.35 | 0.72 |

---

## 2. input/match_list.txt — 次節試合リスト

**パス:** `input/match_list.txt`
**フォーマット:** 1行 = 1試合、タブ区切り

```
# フォーマット: YYYY/MM/DD\tHome Team\tAway Team
2026/04/20	浦和レッズ	ガンバ大阪
2026/04/20	横浜F・マリノス	川崎フロンターレ
```

---

## 3. Spreadsheet — 2026_MatchProbs（次節確率）

**シート名:** `2026_MatchProbs`（`config.json` の `sheets.match_probs` で設定）

| カラム名 | 型 | 説明 |
| :--- | :--- | :--- |
| `Date` | Date | 試合予定日 |
| `Home` | String | ホームチーム |
| `Away` | String | アウェイチーム |
| `Prob_H` | Float (0-1) | ホーム勝利確率 |
| `Prob_D` | Float (0-1) | 引き分け確率 |
| `Prob_A` | Float (0-1) | アウェイ勝利確率 |
| `Home_xG` | Float | ホームの期待ゴール数 (λ_home) |
| `Away_xG` | Float | アウェイの期待ゴール数 (λ_away) |
| `Most_Likely_Score` | String | 最頻スコア（例: "1-1"） |

---

## 4. Spreadsheet — 2026_ExpectedStandings（順位予測）

**シート名:** `2026_ExpectedStandings`（`config.json` の `sheets.expected_standings` で設定）

| カラム名 | 型 | 説明 |
| :--- | :--- | :--- |
| `Rank` | Int | 期待順位（平均順位） |
| `Team` | String | チーム名 |
| `Current_Points` | Int | 現在の実際の勝ち点 |
| `Exp_Points` | Float | 最終勝ち点の期待値（シミュレーション平均） |
| `Prob_Win` | Float (0-1) | 優勝確率 |
| `Prob_ACL` | Float (0-1) | ACL 出場圏（上位 3 位）確率 |
| `Prob_Rel` | Float (0-1) | 降格圏（下位 3 位）確率 |
| `Avg_Rank` | Float | シミュレーションにおける平均最終順位 |

---

## 5. Spreadsheet — 2026_ModelEvaluation（評価ログ）

**シート名:** `2026_ModelEvaluation`（`config.json` の `sheets.model_evaluation` で設定）

| カラム名 | 型 | 説明 |
| :--- | :--- | :--- |
| `Evaluated_At` | DateTime | 評価実行日時 |
| `Match_Date` | Date | 評価対象の試合日 |
| `Home` | String | ホームチーム |
| `Away` | String | アウェイチーム |
| `Prob_H` | Float | 予測したホーム勝率 |
| `Prob_D` | Float | 予測した引き分け率 |
| `Prob_A` | Float | 予測したアウェイ勝率 |
| `Actual_Result` | Enum("H","D","A") | 実際の結果 |
| `RPS` | Float | この試合の RPS 値 |

---

## 6. チーム名正規化ルール

スクレイピング元のサイトと Spreadsheet の間でチーム名が異なる場合があります。
以下のルールで名寄せを行っています（`scraper.py` 内の変換辞書を参照）:

| サイト表記 | 正規化後の名称 |
| :--- | :--- |
| `Urawa Reds` | `浦和レッズ` |
| `Sanfrecce` | `サンフレッチェ広島` |
| （他は実装を確認） | — |

> **注意:** 新チームが昇格・加入した場合は、`scraper.py` の変換辞書に追記すること。
