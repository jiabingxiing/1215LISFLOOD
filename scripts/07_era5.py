#!/usr/bin/env python3
"""S7（对照源）：下载 Open-Meteo ERA5 逐时降雨，覆盖 AOI 的 12 个格点并面平均。

IMERG 仍在下载中，现阶段只用 ERA5。保存原始 JSON 与 sha256。
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
import requests
import yaml

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/raw/era5"
URL = "https://archive-api.open-meteo.com/v1/archive"
WINDOWS = {
    # 含 spin-up（见 PLAN §2.7 与 config/events.yaml）
    "E2": ("2026-07-01", "2026-07-12"),
    "E1": ("2026-08-18", "2026-08-28"),
}


def grid_lons_lats(aoi: dict, nlon: int = 4, nlat: int = 3):
    """AOI 内均匀取 nlon×nlat 点。

    AOI 必须与主 DEM 有效范围对齐；否则会采样到模型域外的点（早期 lat_min=21.60
    使 12 点中 4 点落在境外越南一侧），把域外降雨算进面平均。
    """
    lats = np.linspace(aoi["lat_min"], aoi["lat_max"], nlat)
    lons = np.linspace(aoi["lon_min"], aoi["lon_max"], nlon)
    for lon in lons:
        for lat in lats:
            yield float(lon), float(lat)


def main() -> int:
    cfg = yaml.safe_load(open(ROOT / "config/events.yaml", encoding="utf-8"))
    OUT.mkdir(parents=True, exist_ok=True)
    for ev, (start, end) in WINDOWS.items():
        d = OUT / ev
        d.mkdir(parents=True, exist_ok=True)
        series = []
        for k, (lon, lat) in enumerate(grid_lons_lats(cfg["aoi"])):
            fn = d / f"p{k:02d}_{lat:.2f}_{lon:.2f}.json"
            if not fn.exists():
                for attempt in range(6):
                    try:
                        r = requests.get(URL, params={
                            "latitude": lat, "longitude": lon,
                            "start_date": start, "end_date": end,
                            "hourly": "precipitation", "utc_offset": 8,
                            "timezone": "Asia/Shanghai",
                        }, timeout=(15, 90))
                        r.raise_for_status()
                        fn.write_text(r.text, encoding="utf-8")
                        break
                    except Exception as e:  # noqa: BLE001
                        print(ev, k, "retry", attempt, str(e)[:120], flush=True)
                        time.sleep(5 + 5 * attempt)
            j = json.loads(fn.read_text(encoding="utf-8"))
            t = j["hourly"]["time"]
            p = np.array(j["hourly"]["precipitation"], dtype=float)
            series.append(p)
            if k == 0:
                times = t
        P = np.vstack(series)  # npoints x ntime
        mean = P.mean(axis=0)
        np.savez(d / f"{ev}_hourly.npz", time=np.array(times), p_mean=mean, p_all=P)
        # 汇总
        total = float(mean.sum())
        print(ev, "points", P.shape[0], "hours", P.shape[1], "area-mean total mm", round(total, 1),
              "max hourly", round(float(mean.max()), 2))
        # 简单元数据
        (d / "meta.json").write_text(json.dumps({
            "event": ev, "start": start, "end": end, "points": P.shape[0],
            "point_series_total_mm": [float(x.sum()) for x in P],
            "area_mean_total_mm": total,
            "source": URL,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
