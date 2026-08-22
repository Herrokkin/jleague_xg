# DESIGN.md

システムの設計原則と技術的指針。
エージェントはコードを変更する際、この原則に違反していないか必ず確認すること。

詳細な変更禁止原則は → [`docs/design-docs/core-beliefs.md`](docs/design-docs/core-beliefs.md)

---

## 🎨 コア設計原則

### 1. Model First（モデル優先）
数学的モデル（Dixon-Coles 等）の正確さを最優先する。
- 理論的根拠のない調整（「魔法の定数」の追加など）は絶対に行わない。
- パラメータ変更時は `docs/design-docs/model-logic.md` の数式と照合し、根拠をコメントに残す。
- RPS の改善が数値で確認されない限り、モデル変更をマージしない。

### 2. Reproducibility（再現性）
全ての予測結果は、同じ入力データとシード値から再現可能であること。
- 乱数を使う処理（モンテカルロ等）にはシード引数を設けること（`random_seed: int | None = None`）。
- 入力データ（`results.csv`）のバージョン管理を意識し、変更前の CSV をバックアップする。

### 3. Idempotency（冪等性）
スクレイピングやデータ反映は、何度実行しても副作用（重複データの挿入など）が発生しないこと。
- `results.csv` への書き込みは、既存データとの照合（MatchID または日付+チームの複合キー）を行う。
- Spreadsheet へのアップロードは「クリア → 全件書き込み」のパターンを維持する。

### 4. Decoupling（疎結合）
データ取得、モデル計算、出力反映のロジックを分離し、個別にテスト可能とする。
- `j_league_lib.py` は I/O 副作用のある処理（Spreadsheet 操作など）を最小限に抑える。
- 外部 API（Spreadsheet）の呼び出しは、スクリプトのメイン関数レベルで行う。

### 5. Local First（ローカル優先）
モデル計算は常に `data/results.csv`（Source of Truth）から行う。
- Spreadsheet はダッシュボード表示用のミラーであり、計算の入力源としては使用しない。
- ネットワーク障害時でも予測計算が実行できる状態を維持する。

---

## 📐 技術的指針

### Python コーディング規約

```python
# ✅ 良い例
DIXON_COLES_RHO: float = -0.07  # 定数はファイル上部に集約

def calculate_team_strengths(
    df: pd.DataFrame,
    half_life_days: int = HALF_LIFE_DAYS,
) -> pd.DataFrame:
    """
    チームの攻撃・守備強度を計算する。

    Args:
        df: 試合結果データ (幅広フォーマット)
        half_life_days: 指数減衰の半減期 (日数)

    Returns:
        team_strengths: attack_rate, defense_rate, league_avg_xG を含む DataFrame
    """
    ...
```

| 項目 | 規約 |
| :--- | :--- |
| **型ヒント** | 全ての新規関数に付与 |
| **Docstring** | Google スタイル。数学的アルゴリズムには数式を含める |
| **Linting** | `ruff check .` でエラーゼロを維持 |
| **定数** | ファイル上部にまとめ、マジックナンバーを直書きしない |
| **ログ** | `logging` モジュールを使用（`print` は避ける） |
| **例外処理** | 握りつぶさない。`except Exception as e: logger.error(...)` |

### ログ設計
```python
import logging
logger = logging.getLogger(__name__)

logger.info("Scraping match data for %s", date)
logger.warning("Team %s not found in strengths data", team)
logger.error("Failed to upload to Spreadsheet: %s", e)
```

### テスト方針
- `j_league_lib.py` の純粋関数（`tau_dc`, `ranked_probability_score` 等）はユニットテストを作成する。
- I/O を含む関数はモックを使用するか、結合テスト（`run_pipeline.py`）で確認する。
- テストファイルは `tests/` ディレクトリに配置（未作成の場合は作成すること）。
- **モデル変更時は `backtest_compare.py` で Walk-forward RPS を必ず検証する。**
  改善が確認されない変更はマージしない。

### モデル設計の禁止事項（2026-05-15 確立）

| 禁止 | 理由 |
| :--- | :--- |
| `finishing_factor = G/xG` のチームレベル乗算 | G/xG の持続性は統計的に低く、モデルが運を「スキル」と誤認する。Walk-forward バックテストで旧モデル RPS=0.1693 → 削除後 0.1472 に改善（+13.1%）を確認。 |
| シミュレーション内での `np.random.poisson` 直接使用 | `predict_match_probs.py` と DC 補正が不整合になる。スコア行列からの `np.random.choice` を使用すること。 |

---

## 🔗 関連ドキュメント

- 変更禁止事項の詳細 → `docs/design-docs/core-beliefs.md`
- 数学的背景 → `docs/design-docs/model-logic.md`
- データスキーマ → `docs/generated/db-schema.md`
