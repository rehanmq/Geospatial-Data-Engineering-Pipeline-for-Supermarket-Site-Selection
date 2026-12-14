ANALYZE silver.tracts;
ANALYZE silver.stores;
ANALYZE silver.roads;
ANALYZE silver.masks;
ANALYZE silver.grid;

CREATE TABLE IF NOT EXISTS gold.screen (
  h3_id text PRIMARY KEY, reason text
);
DELETE FROM gold.screen;
INSERT INTO gold.screen
SELECT g.h3_id, CASE
  WHEN EXISTS (SELECT FROM silver.masks m WHERE ST_Intersects(m.shape_m,g.shape_m))
    THEN 'water or park'
  WHEN EXISTS (SELECT FROM silver.stores s, settings p
               WHERE ST_DWithin(s.shape_m,g.center_m,p.store_buffer))
    THEN 'store buffer'
  ELSE NULL END
FROM silver.grid g;

-- A physical temp table computes the 5-mile disk just once per eligible center.
CREATE TEMP TABLE disks ON COMMIT DROP AS
SELECT g.h3_id, g.center_m, ST_Buffer(g.center_m,p.radius,32) AS disk
FROM silver.grid g JOIN gold.screen e USING (h3_id) CROSS JOIN settings p
WHERE e.reason IS NULL;

ANALYZE disks;
CREATE TEMP TABLE features ON COMMIT DROP AS
WITH shares AS MATERIALIZED (
  SELECT d.h3_id, t.population, t.households, t.income, t.hh_size,
    CASE WHEN ST_CoveredBy(t.shape_m,d.disk) THEN 1.0
         ELSE ST_Area(ST_Intersection(t.shape_m,d.disk)) / NULLIF(ST_Area(t.shape_m),0)
    END AS fraction
  FROM disks d JOIN silver.tracts t ON ST_Intersects(t.shape_m,d.disk)
), demand AS (
  SELECT h3_id, sum(population*fraction) AS population,
    sum(income*households*fraction)
      / NULLIF(sum(households*fraction) FILTER (WHERE income IS NOT NULL),0) AS income,
    sum(hh_size*households*fraction)
      / NULLIF(sum(households*fraction) FILTER (WHERE hh_size IS NOT NULL),0) AS hh_size
  FROM shares GROUP BY h3_id
)
SELECT d.h3_id, a.population, a.income, a.hh_size,
       ST_Distance(d.center_m,c.shape_m) AS competitor_m,
       ST_Distance(d.center_m,w.shape_m) AS walmart_m,
       ST_Distance(d.center_m,r.shape_m) AS road_m,
       c.name AS competitor, w.name AS walmart
FROM disks d JOIN demand a USING (h3_id)
CROSS JOIN LATERAL (SELECT name, shape_m FROM silver.stores WHERE NOT walmart
                    ORDER BY shape_m <-> d.center_m LIMIT 1) c
CROSS JOIN LATERAL (SELECT name, shape_m FROM silver.stores WHERE walmart
                    ORDER BY shape_m <-> d.center_m LIMIT 1) w
CROSS JOIN LATERAL (SELECT shape_m FROM silver.roads ORDER BY shape_m <-> d.center_m LIMIT 1) r;
