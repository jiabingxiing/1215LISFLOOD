#!/usr/bin/env python3
"""Probe each SWOT pass (one granule per pass) to see which pass ground
tracks contain river reach geometry inside given AoI polygons.

This avoids downloading the full archive before knowing which passes
intersect the Ningming study area.
"""

from __future__ import annotations

import json
import zipfile
from collections import defaultdict
from pathlib import Path

import earthaccess
import shapefile
from shapely.geometry import box, shape
from shapely.ops import unary_union

ROOT = Path("/data/xiongjiabing/Datasets/洪涝相关数据/SWOT")
MANIFEST = ROOT / "manifest/reach_D_five_provinces.json"
PROBE_DIR = ROOT / "probes"
SCH = Path("/tmp/china_full.json")

AOIS = {
    "ningming_wide": box(106.70, 21.75, 107.90, 22.65),
    "ningming_model": box(106.90, 21.98, 107.70, 22.45),
}


def pass_key(item: dict) -> str:
    p = item["filename"].split("_")
    return f"{p[6]}_{p[7]}"


def probe_one(item: dict, dest: Path, session) -> dict:
    zip_path = dest / item["filename"]
    if not zip_path.exists() or zip_path.stat().st_size == 0:
        with session.get(item["url"], stream=True, timeout=(30, 120)) as r:
            r.raise_for_status()
            with open(zip_path, "wb") as f:
                for chunk in r.iter_content(1 << 20):
                    f.write(chunk)
    out = {"pass": pass_key(item), "filename": item["filename"], "aoi_hits": {}}
    try:
        r = shapefile.Reader(str(zip_path))
        geoms = [shape(s.__geo_interface__) for s in r.shapes()]
        for name, aoi in AOIS.items():
            out["aoi_hits"][name] = sum(1 for g in geoms if g.intersects(aoi))
        out["n_reaches"] = len(geoms)
    except Exception as e:  # noqa: BLE001
        out["error"] = f"{type(e).__name__}: {e}"
    return out


def main() -> None:
    manifest = json.loads(MANIFEST.read_text())
    # choose the smallest granule per pass as probe
    per_pass: dict[str, dict] = {}
    for it in manifest["items"]:
        k = pass_key(it)
        cur = per_pass.get(k)
        if cur is None or it["size_mb"] < cur["size_mb"]:
            per_pass[k] = it
    print(f"passes: {len(per_pass)}")
    PROBE_DIR.mkdir(parents=True, exist_ok=True)
    earthaccess.login(strategy="netrc")
    session = earthaccess.get_requests_https_session()
    results = []
    for i, (k, it) in enumerate(sorted(per_pass.items()), 1):
        res = probe_one(it, PROBE_DIR, session)
        results.append(res)
        hits = res.get("aoi_hits", {})
        print(i, k, res.get("filename", "")[:55], "n=", res.get("n_reaches"),
              "aoi=", hits, res.get("error", ""), flush=True)
    (ROOT / "manifest/pass_probe_results.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=1)
    )
    hit_passes = sorted(
        r["pass"] for r in results
        if r.get("aoi_hits", {}).get("ningming_wide", 0) > 0
    )
    print("passes covering ningming_wide:", hit_passes)


if __name__ == "__main__":
    main()
