"""Produce normalized Dallas layers on a common WGS84 interface."""
import math
import tempfile
from pathlib import Path

import geopandas as gpd
import h3
import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from shapely.geometry import LineString, Point, Polygon, box, mapping
from urllib3.util.retry import Retry

from src.config import DALLAS, HALO, UTM, WGS84, YEAR

ACS = {"B01003_001E": "population", "B19013_001E": "income",
       "B25010_001E": "hh_size", "B11001_001E": "households"}
WALMART = r"\bwal[ -]?mart\b"
CHAINS = WALMART + r"|\b(?:target|costco|sam'?s club|kroger|aldi|tom thumb|h-?e-?b|fiesta mart|winco|whole foods|sprouts|albertsons|central market)\b"


def frame(rows, crs=UTM):
    return gpd.GeoDataFrame(rows, geometry="geometry", crs=crs).to_crs(WGS84)


def hexagons(boundary, res):
    cells = sorted(h3.geo_to_cells(mapping(boundary), res))
    return frame([{"h3_id": cell, "lat": h3.cell_to_latlng(cell)[0],
                   "lon": h3.cell_to_latlng(cell)[1], "geometry": Polygon([(x, y) for y, x in h3.cell_to_boundary(cell)])}
                  for cell in cells], WGS84)


def demo(res):
    """Artificial 16 km study window in Dallas, with 10 km of surrounding inputs."""
    x0, y0 = gpd.GeoSeries([Point(-96.799, 32.785)], crs=WGS84).to_crs(UTM).iloc[0].coords[0]

    def xy(x, y):
        return x0 + 1000*x, y0 + 1000*y

    area = frame([{"geometry": box(*xy(-8, -8), *xy(8, 8))}])
    yield "boundary", area
    yield "grid", hexagons(area.geometry.iloc[0], res)
    tracts = []
    for i in range(-18, 18, 2):
        for j in range(-18, 18, 2):
            x, y = i + 1, j + 1
            pop = int(1450 + 9300*math.exp(-((x+2)**2 + (y-1)**2)/80)
                      + 3700*math.exp(-((x-6)**2 + (y+5)**2)/36))
            size = round(2.6 + 0.3*math.sin(x/3), 2)
            tracts.append(dict(geoid=f"D{len(tracts):04}", population=pop,
                               income=int(63000 + 1500*y + 9000*math.cos(x/5)),
                               hh_size=size, households=round(pop/size), density=pop/4,
                               geometry=box(*xy(i, j), *xy(i+2, j+2))))
    yield "tracts", frame(tracts)
    locations = [(-6, 4), (5, -6), (9, 6), (-4, -4), (1, 1), (6, 3), (-1, 7),
                 (1, -7), (-9, -2), (0, 11), (-12, -9), (12, -3)]
    yield "stores", frame([dict(name=f"Demo {'Walmart' if k < 3 else 'grocer'} {k+1}",
                                walmart=k < 3, geometry=Point(xy(x, y)))
                           for k, (x, y) in enumerate(locations)])
    roads = [((-14, i), (14, i+2)) for i in (-8, -4, 0, 4, 8)]
    roads += [((i, -14), (i-3, 14)) for i in (-6, -1, 4, 9)]
    roads += [((-10, -9), (10, 8)), ((10, -11), (-11, 10))]
    yield "roads", frame([dict(geometry=LineString([xy(*a), xy(*b)])) for a, b in roads])
    yield "masks", frame([dict(kind="water", geometry=Point(xy(4, 5)).buffer(1600)),
                          dict(kind="park", geometry=box(*xy(-5, -1), *xy(-3, 2))) ])


def tiger(session, folder, layer, **filters):
    filename = f"tl_{YEAR}_48_{layer}.zip"
    path = Path(folder) / filename
    url = f"https://www2.census.gov/geo/tiger/TIGER{YEAR}/{layer.upper()}/{filename}"
    with session.get(url, stream=True, timeout=(15, 180)) as response:
        response.raise_for_status()
        with path.open("wb") as out:
            for chunk in response.iter_content(1024 * 1024):
                out.write(chunk)
    return gpd.read_file(f"zip://{path}", engine="pyogrio", **filters).to_crs(WGS84)


def census(session, key, tracts):
    batches = []
    for county in sorted(tracts.COUNTYFP.unique()):
        params = {"get": ",".join(ACS), "for": "tract:*",
                  "in": f"state:48 county:{county}", "key": key}
        try:
            reply = session.get(f"https://api.census.gov/data/{YEAR}/acs/acs5",
                                params=params, timeout=(15, 90))
            reply.raise_for_status()
            header, *rows = reply.json()
            if not set(ACS).issubset(header):
                raise ValueError("Missing ACS fields")
        except (requests.RequestException, ValueError, TypeError):
            # Never print a request URL containing an API key.
            raise RuntimeError(f"ACS download failed for county {county}. Check key and network.") from None
        batch = pd.DataFrame(rows, columns=header).rename(columns=ACS)
        batch["geoid"] = batch.state + batch.county + batch.tract
        batches.append(batch)
    data = pd.concat(batches, ignore_index=True)
    result = tracts.rename(columns={"GEOID": "geoid"}).merge(
        data, on="geoid", how="left", validate="one_to_one")
    for col in ACS.values():
        vals = pd.to_numeric(result[col], errors="coerce")
        result[col] = vals.where(vals >= 0)
    if result[["population", "households"]].isna().any().any():
        raise ValueError("Missing ACS counts. Refusing to treat missing residents as zero.")
    result["density"] = result.population * 1e6 / result.ALAND.where(result.ALAND > 0)
    return result[["geoid", *ACS.values(), "density", "geometry"]]


def osm_layers(area, endpoint):
    """Bound peak Overpass response size and remove tiled duplicates by OSM ID."""
    import osmnx as ox
    from osmnx._errors import InsufficientResponseError
    ox.settings.use_cache = True
    ox.settings.cache_folder = Path("data/osm-cache")
    ox.settings.requests_timeout = 240
    if endpoint:
        ox.settings.overpass_url = endpoint
    # Shrink the polygon sent to Overpass, keeping the full halo in the query.
    region = area.convex_hull.buffer(0.001).simplify(0.00025)
    x1, y1, x2, y2 = region.bounds
    nx, ny = math.ceil((x2-x1)/0.21), math.ceil((y2-y1)/0.18)
    dx, dy = (x2-x1)/nx, (y2-y1)/ny
    tags = {"shop": ["supermarket", "department_store", "wholesale", "hypermarket"],
            "highway": ["motorway", "trunk", "primary", "secondary"],
            "natural": ["water", "wetland"], "waterway": ["riverbank"],
            "landuse": ["reservoir", "basin"], "leisure": ["park", "nature_reserve"]}
    parts = []
    for i in range(nx):
        for j in range(ny):
            tile = box(x1+i*dx, y1+j*dy, x1+(i+1)*dx, y1+(j+1)*dy).intersection(region)
            if tile.area < 1e-9:
                continue
            print(f"OSM tile {i*ny+j+1}/{nx*ny}")
            try:
                features = ox.features_from_polygon(tile, tags)
            except InsufficientResponseError as exc:
                if "No matching features" in str(exc):
                    continue
                raise
            parts.append(features.reindex(columns=[*tags, "name", "brand", "geometry"]))
    if not parts:
        raise ValueError("No OSM features returned")
    osm = gpd.GeoDataFrame(pd.concat(parts), geometry="geometry", crs=WGS84)
    osm = osm.loc[~osm.index.duplicated()].copy()
    osm = osm.loc[osm.intersects(area)].copy()
    names = osm["name"].fillna(osm["brand"]).fillna("Unnamed supermarket")
    labels = names + " " + osm["brand"].fillna("")
    is_chain = labels.str.contains(CHAINS, case=False, regex=True)
    shops = osm.shop.isin(["supermarket", "hypermarket"]) | (osm.shop.isin(tags["shop"]) & is_chain)
    stores = osm.loc[shops, ["geometry"]].copy()
    stores["name"] = names[shops]
    stores["walmart"] = labels[shops].str.contains(WALMART, case=False)
    stores.geometry = stores.geometry.representative_point()
    # Remove coincident copies while keeping nearby independent shops.
    stores = stores.drop_duplicates(subset=["name", "geometry"]).copy()
    if stores.walmart.nunique() != 2:
        raise ValueError("Need both Walmart and non-Walmart stores. Verify OSM coverage.")
    yield "stores", stores
    lines = osm.geom_type.isin(["LineString", "MultiLineString"])
    yield "roads", osm.loc[osm.highway.isin(tags["highway"]) & lines, ["geometry"]]
    parks = osm.leisure.isin(tags["leisure"])
    water = (osm.natural.isin(tags["natural"]) | osm.waterway.isin(tags["waterway"])
             | osm.landuse.isin(tags["landuse"]))
    masks = osm.loc[(parks | water) & osm.geom_type.isin(["Polygon", "MultiPolygon"]),
                    ["geometry"]].copy()
    masks["kind"] = parks.loc[masks.index].map({True: "park", False: "water"})
    if masks.kind.nunique() != 2:
        raise ValueError("Water or park polygons missing")
    yield "masks", masks


def live(cfg):
    if not cfg["key"]:
        raise ValueError("Set CENSUS_API_KEY in .env or a Codespaces secret before running live.")
    with tempfile.TemporaryDirectory() as folder, requests.Session() as session:
        session.mount("https://", HTTPAdapter(max_retries=Retry(
            total=3, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504])))
        place = tiger(session, folder, "place", where=f"GEOID = '{DALLAS}'")
        if len(place) != 1:
            raise ValueError("TIGER Dallas boundary lookup failed")
        city = place[["geometry"]].copy()
        city.geometry = city.geometry.make_valid()
        yield "boundary", city
        yield "grid", hexagons(city.geometry.iloc[0], cfg["resolution"])
        halo = city.to_crs(UTM).buffer(HALO).to_crs(WGS84).iloc[0]
        tracts = tiger(session, folder, "tract", bbox=halo.bounds,
                       columns=["GEOID", "COUNTYFP", "ALAND"])
        yield "tracts", census(session, cfg["key"], tracts[tracts.intersects(halo)].copy())
    yield from osm_layers(halo, cfg["overpass"])
