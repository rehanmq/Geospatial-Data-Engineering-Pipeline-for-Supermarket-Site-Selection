"""Immutable GeoParquet snapshots. Write the manifest only after all files exist."""
import hashlib
import io
import json
import re
from datetime import datetime, timezone
from uuid import uuid4

import fsspec
import geopandas as gpd

from src.config import LAYERS, WGS84, YEAR


class Bronze:
    def __init__(self, uri, snapshot):
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,90}", snapshot):
            raise ValueError("Invalid snapshot identifier")
        self.fs, self.root = fsspec.core.url_to_fs(uri.rstrip("/") + "/" + snapshot)
        self.snapshot = snapshot

    @classmethod
    def create(cls, uri, mode, res, frames):
        now = datetime.now(timezone.utc)
        name = f"{mode}-{now:%Y%m%dT%H%M%SZ}-{uuid4().hex[:8]}"
        obj = cls(uri, name)
        obj.fs.makedirs(obj.root, exist_ok=True)
        meta = dict(snapshot=name, source=mode, resolution=res, created=now.isoformat(),
                    acs_year=YEAR if mode == "live" else None, layers={})
        for layer, frame in frames:
            if layer not in LAYERS or layer in meta["layers"]:
                raise ValueError(f"Unexpected layer {layer}")
            if frame.empty or frame.geometry.isna().any() or frame.geometry.is_empty.any():
                raise ValueError(f"Empty or missing geometry in {layer}")
            buf = io.BytesIO()
            frame.to_crs(WGS84).to_parquet(buf, index=False, compression="zstd")
            raw = buf.getvalue()
            obj.fs.pipe_file(f"{obj.root}/{layer}.parquet", raw)
            meta["layers"][layer] = dict(rows=len(frame), sha256=hashlib.sha256(raw).hexdigest())
            print(f"  {layer}: {len(frame):,} rows")
        if set(meta["layers"]) != set(LAYERS):
            raise ValueError("Incomplete snapshot")
        obj.fs.pipe_file(f"{obj.root}/manifest.json", json.dumps(meta, indent=2).encode())
        print(f"Snapshot {name}")
        return obj

    def manifest(self):
        meta = json.loads(self.fs.cat_file(f"{self.root}/manifest.json"))
        if meta["snapshot"] != self.snapshot or set(meta["layers"]) != set(LAYERS):
            raise ValueError("Manifest mismatch")
        return meta

    def read(self, layer, meta):
        if layer not in LAYERS:
            raise ValueError("Unknown layer")
        raw = self.fs.cat_file(f"{self.root}/{layer}.parquet")
        spec = meta["layers"][layer]
        if hashlib.sha256(raw).hexdigest() != spec["sha256"]:
            raise ValueError(f"Checksum mismatch for {layer}")
        frame = gpd.read_parquet(io.BytesIO(raw))
        if len(frame) != spec["rows"] or frame.crs.to_epsg() != WGS84:
            raise ValueError(f"Invalid row count or CRS in {layer}")
        return frame
