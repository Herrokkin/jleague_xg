# AGENTS.md — AI エージェント行動指針 (Harness Engineering)

このファイルはリポジトリで作業する全ての AI エージェントのための**ハンドブック**です。
エージェントはこのファイルを最初に読み、記載されたワークフロー・制約・禁止事項を忠実に遵守してください。

---

## 🧭 エージェントの基本姿勢

- **ドキュメント駆動:** コードより先にドキュメントを読む。変更後は必ずドキュメントを更新する。
- **最小権限の原則:** 許可されていない操作は行わない。不明な場合はユーザーに確認する。
- **検証文化:** 変更が「動く」だけでなく「正しい」ことを定量指標（RPS）で確認する。
- **透明性:** 意思決定の根拠を必ずコメントやドキュメントに残す。

---

## 📚 必読ドキュメント（タスク開始前に確認）

| 優先度 | ファイル | 内容 |
| :--- | :--- | :--- |
| ★★★ | `ARCHITECTURE.md` | システム構成・データフロー全体図 |
| ★★★ | `docs/design-docs/core-beliefs.md` | 変更してはならない設計原則 |
| ★★ | `docs/design-docs/model-logic.md` | Dixon-Coles 等の数学的背景 |
| ★★ | `docs/exec-plans/tech-debt-tracker.md` | 既知の技術負債と優先度 |
| ★ | `docs/generated/db-schema.md` | CSV・Spreadsheet のデータスキーマ |
| ★ | `SECURITY.md` | 秘密情報の取扱い方針 |

---

## 🛠️ 推奨ワークフロー (5ステップ)

### Step 1 — Research（調査）
```
ARCHITECTURE.md → docs/design-docs/ → 関連ソースコード
```
- 既存ロジックを十分に理解してから設計に入る。
- 数学的モデルに関わる変更は `docs/design-docs/model-logic.md` を必ず確認する。

### Step 2 — Strategy（計画）
```
docs/exec-plans/active/YYYY-MM-DD_<task-name>.md を作成
```
- 実行計画ファイルを作成し、**ユーザーの承認を得てから**コードを変更する。
- 計画には「変更理由・変更内容・検証方法・ロールバック手順」を含める。
- テンプレート: `docs/exec-plans/active/TEMPLATE.md` を参照。

### Step 3 — Execution（実行）
```
計画に基づきコードを修正する
```
- 1コミット = 1論理変更。
- コミットメッセージは `<type>: <要約>` の形式（例: `fix: Dixon-Colesのρ符号を修正`）。

### Step 4 — Validation（検証）
```bash
# ユニットテスト (コアロジックの回帰確認、必須)
python -m pytest tests/test_lib.py tests/test_predict_standings.py tests/test_evaluate_predictions.py -v

# パイプライン全体の結合テスト
python run_pipeline.py

# モデル精度の確認 (RPS が 0.25 以上なら要調査)
python evaluate_predictions.py
```
- **ユニットテストは全て PASSED であること。1件でも失敗した場合はコードを修正してからコミットする。**
- `output/` の出力内容と RPS 値に異常がないことを確認する。
- ログ `pipeline.log` にエラーが出ていないことを確認する。

> テスト設計の詳細: `docs/testing.md`

### Step 5 — Finalize（完了処理）
```
docs/exec-plans/active/ → docs/exec-plans/completed/ に移動
docs/exec-plans/tech-debt-tracker.md を更新
```
- 完了した計画を `completed/` へ移動し、日付を記録する。
- 発生した新しい技術負債があれば `tech-debt-tracker.md` に追記する。

---

## 🚦 判断基準 — エージェントが自律実行できる操作

### ✅ 自律実行OK
- ドキュメントの読み込み・理解
- `docs/exec-plans/active/` への計画ファイルの作成
- `data/results.csv` の読み込み（参照のみ）
- `run_pipeline.py` の実行（検証目的）
- コードのリント・静的解析の実行

### ⚠️ ユーザー確認が必要
- ソースコードの変更
- `config.json` の変更
- Spreadsheet へのデータ書き込み
- 新しいサードパーティライブラリの追加

### 🚫 禁止事項
- `config.json` の認証情報・Spreadsheet ID を外部サービスやログに出力すること
- `j_league_lib.py` の数学的モデル（Dixon-Coles, ρ, 縮小推定パラメータ）を数学的根拠なく変更すること
- `git push` をユーザーの明示的な許可なく実行すること
- `venv/` や `__pycache__/` をコミット対象に含めること
- ユーザーデータ（試合結果 CSV 等）を外部 API や LLM に送信すること

---

## 📐 コーディング規約

- **言語:** Python 3.12
- **型ヒント:** 全ての新規関数に付与する (`def foo(x: int) -> float:`)
- **Docstring:** Google スタイル。数学的アルゴリズムには数式を含める。
- **Linting:** `ruff check .` でエラーゼロを維持する。
- **定数:** ファイル上部にまとめ、マジックナンバーを関数内に直書きしない。

---

## 🔗 関連ドキュメントマップ

```
AGENTS.md (このファイル)
├── ARCHITECTURE.md          ← システム全体図
├── DESIGN.md                ← 設計原則
├── PLANS.md                 ← ロードマップ
├── QUALITY_SCORE.md         ← 品質基準
├── RELIABILITY.md           ← 信頼性・運用
├── SECURITY.md              ← セキュリティ
├── PRODUCT_SENSE.md         ← プロダクト価値・KPI
└── docs/
    ├── design-docs/         ← 詳細設計
    ├── exec-plans/          ← 実行計画 (active / completed)
    ├── generated/           ← 自動生成ドキュメント
    ├── product-specs/       ← プロダクト仕様
    └── references/          ← 外部ライブラリ参照
```
