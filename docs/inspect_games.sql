-- Open data/courtiq.duckdb with DuckDB, then run these learning queries.
SELECT season, count(*) AS games, min(game_date) AS first_game,
       max(game_date) AS last_game
FROM games GROUP BY season;

SELECT game_date, home_team_abbreviation, away_team_abbreviation,
       home_score, away_score, home_win
FROM games ORDER BY game_date, game_id LIMIT 10;

-- UNION ALL stacks both sides to count each team's schedule appearances.
SELECT team_id, count(*) AS games_played
FROM (
    SELECT home_team_id AS team_id FROM games
    UNION ALL
    SELECT away_team_id AS team_id FROM games
) GROUP BY team_id ORDER BY team_id;
