"""Cut the region "The Wounded" maps out of Natural Earth's 1:10m country outlines (public domain).

    python build_geo.py path/to/ne_10m_admin_0_countries.geojson path/to/ne_10m_admin_0_disputed_areas.geojson

Writes geo/region.json: each country's rings clipped to the box below and simplified to about 150 m, plus
the Golan Heights from the disputed-areas layer, which the map dashes like the West Bank and Gaza.
"""
import json
import sys
from pathlib import Path

BOX = (28.0, 26.0, 42.0, 37.0)  # lng0, lat0, lng1, lat1: well past any screen edge, so the cut never shows
TOLERANCE = .0015
DISPUTED = {"Golan Heights": "golan"}
KEEP = {"Israel": "israel", "Palestine": "palestine", "Lebanon": "lebanon", "Syria": "syria",
        "Jordan": "jordan", "Egypt": "egypt", "Saudi Arabia": "saudi"}


def clip(ring):
    """Sutherland-Hodgman against the box."""
    lng0, lat0, lng1, lat1 = BOX
    edges = [(lambda p: p[0] >= lng0, lambda a, b: (lng0, a[1] + (b[1] - a[1]) * (lng0 - a[0]) / (b[0] - a[0]))),
             (lambda p: p[0] <= lng1, lambda a, b: (lng1, a[1] + (b[1] - a[1]) * (lng1 - a[0]) / (b[0] - a[0]))),
             (lambda p: p[1] >= lat0, lambda a, b: (a[0] + (b[0] - a[0]) * (lat0 - a[1]) / (b[1] - a[1]), lat0)),
             (lambda p: p[1] <= lat1, lambda a, b: (a[0] + (b[0] - a[0]) * (lat1 - a[1]) / (b[1] - a[1]), lat1))]
    pts = [tuple(p[:2]) for p in ring]
    for inside, cross in edges:
        out = []
        for i, cur in enumerate(pts):
            prev = pts[i - 1]
            if inside(cur):
                if not inside(prev):
                    out.append(cross(prev, cur))
                out.append(cur)
            elif inside(prev):
                out.append(cross(prev, cur))
        pts = out
        if not pts:
            break
    return pts


def simplify(pts):
    """Douglas-Peucker."""
    if len(pts) < 3:
        return pts
    a, b = pts[0], pts[-1]
    dx, dy = b[0] - a[0], b[1] - a[1]
    norm = (dx * dx + dy * dy) ** .5 or 1e-12
    far, idx = 0.0, 0
    for i in range(1, len(pts) - 1):
        d = abs(dy * (pts[i][0] - a[0]) - dx * (pts[i][1] - a[1])) / norm
        if d > far:
            far, idx = d, i
    if far <= TOLERANCE:
        return [a, b]
    return simplify(pts[:idx + 1])[:-1] + simplify(pts[idx:])


def main():
    out = {}
    for path, wanted in ((sys.argv[1], KEEP), (sys.argv[2], DISPUTED)):
        add_layer(json.loads(Path(path).read_text(encoding="utf-8")), wanted, out)
    target = Path(__file__).resolve().parent / "geo" / "region.json"
    target.write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    print({k: sum(len(r) for r in v) for k, v in out.items()}, target.stat().st_size, "bytes")


def add_layer(layer, wanted, out):
    for feature in layer["features"]:
        key = wanted.get(feature["properties"]["NAME"])
        if not key:
            continue
        geom = feature["geometry"]
        polygons = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
        rings = []
        for polygon in polygons:
            pts = clip(polygon[0])
            if len(pts) < 4:
                continue
            half = len(pts) // 2
            pts = simplify(pts[:half + 1])[:-1] + simplify(pts[half:])
            rings.append([[round(x, 3), round(y, 3)] for x, y in pts])
        if rings:
            out[key] = rings


if __name__ == "__main__":
    main()
