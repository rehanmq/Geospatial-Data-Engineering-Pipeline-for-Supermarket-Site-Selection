-- Fixed anchors make scores stable when an unrelated candidate is added.
CREATE TABLE IF NOT EXISTS gold.sites (
  h3_id text PRIMARY KEY, population float8 NOT NULL, income float8, hh_size float8,
  competitor_m float8 NOT NULL, walmart_m float8 NOT NULL, road_m float8 NOT NULL,
  competitor text NOT NULL, walmart text NOT NULL,
  demand_pts float8 NOT NULL, income_pts float8 NOT NULL, gap_pts float8 NOT NULL,
  separation_pts float8 NOT NULL, access_pts float8 NOT NULL,
  score float8 NOT NULL CHECK (score BETWEEN 0 AND 100)
);
DELETE FROM gold.sites;
WITH points AS (
  SELECT f.*,
    35 * least(1.0, population/250000.0) AS demand_pts,
    CASE WHEN income IS NULL THEN 5.0
         ELSE 10 * greatest(0.0,least(1.0,(income-30000.0)/90000.0)) END AS income_pts,
    20 * least(1.0, competitor_m/5000.0) AS gap_pts,
    20 * least(1.0, walmart_m/9000.0) AS separation_pts,
    15 * greatest(0.0,1.0-road_m/2500.0) AS access_pts
  FROM features f
)
INSERT INTO gold.sites
SELECT p.*, demand_pts+income_pts+gap_pts+separation_pts+access_pts FROM points p;
CREATE INDEX IF NOT EXISTS sites_rank ON gold.sites (score DESC,h3_id);
CREATE OR REPLACE VIEW gold.top10 AS
SELECT row_number() OVER (ORDER BY score DESC,h3_id) AS rank, s.*
FROM gold.sites s ORDER BY score DESC,h3_id LIMIT 10;
