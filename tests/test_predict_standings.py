"""
predict_standings.py のユニットテスト。

対象:
  - determine_remaining_schedule()   残り試合特定
  - calculate_current_standings()    現時点の順位表
  - calculate_rank_probabilities()   順位確率計算
  - create_final_table()             最終予測テーブル生成
"""

import pytest
import pandas as pd
import numpy as np

import predict_standings as ps
import j_league_lib as lib


def _add_points(df):
    """テスト用: Points列を付与したコピーを返す"""
    df = df.copy()
    df["Points"] = df.apply(
        lambda r: 3 if r["G"] > r["GA"] else (1 if r["G"] == r["GA"] else 0), axis=1
    )
    return df


# ---------------------------------------------------------------------------
# determine_remaining_schedule
# ---------------------------------------------------------------------------

class TestDetermineRemainingSchedule:
    def test_played_matches_excluded(self, sample_wide_df):
        # 消化済み (TeamA, TeamB) は残り日程に含まれない
        remaining = ps.determine_remaining_schedule(sample_wide_df)
        assert ("TeamA", "TeamB") not in remaining

    def test_unplayed_matches_included(self, sample_wide_df):
        # (TeamB, TeamA) はまだ未消化 → 残り日程に含まれる
        remaining = ps.determine_remaining_schedule(sample_wide_df)
        assert ("TeamB", "TeamA") in remaining

    def test_remaining_count_is_correct(self, sample_wide_df):
        # 4チーム×3試合=12組 - 消化済み4試合 = 8試合残
        remaining = ps.determine_remaining_schedule(sample_wide_df)
        assert len(remaining) == 8

    def test_remaining_contains_only_registered_teams(self, sample_wide_df):
        teams = set(sample_wide_df["Team"].unique())
        remaining = ps.determine_remaining_schedule(sample_wide_df)
        for home, away in remaining:
            assert home in teams
            assert away in teams

    def test_no_self_match(self, sample_wide_df):
        remaining = ps.determine_remaining_schedule(sample_wide_df)
        for home, away in remaining:
            assert home != away


# ---------------------------------------------------------------------------
# calculate_current_standings
# ---------------------------------------------------------------------------

class TestCalculateCurrentStandings:
    def test_all_teams_in_standings(self, sample_wide_df):
        standings = ps.calculate_current_standings(_add_points(sample_wide_df))
        assert len(standings) == 4

    def test_required_columns(self, sample_wide_df):
        standings = ps.calculate_current_standings(_add_points(sample_wide_df))
        for col in ("Team", "Played", "Points", "GF", "GA", "GD"):
            assert col in standings.columns

    def test_points_nonnegative(self, sample_wide_df):
        standings = ps.calculate_current_standings(_add_points(sample_wide_df))
        assert (standings["Points"] >= 0).all()

    def test_gd_equals_gf_minus_ga(self, sample_wide_df):
        standings = ps.calculate_current_standings(_add_points(sample_wide_df))
        assert (standings["GD"] == standings["GF"] - standings["GA"]).all()

    def test_played_count_correct(self, sample_wide_df):
        # 各チーム2試合ずつ
        standings = ps.calculate_current_standings(_add_points(sample_wide_df))
        assert (standings["Played"] == 2).all()

    def test_total_points_consistent(self, sample_wide_df):
        # 各試合で 3pt または 2pt (引き分け) が分配される
        standings = ps.calculate_current_standings(_add_points(sample_wide_df))
        total_pts = standings["Points"].sum()
        assert total_pts > 0


# ---------------------------------------------------------------------------
# calculate_rank_probabilities
# ---------------------------------------------------------------------------

class TestCalculateRankProbabilities:
    def _make_sim(self, teams, pts_list):
        return {t: {"points": pts_list, "gf": [3] * len(pts_list), "ga": [1] * len(pts_list)}
                for t in teams}

    def test_returns_all_teams(self):
        teams = ["A", "B", "C"]
        sim   = self._make_sim(teams, [10, 8, 6])
        result = ps.calculate_rank_probabilities(sim, 3, 3)
        assert set(result["Team"]) == set(teams)

    def test_required_columns(self):
        teams = ["A", "B"]
        sim   = self._make_sim(teams, [10, 5])
        result = ps.calculate_rank_probabilities(sim, 2, 2)
        for col in ("P(Champion)", "P(ACL Top3)", "P(Relegation)"):
            assert col in result.columns

    def test_dominant_team_high_champion_prob(self):
        # 常に高ポイントのチームは優勝確率が高い
        sim = {
            "Strong": {"points": [90] * 200, "gf": [80] * 200, "ga": [20] * 200},
            "Weak":   {"points": [10] * 200, "gf": [20] * 200, "ga": [80] * 200},
        }
        result = ps.calculate_rank_probabilities(sim, 200, 2)
        strong_row = result[result["Team"] == "Strong"].iloc[0]
        assert float(strong_row["P(Champion)"].replace("%", "")) > 90.0

    def test_champion_prob_format_is_percentage(self):
        teams = ["A", "B"]
        sim   = self._make_sim(teams, [10, 5])
        result = ps.calculate_rank_probabilities(sim, 2, 2)
        for _, row in result.iterrows():
            assert "%" in row["P(Champion)"]

    def test_with_current_standings(self):
        # current_standings を渡してもエラーなく動作する
        teams = ["A", "B", "C"]
        sim   = self._make_sim(teams, [5, 5, 5])
        standings = pd.DataFrame([
            {"Team": "A", "Points": 30, "GF": 20, "GA": 10},
            {"Team": "B", "Points": 20, "GF": 15, "GA": 15},
            {"Team": "C", "Points": 10, "GF": 10, "GA": 20},
        ])
        result = ps.calculate_rank_probabilities(sim, 3, 3, current_standings=standings)
        assert len(result) == 3


# ---------------------------------------------------------------------------
# create_final_table
# ---------------------------------------------------------------------------

class TestCreateFinalTable:
    def _setup(self, sample_wide_df):
        df = _add_points(sample_wide_df)
        strengths = lib.calculate_team_strengths(df)
        standings = ps.calculate_current_standings(df)
        teams = list(strengths.index)
        sim_results = {
            t: {"points": [5] * 50, "gf": [3] * 50, "ga": [2] * 50}
            for t in teams
        }
        return standings, sim_results, strengths

    def test_required_columns(self, sample_wide_df):
        standings, sim_results, strengths = self._setup(sample_wide_df)
        final = ps.create_final_table(standings, sim_results, strengths)
        for col in ("Team", "xPoints", "Points", "Played"):
            assert col in final.columns

    def test_sorted_by_xpoints_descending(self, sample_wide_df):
        standings, sim_results, strengths = self._setup(sample_wide_df)
        final = ps.create_final_table(standings, sim_results, strengths)
        xpts = list(final["xPoints"])
        assert xpts == sorted(xpts, reverse=True)

    def test_all_teams_present(self, sample_wide_df):
        standings, sim_results, strengths = self._setup(sample_wide_df)
        final = ps.create_final_table(standings, sim_results, strengths)
        assert len(final) == 4
