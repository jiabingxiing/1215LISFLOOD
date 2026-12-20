"""PLAN24-R2：对任意 E2 运行目录提取 HOO 水位序列与断面法向通量 `Q_n`（只读运行）。

与 `scripts/plan24_r1/24r1_02_extract_hoo_timeseries.py` 同一算法、同一观测算子
（候选几何 `data/processed/plan24_r1/hoo_candidates.gpkg`，P24-R1 冻结），只把运行目录参数化，
并把 ASCII 读取换成逐位等价的快速实现（`common.read_asc_fast`）。

符号约定（P24-R1）：Qx 东向为正；Qy 数组南向为正；`Q_n = Σ(qx*tx − qy*ty)·dl`。
断面 WSE 统计只用有效主槽湿格（走廊占比 ≥ 0.25，h > 0.05 m）。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio

from . import common as C

ROOT = C.ROOT
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from lfp.diagnostics.plan24_r1.hoo_compare import candidate_metrics, q_peak_table  # noqa: E402
from lfp.diagnostics.plan24_r1.section_geometry import corridor_fraction_50m, grid_from_asc  # noqa: E402
from lfp.diagnostics.plan24_r1.stage_anomaly import (  # noqa: E402
    flux_snapshot_rows, observed_series, section_cells, stage_snapshot_rows,
)

HOO_GPKG = ROOT / "data/processed/plan24_r1/hoo_candidates.gpkg"
STATIONS = ("80704000", "80704100", "80703500")
BASE_H = 48.0
STATION_NAMES = {"80704000": "宁明", "80704100": "宁明县城", "80703500": "那堪"}


def _grid(dem_asc: Path):
    sys.path.insert(0, str(ROOT / "scripts"))
    return grid_from_asc(dem_asc)


def prepare_sections(run_dir: Path):
    """断面采样格与通量带（与 P24-R1 相同的几何与带宽规则）。"""
    run_dir = Path(run_dir)
    grid = _grid(run_dir / "dem.asc")
    dem = C.read_asc_fast(run_dir / "dem.asc")[0]
    with rasterio.open(ROOT / "data/processed/channel/corridor_12.5.tif") as ds:
        corridor50 = corridor_fraction_50m(ds.read(1) > 0, (grid.nrows, grid.ncols))
    geoms = gpd.read_file(HOO_GPKG, layer="candidate_geometries")
    cand = gpd.read_file(HOO_GPKG, layer="hoo_candidates")
    gdf = geoms.copy()
    gdf["half_width"] = gdf["half_width_m"]
    gdf["band_lo"] = gdf["band_lo_m"]
    gdf["band_hi"] = gdf["band_hi_m"]
    geoms_by_id = {r.geometry_id: r for r in gdf.itertuples(index=False)}
    cell_cache, tr_cache = {}, {}
    for gid, g in geoms_by_id.items():
        if g.kind != "section" or not bool(g.usable):
            continue
        d = dict(center_x=g.center_x, center_y=g.center_y, tangent_x=g.tangent_x,
                 tangent_y=g.tangent_y, half_width=g.half_width_m,
                 band_lo=g.band_lo_m, band_hi=g.band_hi_m, width_m=g.width_m)
        sc = section_cells(d, grid, corridor50, frac_threshold=0.25)
        cell_cache[gid] = sc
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
        tr_cache[gid] = dict(transect=tr, mask=mask, band=(lo, hi), corridor_run=(run_s, run_e))
    valid_ids = [c for c in cand.itertuples(index=False) if c.geometry_id in geoms_by_id]
    return grid, dem, list(valid_ids), geoms_by_id, cell_cache, tr_cache


_EX: dict | None = None


def _ex_frame(i: int):
    ctx, g = _EX, _EX["run_dir"]
    t_h = float(ctx["times_h"][i])
    h, _ = C.read_asc_fast(g / f"res-{i:04d}.wd")
    qx, _ = C.read_asc_fast(g / f"res-{i:04d}.Qx")
    qy, _ = C.read_asc_fast(g / f"res-{i:04d}.Qy")
    return (stage_snapshot_rows(i, t_h, h, ctx["dem"], ctx["valid_ids"], ctx["geoms_by_id"], ctx["cell_cache"]),
            flux_snapshot_rows(i, t_h, qx, qy, ctx["grid"], ctx["tr_cache"], ctx["geoms_by_id"]))


def extract(run_dir: Path, out_dir: Path, verbose: bool = False, n_proc: int = 12) -> dict:
    """遍历快照 → `hoo_station_timeseries.parquet` / `hoo_section_flux.parquet` / 通量带清单。

    `t_h` = 自模拟起点的小时（与 `observed_series` 同一起点；求解器日志的 t 为秒）。
    fork 多进程，每帧读 wd/Qx/Qy 一次；写 `hoo_manifest.json`（提取器哈希、时间基准）供缓存校验。
    """
    global _EX
    run_dir, out_dir = Path(run_dir), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    grid, dem, valid_ids, geoms_by_id, cell_cache, tr_cache = prepare_sections(run_dir)
    times_h = C.snapshot_times_h(run_dir)
    _EX = dict(run_dir=run_dir, dem=dem, grid=grid, valid_ids=valid_ids, geoms_by_id=geoms_by_id, cell_cache=cell_cache,
               tr_cache=tr_cache, times_h=times_h)
    import multiprocessing as mp
    srows, frows = [], []
    with mp.get_context("fork").Pool(n_proc) as pool:
        for i, (s, f) in enumerate(pool.imap(_ex_frame, range(len(times_h)), chunksize=4)):
            srows.extend(s)
            frows.extend(f)
            if verbose and (i + 1) % 100 == 0:
                print(f"  frame {i+1}/{len(times_h)} t={times_h[i]:.1f}h", flush=True)
    stage_df, flux_df = pd.DataFrame(srows), pd.DataFrame(frows)
    stage_df.to_parquet(out_dir / "hoo_station_timeseries.parquet", index=False)
    flux_df.to_parquet(out_dir / "hoo_section_flux.parquet", index=False)
    pd.DataFrame([dict(geometry_id=gid, band_lo_m=v["band"][0], band_hi_m=v["band"][1],
                       n_samples=int(v["mask"].sum())) for gid, v in tr_cache.items()]
                 ).to_csv(out_dir / "hoo_flux_band.csv", index=False, encoding="utf-8-sig")
    man = dict(extractor="lfp/plan24_r2/hoo_extract.py", extractor_sha256=C.sha256(Path(__file__)),
               operator_gpkg_sha256=C.sha256(HOO_GPKG), time_base="t_h = hours since simulation start (2026-07-01 00:00 +08:00)",
               n_frames=int(len(times_h)), n_stage_rows=int(len(stage_df)), n_flux_rows=int(len(flux_df)), created_utc=C.now_utc())
    C.write_json(out_dir / "hoo_manifest.json", man)
    return dict(**man, out_dir=str(out_dir), stage=stage_df, flux=flux_df)


def up_to_date(out_dir: Path) -> bool:
    """已有提取结果与当前提取器/算子版本一致。"""
    f = Path(out_dir) / "hoo_manifest.json"
    if not f.exists():
        return False
    m = json.loads(f.read_text())
    return m.get("extractor_sha256") == C.sha256(Path(__file__)) and m.get("operator_gpkg_sha256") == C.sha256(HOO_GPKG) \
        and (Path(out_dir) / "hoo_station_timeseries.parquet").exists()


def load(out_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    out_dir = Path(out_dir)
    return (pd.read_parquet(out_dir / "hoo_station_timeseries.parquet"),
            pd.read_parquet(out_dir / "hoo_section_flux.parquet"))


def observations(event: str = "E2") -> dict:
    return {sid: observed_series(event, sid) for sid in STATIONS}


def metrics(stage_df: pd.DataFrame, flux_df: pd.DataFrame, obs: dict | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """逐候选水位指标表 + 断面 `Q_n` 峰值表（全部候选并列，不选优）。"""
    obs = obs or observations()
    return candidate_metrics(stage_df, obs, base_time_h=BASE_H), q_peak_table(flux_df, obs, base_time_h=BASE_H)


def class_summary(metrics_df: pd.DataFrame) -> pd.DataFrame:
    """按 站 × HOO 类别 的 NSE/RMSE/峰时中位数与范围（候选间离散度）。"""
    m = metrics_df.dropna(subset=["nse_rise"]).copy()
    if m.empty:
        return m
    g = m.groupby(["station_id", "hoo_class"])
    out = g.agg(n=("candidate_id", "size"), nse_median=("nse_rise", "median"),
                nse_min=("nse_rise", "min"), nse_max=("nse_rise", "max"),
                rmse_median=("rmse_m", "median"), rmse_min=("rmse_m", "min"), rmse_max=("rmse_m", "max"),
                peak_median_h=("peak_timing_h", "median"), peak_min_h=("peak_timing_h", "min"),
                peak_max_h=("peak_timing_h", "max"), bias_median_m=("bias_m", "median")).reset_index()
    return out
