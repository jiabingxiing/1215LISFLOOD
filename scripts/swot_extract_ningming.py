#!/usr/bin/env python3
"""Build SWOT CSV time series for the Ningming study area (Reach + Node).

Outputs one CSV per product restricted to the Ningming-wide AoI
(106.70-107.90E, 21.75-22.65N), from the downloaded Version D granules of
the 4 passes that actually cover the area.
"""

from __future__ import annotations

import csv
from pathlib import Path

import shapefile
from shapely.geometry import Point, box, shape

ROOT = Path("/data/xiongjiabing/Datasets/洪涝相关数据/SWOT")
AOI = box(106.70, 21.75, 107.90, 22.65)
PASSES = {"271_AS", "299_AS", "340_AS", "577_AS"}

REACH_FIELDS = [
    "reach_id", "river_name", "time_str", "wse", "wse_u", "slope", "width",
    "width_u", "area_total", "p_lon", "p_lat",
]
NODE_FIELDS = [
    "reach_id", "node_id", "river_name", "time_str", "wse", "wse_u", "width",
    "lon", "lat", "node_q",
]


def pass_key(path: Path) -> str:
    p = path.name.split("_")
    return f"{p[6]}_{p[7]}"


def extract_reach(zips: list[Path]) -> list[dict]:
    rows = []
    for z in zips:
        if pass_key(z) not in PASSES:
            continue
        r = shapefile.Reader(str(z))
        for sr in r.iterShapeRecords():
            rec = sr.record
            if rec["p_lon"] in (None, -999999):
                continue
            if AOI.contains(Point(rec["p_lon"], rec["p_lat"])):
                rows.append({k: rec[k] for k in REACH_FIELDS})
    return rows


def extract_node(zips: list[Path]) -> list[dict]:
    rows = []
    for z in zips:
        if pass_key(z) not in PASSES:
            continue
        r = shapefile.Reader(str(z))
        for sr in r.iterShapeRecords():
            if sr.shape.shapeType != shapefile.POINT:
                continue
            x, y = sr.shape.points[0]
            if AOI.contains(Point(x, y)):
                rec = sr.record
                d = {k: rec[k] for k in NODE_FIELDS}
                d["lon"], d["lat"] = x, y
                rows.append(d)
    return rows


def write_csv(rows: list[dict], fields: list[str], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {path} rows={len(rows)}")


def main() -> None:
    reach_zips = sorted((ROOT / "river_reach_D").glob("*.zip"))
    node_zips = sorted((ROOT / "river_node_D").glob("*.zip"))
    reach_rows = extract_reach(reach_zips)
    node_rows = extract_node(node_zips)
    write_csv(reach_rows, REACH_FIELDS, ROOT / "ningming_reach_timeseries.csv")
    write_csv(node_rows, NODE_FIELDS, ROOT / "ningming_node_timeseries.csv")


if __name__ == "__main__":
    main()
