#!/usr/bin/env python3
"""Probe which SWOT passes actually contain river reaches inside the
Ningming study area.

For each pass found by the CMR AoI query, download the smallest granule of
that pass and count reach geometries intersecting the Ningming AoI.
"""

from __future__ import annotations

import json
import zipfile
from collections import defaultdict
from pathlib import Path

import earthaccess
import requests
import shapefile
from shapely.geometry import box, shape

ROOT = Path("/data/xiongjiabing/Datasets/洪涝相关数据/SWOT")
PROBE_DIR = ROOT / "probes"
NM_MANIFEST = ROOT / "manifest/reach_D_ningming.json"
OUT = ROOT / "manifest/pass_probe_ningming.json"

AOIS = {
    "ningming_wide": box(106.70, 21.75, 107.90, 22.65),
    "ningming_model": box(106.90, 21.98, 107.70, 22.45),
}


def zip_ok(p: Path) -> bool:
    try:
        with zipfile.ZipFile(p) as z:
            return z.testzip() is None
    except Exception:
        return False


def ensure_file(item: dict, session) -> Path:
    PROBE_DIR.mkdir(parents=True, exist_ok=True)
    dest = PROBE_DIR / item["filename"]
    if dest.exists() and zip_ok(dest):
        return dest
    part = dest.with_suffix(".part")
    with session.get(item["url"], stream=True, timeout=(30, 180)) as r:
        r.raise_for_status()
        with open(part, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                if chunk:
                    f.write(chunk)
    if not zip_ok(part):
        part.unlink(missing_ok=True)
        raise RuntimeError(f"invalid zip after download: {item['filename']}")
    part.replace(dest)
    return dest


def probe(item: dict, session) -> dict:
    res = {"pass": item["pass"] + "_" + item["arc"], "filename": item["filename"],
           "size_mb": item["size_mb"], "n_reaches": 0, "aoi_hits": {}}
    try:
        p = ensure_file(item, session)
    except Exception as e:  # noqa: BLE001
        res["error"] = f"{type(e).__name__}: {e}"
        return res
    try:
        r = shapefile.Reader(str(p))
        geoms = [shape(s.__geo_interface__) for s in r.shapes()]
        res["n_reaches"] = len(geoms)
        for name, aoi in AOIS.items():
            res["aoi_hits"][name] = sum(1 for g in geoms if g.intersects(aoi))
    except Exception as e:  # noqa: BLE001
        res["error"] = f"{type(e).__name__}: {e}"
    return res


def main() -> None:
    earthaccess.login(strategy="netrc")
    session = earthaccess.get_requests_https_session()
    data = json.loads(NM_MANIFEST.read_text(encoding="utf-8"))
    items_by_pass: dict[str, list[dict]] = defaultdict(list)
    for it in data["items"]:
        p = it["filename"].split("_")
        key = p[6] + "_" + p[7]
        it["pass"] = p[6]
        it["arc"] = p[7]
        items_by_pass[key].append(it)
    results = []
    for i, (key, its) in enumerate(sorted(items_by_pass.items()), 1):
        it = min(its, key=lambda x: x["size_mb"])
        if it["size_mb"] < 1.0:
            # tiny granules carry no reaches; still skip download
            print(i, key, "skip tiny", it["size_mb"], flush=True)
            results.append({"pass": key, "filename": it["filename"],
                            "size_mb": it["size_mb"], "n_reaches": 0,
                            "aoi_hits": {"ningming_wide": 0, "ningming_model": 0}})
            continue
        r = probe(it, session)
        results.append(r)
        print(i, key, r["filename"][:60], "n=", r["n_reaches"], "aoi=",
              r.get("aoi_hits"), r.get("error", ""), flush=True)
    OUT.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    hits = sorted(r["pass"] for r in results
                  if r.get("aoi_hits", {}).get("ningming_wide", 0) > 0)
    print("passes covering ningming_wide:", hits)


if __name__ == "__main__":
    main()
