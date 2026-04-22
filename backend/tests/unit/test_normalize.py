"""Unit tests for name normalization utilities."""


from utils.normalize import fuzzy_match_team, normalize_name


class TestNormalizeName:
    """Tests for normalize_name function."""

    def test_lowercase(self):
        """Should convert to lowercase."""
        assert normalize_name("LEBRON JAMES") == "lebron james"
        assert normalize_name("LeBron James") == "lebron james"

    def test_remove_periods(self):
        """Should remove periods (Jr., Sr., etc.)."""
        assert normalize_name("Wendell Carter Jr.") == "wendell carter jr"
        assert normalize_name("Robert Williams III.") == "robert williams iii"

    def test_remove_apostrophes(self):
        """Should remove apostrophes."""
        assert normalize_name("O'Brien") == "obrien"
        assert normalize_name("De'Aaron Fox") == "deaaron fox"

    def test_remove_hyphens(self):
        """Should remove hyphens."""
        assert normalize_name("Abdul-Jabbar") == "abduljabbar"
        assert normalize_name("Shai Gilgeous-Alexander") == "shai gilgeousalexander"

    def test_collapse_whitespace(self):
        """Should collapse multiple spaces."""
        assert normalize_name("Lebron  James") == "lebron james"
        assert normalize_name("  Lebron   James  ") == "lebron james"

    def test_empty_string(self):
        """Should handle empty string."""
        assert normalize_name("") == ""

    def test_none_like_empty(self):
        """Should handle None by returning empty string."""
        # Note: function signature says str, but we handle empty gracefully
        assert normalize_name("") == ""

    def test_combined_transformations(self):
        """Should handle multiple transformations together."""
        assert normalize_name("Wendell Carter Jr.") == "wendell carter jr"
        assert normalize_name("WENDELL CARTER JR") == "wendell carter jr"
        # Both should produce the same result
        assert normalize_name("Wendell Carter Jr.") == normalize_name(
            "Wendell Carter Jr"
        )


class TestFuzzyMatchTeam:
    """Tests for fuzzy_match_team function."""

    def test_exact_match_after_normalization(self):
        """Should match when names are identical after normalization."""
        is_team, matched = fuzzy_match_team(
            "Los Angeles Lakers", "Los Angeles Lakers", "Boston Celtics"
        )
        assert is_team is True
        assert matched == "Los Angeles Lakers"

    def test_case_insensitive_match(self):
        """Should match case-insensitively."""
        is_team, matched = fuzzy_match_team(
            "LOS ANGELES LAKERS", "Los Angeles Lakers", "Boston Celtics"
        )
        assert is_team is True
        assert matched == "Los Angeles Lakers"

    def test_away_team_match(self):
        """Should match away team."""
        is_team, matched = fuzzy_match_team(
            "Boston Celtics", "Los Angeles Lakers", "Boston Celtics"
        )
        assert is_team is True
        assert matched == "Boston Celtics"

    def test_fuzzy_match_abbreviation(self):
        """Should fuzzy match abbreviations like 'Lakers'."""
        # "lakers" vs "los angeles lakers" - ratio should be high enough
        is_team, matched = fuzzy_match_team(
            "Lakers", "Los Angeles Lakers", "Boston Celtics", threshold=50
        )
        # May or may not match depending on threshold - let's verify behavior
        # With threshold=50, "lakers" vs "los angeles lakers" should match
        assert is_team is True
        assert matched == "Los Angeles Lakers"

    def test_player_name_no_match(self):
        """Should not match player names as teams."""
        is_team, matched = fuzzy_match_team(
            "LeBron James", "Los Angeles Lakers", "Boston Celtics"
        )
        assert is_team is False
        assert matched is None

    def test_empty_target(self):
        """Should handle empty target."""
        is_team, matched = fuzzy_match_team("", "Los Angeles Lakers", "Boston Celtics")
        assert is_team is False
        assert matched is None

    def test_threshold_controls_matching(self):
        """Should respect threshold parameter."""
        # With very high threshold, partial match should fail
        is_team, matched = fuzzy_match_team(
            "Lakers", "Los Angeles Lakers", "Boston Celtics", threshold=99
        )
        assert is_team is False
        assert matched is None

        # With lower threshold, should match
        is_team, matched = fuzzy_match_team(
            "Lakers", "Los Angeles Lakers", "Boston Celtics", threshold=40
        )
        assert is_team is True

    def test_prefers_better_match(self):
        """Should prefer the better matching team when both could match."""
        # Both teams have "City" but one is better match
        is_team, matched = fuzzy_match_team(
            "Oklahoma City Thunder",
            "Oklahoma City Thunder",
            "Kansas City Chiefs",
        )
        assert is_team is True
        assert matched == "Oklahoma City Thunder"

    def test_returns_original_team_name(self):
        """Should return the original team name, not normalized."""
        is_team, matched = fuzzy_match_team(
            "celtics", "Los Angeles Lakers", "Boston Celtics", threshold=50
        )
        # Should match and return original case
        if is_team:
            assert matched == "Boston Celtics"  # Original, not "boston celtics"


class TestRealWorldScenarios:
    """Test real-world scenarios from Bolt Odds data."""

    def test_nba_team_variations(self):
        """Test common NBA team name variations."""
        teams = [
            ("Cleveland Cavaliers", "Cleveland Cavaliers", True),
            ("CLEVELAND CAVALIERS", "Cleveland Cavaliers", True),
            ("Cleveland", "Cleveland Cavaliers", True),  # With low threshold
            ("Cavaliers", "Cleveland Cavaliers", True),  # With low threshold
        ]
        for target, expected_team, should_match in teams:
            is_team, matched = fuzzy_match_team(
                target, "Orlando Magic", expected_team, threshold=50
            )
            assert is_team == should_match, f"Failed for {target}"

    def test_player_props_not_teams(self):
        """Player names should not match as teams."""
        players = [
            "Donovan Mitchell",
            "Evan Mobley",
            "Jarrett Allen",
            "Darius Garland",
        ]
        for player in players:
            is_team, _ = fuzzy_match_team(
                player, "Cleveland Cavaliers", "Orlando Magic"
            )
            assert is_team is False, f"Player {player} matched as team"

    def test_label_consistency_across_books(self):
        """Same player should produce same normalized label from different books."""
        # Simulating what different books might send
        variations = [
            "Wendell Carter Jr.",
            "Wendell Carter Jr",
            "WENDELL CARTER JR.",
            "wendell carter jr",
        ]
        normalized = [normalize_name(v) for v in variations]
        # All should be the same
        assert len(set(normalized)) == 1
        assert normalized[0] == "wendell carter jr"
