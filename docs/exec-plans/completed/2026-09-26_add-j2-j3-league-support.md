# Exec Plans — J2/J3 リーグ対応

**タスク名:** add-j2-j3-league-support
**作成日:** 2026-09-26
**ステータス:** ✅ 完了

---

## 🎯 概要

現在 J1 専用（決め打ち）で動作している xG 分析・予測パイプライン（スクレイピング → モデル計算 → Spreadsheet 書込み）を、J2・J3 でも同様に動作するように拡張する。Spreadsheet は既存の同一スプレッドシートに、J2/J3 用の新規シート（Result / ExpectedStandings / MatchProbs / ModelEvaluation）を作成し書き込む。**GAS ダッシュボード（`gas/`）のリーグ切替 UI 対応は今回のスコープ外**（シート作成・データ書込みまで）。

---

## 📋 変更理由

- 問題: `config.json` が単一トップレベル構造で J1 専用。`scraper.py` の `FIXTURES_URL` が `category=j1` にハードコードされている。`data/results.csv`・シート名にリーグ区分がなく、J2/J3 データを追加すると J1 のデータと混在し、チーム強度推定が破綻する。
- 影響範囲: `config.json`, `config.json.example`, `scraper.py`, `j_league_lib.py`, `predict_standings.py`, `predict_match_probs.py`, `evaluate_predictions.py`, `run_pipeline.py`, Google Spreadsheet（新規シート4種 × 2リーグ）。
- 優先度の根拠: ユーザー要望。既存 J1 運用への影響を最小化しつつ拡張する（J1 のシート名・CSV パスは変更しない）。

### ⚠️ ドキュメント記載との乖離（今回発見・参考情報）

`ARCHITECTURE.md` / `docs/generated/db-schema.md` は「results.csv は 8行/試合固定 (G/GA/xG/xGA のみ)」「シート名は `2026_` prefix」と記載しているが、実際のコード・データは **12行/試合固定（G/GA/xG/xGA/PK/PKA）・シート名 `2026-27_` prefix** で運用されている（PK/PKA 追加、シーズン切替の反映漏れ）。本タスクの本題ではないため、別途ドキュメント更新タスクとして `tech-debt-tracker.md` に追記する（下記「完了記録」参照）。

---

## 🧩 設計判断（ユーザー承認済み）

| 論点 | 決定 |
| :--- | :--- |
| config 構造 | 1つの `config.json` に `"leagues": {"j1": {...}, "j2": {...}, "j3": {...}}` でネスト。`spreadsheet_id` は共通のためトップレベルに残す |
| 実行方式 | `run_pipeline.py` の1起動で J1 → J2 → J3 を順次実行（launchd 設定変更なし） |
| team_mapping | 公式クラブ一覧ページ（`/j2/club/`, `/j3/club/`）の掲載順で採番し、`config.json` に静的記載（J1と同方式）。詳細は下記「確認事項」参照 |
| GAS 対応範囲 | 今回は Spreadsheet シート作成 + データ書込みまで。ダッシュボード UI のリーグ切替は次フェーズ |
| J1 の既存シート名・CSV パス | **変更しない**（`2026-27_Result` / `data/results.csv` のまま）。新規は `2026-27_J2_*` / `2026-27_J3_*`、`data/results_j2.csv` / `data/results_j3.csv` |

---

## ❓ 確認事項（回答済み）

1. **J2/J3 の `season_start_date` / `total_matchdays` / `teams_count`** → 回答: J2/J3 とも **20クラブ・38節**（J1と同一構成）。`season_start_date` は各リーグの初回スクレイピング結果から実データで確定させる（次節取得 `--upcoming` で開幕前の対戦カードが検出でき次第、設定値を確定）。
2. **J.League公式サイトの URL パターン** → 回答: OK（`https://www.jleague.jp/j2/match/search-list/?category=j2` 等の類推で進めて問題ない想定）。実行時に404等になれば個別調整。
3. **team_mapping の採番方式** → 回答: 「初出現順の連番」ではなく、公式クラブ一覧ページの掲載順で採番する。
   - J2: https://www.jleague.jp/j2/club/ （札幌→八戸→仙台→秋田→山形→いわき→栃木シティ→大宮→横浜FC→湘南→甲府→新潟→富山→磐田→藤枝→徳島→今治→鳥栖→大分→宮崎）
   - J3: https://www.jleague.jp/j3/club/ （福島→栃木SC→群馬→相模原→松本→長野→金沢→岐阜→滋賀→大阪→奈良→鳥取→山口→讃岐→愛媛→高知→北九州→熊本→鹿児島→琉球）

   → **設計変更:** この回答により「スクレイパーが未知チームを自動検出して連番採番する」仕組みは不要になった。J1 と同様に `config.json` に **静的な `team_mapping` を直接記載**する方式に変更する（`data/team_mapping.<league>.json` の自動生成ファイルは廃止）。番号はクラブ一覧ページの掲載順（01〜20）。

   ⚠️ **既知の不確実性:** クラブ一覧ページ取得時、チーム名の全角/半角表記（例: `ＦＣ` vs `FC`）に取得経路由来のブレがある可能性があるため、**初回スクレイピング時に実際の試合ページの表記と突合し、必要なら `team_mapping` の値を修正する**（J1でも `Ｖ・ファーレン長崎` のような全角文字が実データで問題になった前例あり）。また `team_mapping` の**キー**（スクレイピング時の生チーム名との照合キー）は J1 同様、実際の対戦カード取得結果を見て必要に応じて追記する運用とする。

---

## 🔧 変更内容

| ファイル | 変更の種類 | 詳細 |
| :--- | :--- | :--- |
| `config.json` / `config.json.example` | 修正 | トップレベルに `spreadsheet_id` を残し、`season`/`sheets`/`team_mapping`/`fixture_category`/`data_file`/`total_matchdays`/`teams_count` 等を `leagues.j1` / `leagues.j2` / `leagues.j3` にネスト。J1 の既存値はそのまま `leagues.j1` に移設（値は変更しない） |
| `j_league_lib.py` | 修正 | `load_config(config_path, league="j1")` にシグネチャ変更。`leagues.<league>` を展開し `spreadsheet_id` を注入して従来と同じフラット形状の dict を返す（下流コードは無変更で動作）。新旧 config 形式の両対応（`"leagues"` キー有無で分岐、後方互換） |
| `scraper.py` | 修正 | 同様に `load_config()` を更新（j_league_lib と重複実装、両方修正）。`FIXTURES_URL` のモジュール定数を廃止し `config["fixture_category"]` から動的に URL 組み立て。`--league {j1,j2,j3}` 引数を追加（デフォルト `j1`、後方互換） |
| `predict_standings.py` | 修正 | `--league` 引数追加、`load_config(league=args.league)` |
| `predict_match_probs.py` | 修正 | 同上 |
| `evaluate_predictions.py` | 修正 | 同上 |
| `run_pipeline.py` | 修正 | `LEAGUES = ["j1", "j2", "j3"]` でループし、各ステップコマンドに `--league <lg>` を付与。リーグ単位で `scrape_ok` を独立管理（1リーグの失敗が他リーグをブロックしない） |
| Google Spreadsheet | 追加（コード変更ではなく実行操作） | `2026-27_J2_Result` / `2026-27_J2_ExpectedStandings` / `2026-27_J2_MatchProbs` / `2026-27_J2_ModelEvaluation`、J3 も同様の4シートを `gws sheets spreadsheets batchUpdate`（addSheet）で新規作成しヘッダー行を設定 |
| `docs/generated/db-schema.md` | 修正 | リーグ別シート命名規則の追記、既存記載の実態との乖離修正（PK/PKA, 12行/試合, `2026-27_` prefix） |
| `docs/exec-plans/tech-debt-tracker.md` | 追記 | 新規TD項目（ドキュメント乖離、`load_config` 重複実装の解消は別タスク） |

**変更しないもの（明示）:** `j_league_lib.py` の数学モデル部分（Dixon-Coles, ρ, 縮小推定, 時間減衰）、`bulk_scrape.py` / `optimize_rho.py` / `backtest_compare.py`（J1専用ツールとして現状維持、必要になれば別タスク）、`gas/` 一式（次フェーズ）。

---

## ✅ 検証方法

```bash
# 1. ユニットテスト（既存の回帰確認）
python -m pytest tests/test_lib.py tests/test_predict_standings.py tests/test_evaluate_predictions.py -v

# 2. J1 が従来通り動くことを確認（後方互換の要）
python run_pipeline.py   # または --league j1 のみ実行するデバッグモード
python evaluate_predictions.py --league j1

# 3. J2/J3 を個別に確認（新規シート作成後）
python scraper.py --league j2
python predict_standings.py --league j2
python predict_match_probs.py --league j2
# J3 も同様

# 4. RPS 確認（J1 の既存精度が劣化していないこと）
python evaluate_predictions.py --league j1
```

受入条件:
- [ ] `python -m pytest tests/ -v` が全て PASSED
- [ ] `--league` 未指定時、J1 が変更前と完全に同じ挙動・同じシート/CSVに書き込む（後方互換）
- [ ] J2/J3 それぞれで `run_pipeline.py` の①〜⑤が新規シートに正常書込みされる
- [ ] `pipeline.log` にエラーが出ていない
- [ ] J1 の RPS が変更前後で悪化していない

---

## 🔁 ロールバック手順

```bash
# コード変更を戻す
git revert <commit-hash>

# config.json は変更前にバックアップを取ってから着手
cp config.json config.json.bak.$(date +%Y%m%d)
# 問題があれば手動で復元
cp config.json.bak.YYYYMMDD config.json

# 新規作成したSpreadsheetシートは実データに影響しないため、
# 問題があれば該当シートを削除するだけでよい（J1シートには一切触れない）
```

---

## 📝 備考・懸念点

- J.League公式サイトの HTML 構造が J1/J2/J3 で共通か未検証（TD-001 と同種のリスク）。初回スクレイピングで確認する。
- team_mapping は公式クラブ一覧ページの掲載順で採番した静的な値を `config.json` に直接記載する（J1と同じ方式）。取得経路由来の全角/半角表記ブレの可能性があるため、初回スクレイピング後に実データと突合し、必要に応じて修正する。

---

## 🗓️ 完了記録

- **完了日:** 2026-09-26

- **実際の変更内容との差分:**
  - team_mapping の自動生成方式は当初案（初出現順の連番）からユーザー回答により静的記載方式（公式クラブ一覧順）へ変更（本文参照）。
  - 想定外に `input/match_list.txt`（次節対戦カード一時ファイル）もリーグ間で衝突するパスだったため、`match_list_file` を config に追加してリーグ別に分離した（当初の変更内容表に無かった追加対応）。
  - `output/latest_match_probs.csv`（predict_match_probs → evaluate_predictions 間の受け渡しファイル）も同様の衝突があったため `latest_match_probs_<league>.csv` に変更。
  - `j_league_lib.load_and_preprocess_data(source=None, config=None)` の `config` 引数が既存コードで未使用(dead parameter)だったため、`config["data_file"]` を実際に使うよう修正して活用した（既存関数のバグ修正を兼ねる）。
  - 実際のスクレイピング結果から、J2の7チーム・J3の1チームで想定した`team_mapping`キー（正式名）と実際のサイト表示（地域略称、例:「仙台」「山形」「栃木Ｃ」）が不一致だったため、エイリアスキーを追加。これは計画時点で「初回スクレイピング後に確認・修正」と明記していた既知の不確実性が実際に顕在化したもの。

- **新たに発生した技術負債（あれば）:**
  - TD-011: J2/J3 は本タスク以降のデータしか蓄積されない（`bulk_scrape.py` 未対応）
  - TD-012: `load_config()` の重複実装がさらに拡大
  - TD-013: team_mapping エイリアスキーの継続保守が必要

- **副次的に修正したドキュメント:**
  - `ARCHITECTURE.md`: 「8行/試合固定」「`i += 8`」の誤記を「12行/試合固定」「`RECORDS_PER_TEAM=6`」に修正、マルチリーグ対応の説明を追加
  - `docs/generated/db-schema.md`: シート命名（`2026_` → `2026-27_`）、Result CSVスキーマ（PK/PKA追加、MatchID列は未使用と明記）の乖離を修正、マルチリーグ対応セクションを新設
  - `docs/exec-plans/tech-debt-tracker.md`: TD-009（テスト未整備）が実態と乖離していたため解決済みへ移動。TD-011/012/013 を新規追加

- **検証結果:**
  - `pytest tests/ -v` : 120 passed
  - `run_pipeline.py` フル実行（J1→J2→J3）: 全ステップ正常完了。J1は既存シート・既存CSVへの書込みが変更前と完全に同一の挙動であることを確認（後方互換）
  - J2/J3: 対戦カード取得・チームマッピング・シート書込み経路を確認。両リーグとも過去データが本タスク実行時点でゼロのため、`predict_standings.py`/`predict_match_probs.py` は「データなし」で正常スキップ（バグではなく既知の制約、TD-011参照）。今後の日次実行でデータが蓄積され次第、予測が生成される見込み
