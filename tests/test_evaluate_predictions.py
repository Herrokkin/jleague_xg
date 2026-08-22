"""
evaluate_predictions.py のユニットテスト。

対象:
  - determine_actual_outcome()  試合結果→RPS用インデックス変換
  - parse_pct()                 文字列パーセント→float変換
"""

import pytest
import evaluate_predictions as ep


# ---------------------------------------------------------------------------
# determine_actual_outcome
# ---------------------------------------------------------------------------

class TestDetermineActualOutcome:
    def test_home_win_returns_zero(self):
        assert ep.determine_actual_outcome(2, 1) == 0

    def test_away_win_returns_two(self):
        assert ep.determine_actual_outcome(0, 1) == 2

    def test_draw_returns_one(self):
        assert ep.determine_actual_outcome(1, 1) == 1

    def test_goalless_draw_returns_one(self):
        assert ep.determine_actual_outcome(0, 0) == 1

    def test_high_scoring_home_win(self):
        assert ep.determine_actual_outcome(5, 2) == 0

    def test_high_scoring_away_win(self):
        assert ep.determine_actual_outcome(1, 4) == 2

    def test_return_values_are_in_valid_range(self):
        for h_g, a_g in [(0, 0), (1, 0), (0, 1), (3, 2), (2, 3)]:
            result = ep.determine_actual_outcome(h_g, a_g)
            assert result in (0, 1, 2)


# ---------------------------------------------------------------------------
# parse_pct
# ---------------------------------------------------------------------------

class TestParsePct:
    def test_standard_percentage_string(self):
        assert ep.parse_pct("62.3%") == pytest.approx(0.623)

    def test_100_percent(self):
        assert ep.parse_pct("100.0%") == pytest.approx(1.0)

    def test_zero_percent(self):
        assert ep.parse_pct("0.0%") == pytest.approx(0.0)

    def test_integer_percent(self):
        assert ep.parse_pct("50%") == pytest.approx(0.5)

    def test_small_decimal_percent(self):
        assert ep.parse_pct("0.1%") == pytest.approx(0.001)

    def test_invalid_string_returns_none(self):
        assert ep.parse_pct("invalid") is None

    def test_none_returns_none(self):
        assert ep.parse_pct(None) is None

    def test_empty_string_returns_none(self):
        assert ep.parse_pct("") is None

    def test_whitespace_string_returns_none(self):
        assert ep.parse_pct("  ") is None

    def test_leading_trailing_whitespace_stripped(self):
        assert ep.parse_pct(" 45.0% ") == pytest.approx(0.45)
