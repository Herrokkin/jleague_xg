"""
j_league_lib.py のユニットテスト。

対象:
  - tau_dc()                      Dixon-Coles τ補正関数
  - calculate_points()            勝ち点計算
  - ranked_probability_score()    RPS評価指標
  - load_config()                 設定ファイル読み込み
  - get_sheet_name()              シート名解決
  - calculate_home_advantage_factor()  乗算型ホームアドバンテージ
  - load_and_preprocess_data()    long→wide変換
  - calculate_team_strengths()    攻守強度 + 縮小推定
  - predict_match_score()         スコア確率行列生成
  - read_from_csv()               CSV読み込み
"""

import json
import pytest
import numpy as np
import pandas as pd

import j_league_lib as lib


# ---------------------------------------------------------------------------
# tau_dc
# ---------------------------------------------------------------------------

class TestTauDc:
    def test_zero_zero_negative_rho_gt_one(self):
        # ρ < 0 のとき τ(0,0) = 1 - λμρ > 1
        result = lib.tau_dc(0, 0, 1.5, 1.0, -0.07)
        assert result == pytest.approx(1 - 1.5 * 1.0 * (-0.07))
        assert result > 1.0

    def test_one_zero_negative_rho_lt_one(self):
        # τ(1,0) = 1 + μρ < 1
        result = lib.tau_dc(1, 0, 1.5, 1.0, -0.07)
        assert result == pytest.approx(1 + 1.0 * (-0.07))
        assert result < 1.0

    def test_zero_one_negative_rho_lt_one(self):
        # τ(0,1) = 1 + λρ < 1
        result = lib.tau_dc(0, 1, 1.5, 1.0, -0.07)
        assert result == pytest.approx(1 + 1.5 * (-0.07))
        assert result < 1.0

    def test_one_one_negative_rho_gt_one(self):
        # τ(1,1) = 1 - ρ > 1
        result = lib.tau_dc(1, 1, 1.5, 1.0, -0.07)
        assert result == pytest.approx(1 - (-0.07))
        assert result > 1.0

    def test_high_score_is_neutral(self):
        # x+y >= 2 (非 0-0,1-0,0-1,1-1) → 1.0
        for x, y in [(2, 0), (0, 2), (2, 2), (3, 1), (5, 3)]:
            assert lib.tau_dc(x, y, 1.5, 1.0, -0.07) == 1.0

    def test_rho_zero_always_one(self):
        # ρ=0 → 全スコアで 1.0 (補正なし)
        for x, y in [(0, 0), (1, 0), (0, 1), (1, 1), (2, 3)]:
            assert lib.tau_dc(x, y, 1.5, 1.0, 0.0) == 1.0

    def test_global_rho_constant_is_negative(self):
        # プロジェクト定数 DIXON_COLES_RHO が負値であることを確認
        assert lib.DIXON_COLES_RHO < 0


# ---------------------------------------------------------------------------
# calculate_points
# ---------------------------------------------------------------------------

class TestCalculatePoints:
    def test_home_win(self):
        assert lib.calculate_points(2, 1) == (3, 0)

    def test_away_win(self):
        assert lib.calculate_points(0, 3) == (0, 3)

    def test_score_draw(self):
        assert lib.calculate_points(2, 2) == (1, 1)

    def test_goalless_draw(self):
        assert lib.calculate_points(0, 0) == (1, 1)

    def test_high_score_home_win(self):
        assert lib.calculate_points(5, 2) == (3, 0)


class TestCalculateNpxg:
    def test_no_pk_returns_xg_unchanged(self):
        assert lib.calculate_npxg(2.97, 0) == 2.97

    def test_one_pk_subtracts_default_value(self):
        assert lib.calculate_npxg(2.97, 1) == pytest.approx(2.21)

    def test_multiple_pk_subtract_cumulatively(self):
        assert lib.calculate_npxg(3.0, 2) == pytest.approx(3.0 - 2 * 0.76)

    def test_custom_pk_xg_value(self):
        assert lib.calculate_npxg(2.0, 1, pk_xg_value=0.7) == pytest.approx(1.3)

    def test_result_never_goes_negative(self):
        assert lib.calculate_npxg(0.5, 2) == 0


# ---------------------------------------------------------------------------
# ranked_probability_score
# ---------------------------------------------------------------------------

class TestRankedProbabilityScore:
    def test_perfect_home_win(self):
        assert lib.ranked_probability_score([1.0, 0.0, 0.0], 0) == pytest.approx(0.0)

    def test_perfect_draw(self):
        assert lib.ranked_probability_score([0.0, 1.0, 0.0], 1) == pytest.approx(0.0)

    def test_perfect_away_win(self):
        assert lib.ranked_probability_score([0.0, 0.0, 1.0], 2) == pytest.approx(0.0)

    def test_uniform_prediction_approx_185(self):
        # 無作為予測 (1/3,1/3,1/3) → RPS = 5/27 ≈ 0.185
        rps = lib.ranked_probability_score([1/3, 1/3, 1/3], 0)
        assert rps == pytest.approx(5 / 27, rel=1e-5)

    def test_worst_prediction_home_win(self):
        # アウェイ確信でホーム勝ち → RPS = 2/3
        rps = lib.ranked_probability_score([0.0, 0.0, 1.0], 0)
        assert rps == pytest.approx(2 / 3, rel=1e-5)

    def test_rps_better_prediction_lower_value(self):
        # 正しい方向に高確率 → 低い方向に高確率より RPS が小さい
        good = lib.ranked_probability_score([0.7, 0.2, 0.1], 0)
        bad  = lib.ranked_probability_score([0.1, 0.2, 0.7], 0)
        assert good < bad

    def test_rps_always_nonnegative(self):
        rps = lib.ranked_probability_score([0.5, 0.3, 0.2], 1)
        assert rps >= 0.0


# ---------------------------------------------------------------------------
# load_config
# ---------------------------------------------------------------------------

class TestLoadConfig:
    def test_valid_config(self, tmp_path):
        cfg = {"season": "2026", "teams_count": 20}
        p = tmp_path / "config.json"
        p.write_text(json.dumps(cfg))
        result = lib.load_config(str(p))
        assert result["season"] == "2026"
        assert result["teams_count"] == 20

    def test_missing_file_returns_none(self):
        result = lib.load_config("/nonexistent/no_such_file.json")
        assert result is None


# ---------------------------------------------------------------------------
# get_sheet_name
# ---------------------------------------------------------------------------

class TestGetSheetName:
    def test_new_format_returns_mapped_name(self):
        config = {"sheets": {"results": "2026_Result", "match_probs": "2026_MatchProbs"}}
        assert lib.get_sheet_name(config, "results") == "2026_Result"
        assert lib.get_sheet_name(config, "match_probs") == "2026_MatchProbs"

    def test_legacy_format_results_key(self):
        # 旧フォーマット: "sheet_name" のみ持つ設定
        config = {"sheet_name": "OLD_Result"}
        assert lib.get_sheet_name(config, "results") == "OLD_Result"

    def test_legacy_format_non_results_returns_key(self):
        config = {"sheet_name": "OLD_Result"}
        assert lib.get_sheet_name(config, "match_probs") == "match_probs"

    def test_missing_sheets_key_returns_key_itself(self):
        config = {"sheets": {}}
        assert lib.get_sheet_name(config, "unknown_sheet") == "unknown_sheet"


# ---------------------------------------------------------------------------
# calculate_home_advantage_factor
# ---------------------------------------------------------------------------

class TestCalculateHomeAdvantageFactor:
    def test_returns_float(self, sample_wide_df):
        factor = lib.calculate_home_advantage_factor(sample_wide_df)
        assert isinstance(factor, float)

    def test_factor_positive(self, sample_wide_df):
        factor = lib.calculate_home_advantage_factor(sample_wide_df)
        assert factor > 0.0

    def test_equal_home_away_xg_gives_factor_one(self):
        df = pd.DataFrame([
            {"Home or Away": "H", "xG": 1.5},
            {"Home or Away": "H", "xG": 1.5},
            {"Home or Away": "A", "xG": 1.5},
            {"Home or Away": "A", "xG": 1.5},
        ])
        assert lib.calculate_home_advantage_factor(df) == pytest.approx(1.0)

    def test_higher_home_xg_gives_factor_gt_one(self):
        df = pd.DataFrame([
            {"Home or Away": "H", "xG": 2.0},
            {"Home or Away": "A", "xG": 1.0},
        ])
        assert lib.calculate_home_advantage_factor(df) == pytest.approx(2.0)

    def test_zero_away_xg_returns_one_fallback(self):
        df = pd.DataFrame([
            {"Home or Away": "H", "xG": 1.5},
            {"Home or Away": "A", "xG": 0.0},
        ])
        assert lib.calculate_home_advantage_factor(df) == pytest.approx(1.0)


# ---------------------------------------------------------------------------
# load_and_preprocess_data
# ---------------------------------------------------------------------------

class TestLoadAndPreprocessData:
    def test_wide_columns_present(self, sample_long_df):
        result = lib.load_and_preprocess_data(source=sample_long_df)
        for col in ("G", "GA", "xG", "xGA"):
            assert col in result.columns

    def test_match_date_is_datetime(self, sample_long_df):
        result = lib.load_and_preprocess_data(source=sample_long_df)
        assert pd.api.types.is_datetime64_any_dtype(result["Match Date"])

    def test_four_teams_in_output(self, sample_long_df):
        result = lib.load_and_preprocess_data(source=sample_long_df)
        assert len(result["Team"].unique()) == 4

    def test_home_away_column_preserved(self, sample_long_df):
        result = lib.load_and_preprocess_data(source=sample_long_df)
        assert set(result["Home or Away"].unique()) == {"H", "A"}

    def test_no_null_values_in_metrics(self, sample_long_df):
        result = lib.load_and_preprocess_data(source=sample_long_df)
        for col in ("G", "GA", "xG", "xGA"):
            assert result[col].isna().sum() == 0

    def test_column_rename_compat(self):
        # 旧カラム名 (Date / H/A / ResultType) → 正規化されること
        rows = [
            ["2026/01/01", "TeamA", "H", "G",   2],
            ["2026/01/01", "TeamA", "H", "GA",  1],
            ["2026/01/01", "TeamA", "H", "xG",  1.5],
            ["2026/01/01", "TeamA", "H", "xGA", 0.8],
        ]
        df = pd.DataFrame(rows, columns=["Date", "Team", "H/A", "ResultType", "Value"])
        result = lib.load_and_preprocess_data(source=df)
        assert result is not None
        assert "G" in result.columns


# ---------------------------------------------------------------------------
# calculate_team_strengths
# ---------------------------------------------------------------------------

class TestCalculateTeamStrengths:
    def test_all_teams_present(self, sample_wide_df):
        strengths = lib.calculate_team_strengths(sample_wide_df)
        for team in sample_wide_df["Team"].unique():
            assert team in strengths.index

    def test_required_columns(self, sample_wide_df):
        strengths = lib.calculate_team_strengths(sample_wide_df)
        for col in ("attack_rate", "defense_rate", "league_avg_xG",
                    "shrunk_xG", "shrunk_xGA"):
            assert col in strengths.columns

    def test_attack_rate_positive(self, sample_wide_df):
        strengths = lib.calculate_team_strengths(sample_wide_df)
        assert (strengths["attack_rate"] > 0).all()

    def test_defense_rate_positive(self, sample_wide_df):
        strengths = lib.calculate_team_strengths(sample_wide_df)
        assert (strengths["defense_rate"] > 0).all()

    def test_shrinkage_pulls_outlier_toward_league_avg(self):
        # 1試合しかない極端チームは縮小推定でリーグ平均に引き寄せられる
        df = pd.DataFrame([
            {"Match Date": pd.Timestamp("2026-01-01"), "Team": "Outlier", "Home or Away": "H",
             "G": 5, "GA": 0, "xG": 5.0, "xGA": 0.0},
            {"Match Date": pd.Timestamp("2026-01-01"), "Team": "Normal",  "Home or Away": "A",
             "G": 0, "GA": 5, "xG": 0.0, "xGA": 5.0},
            {"Match Date": pd.Timestamp("2026-01-02"), "Team": "Avg1",    "Home or Away": "H",
             "G": 1, "GA": 1, "xG": 1.2, "xGA": 1.0},
            {"Match Date": pd.Timestamp("2026-01-02"), "Team": "Avg2",    "Home or Away": "A",
             "G": 1, "GA": 1, "xG": 1.0, "xGA": 1.2},
        ])
        strengths = lib.calculate_team_strengths(df)
        assert strengths.loc["Outlier", "shrunk_xG"] < 5.0

    def test_league_avg_xg_consistent_across_teams(self, sample_wide_df):
        strengths = lib.calculate_team_strengths(sample_wide_df)
        # league_avg_xG は全チームで同一
        vals = strengths["league_avg_xG"].unique()
        assert len(vals) == 1


# ---------------------------------------------------------------------------
# predict_match_score
# ---------------------------------------------------------------------------

class TestPredictMatchScore:
    def test_returns_10x10_matrix(self, sample_strengths, sample_home_adv):
        matrix, _ = lib.predict_match_score(
            "TeamA", "TeamB", sample_strengths, sample_home_adv, lib.DIXON_COLES_RHO
        )
        assert matrix is not None
        assert matrix.shape == (10, 10)

    def test_matrix_sums_to_one(self, sample_strengths, sample_home_adv):
        matrix, _ = lib.predict_match_score(
            "TeamA", "TeamB", sample_strengths, sample_home_adv, lib.DIXON_COLES_RHO
        )
        assert matrix.sum() == pytest.approx(1.0, abs=1e-6)

    def test_all_matrix_values_nonnegative(self, sample_strengths, sample_home_adv):
        matrix, _ = lib.predict_match_score(
            "TeamA", "TeamB", sample_strengths, sample_home_adv, lib.DIXON_COLES_RHO
        )
        assert (matrix >= 0).all()

    def test_outcome_probs_sum_to_one(self, sample_strengths, sample_home_adv):
        _, summary = lib.predict_match_score(
            "TeamA", "TeamB", sample_strengths, sample_home_adv, lib.DIXON_COLES_RHO
        )
        total = summary["home_win_prob"] + summary["draw_prob"] + summary["away_win_prob"]
        assert total == pytest.approx(1.0, abs=1e-5)

    def test_unknown_team_returns_none(self, sample_strengths, sample_home_adv):
        matrix, summary = lib.predict_match_score(
            "NoSuchTeam", "TeamA", sample_strengths, sample_home_adv, lib.DIXON_COLES_RHO
        )
        assert matrix is None
        assert summary["home_win_prob"] == 0.0
        assert summary["draw_prob"] == 0.0
        assert summary["away_win_prob"] == 0.0

    def test_summary_xg_positive(self, sample_strengths, sample_home_adv):
        _, summary = lib.predict_match_score(
            "TeamA", "TeamB", sample_strengths, sample_home_adv, lib.DIXON_COLES_RHO
        )
        assert summary["home_xg"] > 0.0
        assert summary["away_xg"] > 0.0

    def test_higher_home_advantage_increases_home_win_prob(self, sample_strengths):
        _, s_low  = lib.predict_match_score("TeamA", "TeamB", sample_strengths, 1.0, lib.DIXON_COLES_RHO)
        _, s_high = lib.predict_match_score("TeamA", "TeamB", sample_strengths, 1.8, lib.DIXON_COLES_RHO)
        assert s_high["home_win_prob"] > s_low["home_win_prob"]

    def test_dc_correction_increases_zero_zero_prob(self, sample_strengths, sample_home_adv):
        # ρ < 0 のとき 0-0 確率は独立ポアソンより高い
        matrix_dc, _ = lib.predict_match_score(
            "TeamA", "TeamB", sample_strengths, sample_home_adv, lib.DIXON_COLES_RHO
        )
        matrix_no_dc, _ = lib.predict_match_score(
            "TeamA", "TeamB", sample_strengths, sample_home_adv, 0.0
        )
        assert matrix_dc[0, 0] > matrix_no_dc[0, 0]


# ---------------------------------------------------------------------------
# read_from_csv
# ---------------------------------------------------------------------------

class TestReadFromCsv:
    def test_valid_file_returns_dataframe(self, tmp_path):
        content = (
            "Match Date,Team,Home or Away,Result Type,Value\n"
            "2026/01/01,TeamA,H,G,2\n"
            "2026/01/01,TeamA,H,GA,1\n"
        )
        p = tmp_path / "results.csv"
        p.write_text(content, encoding="utf-8-sig")
        result = lib.read_from_csv(str(p))
        assert result is not None
        assert len(result) == 2

    def test_columns_stripped(self, tmp_path):
        content = " Match Date , Team , Home or Away , Result Type , Value \n2026/01/01,TeamA,H,G,2\n"
        p = tmp_path / "results.csv"
        p.write_text(content)
        result = lib.read_from_csv(str(p))
        assert "Match Date" in result.columns

    def test_nonexistent_file_returns_none(self):
        result = lib.read_from_csv("/nonexistent/path/data.csv")
        assert result is None
