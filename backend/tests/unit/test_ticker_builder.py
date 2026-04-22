"""Unit tests for TickerBuilder."""

import time
from unittest.mock import AsyncMock, MagicMock

import pytest
from pyinstrument import Profiler

from services.market.market_state import MarketState
from services.ticker_service.ticker_builder import TickerBuilder


@pytest.fixture
def mock_http_client() -> MagicMock:
    """Create a mock Kalshi HTTP client."""
    return MagicMock()


@pytest.fixture
def builder(mock_http_client: MagicMock) -> TickerBuilder:
    """Create a TickerBuilder with mocked dependencies."""
    builder = TickerBuilder(mock_http_client)
    # Pre-populate team directory cache to avoid HTTP calls
    builder.team_directory._cache = {
        "NBA:Denver Nuggets": {"c": "DEN", "t": 9999999999},
        "NBA:Los Angeles Lakers": {"c": "LAL", "t": 9999999999},
        "NFL:Kansas City Chiefs": {"c": "KC", "t": 9999999999},
        "NFL:San Francisco 49ers": {"c": "SF", "t": 9999999999},
        "NHL:Colorado Avalanche": {"c": "COL", "t": 9999999999},
        "NHL:Vegas Golden Knights": {"c": "VGK", "t": 9999999999},
    }
    # Pre-populate player directory cache
    builder.player_directory._cache = {
        "NBA:LeBron James": {"c": "LBJAMES", "t": 9999999999},
        "NBA:Nikola Jokic": {"c": "NJOKIC", "t": 9999999999},
        "NFL:Patrick Mahomes": {"c": "PMAHOMES", "t": 9999999999},
    }
    return builder


def make_market(
    sport: str = "NBA",
    market_type: str = "moneyline",
    labels: list[str] | None = None,
    line: float | None = None,
    player: str | None = None,
    home_team: str = "Denver Nuggets",
    away_team: str = "Los Angeles Lakers",
    commence_time: str = "2025-01-26T19:00:00Z",
) -> MarketState:
    """Create a MarketState for testing.

    Sets all fields directly on MarketState including market_type, line, player.
    """
    if labels is None:
        labels = ["Los Angeles Lakers", "Denver Nuggets"]

    # Build market_key for identification
    if player and line is not None:
        market_key = f"test123:{market_type}:{player}:{line}"
    elif line is not None:
        market_key = f"test123:{market_type}:{line}"
    else:
        market_key = f"test123:{market_type}"

    market = MarketState()
    market.sport = sport
    market.event_id = "test123"
    market.market_key = market_key
    market.labels = labels
    market.home_team = home_team
    market.away_team = away_team
    market.commence_time = commence_time

    # Set market classification fields directly
    market.market_type = market_type
    market.line = line
    market.player = player

    # Set up label-to-index mapping
    for i, label in enumerate(labels):
        if label:
            market._label_to_idx[label] = i

    return market


class TestMoneyline:
    """Tests for moneyline ticker construction.

    Each moneyline outcome has its own Kalshi binary market.
    YES on a moneyline ticker = that team wins.
    yes_side must map to the label whose team the ticker represents.
    """

    @pytest.mark.asyncio
    async def test_moneyline_home_team(self, builder: TickerBuilder) -> None:
        """Ticker for home team: YES = Denver wins → yes_side maps to Denver's label."""
        market = make_market(
            market_type="moneyline",
            labels=["Los Angeles Lakers", "Denver Nuggets"],
        )

        # label_index=1 → Denver Nuggets (home team)
        ticker, yes_side = await builder.build(market, label_index=1)

        assert ticker is not None
        assert "KXNBAGAME" in ticker
        assert ticker.endswith("-DEN")
        assert yes_side == 1  # YES → label_1 (Denver)

    @pytest.mark.asyncio
    async def test_moneyline_away_team(self, builder: TickerBuilder) -> None:
        """Ticker for away team: YES = Lakers wins → yes_side maps to Lakers' label."""
        market = make_market(
            market_type="moneyline",
            labels=["Los Angeles Lakers", "Denver Nuggets"],
        )

        # label_index=0 → Los Angeles Lakers (away team)
        ticker, yes_side = await builder.build(market, label_index=0)

        assert ticker is not None
        assert "KXNBAGAME" in ticker
        assert ticker.endswith("-LAL")
        assert yes_side == 0  # YES → label_0 (Lakers)

    @pytest.mark.asyncio
    async def test_moneyline_case_insensitive(self, builder: TickerBuilder) -> None:
        """Should match team names case-insensitively."""
        market = make_market(
            market_type="moneyline",
            labels=["los angeles lakers", "denver nuggets"],  # Lowercase
        )

        ticker, yes_side = await builder.build(market, label_index=0)

        assert ticker is not None
        assert ticker.endswith("-LAL")
        assert yes_side == 0


class TestTotal:
    """Tests for total (over/under) ticker construction.

    Kalshi YES on a total = Over.  yes_side must always map to the
    Over label, regardless of which label_index is passed.
    """

    @pytest.mark.asyncio
    async def test_total_over(self, builder: TickerBuilder) -> None:
        """Building from the Over label: YES → Over → label_0."""
        market = make_market(
            market_type="total",
            labels=["Over 225.5", "Under 225.5"],
            line=225.5,
        )

        ticker, yes_side = await builder.build(market, label_index=0)

        assert ticker is not None
        assert "KXNBATOTAL" in ticker
        assert "-225" in ticker
        assert yes_side == 0  # YES → Over → label_0

    @pytest.mark.asyncio
    async def test_total_under(self, builder: TickerBuilder) -> None:
        """Building from the Under label: YES still → Over → label_0."""
        market = make_market(
            market_type="total",
            labels=["Over 225.5", "Under 225.5"],
            line=225.5,
        )

        ticker, yes_side = await builder.build(market, label_index=1)

        assert ticker is not None
        assert "-225" in ticker
        assert yes_side == 0  # YES → Over → label_0 (not label_1!)

    @pytest.mark.asyncio
    async def test_total_missing_line_returns_none(
        self, builder: TickerBuilder
    ) -> None:
        """Should return None when line is missing."""
        market = make_market(
            market_type="total",
            labels=["Over", "Under"],
            line=None,
        )

        ticker, yes_side = await builder.build(market, label_index=0)

        assert ticker is None
        assert yes_side is None


class TestSpread:
    """Tests for spread ticker construction.

    Kalshi spread ticker = {BASE}-{FAVORITE_CODE}{LINE}.
    YES = favorite wins by LINE+ points.
    yes_side must map to the favorite team's label.

    Line is normalized to home perspective by the Bolt parser:
        line < 0 → home is favorite (giving points)
        line > 0 → away is favorite (giving points)
    """

    @pytest.mark.asyncio
    async def test_home_favorite_label_is_favorite(
        self, builder: TickerBuilder
    ) -> None:
        """Home (Denver) is favorite. Label = Denver -5.5.
        Ticker = DEN5, YES → Denver → label_0."""
        market = make_market(
            market_type="spread",
            labels=["Denver Nuggets -5.5", "Los Angeles Lakers +5.5"],
            line=-5.5,  # Negative → home (Denver) is favorite
        )

        ticker, yes_side = await builder.build(market, label_index=0)

        assert ticker is not None
        assert "KXNBASPREAD" in ticker
        assert "DEN5" in ticker
        assert yes_side == 0  # YES → Denver → label_0

    @pytest.mark.asyncio
    async def test_home_favorite_label_is_underdog(
        self, builder: TickerBuilder
    ) -> None:
        """Home (Denver) is favorite. Label = Lakers +5.5 (underdog).
        Ticker still = DEN5, YES → Denver → label_0."""
        market = make_market(
            market_type="spread",
            labels=["Denver Nuggets -5.5", "Los Angeles Lakers +5.5"],
            line=-5.5,
        )

        ticker, yes_side = await builder.build(market, label_index=1)

        assert ticker is not None
        assert "DEN5" in ticker
        assert yes_side == 0  # YES → Denver (favorite) → label_0

    @pytest.mark.asyncio
    async def test_away_favorite_label_is_favorite(
        self, builder: TickerBuilder
    ) -> None:
        """Away (Lakers) is favorite. Label = Lakers -5.5.
        Ticker = LAL5, YES → Lakers → label_0."""
        market = make_market(
            market_type="spread",
            labels=["Los Angeles Lakers -5.5", "Denver Nuggets +5.5"],
            line=5.5,  # Positive → away (Lakers) is favorite
        )

        ticker, yes_side = await builder.build(market, label_index=0)

        assert ticker is not None
        assert "KXNBASPREAD" in ticker
        assert "LAL5" in ticker
        assert yes_side == 0  # YES → Lakers → label_0

    @pytest.mark.asyncio
    async def test_away_favorite_label_is_underdog(
        self, builder: TickerBuilder
    ) -> None:
        """Away (Lakers) is favorite. Label = Denver +5.5 (underdog).
        Ticker = LAL5, YES → Lakers → label_0."""
        market = make_market(
            market_type="spread",
            labels=["Los Angeles Lakers -5.5", "Denver Nuggets +5.5"],
            line=5.5,
        )

        ticker, yes_side = await builder.build(market, label_index=1)

        assert ticker is not None
        assert "LAL5" in ticker
        assert yes_side == 0  # YES → Lakers (favorite) → label_0

    @pytest.mark.asyncio
    async def test_spread_whole_number_rejected(self, builder: TickerBuilder) -> None:
        """Should reject whole-number spreads (push not representable on Kalshi)."""
        market = make_market(
            market_type="spread",
            labels=["Denver Nuggets -5", "Los Angeles Lakers +5"],
            line=-5.0,
        )

        ticker, yes_side = await builder.build(market, label_index=0)

        assert ticker is None
        assert yes_side is None

    @pytest.mark.asyncio
    async def test_spread_missing_line_returns_none(
        self, builder: TickerBuilder
    ) -> None:
        """Should return None when line is missing."""
        market = make_market(
            market_type="spread",
            labels=["Lakers", "Nuggets"],
            line=None,
        )

        ticker, yes_side = await builder.build(market, label_index=0)

        assert ticker is None
        assert yes_side is None


class TestPlayerProp:
    """Tests for player prop ticker construction.

    Kalshi YES on a player prop = Over (player achieves N+ stat).
    yes_side must always map to the Over label.
    """

    @pytest.mark.asyncio
    async def test_player_points_over(self, builder: TickerBuilder) -> None:
        """Over label: YES → Over → label_0."""
        market = make_market(
            market_type="points",
            labels=["Over 25.5", "Under 25.5"],
            line=25.0,  # Kalshi uses whole numbers
            player="LeBron James",
        )

        ticker, yes_side = await builder.build(market, label_index=0)

        assert ticker is not None
        assert "KXNBAPTS" in ticker
        assert "LBJAMES" in ticker
        assert "-25" in ticker
        assert yes_side == 0  # YES → Over → label_0

    @pytest.mark.asyncio
    async def test_player_prop_under(self, builder: TickerBuilder) -> None:
        """Under label: YES still → Over → label_0."""
        market = make_market(
            market_type="points",
            labels=["Over 25.5", "Under 25.5"],
            line=25.0,
            player="LeBron James",
        )

        ticker, yes_side = await builder.build(market, label_index=1)

        assert ticker is not None
        assert yes_side == 0  # YES → Over → label_0 (not label_1!)

    @pytest.mark.asyncio
    async def test_player_prop_half_line(self, builder: TickerBuilder) -> None:
        """Half-line (25.5) should ceil to 26 on Kalshi."""
        market = make_market(
            market_type="points",
            labels=["Over 25.5", "Under 25.5"],
            line=25.5,
            player="LeBron James",
        )

        ticker, yes_side = await builder.build(market, label_index=0)

        assert ticker is not None
        assert "-26" in ticker  # 25.5 → ceil to 26
        assert yes_side == 0

    @pytest.mark.asyncio
    async def test_player_prop_missing_player_returns_none(
        self, builder: TickerBuilder
    ) -> None:
        """Should return None when player name is missing."""
        market = make_market(
            market_type="points",
            labels=["Over 25.5", "Under 25.5"],
            line=25.0,
            player=None,
        )

        ticker, yes_side = await builder.build(market, label_index=0)

        assert ticker is None
        assert yes_side is None

    @pytest.mark.asyncio
    async def test_player_prop_fractional_line_rejected(
        self, builder: TickerBuilder
    ) -> None:
        """Should reject non-half fractional lines (not representable on Kalshi)."""
        market = make_market(
            market_type="points",
            labels=["Over 25.3", "Under 25.3"],
            line=25.3,
            player="LeBron James",
        )

        ticker, yes_side = await builder.build(market, label_index=0)

        assert ticker is None
        assert yes_side is None


class TestUnsupportedMarkets:
    """Tests for unsupported market types."""

    @pytest.mark.asyncio
    async def test_unsupported_sport_returns_none(self, builder: TickerBuilder) -> None:
        """Should return None for unsupported sports."""
        market = make_market(
            sport="WNBA",  # Not in KALSHI_MARKET_MAP
            market_type="moneyline",
        )

        ticker, yes_side = await builder.build(market, label_index=0)

        assert ticker is None
        assert yes_side is None

    @pytest.mark.asyncio
    async def test_unsupported_market_type_returns_none(
        self, builder: TickerBuilder
    ) -> None:
        """Should return None for unsupported market types."""
        market = make_market(
            market_type="first_basket",  # Not supported
        )

        ticker, yes_side = await builder.build(market, label_index=0)

        assert ticker is None
        assert yes_side is None

    @pytest.mark.asyncio
    async def test_invalid_label_index_returns_none(
        self, builder: TickerBuilder
    ) -> None:
        """Should return None for invalid label index."""
        market = make_market(
            labels=["Lakers", "Nuggets"],  # Only 2 labels
        )

        ticker, yes_side = await builder.build(market, label_index=5)  # Out of range

        assert ticker is None
        assert yes_side is None

    @pytest.mark.asyncio
    async def test_empty_label_returns_none(self, builder: TickerBuilder) -> None:
        """Should return None when requested label is empty."""
        market = make_market(
            labels=["Lakers", ""],  # Empty second label
        )

        ticker, yes_side = await builder.build(market, label_index=1)

        assert ticker is None
        assert yes_side is None


class TestTickerFormat:
    """Tests for ticker format: date encoding and team order in the base."""

    @pytest.mark.asyncio
    async def test_ticker_date_format(self, builder: TickerBuilder) -> None:
        """Should include date in YYMMMDD format (Eastern time)."""
        market = make_market(commence_time="2025-01-26T19:00:00Z")

        ticker, _ = await builder.build(market, label_index=0)

        assert ticker is not None
        assert "25JAN26" in ticker

    @pytest.mark.asyncio
    async def test_ticker_team_order(self, builder: TickerBuilder) -> None:
        """Base ticker should be {PREFIX}-{DATE}{AWAY}{HOME}-{SUFFIX}."""
        market = make_market(
            home_team="Denver Nuggets",
            away_team="Los Angeles Lakers",
        )

        ticker, _ = await builder.build(market, label_index=0)

        assert ticker is not None
        base_part = ticker.split("-")[1]
        assert "LAL" in base_part
        assert base_part.index("LAL") < base_part.index("DEN")


class TestEdgeCases:
    """Tests for edge cases: missing data, unknown teams, empty market_type."""

    @pytest.mark.asyncio
    async def test_missing_team_codes_returns_none(
        self, mock_http_client: MagicMock
    ) -> None:
        """Should return None when team codes can't be resolved."""
        builder = TickerBuilder(mock_http_client)
        builder.team_directory.fill_from_event = AsyncMock()

        market = make_market(
            home_team="Unknown Team",
            away_team="Another Unknown Team",
        )

        ticker, yes_side = await builder.build(market, label_index=0)

        assert ticker is None
        assert yes_side is None

    @pytest.mark.asyncio
    async def test_missing_market_type_returns_none(
        self, builder: TickerBuilder
    ) -> None:
        """Should return None when market_type is empty."""
        market = make_market(market_type="moneyline")
        market.market_type = ""

        ticker, yes_side = await builder.build(market, label_index=0)

        assert ticker is None
        assert yes_side is None


# =============================================================================
# Profiling
# =============================================================================

NBA_TEAMS = [
    "Atlanta Hawks",
    "Boston Celtics",
    "Brooklyn Nets",
    "Charlotte Hornets",
    "Chicago Bulls",
    "Cleveland Cavaliers",
    "Dallas Mavericks",
    "Denver Nuggets",
    "Detroit Pistons",
    "Golden State Warriors",
    "Houston Rockets",
    "Indiana Pacers",
    "LA Clippers",
    "Los Angeles Lakers",
    "Memphis Grizzlies",
    "Miami Heat",
    "Milwaukee Bucks",
    "Minnesota Timberwolves",
    "New Orleans Pelicans",
    "New York Knicks",
    "Oklahoma City Thunder",
    "Orlando Magic",
    "Philadelphia 76ers",
    "Phoenix Suns",
    "Portland Trail Blazers",
    "Sacramento Kings",
    "San Antonio Spurs",
    "Toronto Raptors",
    "Utah Jazz",
    "Washington Wizards",
]


class TestProfile:
    """Pyinstrument profiling for TickerBuilder.build()."""

    @pytest.mark.asyncio
    async def test_warm_cache_profile(self, builder: TickerBuilder) -> None:
        """Profile build() with warm caches across market types."""
        markets = [
            make_market(market_type="moneyline"),
            make_market(
                market_type="total", labels=["Over 225.5", "Under 225.5"], line=225.5
            ),
            make_market(
                market_type="spread",
                labels=["Denver Nuggets -5.5", "Los Angeles Lakers +5.5"],
                line=-5.5,
            ),
            make_market(
                market_type="points",
                labels=["Over 25.5", "Under 25.5"],
                line=25.0,
                player="LeBron James",
            ),
        ]

        profiler = Profiler(async_mode="enabled")
        profiler.start()
        for _ in range(1000):
            for m in markets:
                await builder.build(m, label_index=0)
        profiler.stop()

        print("\n\n=== WARM CACHE PROFILE (4 types × 1000 iters) ===")
        print(profiler.output_text(show_all=True))

    @pytest.mark.asyncio
    async def test_cold_cache_profile(self) -> None:
        """Profile build() with cache misses triggering mocked discovery."""
        http = MagicMock()
        b = TickerBuilder(http)

        # Mock discovery to populate cache on call (simulates API response)
        async def fake_fill_team(sport, event):
            b.team_directory._cache[f"{sport}:{event['home_team']}"] = {
                "c": "DEN",
                "t": 9999999999,
            }
            b.team_directory._cache[f"{sport}:{event['away_team']}"] = {
                "c": "LAL",
                "t": 9999999999,
            }

        async def fake_fill_series(sport, _event, player, _series):
            b.player_directory._cache[f"{sport}:{player}"] = {
                "c": "LBJAMES",
                "t": 9999999999,
            }

        b.team_directory.fill_from_event = AsyncMock(side_effect=fake_fill_team)
        b.player_directory.fill_for_series = AsyncMock(side_effect=fake_fill_series)

        markets = [
            make_market(market_type="moneyline"),
            make_market(
                market_type="points",
                labels=["Over 25.5", "Under 25.5"],
                line=25.0,
                player="LeBron James",
            ),
        ]

        profiler = Profiler(async_mode="enabled")
        profiler.start()
        for _ in range(200):
            b.team_directory._cache.clear()
            b.player_directory._cache.clear()
            for m in markets:
                await b.build(m, label_index=0)
        profiler.stop()

        print("\n\n=== COLD CACHE PROFILE (2 types × 200 iters) ===")
        print(profiler.output_text(show_all=True))

    @pytest.mark.asyncio
    async def test_fuzzy_match_profile(self) -> None:
        """Profile team code lookup when fuzzy matching is required."""
        http = MagicMock()
        b = TickerBuilder(http)

        # Populate cache with many teams to stress fuzzy matching
        for i, team in enumerate(NBA_TEAMS):
            b.team_directory._cache[f"NBA:{team}"] = {"c": f"T{i:02d}", "t": 9999999999}
        # Duplicate across sports to inflate cache size
        for sport in (
            "NFL",
            "NHL",
            "NCAAB",
            "NCAAF",
            "MLB",
            "MLS",
            "WNBA",
            "CFL",
            "XFL",
            "AAF",
            "UFL",
            "PLL",
            "NLL",
            "USFL",
            "EPL",
            "LIGA",
            "BUND",
        ):
            for i, team in enumerate(NBA_TEAMS):
                b.team_directory._cache[f"{sport}:{team} {sport}"] = {
                    "c": f"X{i:02d}",
                    "t": 9999999999,
                }

        profiler = Profiler(async_mode="enabled")
        profiler.start()
        for _ in range(500):
            # Slightly misspelled name forces fuzzy path
            b.team_directory.get_code("NBA", "Los Angeles Laker")
        profiler.stop()

        print("\n\n=== FUZZY MATCH PROFILE (500 lookups, ~500 cache entries) ===")
        print(profiler.output_text(show_all=True))

    @pytest.mark.asyncio
    async def test_batch_throughput(self, builder: TickerBuilder) -> None:
        """Profile a realistic batch of 500 mixed markets."""
        templates = [
            {"market_type": "moneyline"},
            {
                "market_type": "total",
                "labels": ["Over 225.5", "Under 225.5"],
                "line": 225.5,
            },
            {
                "market_type": "spread",
                "labels": ["Los Angeles Lakers -5.5", "Denver Nuggets +5.5"],
                "line": -5.5,
            },
            {
                "market_type": "points",
                "labels": ["Over 25.5", "Under 25.5"],
                "line": 25.0,
                "player": "LeBron James",
            },
            {"market_type": "first_basket"},  # Unsupported — tests early-exit path
        ]
        batch = [make_market(**templates[i % len(templates)]) for i in range(500)]

        profiler = Profiler(async_mode="enabled")
        t0 = time.perf_counter()
        profiler.start()
        for m in batch:
            await builder.build(m, label_index=0)
        profiler.stop()
        elapsed = time.perf_counter() - t0

        print(
            f"\n\n=== BATCH THROUGHPUT: 500 markets in {elapsed * 1000:.1f}ms ({500 / elapsed:.0f} markets/sec) ==="
        )
        print(profiler.output_text(show_all=True))
