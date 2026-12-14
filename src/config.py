"""All deployment-specific settings are read here."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WGS84, UTM = 4326, 32614
YEAR = 2024
DALLAS = "4819000"
RADIUS = 8046.72
HALO = 10000
STORE_BUFFER = 1000
LAYERS = ("boundary", "tracts", "stores", "roads", "masks", "grid")


def resolution(value):
    result = int(value)
    if result not in (7, 8):
        raise ValueError("H3_RESOLUTION must be 7 or 8")
    return result


def settings():
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    return {
        "dsn": os.getenv("DATABASE_URL", "").strip(),
        "bronze": os.getenv("BRONZE_URI") or str(ROOT / "data/bronze"),
        "resolution": resolution(os.getenv("H3_RESOLUTION", "8")),
        "key": os.getenv("CENSUS_API_KEY", "").strip(),
        "overpass": os.getenv("OVERPASS_URL", "").strip(),
    }
