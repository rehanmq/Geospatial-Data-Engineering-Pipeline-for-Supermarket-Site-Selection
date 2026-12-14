"""PostGIS writer and small read API, isolated from the dashboard."""

import pandas as pd
import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.config import ROOT, RADIUS, STORE_BUFFER, LAYERS

FIELDS = {
    "boundary": [], "grid": ["h3_id", "lat", "lon"],
    "tracts": ["geoid", "population", "income", "hh_size", "households", "density"],
    "stores": ["name", "walmart"], "roads": [], "masks": ["kind"],
}


def connect(cfg):
    return psycopg.connect(cfg["dsn"], connect_timeout=12, row_factory=dict_row)


def initialized(cfg):
    with connect(cfg) as db:
        if db.execute("SELECT to_regclass('gold.run') AS t").fetchone()["t"] is None:
            return False
        return db.execute("SELECT 1 FROM gold.run").fetchone() is not None


def execute_file(db, name):
    db.execute((ROOT / "sql" / name).read_text())


def publish(cfg, snapshot):
    manifest = snapshot.manifest()
    with connect(cfg) as db:
        # Hold one writer lock. Any failed copy, model or assertion rolls back the refresh.
        db.execute("SELECT pg_advisory_xact_lock(48202407)")
        execute_file(db, "01_silver.sql")
        for layer in LAYERS:
            frame = snapshot.read(layer, manifest)
            fields = FIELDS[layer]
            query = sql.SQL("COPY silver.{} ({}) FROM STDIN").format(
                sql.Identifier(layer), sql.SQL(",").join(map(sql.Identifier, fields+["geom"])))
            with db.cursor() as cur, cur.copy(query) as stream:
                for row in frame[fields+["geometry"]].itertuples(index=False, name=None):
                    values = [None if pd.isna(v) else v for v in row[:-1]]
                    stream.write_row([*values, "SRID=4326;" + row[-1].wkt])
            del frame
        db.execute("CREATE TEMP TABLE settings(radius float8, store_buffer float8) ON COMMIT DROP")
        db.execute("INSERT INTO settings VALUES (%s,%s)", (RADIUS, STORE_BUFFER))
        for name in ("02_features.sql", "03_scores.sql", "04_checks.sql"):
            print(name)
            execute_file(db, name)
        db.execute("DELETE FROM gold.run")
        db.execute("INSERT INTO gold.run (manifest) VALUES (%s)", (Jsonb(manifest),))
        count = db.execute("SELECT count(*) AS n FROM gold.sites").fetchone()["n"]
    print(f"Published {count:,} eligible cells. Reload the dashboard.")


def read_dashboard(cfg):
    with connect(cfg) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        meta = db.execute("SELECT manifest FROM gold.run").fetchone()["manifest"]
        sites = db.execute("""
            SELECT s.*, g.lon, g.lat, ST_AsGeoJSON(g.geom,6)::json->'coordinates' AS polygon
            FROM gold.sites s JOIN silver.grid g USING (h3_id)
            ORDER BY s.score DESC,s.h3_id
        """).fetchall()
        stores = db.execute("""
            SELECT name, walmart, ST_X(geom) AS lon, ST_Y(geom) AS lat FROM silver.stores
        """).fetchall()
        roads = db.execute("""
            SELECT ST_AsGeoJSON(ST_Simplify(r.geom,0.00025),5)::json->'coordinates' AS path
            FROM (SELECT (ST_Dump(geom)).geom FROM silver.roads) r
            CROSS JOIN silver.boundary b WHERE r.geom && b.geom
        """).fetchall()
        border = db.execute("""
            SELECT ST_AsGeoJSON(ST_SimplifyPreserveTopology(geom,0.00025),6)::json AS outline
            FROM silver.boundary
        """).fetchone()["outline"]
        exclusions = db.execute("""
            SELECT reason, count(*) AS n FROM gold.screen WHERE reason IS NOT NULL GROUP BY reason
        """).fetchall()
    return meta, sites, stores, roads, border, exclusions
