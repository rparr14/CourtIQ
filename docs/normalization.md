# Step 2 learning guide

## Why one row per game?

The source records each team's perspective separately. One game becomes two rows: `AAA vs. BBB` and `BBB @ AAA`. A game table puts both perspectives together, giving later experiments one consistent outcome per matchup.

`normalize()` validates both records first, selects home and away rows using the matchup marker, and merges them by `GAME_ID`. A one-to-one merge rejects ambiguous pairs. It never assumes adjacent rows belong together. Sorting by date and ID gives deterministic output.

## `games` schema

| Column | DuckDB type | Meaning |
| --- | --- | --- |
| `game_id` | VARCHAR, primary key | Source ID including leading zeros |
| `season` | VARCHAR | `2021-22` |
| `game_date` | DATE | Calendar date from source, not tipoff time |
| `home_team_id` / `away_team_id` | BIGINT | Source team identifiers |
| `home_team_abbreviation` / `away_team_abbreviation` | VARCHAR | Source display labels |
| `home_score` / `away_score` | INTEGER | Final scores, including overtime |
| `home_win` | BOOLEAN | Whether home score exceeds away score |
| `winner_team_id` | BIGINT | Winning team's identifier |

Parquet stores the date as a normalized Pandas timestamp; the SQL table explicitly stores it as DATE. All fields are required. Scores and outcome fields are post-game targets, not same-game pre-game predictors. A calendar date cannot establish tipoff ordering; later feature logic must avoid using other same-date games without reliable timestamps.

## Why Parquet plus DuckDB?

Parquet is the reusable cleaned dataset. DuckDB is the persistent analytical database for SQL joins, filtering, and summaries. The importer reads back both stores and compares their values to the normalized DataFrame. `dataset_imports` preserves source hashes, transform version, creation time, and package version.

Database work uses a transaction: either the season's rows and metadata commit together, or database changes roll back. File writes are separate from that transaction; the cleaned manifest is written last and a successful exit indicates completion.

## Try SQL from Python

After creating the project's environment and installing dependencies, run its Python interactively from the project directory:

```python
import duckdb

with duckdb.connect("data/courtiq.duckdb", read_only=True) as con:
    rows = con.execute("""
        SELECT game_date, home_team_abbreviation, away_team_abbreviation,
               home_score, away_score, home_win
        FROM games
        ORDER BY game_date, game_id
        LIMIT 5
    """).fetchall()
    print(rows)
```

`SELECT` chooses columns, `FROM` chooses the table, `ORDER BY` makes result order explicit, and `LIMIT` keeps the example small. Read-only access prevents this inspection from modifying the database.

More examples: [inspect_games.sql](inspect_games.sql). DuckDB references: [Python connections](https://duckdb.org/docs/current/clients/python/dbapi) and [Pandas imports](https://duckdb.org/docs/current/guides/python/import_pandas).

## Verified result

The real 2021–22 dataset has 1,230 unique games and 30 teams with 82 appearances each. Reconstructing team rows from the SQL table matched all 2,460 raw records on game ID, team ID, score, date, and outcome. The complete offline suite has 25 passing tests. No prediction models or accuracy estimates have been produced.
