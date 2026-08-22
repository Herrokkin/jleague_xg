"""
共有フィクスチャとsys.pathセットアップ。
全テストファイルで自動ロードされる。
"""
import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest
import pandas as pd


def _build_long_df():
    """4チーム×4試合のサンプルデータ (long format / 8行/試合)"""
    rows = []

    def add_match(date, home, away, h_g, a_g, h_xg, a_xg):
        rows.extend([
            [date, home, "H", "G",   h_g],
            [date, home, "H", "GA",  a_g],
            [date, home, "H", "xG",  h_xg],
            [date, home, "H", "xGA", a_xg],
            [date, away, "A", "G",   a_g],
            [date, away, "A", "GA",  h_g],
            [date, away, "A", "xG",  a_xg],
            [date, away, "A", "xGA", h_xg],
        ])

    add_match("2026/01/01", "TeamA", "TeamB", 2, 1, 1.50, 0.80)
    add_match("2026/01/01", "TeamC", "TeamD", 0, 0, 1.00, 1.10)
    add_match("2026/01/08", "TeamA", "TeamC", 1, 2, 0.90, 1.60)
    add_match("2026/01/08", "TeamB", "TeamD", 3, 1, 2.20, 0.60)

    return pd.DataFrame(
        rows,
        columns=["Match Date", "Team", "Home or Away", "Result Type", "Value"],
    )


@pytest.fixture(scope="session")
def sample_long_df():
    """long format サンプルデータ (4チーム×4試合)"""
    return _build_long_df()


@pytest.fixture(scope="session")
def sample_wide_df(sample_long_df):
    """load_and_preprocess_data 相当の wide format"""
    import j_league_lib as lib
    return lib.load_and_preprocess_data(source=sample_long_df)


@pytest.fixture(scope="session")
def sample_strengths(sample_wide_df):
    """calculate_team_strengths の出力"""
    import j_league_lib as lib
    return lib.calculate_team_strengths(sample_wide_df)


@pytest.fixture(scope="session")
def sample_home_adv(sample_wide_df):
    """calculate_home_advantage_factor の出力"""
    import j_league_lib as lib
    return lib.calculate_home_advantage_factor(sample_wide_df)
