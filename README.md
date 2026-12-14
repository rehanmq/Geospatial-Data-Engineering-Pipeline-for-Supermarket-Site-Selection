# Dallas supermarket site selection

**Which parts of Dallas combine strong nearby demand, limited competition and access to major roads?**

This geospatial pipeline ranks H3 cells for a large-format supermarket. The dashboard explains each score, shows existing stores and exports a top-ten shortlist. Analysts can change the weights and require a minimum distance between recommendations without rebuilding the warehouse.

**Python 3.12 · PostgreSQL 16 · PostGIS · GeoParquet · H3 · Streamlit · Pydeck**

> The first launch uses a synthetic 16 × 16 km window near downtown Dallas. Its store locations, roads, masks and demographics are fictional. The live pipeline uses the Dallas city boundary and public data. Both modes use the same warehouse, scoring SQL and dashboard.

## Run the demo

From the repository root with Docker Compose v2 installed, run

```bash
docker compose up --build -d --wait
```

Open [localhost:8501](http://localhost:8501). The first build downloads images and packages. After that, the demo uses local data, local database storage and an inline map background. No cloud account, API key or map token is needed.

**GitHub Codespaces** · Commit the contents of this folder at the repository root, including the hidden directories. Choose **Code → Codespaces → Create codespace**. The dev container starts both services and attaches the terminal to the Python service. Open port **8501** from **Ports**. Use the Python commands directly inside that terminal. No nested Docker daemon is needed.

**A one-minute walkthrough**

1. Select the highest-scoring hexagon. Compare its estimated five-mile population with its nearest competitor and Walmart distances.
2. Increase the road-access weight and choose **Apply weights**. Check the new leader's score breakdown.
3. Set minimum spacing to 3 km. Review how many distinct areas remain, then download the CSV with coordinates, weights and snapshot ID.

<img width="1440" height="932" alt="Screenshot 2026-12-14 at 6 36 28 AM" src="https://github.com/user-attachments/assets/784fe1b3-635a-4476-90f8-ea48c84dffc3" />

<br><br>

<img width="1440" height="932" alt="Screenshot 2026-12-14 at 6 36 17 AM" src="https://github.com/user-attachments/assets/5b305459-0cc3-49c1-a28f-fae506e90fd1" />

<br><br>

<img width="1440" height="932" alt="Screenshot 2026-12-14 at 6 36 33 AM" src="https://github.com/user-attachments/assets/c75878a0-fd39-4e4a-8403-c02149c46be4" />

<br><br>

## Local architecture

```mermaid
flowchart TD
  C["ACS + TIGER/Line"] --> I["Python ingestion"]
  O["OpenStreetMap via OSMnx"] --> I
  D["Synthetic demo"] --> B
  I --> B["Bronze · GeoParquet + manifest"]
  B --> S["Silver · PostGIS + GiST indexes"]
  S --> F["H3 screens and five-mile catchments"]
  F --> G["Gold · MCDA scores and top 10"]
  G --> U["Streamlit + Pydeck"]
  U --> X["Scenario CSV"]
```

| Engineering decision | Why it matters |
| --- | --- |
| Generate H3 cells in Python | No H3 database extension is required. |
| Store WGS84 and index projected geometry | Maps use longitude and latitude. Distance, buffers and intersections use meters in UTM zone 14N. |
| Fetch a 10 km margin around the city | Five-mile disks can cross municipal and county boundaries. Only centers inside Dallas qualify. |
| Use indexed nearest-neighbor joins | PostGIS finds the nearest road, rival and Walmart separately without building a full distance matrix. |
| Publish inside one transaction | A failed load or validation rolls back. Dashboard reads use a consistent snapshot. |
| Hash every GeoParquet layer | A snapshot can be checked and replayed without contacting source APIs. |

## Run with Dallas data

Request a [Census Data API key](https://api.census.gov/data/key_signup.html). Copy `.env.example` to `.env` if one does not already exist. Set `CENSUS_API_KEY` in that file or use a Codespaces secret. Keep credentials out of Git.

| Action | Laptop terminal | Codespaces terminal |
| --- | --- | --- |
| Publish live data | `docker compose exec app python -m src.pipeline live` | `python -m src.pipeline live` |
| Restore synthetic data | `docker compose exec app python -m src.pipeline demo` | `python -m src.pipeline demo` |
| Replay a saved snapshot | `docker compose exec app python -m src.pipeline replay SNAPSHOT_ID` | `python -m src.pipeline replay SNAPSHOT_ID` |
| Run tests against the stack | `docker compose exec -e TEST_STACK=1 app python -m unittest discover -s tests -v` | `TEST_STACK=1 python -m unittest discover -s tests -v` |

Refresh the dashboard after a successful publication. The current snapshot ID appears under **How to interpret this ranking**. Replay reads `data/bronze/SNAPSHOT_ID/manifest.json` and its six GeoParquet files. Each explicit run replaces only the active silver and gold data in this project's dedicated database. Restarting Compose preserves an initialized dataset.

Live ingestion requires network access. Public Overpass servers can throttle large queries. The loader splits the region into tiles, caches responses under `data/osm-cache` and removes duplicated OSM IDs. Retry a failed run to reuse cached tiles. For a fresh OSM pull, move that cache directory aside first. A failed run never automatically substitutes demo data.

### Inputs and data contracts

| Data | Fields or tags | Processing |
| --- | --- | --- |
| [2024 TIGER/Line](https://www.census.gov/geographies/mapping-files/2024/geo/tiger-line-file.html) | Texas places and tracts | Dallas place GEOID `4819000`. Select intersecting tracts and discover counties dynamically. |
| [2020–2024 ACS five-year](https://api.census.gov/data/2024/acs/acs5/groups.html) | Population `B01003_001E`, median household income `B19013_001E`, average household size `B25010_001E`, households `B11001_001E` | Join on tract GEOID. Density is residents per km² of TIGER land area. Negative sentinel estimates become null. Missing counts halt publication. |
| [OpenStreetMap](https://www.openstreetmap.org/copyright) stores | Supermarkets, hypermarkets and selected department or wholesale chains | Includes Walmart, Target, Costco, Kroger, Tom Thumb, H-E-B and others where tagged. Convert store footprints to representative points. |
| OpenStreetMap roads and masks | Motorway, trunk, primary and secondary roads. Water, wetlands, reservoirs, basins, parks and nature reserves | Keep linework for road distances and polygon features for exclusions. |
| [H3](https://h3geo.org/docs/api/regions/) | Resolution 8 by default, 7 for coarser analysis | Assign an H3 ID, center and polygon to each candidate. |

Live map data © OpenStreetMap contributors, available under the [Open Database License](https://www.openstreetmap.org/copyright). Review attribution and share-alike obligations before distributing derived databases. This independent portfolio project has no retailer affiliation.

## How the ranking works

1. **Screen the grid.** Reject any hexagon intersecting mapped park or water polygons. Reject centers within 1,000 m of any existing store. A cell touching a small park is excluded conservatively.
2. **Estimate demand.** Buffer each remaining center by 8,046.72 m. Multiply each tract's population and households by the fraction of its polygon inside the disk. Aggregate income and household size with the estimated household counts as weights. The income measure is a weighted average of tract medians. It cannot recover the true catchment median.
3. **Measure separation and access.** Use GiST-assisted `<->` nearest-neighbor searches and `ST_Distance` in EPSG:32614. A rival is any retained non-Walmart store. Distance to a Walmart approximates potential cannibalization.
4. **Score and rank.** Clamp each factor to 0–1 and add its weighted points. Equal totals break by H3 ID. The dashboard rescales custom weights to total 100. With spacing enabled, it greedily skips centers too close to a higher-ranked selection. This can produce fewer than ten results.

| Factor | Points | Normalized value before clamping |
| --- | ---: | --- |
| Population | 35 | Residents ÷ 250,000 |
| Income | 10 | (Income − $30,000) ÷ $90,000. Missing values receive half credit. |
| Competitor gap | 20 | Nearest rival meters ÷ 5,000 |
| Walmart separation | 20 | Nearest Walmart meters ÷ 9,000 |
| Road access | 15 | 1 − nearest major road meters ÷ 2,500 |

The weights and saturation thresholds are design assumptions. For example, 125,000 residents, $75,000 income, a rival 2.5 km away, a Walmart 4.5 km away and a road 1.25 km away yield **50/100**. Try zero income weight to assess how the purchasing-power assumption changes coverage.

**Decision limits** · Adjacent catchments overlap. Do not sum their populations. Area allocation assumes uniform population within tracts, including nonresidential land. ACS sampling uncertainty is not propagated. OpenStreetMap can omit or duplicate stores. Distances beyond the 10 km data margin can overstate separation, but both separation factors saturate within that margin. A nearby highway may have no usable entrance. Verify parcels, site acreage, zoning, flood risk, road access, drive times, competition and actual sales before underwriting a site.

## Inspect and validate

```bash
docker compose exec db psql -U retail -d retail -c \
  "SELECT rank, h3_id, round(score::numeric,2) AS points,
          round(population) AS residents, round(competitor_m) AS rival_m,
          round(walmart_m) AS own_m, round(road_m) AS road_m
   FROM gold.top10 ORDER BY rank;"
```

The dashboard initially uses this baseline ranking. Scenario changes only affect the browser session and CSV. Run `python -m unittest discover -s tests -v` for dependency-free ranking tests. The Compose tests also check raw distance agreement, exclusions, ACS cleanup, OSM classification, GeoParquet integrity and Streamlit execution. GitHub Actions builds the services, checks health and compares the top ten before and after replay. It uses synthetic data and requires no secrets.

For local diagnostics use `docker compose ps` and `docker compose logs --tail 100 app db`. Stop with `docker compose down` to retain the database. The development password is for the isolated local network. The database has no published port. Keep the forwarded dashboard port private.

## Future GCP deployment

```mermaid
flowchart TD
  T["Cloud Scheduler"] --> J["Cloud Run Job · ingestion"]
  K["Secret Manager"] --> J
  J --> B["GCS · versioned GeoParquet"]
  B --> P["Cloud Run Job · publish"]
  P --> S["Cloud SQL · PostgreSQL + PostGIS"]
  S --> A["Cloud Run · Streamlit"]
  K --> A
  K --> P
  B -.-> Q["Optional BigQuery GEOGRAPHY models"]
  Q -.-> R["BigQuery read adapter"]
  R -.-> A
```

**Migration plan** · The cloud diagram is a target design. No GCP resources are provisioned.

- **Storage** — `src/storage.py` uses fsspec. Build with `docker build --build-arg WITH_GCS=true -t retail-cloud .`, set `BRONZE_URI=gs://YOUR_BUCKET/retail/bronze` and grant a runtime service account access to that prefix. Keep the default `./data/bronze` locally.
- **PostGIS** — Enable [PostGIS in Cloud SQL](https://docs.cloud.google.com/sql/docs/postgres/extensions), configure connectivity and inject `DATABASE_URL` from Secret Manager. A nonempty URL disables automatic seeding. Use a dedicated writer for the pipeline and a read-only identity for the app. The current `live` command ingests and publishes together. Split those stages at the manifest boundary for separate jobs.
- **Serving** — The standalone app image listens on the injected [Cloud Run port](https://docs.cloud.google.com/run/docs/container-contract). Deploy it behind authentication. Bound service concurrency and instance count to database capacity.
- **BigQuery alternative** — Implement a separate reader and port the spatial SQL to [GoogleSQL GEOGRAPHY](https://docs.cloud.google.com/bigquery/docs/geospatial-intro). Replace PostgreSQL COPY, projected generated columns and GiST nearest-neighbor logic. Keep the H3 strings and compare distances, exclusion counts and rankings against a fixed PostGIS snapshot before switching.

## Repository map

```text
dallas-site-selection/
  .devcontainer/devcontainer.json
  .github/workflows/smoke.yml
  .streamlit/config.toml
  .dockerignore
  .env.example
  .gitignore
  Dockerfile
  Dockerfile.postgis
  docker-compose.yml
  requirements.txt
  README.md
  src/
    __init__.py
    config.py
    sources.py
    storage.py
    pipeline.py
    warehouse.py
    ranking.py
  sql/
    01_silver.sql
    02_features.sql
    03_scores.sql
    04_checks.sql
  app/dashboard.py
  tests/
    test_ranking.py
    test_stack.py
```

Runtime snapshots and caches live under `data/` and stay out of Git. For a coarser grid, set `H3_RESOLUTION=7` and publish a new demo or live snapshot. The default is 8. The app limits numeric library threads and Postgres parallelism. Live memory usage depends on OSM density and has not been benchmarked on Codespaces.
