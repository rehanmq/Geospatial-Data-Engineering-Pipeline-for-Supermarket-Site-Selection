-- PostgreSQL 16 with PostGIS pre-enabled. The writer owns just these schemas.
CREATE SCHEMA IF NOT EXISTS silver;
CREATE SCHEMA IF NOT EXISTS gold;
CREATE TABLE IF NOT EXISTS silver.boundary (geom geometry(Geometry,4326) NOT NULL);
CREATE TABLE IF NOT EXISTS silver.grid (
  h3_id text PRIMARY KEY, lat float8 NOT NULL, lon float8 NOT NULL,
  geom geometry(Polygon,4326) NOT NULL,
  center_m geometry(Point,32614) GENERATED ALWAYS AS
    (ST_Transform(ST_SetSRID(ST_MakePoint(lon,lat),4326),32614)) STORED,
  shape_m geometry(Polygon,32614) GENERATED ALWAYS AS (ST_Transform(geom,32614)) STORED
);
CREATE TABLE IF NOT EXISTS silver.tracts (
  geoid text PRIMARY KEY, population float8 NOT NULL CHECK (population >= 0),
  income float8, hh_size float8, households float8 NOT NULL CHECK (households >= 0),
  density float8, geom geometry(Geometry,4326) NOT NULL,
  shape_m geometry(Geometry,32614) GENERATED ALWAYS AS
    (ST_MakeValid(ST_Transform(geom,32614))) STORED
);
CREATE TABLE IF NOT EXISTS silver.stores (
  name text NOT NULL, walmart boolean NOT NULL, geom geometry(Point,4326) NOT NULL,
  shape_m geometry(Point,32614) GENERATED ALWAYS AS (ST_Transform(geom,32614)) STORED
);
CREATE TABLE IF NOT EXISTS silver.roads (
  geom geometry(Geometry,4326) NOT NULL,
  shape_m geometry(Geometry,32614) GENERATED ALWAYS AS (ST_Transform(geom,32614)) STORED
);
CREATE TABLE IF NOT EXISTS silver.masks (
  kind text NOT NULL CHECK (kind IN ('water','park')), geom geometry(Geometry,4326) NOT NULL,
  shape_m geometry(Geometry,32614) GENERATED ALWAYS AS
    (ST_MakeValid(ST_Transform(geom,32614))) STORED
);
CREATE INDEX IF NOT EXISTS grid_gix ON silver.grid USING gist (shape_m);
CREATE INDEX IF NOT EXISTS tracts_gix ON silver.tracts USING gist (shape_m);
CREATE INDEX IF NOT EXISTS walmart_gix ON silver.stores USING gist (shape_m) WHERE walmart;
CREATE INDEX IF NOT EXISTS rivals_gix ON silver.stores USING gist (shape_m) WHERE NOT walmart;
CREATE INDEX IF NOT EXISTS stores_gix ON silver.stores USING gist (shape_m);
CREATE INDEX IF NOT EXISTS roads_gix ON silver.roads USING gist (shape_m);
CREATE INDEX IF NOT EXISTS masks_gix ON silver.masks USING gist (shape_m);
CREATE TABLE IF NOT EXISTS gold.run (
  singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
  manifest jsonb NOT NULL, published timestamptz DEFAULT now()
);
-- DELETE preserves the previous committed snapshot for concurrent readers.
DELETE FROM silver.boundary;
DELETE FROM silver.grid;
DELETE FROM silver.tracts;
DELETE FROM silver.stores;
DELETE FROM silver.roads;
DELETE FROM silver.masks;
