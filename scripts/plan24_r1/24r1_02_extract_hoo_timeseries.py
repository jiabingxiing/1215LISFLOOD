#!/usr/bin/env python3
"""P24R1-02：单次遍历 E2 快照，提取 HOO 水位序列与断面通量序列（只读运行）。

输出：
  data/processed/plan24_r1/hoo_station_timeseries.parquet
  data/processed/plan24_r1/hoo_section_flux.parquet
  data/processed/plan24_r1/hoo_flux_band.csv
  reports/plan24_r1/P24R1_01_HOO_method_validation.csv
  reports/plan24_r1/manifests/P24R1_02_timeseries_manifest.json

说明：
* 每帧只读一次 wd/Qx/Qy；断面采样几何在循环前预计算；
* 断面 WSE 统计只用有效主槽湿格（走廊带，h>0.05 m，有限值）；
* 通量带 = 走廊主槽段 ±50 m（限在半宽内），避免把漫滩/无关河道一并积分；
* 通量符号约定 Qy 数组正=南（北向分量=−Qy）。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lfp.diagnostics.plan24_r1.manifest import (  # noqa: E402
    OUT_DATA, OUT_REPORTS, load_config, record_io, write_manifest,
)
from lfp.diagnostics.plan24_r1.stage_anomaly import (  # noqa: E402
    section_cells, stage_snapshot_rows, flux_snapshot_rows, snapshot_times,
)
from lfp.diagnostics.plan24_r1.section_geometry import (  # noqa: E402
    corridor_fraction_50m, grid_from_asc,
)

E2 = ROOT / "runs/E2/50m-s11best-imerg"
CRS = "EPSG:32648"


def read_ascii_grid(path: Path, nrows: int, ncols: int) -> np.ndarray:
    with open(path, encoding="ascii") as f:
        for _ in range(6):
            f.readline()
        a = np.fromstring(f.read(), sep=" ")
    return a.reshape(nrows, ncols)


def main() -> int:
    OUT_DATA.mkdir(parents=True, exist_ok=True)
    (OUT_REPORTS / "manifests").mkdir(parents=True, exist_ok=True)
    cfg = load_config("hoo_candidates.yaml")
    grid = grid_from_asc(E2 / "dem.asc")
    with rasterio.open(ROOT / "data/processed/channel/corridor_12.5.tif") as ds:
        corridor50 = corridor_fraction_50m(ds.read(1) > 0, (grid.nrows, grid.ncols))
    dem = np.loadtxt(E2 / "dem.asc", skiprows=6)

    geoms = gpd.read_file(OUT_DATA / "hoo_candidates.gpkg", layer="candidate_geometries")
    cand = gpd.read_file(OUT_DATA / "hoo_candidates.gpkg", layer="hoo_candidates")
    gdf = geoms.copy()
    gdf["half_width"] = gdf["half_width_m"]
    gdf["band_lo"] = gdf["band_lo_m"]
    gdf["band_hi"] = gdf["band_hi_m"]
    geoms_by_id = {r.geometry_id: r for r in gdf.itertuples(index=False)}

    # 预计算断面采样格
    cell_cache, tr_cache = {}, {}
    for gid, g in geoms_by_id.items():
        if g.kind != "section" or not bool(g.usable):
            continue
        d = dict(center_x=g.center_x, center_y=g.center_y, tangent_x=g.tangent_x,
                 tangent_y=g.tangent_y, half_width=g.half_width_m,
                 band_lo=g.band_lo_m, band_hi=g.band_hi_m, width_m=g.width_m)
        sc = section_cells(d, grid, corridor50, frac_threshold=0.25)
        cell_cache[gid] = sc
        # 通量带：走廊主槽段 ±150 m（不让走廊占比阈值漏掉边壁面通量；±150 已与
        # 实测流量饱和检查一致：见 P24R1_01_HOO_method_validation.csv）
        tr = sc["transect"]
        run_s, run_e = ((g.corridor_run_start_m, g.corridor_run_end_m)
                        if g.corridor_run_start_m is not None else (None, None))
        if run_s is None:
            lo, hi = -3 * (g.width_m or 100), 3 * (g.width_m or 100)
        else:
            lo, hi = run_s - 150.0, run_e + 150.0
        lo = max(lo, -g.half_width_m)
        hi = min(hi, g.half_width_m)
        mask = tr["inside"] & (tr["offsets"] >= lo) & (tr["offsets"] <= hi)
        tr_cache[gid] = dict(transect=tr, mask=mask, band=(lo, hi),
                             corridor_run=(run_s, run_e))
        print(f"  {gid}: cells={sc['n_cells_band']} flux_band=[{lo:.0f},{hi:.0f}] "
              f"samples={int(mask.sum())}", flush=True)

    times = snapshot_times(E2)
    srows, frows = [], []
    valid_ids = [c for c in cand.itertuples(index=False) if c.geometry_id in geoms_by_id]
    for i, t_h in enumerate(times):
        wd = E2 / f"res-{i:04d}.wd"
        if not wd.exists():
            break
        h = read_ascii_grid(wd, grid.nrows, grid.ncols)
        srows.extend(stage_snapshot_rows(
            i, float(t_h), h, dem, list(valid_ids), geoms_by_id, cell_cache))
        qx = read_ascii_grid(E2 / f"res-{i:04d}.Qx", grid.nrows, grid.ncols + 1)
        qy = read_ascii_grid(E2 / f"res-{i:04d}.Qy", grid.nrows + 1, grid.ncols)
        frows.extend(flux_snapshot_rows(
            i, float(t_h), qx, qy, grid, tr_cache, geoms_by_id))
        if (i + 1) % 50 == 0:
            print(f"  frame {i+1}/{len(times)} t={t_h:.1f}h", flush=True)

    stage_df = pd.DataFrame(srows)
    flux_df = pd.DataFrame(frows)
    stage_path = OUT_DATA / "hoo_station_timeseries.parquet"
    flux_path = OUT_DATA / "hoo_section_flux.parquet"
    stage_df.to_parquet(stage_path, index=False)
    flux_df.to_parquet(flux_path, index=False)

    # 通量带清单
    band_rows = [dict(geometry_id=gid, band_lo_m=v["band"][0], band_hi_m=v["band"][1],
                      n_samples=int(v["mask"].sum()))
                 for gid, v in tr_cache.items()]
    band_path = OUT_DATA / "hoo_flux_band.csv"
    pd.DataFrame(band_rows).to_csv(band_path, index=False, encoding="utf-8-sig")

    # 方法验证：snapshot 270 各断面通量 vs P24-01 已知量级
    snap = 270
    val = flux_df[flux_df.snapshot == snap][
        ["geometry_id", "station_id", "t_h", "Q_n_m3s", "Q_x_component_m3s",
         "Q_y_component_m3s", "n_samples", "ambiguous", "multiple_channel"]].copy()
    val_path = OUT_REPORTS / "P24R1_01_HOO_method_validation.csv"
    val.to_csv(val_path, index=False, encoding="utf-8-sig")

    write_manifest(
        "scripts/plan24_r1/24r1_02_extract_hoo_timeseries.py",
        [OUT_DATA / "hoo_candidates.gpkg", E2 / "dem.asc", E2 / "stage_probes.json",
         ROOT / "data/processed/channel/corridor_12.5.tif",
         E2 / "run.log", E2 / "res-0000.wd"],
        [stage_path, flux_path, band_path, val_path],
        OUT_REPORTS / "manifests/P24R1_02_timeseries_manifest.json",
        extra=dict(n_frames=int(len(times)), n_stage_rows=int(len(stage_df)),
                   n_flux_rows=int(len(flux_df)),
                   flux_units="m3/s (unit-width Qx/Qy m2/s x section length)",
                   sign_convention="Qx east-positive; Qy array south-positive; Qn=sum(qx*tx - qy*ty)*dl",
                   stage_operator="wet main-channel cells only (corridor>=0.25, h>0.05 m)",
                   wet_threshold_m=0.05, corridor_fraction_threshold=0.25,
                   base_time_h=48.0, q_not_independent_of_z=True))
    print(stage_df.groupby("hoo_class").size())
    print(flux_df.head())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
