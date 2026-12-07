"""Convert Census cartographic boundary shapefiles (already generalized at 1:20,000,000) to local GeoJSON."""
import io
import json
import zipfile
from pathlib import Path

import shapefile

ATTRIBUTION = "U.S. Census Bureau, Cartographic Boundary Files (public domain)"


def shapefile_zip_to_geojson(zip_path: Path, out_path: Path, geo_type: str, precision: int = 4, keep: set[str] | None = None) -> int:
    """Write a FeatureCollection with properties geo_type, geo_id (GEOID) and name. Returns feature count."""
    with zipfile.ZipFile(zip_path) as z:
        stem = next(n[:-4] for n in z.namelist() if n.endswith(".shp"))
        reader = shapefile.Reader(shp=io.BytesIO(z.read(stem + ".shp")), dbf=io.BytesIO(z.read(stem + ".dbf")))
        fields = [f[0] for f in reader.fields[1:]]

        def rnd(c):
            return [round(c[0], precision), round(c[1], precision)] if isinstance(c[0], (int, float)) else [rnd(x) for x in c]

        features = []
        for sr in reader.iterShapeRecords():
            rec = dict(zip(fields, sr.record))
            if keep is not None and str(rec["GEOID"]) not in keep:
                continue
            geom = sr.shape.__geo_interface__
            features.append({
                "type": "Feature",
                "properties": {"geo_type": geo_type, "geo_id": str(rec["GEOID"]), "name": rec.get("NAME") or rec.get("NAMELSAD")},
                "geometry": {"type": geom["type"], "coordinates": rnd(geom["coordinates"])},
            })
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"type": "FeatureCollection", "attribution": ATTRIBUTION, "features": features}, separators=(",", ":")))
    tmp.replace(out_path)
    return len(features)
