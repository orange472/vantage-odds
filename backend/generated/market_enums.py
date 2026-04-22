# This file is auto-generated from shared/market_data.json.
# Do not edit by hand.
from enum import Enum


class SportKey(str, Enum):
    NFL = 'NFL'
    NBA = 'NBA'
    NHL = 'NHL'
    NCAAF = 'NCAAF'
    NCAAB = 'NCAAB'
    MLB = 'MLB'


class MainMarket(str, Enum):
    MONEYLINE = 'moneyline'
    SPREAD = 'spread'
    TOTAL = 'total'
    TEAM_TOTAL = 'team_total'


class PropMarket(str, Enum):
    POINTS = 'points'
    ASSISTS = 'assists'
    REBOUNDS = 'rebounds'
    THREES = 'threes'
    BLOCKS = 'blocks'
    STEALS = 'steals'
    TURNOVERS = 'turnovers'
    POINTS_REBOUNDS_ASSISTS = 'points_+_assists_+_rebounds'
    POINTS_REBOUNDS = 'points_+_rebounds'
    POINTS_ASSISTS = 'points_+_assists'
    REBOUNDS_ASSISTS = 'assists_+_rebounds'
    FIELD_GOALS = 'field_goals'
    FIELD_GOALS_ATTEMPTED = 'field_goals_attempted'
    FREE_THROWS = 'free_throws'
    FREE_THROWS_ATTEMPTED = 'free_throws_attempted'
    FOULS = 'fouls'
    STEALS_BLOCKS = 'steals_+_blocks'
    THREES_ATTEMPTED = 'threes_attempted'
    DOUBLE_DOUBLE = 'double-doubles'
    TRIPLE_DOUBLE = 'triple-doubles'
    PASSING_YARDS = 'passing_yards'
    PASSING_ATTEMPTS = 'passing_attempts'
    PASSING_COMPLETIONS = 'passing_completions'
    PASSING_TOUCHDOWNS = 'passing_touchdowns'
    INTERCEPTIONS = 'interceptions'
    RUSHING_YARDS = 'rushing_yards'
    RUSHING_ATTEMPTS = 'rushing_attempts'
    RUSHING_TOUCHDOWNS = 'rushing_touchdowns'
    RECEIVING_YARDS = 'receiving_yards'
    RECEPTIONS = 'receptions'
    RECEIVING_TOUCHDOWNS = 'receiving_touchdowns'
    ANYTIME_TOUCHDOWN = 'anytime_touchdown'
    GOALS = 'goals'
    SHOTS_ON_GOAL = 'shots_on_goal'
    POWER_PLAY_POINTS = 'power_play_points'
    BLOCKED_SHOTS = 'blocked_shots'
    GOALIE_SAVES = 'goalie_saves'
    HOME_RUNS = 'home_runs'
    HITS = 'hits'
    TOTAL_BASES = 'total_bases'
    RBIS = 'rbis'
    RUNS_SCORED = 'runs_scored'
    STOLEN_BASES = 'stolen_bases'
    BATTER_STRIKEOUTS = 'batter_strikeouts'
    BATTER_WALKS = 'batter_walks'
    PITCHER_STRIKEOUTS = 'pitcher_strikeouts'
    PITCHER_WIN = 'pitcher_win'
    HITS_ALLOWED = 'hits_allowed'
    PITCHER_WALKS = 'pitcher_walks'
    EARNED_RUNS = 'earned_runs'
    OUTS = 'outs'


MARKET_LABELS: dict[str, str] = {
    'moneyline': 'Moneyline',
    'spread': 'Spread',
    'total': 'Total',
    'team_total': 'Team Total',
    'points': 'Points',
    'assists': 'Assists',
    'rebounds': 'Rebounds',
    'threes': 'Threes',
    'blocks': 'Blocks',
    'steals': 'Steals',
    'turnovers': 'Turnovers',
    'points_+_assists_+_rebounds': 'PRA',
    'points_+_rebounds': 'Pts+Reb',
    'points_+_assists': 'Pts+Ast',
    'assists_+_rebounds': 'Reb+Ast',
    'field_goals': 'FGM',
    'field_goals_attempted': 'FGA',
    'free_throws': 'FTM',
    'free_throws_attempted': 'FTA',
    'fouls': 'Fouls',
    'steals_+_blocks': 'Stl+Blk',
    'threes_attempted': '3PA',
    'double-doubles': 'Double Dbl',
    'triple-doubles': 'Triple Dbl',
    'passing_yards': 'Pass Yds',
    'passing_attempts': 'Pass Att',
    'passing_completions': 'Pass Cmp',
    'passing_touchdowns': 'Pass TDs',
    'interceptions': 'Pass Int',
    'rushing_yards': 'Rush Yds',
    'rushing_attempts': 'Rush Att',
    'rushing_touchdowns': 'Rush TDs',
    'receiving_yards': 'Rec Yds',
    'receptions': 'Receptions',
    'receiving_touchdowns': 'Rec TDs',
    'anytime_touchdown': 'Anytime TD',
    'goals': 'Goals',
    'shots_on_goal': 'SOG',
    'power_play_points': 'PPP',
    'blocked_shots': 'Blocked Shots',
    'goalie_saves': 'Saves',
    'home_runs': 'Home Runs',
    'hits': 'Hits',
    'total_bases': 'Total Bases',
    'rbis': 'RBIs',
    'runs_scored': 'Runs',
    'stolen_bases': 'Stolen Bases',
    'batter_strikeouts': 'Batter K',
    'batter_walks': 'Batter BB',
    'pitcher_strikeouts': 'Pitcher K',
    'pitcher_win': 'Win',
    'hits_allowed': 'Hits Allowed',
    'pitcher_walks': 'Pitcher BB',
    'earned_runs': 'Earned Runs',
    'outs': 'Outs',
}


PERIOD_LABELS: dict[str, str] = {
    '1h': '1st Half',
    '2h': '2nd Half',
    '1q': '1st Qtr',
    '2q': '2nd Qtr',
    '3q': '3rd Qtr',
    '4q': '4th Qtr',
}


BOOK_LABELS: dict[str, str] = {
    '888': '888sport',
    'ballybet': 'Bally Bet',
    'bet99': 'Bet99',
    'betmgm': 'BetMGM',
    'betonline': 'BetOnline',
    'betrivers': 'BetRivers',
    'bwin': 'bwin',
    'dk predictions': 'DK Predictions',
    'draftkings': 'DraftKings',
    'espnbet': 'ESPN BET',
    'fanduel': 'FanDuel',
    'hardrock': 'Hard Rock',
    'leovegas': 'LeoVegas',
    'neobet': 'NeoBet',
    'northstar': 'NorthStar',
    'partysports': 'PartySports',
    'pinnacle': 'Pinnacle',
    'playfallsview': 'PlayFallsview',
    'playnow': 'PlayNow',
    'pokerstars': 'PokerStars',
    'ps3838': 'PS3838',
    'sportsinteraction': 'Sports Interaction',
    'thescore': 'theScore',
    'kalshi': 'Kalshi',
    'miseojeu': 'Mise-o-jeu',
}


SPORT_PROPS_MAP: dict[SportKey, list[PropMarket]] = {
    SportKey.NFL: [
        PropMarket.PASSING_YARDS,
        PropMarket.PASSING_TOUCHDOWNS,
        PropMarket.PASSING_COMPLETIONS,
        PropMarket.PASSING_ATTEMPTS,
        PropMarket.INTERCEPTIONS,
        PropMarket.RUSHING_YARDS,
        PropMarket.RUSHING_ATTEMPTS,
        PropMarket.RUSHING_TOUCHDOWNS,
        PropMarket.RECEIVING_YARDS,
        PropMarket.RECEPTIONS,
        PropMarket.RECEIVING_TOUCHDOWNS,
        PropMarket.ANYTIME_TOUCHDOWN,
    ],
    SportKey.NCAAF: [
        PropMarket.PASSING_YARDS,
        PropMarket.PASSING_TOUCHDOWNS,
        PropMarket.RUSHING_YARDS,
        PropMarket.RUSHING_TOUCHDOWNS,
        PropMarket.RECEIVING_YARDS,
        PropMarket.RECEIVING_TOUCHDOWNS,
        PropMarket.ANYTIME_TOUCHDOWN,
    ],
    SportKey.NBA: [
        PropMarket.POINTS,
        PropMarket.REBOUNDS,
        PropMarket.ASSISTS,
        PropMarket.THREES,
        PropMarket.BLOCKS,
        PropMarket.STEALS,
        PropMarket.TURNOVERS,
        PropMarket.POINTS_REBOUNDS_ASSISTS,
        PropMarket.FIELD_GOALS,
        PropMarket.FIELD_GOALS_ATTEMPTED,
        PropMarket.FREE_THROWS,
        PropMarket.FREE_THROWS_ATTEMPTED,
        PropMarket.FOULS,
        PropMarket.STEALS_BLOCKS,
        PropMarket.THREES_ATTEMPTED,
        PropMarket.DOUBLE_DOUBLE,
        PropMarket.TRIPLE_DOUBLE,
    ],
    SportKey.NCAAB: [
        PropMarket.POINTS,
        PropMarket.REBOUNDS,
        PropMarket.ASSISTS,
        PropMarket.THREES,
        PropMarket.BLOCKS,
        PropMarket.STEALS,
    ],
    SportKey.NHL: [
        PropMarket.POINTS,
        PropMarket.GOALS,
        PropMarket.ASSISTS,
        PropMarket.SHOTS_ON_GOAL,
        PropMarket.GOALIE_SAVES,
    ],
    SportKey.MLB: [
        PropMarket.HOME_RUNS,
        PropMarket.HITS,
        PropMarket.TOTAL_BASES,
        PropMarket.RBIS,
        PropMarket.PITCHER_STRIKEOUTS,
        PropMarket.HITS_ALLOWED,
        PropMarket.OUTS,
    ],
}


__all__ = [
    "SportKey",
    "MainMarket",
    "PropMarket",
    "MARKET_LABELS",
    "PERIOD_LABELS",
    "BOOK_LABELS",
    "SPORT_PROPS_MAP",
]
