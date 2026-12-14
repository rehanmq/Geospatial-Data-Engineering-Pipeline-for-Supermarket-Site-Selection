"""Run in the Compose app service after the first demo publication."""
import os
import tempfile
import unittest
from unittest.mock import Mock, patch

from src.config import settings, ROOT


@unittest.skipUnless(os.getenv("TEST_STACK") == "1", "requires the Compose stack")
class StackTest(unittest.TestCase):
    def test_top10_and_raw_distances(self):
        from src.warehouse import connect, read_dashboard
        from src.ranking import DEFAULT, rerank
        cfg = settings()
        meta, sites, stores, roads, border, exclusions = read_dashboard(cfg)
        self.assertTrue(stores and roads and border and exclusions)
        self.assertGreaterEqual(len(sites), 10)
        with connect(cfg) as db:
            rows = db.execute("""
                SELECT t.*, (SELECT min(ST_Distance(g.center_m, s.shape_m))
                 FROM silver.stores s WHERE NOT s.walmart) AS brute_m
                FROM gold.top10 t JOIN silver.grid g USING (h3_id) ORDER BY rank
            """).fetchall()
            self.assertEqual([r["h3_id"] for r in rows],
                             [s["h3_id"] for s in rerank(sites, DEFAULT)[:10]])
            for row in rows:
                self.assertAlmostEqual(row["competitor_m"], row["brute_m"], places=5)
                self.assertGreater(row["walmart_m"], 1000)
                self.assertGreater(row["population"], 0)
                self.assertTrue(0 <= row["score"] <= 100)
            self.assertFalse(db.execute("""
                SELECT 1 FROM gold.sites s JOIN silver.grid g USING(h3_id)
                JOIN silver.masks m ON ST_Intersects(g.shape_m,m.shape_m) LIMIT 1
            """).fetchone())
            self.assertEqual(meta["layers"]["grid"]["rows"], len(sites)+sum(e["n"] for e in exclusions))

    def test_demo_parquet_integrity(self):
        from src.sources import demo
        from src.storage import Bronze
        with tempfile.TemporaryDirectory() as folder:
            obj = Bronze.create(folder, "demo", 7, demo(7))
            meta = obj.manifest()
            self.assertGreater(len(obj.read("grid", meta)), 10)
            meta["layers"]["grid"]["sha256"] = "tampered"
            with self.assertRaises(ValueError):
                obj.read("grid", meta)

    def test_acs_join_and_sentinels(self):
        import geopandas as gpd
        from shapely.geometry import box
        from src.sources import census, ACS
        tracts = gpd.GeoDataFrame(dict(GEOID=["48113000100"], COUNTYFP=["113"], ALAND=[2000000]),
                                  geometry=[box(-97,32,-96,33)], crs=4326)
        session = Mock()
        session.get.return_value.json.return_value = [
            [*ACS, "state", "county", "tract"],
            ["6000", "-666666666", "2.40", "2500", "48", "113", "000100"]]
        result = census(session, "test", tracts)
        self.assertTrue(result.income.isna().all())
        self.assertEqual(result.density.iloc[0], 3000)
        self.assertEqual(result.hh_size.iloc[0], 2.4)

    def test_osm_tags_and_geometries(self):
        import geopandas as gpd
        from shapely.geometry import box, LineString, Point
        from src.sources import osm_layers
        area = box(-96.88,32.74,-96.78,32.84)
        mock_data = gpd.GeoDataFrame([
            dict(name="Wal-Mart Supercenter", shop="department_store", geometry=area),
            dict(name="Target", shop="department_store", geometry=Point(-96.8,32.79)),
            dict(shop="supermarket", geometry=Point(-96.82,32.79)),
            dict(highway="primary", geometry=LineString([(-96.85,32.75),(-96.80,32.82)])),
            dict(leisure="park", geometry=area),
            dict(natural="water", geometry=area)
        ], crs=4326)
        with patch("osmnx.features_from_polygon", return_value=mock_data):
            layers = dict(osm_layers(area, ""))
        self.assertEqual(len(layers["stores"]), 3)
        self.assertEqual(layers["stores"].walmart.sum(), 1)
        self.assertEqual(len(layers["roads"]), 1)
        self.assertEqual(set(layers["masks"].kind), {"park", "water"})

    def test_dashboard_execution(self):
        from streamlit.testing.v1 import AppTest
        app = AppTest.from_file(str(ROOT / "app/dashboard.py"), default_timeout=45).run()
        self.assertFalse(list(app.exception))
        self.assertFalse(list(app.error))
        self.assertEqual(len(app.metric), 4)
        self.assertEqual(len(app.dataframe[0].value), 10)
        app.selectbox[0].select_index(1).run()
        self.assertFalse(list(app.exception))
        self.assertTrue(app.subheader[0].value.startswith("#2"))


if __name__ == "__main__":
    unittest.main()
