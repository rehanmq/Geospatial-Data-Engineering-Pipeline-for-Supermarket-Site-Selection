DO $$
BEGIN
  IF (SELECT count(*) FROM gold.sites) < 10 OR
     (SELECT count(*) FROM gold.sites) <> (SELECT count(*) FROM gold.screen WHERE reason IS NULL)
  THEN RAISE EXCEPTION 'Too few eligible sites or missing input coverage'; END IF;

  IF EXISTS (SELECT FROM gold.sites JOIN gold.screen USING (h3_id)
             WHERE reason IS NOT NULL OR least(competitor_m,walmart_m) <= (SELECT store_buffer FROM settings)
                OR population < 0 OR road_m < 0
                OR abs(score-demand_pts-income_pts-gap_pts-separation_pts-access_pts)>0.00001)
  THEN RAISE EXCEPTION 'Eligibility, distance or MCDA invariant failed'; END IF;

  IF EXISTS (SELECT FROM silver.grid g WHERE NOT EXISTS
    (SELECT FROM silver.boundary b WHERE ST_Covers(b.geom, ST_SetSRID(ST_Point(g.lon,g.lat),4326))))
  THEN RAISE EXCEPTION 'Candidate center outside the study boundary'; END IF;

  IF NOT EXISTS (SELECT FROM gold.sites WHERE income IS NOT NULL AND population > 0)
  THEN RAISE EXCEPTION 'Missing demand estimates'; END IF;
END $$;
