import scraper


# ---------------------------------------------------------------------------
# _result_row_key
# ---------------------------------------------------------------------------

class TestResultRowKey:
    def test_trailing_zero_values_are_equal(self):
        # Sheets へ USER_ENTERED で書き込むと "1.10" は数値 1.1 として保存され、
        # 読み出すと末尾ゼロが落ちる。文字列のままだと別レコード扱いになってしまう。
        row_csv   = ["2026/08/08", "05_柏レイソル", "H", "xG", "1.10"]
        row_sheet = ["2026/08/08", "05_柏レイソル", "H", "xG", "1.1"]
        assert scraper._result_row_key(row_csv) == scraper._result_row_key(row_sheet)

    def test_integer_looking_values_are_equal(self):
        row_csv   = ["2026/08/09", "07_東京ヴェルディ", "H", "xG", "2.00"]
        row_sheet = ["2026/08/09", "07_東京ヴェルディ", "H", "xG", "2"]
        assert scraper._result_row_key(row_csv) == scraper._result_row_key(row_sheet)

    def test_different_teams_are_not_equal(self):
        row_a = ["2026/08/08", "05_柏レイソル", "H", "xG", "1.1"]
        row_b = ["2026/08/08", "02_水戸ホーリーホック", "H", "xG", "1.1"]
        assert scraper._result_row_key(row_a) != scraper._result_row_key(row_b)

    def test_different_values_are_not_equal(self):
        row_a = ["2026/08/08", "05_柏レイソル", "H", "xG", "1.1"]
        row_b = ["2026/08/08", "05_柏レイソル", "H", "xG", "1.2"]
        assert scraper._result_row_key(row_a) != scraper._result_row_key(row_b)


# ---------------------------------------------------------------------------
# parse_sprite_position
# ---------------------------------------------------------------------------

class TestParseSpritePosition:
    def test_extracts_position_from_real_style_string(self):
        style = (
            'width: 80px; height: 80px; transform: scale(0.4); '
            'transform-origin: left top; '
            'background-image: url("/img/common/2026_27/team_emb_l.webp"); '
            'background-position: -560px 0px; background-repeat: no-repeat; '
            'position: absolute; top: 0px; left: 0px;'
        )
        assert scraper.parse_sprite_position(style) == (-560, 0)

    def test_extracts_negative_both_axes(self):
        style = 'background-position: -160px -80px; background-repeat: no-repeat;'
        assert scraper.parse_sprite_position(style) == (-160, -80)

    def test_returns_none_for_missing_position(self):
        style = 'background-image: url("/img/common/2026_27/team_emb_l.webp");'
        assert scraper.parse_sprite_position(style) is None

    def test_returns_none_for_none_input(self):
        assert scraper.parse_sprite_position(None) is None

    def test_returns_none_for_empty_string(self):
        assert scraper.parse_sprite_position("") is None


# ---------------------------------------------------------------------------
# parse_xg_widget_text
# ---------------------------------------------------------------------------

class TestParseXgWidgetText:
    def test_parses_final_full_time_text(self):
        # 全角数字混じり、実際の「試合速報」タブの文言そのまま
        text = "この試合のシュート：１９本、枠内シュート：５本、ゴール期待値：２．９７"
        result = scraper.parse_xg_widget_text(text)
        assert result == {
            "label": "この試合のシュート",
            "shots": "19",
            "on_target": "5",
            "xg": "2.97",
        }

    def test_parses_in_progress_text_with_different_label(self):
        text = "ここまでのシュート：８本、枠内シュート：４本、ゴール期待値：１．３１"
        result = scraper.parse_xg_widget_text(text)
        assert result["label"] == "ここまでのシュート"
        assert result["shots"] == "8"
        assert result["on_target"] == "4"
        assert result["xg"] == "1.31"

    def test_returns_none_when_pattern_not_found(self):
        assert scraper.parse_xg_widget_text("キックオフ") is None

    def test_returns_none_for_empty_text(self):
        assert scraper.parse_xg_widget_text("") is None
        assert scraper.parse_xg_widget_text(None) is None


# ---------------------------------------------------------------------------
# extract_match_xg_stats
# ---------------------------------------------------------------------------

class TestExtractMatchXgStats:
    def test_prefers_full_time_over_in_progress_for_same_sprite(self):
        widget_infos = [
            {"sprite": (-560, 0), "text": "ここまでのシュート：１５本、枠内シュート：４本、ゴール期待値：２．１０"},
            {"sprite": (-560, 0), "text": "この試合のシュート：１９本、枠内シュート：５本、ゴール期待値：２．９７"},
            {"sprite": (0, -160), "text": "この試合のシュート：１０本、枠内シュート：４本、ゴール期待値：１．４６"},
        ]
        result = scraper.extract_match_xg_stats(widget_infos)
        assert result[(-560, 0)]["xg"] == "2.97"
        assert result[(0, -160)]["xg"] == "1.46"

    def test_falls_back_to_in_progress_when_no_full_time_widget(self):
        # Full Timeウィジェットが取得できなかった場合、途中経過の最後の値を採用する
        widget_infos = [
            {"sprite": (-560, 0), "text": "ここまでのシュート：７本、枠内シュート：１本、ゴール期待値：０．７９"},
            {"sprite": (-560, 0), "text": "ここまでのシュート：１３本、枠内シュート：２本、ゴール期待値：１．７８"},
        ]
        result = scraper.extract_match_xg_stats(widget_infos)
        assert result[(-560, 0)]["xg"] == "1.78"

    def test_ignores_widgets_without_sprite_or_unparseable_text(self):
        widget_infos = [
            {"sprite": None, "text": "この試合のシュート：１９本、枠内シュート：５本、ゴール期待値：２．９７"},
            {"sprite": (-560, 0), "text": "キックオフ"},
        ]
        assert scraper.extract_match_xg_stats(widget_infos) == {}

    def test_two_teams_resolve_independently_via_sprite_lookup(self):
        widget_infos = [
            {"sprite": (-560, 0), "text": "この試合のシュート：１９本、枠内シュート：５本、ゴール期待値：２．９７"},
            {"sprite": (0, -160), "text": "この試合のシュート：１０本、枠内シュート：４本、ゴール期待値：１．４６"},
        ]
        xg_by_sprite = scraper.extract_match_xg_stats(widget_infos)
        home_sprite, away_sprite = (0, -160), (-560, 0)
        assert xg_by_sprite[home_sprite]["xg"] == "1.46"
        assert xg_by_sprite[away_sprite]["xg"] == "2.97"


# ---------------------------------------------------------------------------
# count_pk_awards
# ---------------------------------------------------------------------------

class TestCountPkAwards:
    def test_counts_one_award_per_widget(self):
        widget_infos = [
            {"sprite": (-560, 0), "text": "Ｊクルークスのハンドリングのファウルにより、ＰＫを獲得する"},
        ]
        assert scraper.count_pk_awards(widget_infos) == {(-560, 0): 1}

    def test_no_awards_returns_empty_dict(self):
        assert scraper.count_pk_awards([]) == {}

    def test_multiple_awards_for_same_team_accumulate(self):
        widget_infos = [
            {"sprite": (-560, 0), "text": "ハンドリングのファウルにより、ＰＫを獲得する"},
            {"sprite": (-560, 0), "text": "ファウルにより、ＰＫを獲得する"},
        ]
        assert scraper.count_pk_awards(widget_infos) == {(-560, 0): 2}

    def test_awards_for_both_teams_tracked_independently(self):
        widget_infos = [
            {"sprite": (-560, 0), "text": "ＰＫを獲得する"},
            {"sprite": (0, -160), "text": "ＰＫを獲得する"},
        ]
        assert scraper.count_pk_awards(widget_infos) == {(-560, 0): 1, (0, -160): 1}

    def test_ignores_widgets_without_sprite(self):
        widget_infos = [{"sprite": None, "text": "ＰＫを獲得する"}]
        assert scraper.count_pk_awards(widget_infos) == {}
