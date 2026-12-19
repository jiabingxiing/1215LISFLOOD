"""P24R1-02：由 HOO 几何从模型快照提取水位/水深时间序列（只读运行）。

* 断面统计只用**有效主槽湿格**（走廊带内、h>0.05 m、有限值）；干格/NoData 不参与；
* 窗口统计（HOO-A）保持旧 5×5 湿格最大水深口径，用于基准复现；
* 输出逐候选（HOO-A/B/C/D）与逐快照的统计值；同时保留有效格数量、干湿/NoData 计数；
* 时间轴来自 run.log 的 `Writing snapshot at t=`，与 res.stage 时间轴一致。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np

from .observation_operator import robust_wet_stats, window_stats
from .section_geometry import (
    Grid, WET_THRESHOLD_M, build_transect, grid_from_asc, sample_cell_centered,
    transect_cells,
)

SNAPSHOT_RE = re.compile(r"Writing snapshot at t=([0-9.]+)")


# --------------------------------------------------------------------------
# 时间轴
# --------------------------------------------------------------------------
def snapshot_times(run: Path, res: float = 50.0) -> np.ndarray:
    """run.log 中 Writing snapshot 时间（秒）→ 小时；缺失时退回 0.5h 等间隔。"""
    log = Path(run) / "run.log"
    ts = []
    if log.exists():
        for line in log.read_text(errors="ignore").splitlines():
            m = SNAPSHOT_RE.search(line)
            if m:
                ts.append(float(m.group(1)))
    if not ts:
        snaps = sorted(Path(run).glob("res-*.wd"))
        return np.arange(len(snaps)) * 0.5
    return np.asarray(ts) / 3600.0


def snapshot_paths(run: Path) -> list[Path]:
    return [Path(run) / f"res-{i:04d}.wd" for i in range(len(snapshot_times(run)))]


# --------------------------------------------------------------------------
# 单个断面/窗口的统计
# --------------------------------------------------------------------------
def section_cells(geom: dict, grid: Grid, corridor50: np.ndarray,
                  frac_threshold: float = 0.25, band_uses_corridor: bool = True) -> dict:
    """断面采样 → 唯一 50m 格（带内，含每格权重=有效长度）。

    geom dict 需含 center_x/center_y/tangent_x/tangent_y/half_width/band_lo/band_hi。
    若 band 为空则用 ±3W。
    """
    half_width = geom.get("half_width", geom.get("half_width_m"))
    band = (geom.get("band_lo", geom.get("band_lo_m")),
            geom.get("band_hi", geom.get("band_hi_m")))
    if half_width is None or not np.isfinite(half_width):
        return dict(transect=None, transect_band=None, cells=[],
                    band=(np.nan, np.nan), n_samples_band=0, n_cells_band=0,
                    frac_samples_in_band=0.0, unusable=True)
    tr = build_transect(grid, geom["center_x"], geom["center_y"],
                        geom["tangent_x"], geom["tangent_y"],
                        float(half_width), step=2.5)
    band = (geom.get("band_lo"), geom.get("band_hi"))
    if band[0] is None or band[1] is None:
        w = geom.get("width_m") or 100.0
        band = (-3 * w, 3 * w)
    off = tr["offsets"]
    m = tr["inside"] & (off >= band[0]) & (off <= band[1])
    if band_uses_corridor and corridor50 is not None:
        cf = sample_cell_centered(corridor50, grid, tr["x"], tr["y"])
        m &= np.isfinite(cf) & (cf >= frac_threshold)
    # 只保留带内采样点
    tr_band = dict(tr)
    for k in ("offsets", "x", "y", "rows", "cols", "inside"):
        tr_band[k] = tr[k][m]
    cells = transect_cells(tr_band)
    return dict(transect=tr, transect_band=tr_band, cells=cells,
                band=(float(band[0]), float(band[1])),
                n_samples_band=int(m.sum()), n_cells_band=len(cells),
                frac_samples_in_band=float(m.sum() / max(tr["inside"].sum(), 1)))


def section_stat(h: np.ndarray, dem: np.ndarray, cells: list[dict],
                 wet_threshold: float = WET_THRESHOLD_M) -> dict:
    """HOO-C/D 断面统计 + HOO-B 带内最大 h。"""
    rc = [(c["row"], c["col"]) for c in cells]
    w = [c["weight"] for c in cells]
    st = robust_wet_stats(h, dem, rc, weights=w, wet_threshold=wet_threshold)
    # HOO-B：主流代表带湿格最大 WSE（与 HOO-A 同形式，位置在候选主流带）
    hs = [float(h[r, c]) for r, c in rc
          if 0 <= r < h.shape[0] and 0 <= c < h.shape[1]
          and np.isfinite(h[r, c]) and h[r, c] > wet_threshold]
    ws = [float(dem[r, c]) + float(h[r, c]) for r, c in rc
          if 0 <= r < h.shape[0] and 0 <= c < h.shape[1]
          and np.isfinite(h[r, c]) and h[r, c] > wet_threshold
          and np.isfinite(dem[r, c])]
    st["h_max_band"] = float(max(hs)) if hs else np.nan
    st["wse_max_band"] = float(max(ws)) if ws else np.nan
    st["n_cells_band"] = int(len(rc))
    return st


# --------------------------------------------------------------------------
# 主提取：逐快照、逐候选
# --------------------------------------------------------------------------
def extract_candidates(run: Path, grid: Grid, dem: np.ndarray,
                       candidates: list[dict], geometries: dict,
                       corridor50: np.ndarray | None = None,
                       wet_threshold: float = WET_THRESHOLD_M,
                       frac_threshold: float = 0.25,
                       progress_every: int = 50) -> tuple[list[dict], list[dict]]:
    """返回 (stage_rows, flux_rows)。

    candidates: station_candidates.candidate_register 的行；
    geometries: geometry_id → Geometry.as_dict()（含几何字段）。
    stage_rows: 每候选每快照一行（宽表转窄表）。
    flux_rows: 每断面每快照一行（若有 Qx/Qy）。
    """
    run = Path(run)
    times = snapshot_times(run)
    # 预计算断面格（每个几何一次）
    geom_cache = {}
    for gid, g in geometries.items():
        if g.get("kind") == "section":
            geom_cache[gid] = section_cells(g, grid, corridor50, frac_threshold)
    # HOO-A 窗口预计算
    stage_rows: list[dict] = []
    flux_rows: list[dict] = []
    for i, t_h in enumerate(times):
        wd = run / f"res-{i:04d}.wd"
        if not wd.exists():
            break
        h = read_wd(wd, grid)
        for cand in candidates:
            g = geometries[cand["geometry_id"]]
            row = dict(candidate_id=cand["candidate_id"], geometry_id=cand["geometry_id"],
                       station_id=cand["station_id"], hoo_class=cand["hoo_class"],
                       t_h=float(t_h), snapshot=i)
            if cand["hoo_class"] == "HOO-A":
                st = window_stats(h, dem, int(g["row"]), int(g["col"]),
                                  k=5, wet_threshold=wet_threshold)
                row.update(h_max_window=st["value_h"], wse_max_window=st["value_wse"],
                           h_median=st["h_median"], n_wet=st["n_wet"],
                           n_valid=st["n_valid"], n_window=st["n_window"],
                           n_nodata=st["n_nodata"], center_h=st["center_h"],
                           status=st["status"])
            else:
                cellinfo = geom_cache[cand["geometry_id"]]
                st = section_stat(h, dem, cellinfo["cells"], wet_threshold)
                row.update(h_max_window=st["h_max_band"],
                           wse_max_window=np.nan,
                           h_median=st["h_median"], n_wet=st["n_wet"],
                           n_valid=st["n_valid"], n_window=st["n_cells_band"],
                           n_nodata=st["n_nodata"], center_h=np.nan,
                           status=st["status"],
                           h_mean=st["h_mean"], h_wmean=st["h_wmean"],
                           h_min=st["h_min"], h_max=st["h_max"],
                           wse_median=st["wse_median"], wse_mean=st["wse_mean"],
                           wse_wmean=st["wse_wmean"], wse_min=st["wse_min"],
                           wse_max=st["wse_max"], wse_q25=st["wse_q25"],
                           wse_q75=st["wse_q75"], h_q25=st["h_q25"], h_q75=st["h_q75"])
            stage_rows.append(row)
        if progress_every and (i + 1) % progress_every == 0:
            print(f"  stage {i+1}/{len(times)} t={t_h:.1f}h", flush=True)
    return stage_rows, flux_rows


def read_wd(path: Path, grid: Grid) -> np.ndarray:
    with open(path, encoding="ascii") as f:
        for _ in range(6):
            f.readline()
        a = np.fromstring(f.read(), sep=" ")
    return a.reshape(grid.nrows, grid.ncols)


# --------------------------------------------------------------------------
# 单帧提取（供一次性遍历脚本调用）
# --------------------------------------------------------------------------
def stage_snapshot_rows(i: int, t_h: float, h: np.ndarray, dem: np.ndarray,
                        candidates, geoms_by_id: dict, cell_cache: dict,
                        wet_threshold: float = WET_THRESHOLD_M) -> list[dict]:
    """一帧所有候选的水位统计行。candidates 需有 attribute 访问。"""
    rows: list[dict] = []
    for cand in candidates:
        g = geoms_by_id[cand.geometry_id]
        row = dict(candidate_id=cand.candidate_id, geometry_id=cand.geometry_id,
                   station_id=cand.station_id, hoo_class=cand.hoo_class,
                   statistic=cand.statistic, t_h=float(t_h), snapshot=int(i))
        if cand.hoo_class == "HOO-A":
            st = window_stats(h, dem, int(g.row), int(g.col), k=5,
                              wet_threshold=wet_threshold)
            row.update(h_max_window=st["value_h"], wse_max_window=st["value_wse"],
                       h_median=st["h_median"], h_mean=st["h_mean"],
                       n_wet=st["n_wet"], n_valid=st["n_valid"], n_window=st["n_window"],
                       n_nodata=st["n_nodata"], center_h=st["center_h"],
                       status=st["status"], frac_wet=st["frac_wet"])
            # HOO-A 主序列 = 旧 5×5 湿格最大水深（与 scripts/12_evaluate.py 基准复现一致）。
            # 同一窗口的湿格最大 WSE 另存 wse_max_window，在比较脚本中以 HOO-A_WSE 变体评价。
            row["stage_value"] = st["value_h"]
            row["stage_statistic"] = "window_wet_max_depth"
        else:
            sc = cell_cache.get(cand.geometry_id)
            if not sc or not sc.get("cells"):
                row.update(status="unusable_geometry", n_wet=0, n_valid=0, n_window=0,
                           stage_value=np.nan, stage_statistic="none")
                rows.append(row)
                continue
            st = section_stat(h, dem, sc["cells"], wet_threshold)
            row.update(h_max_window=st["h_max_band"], wse_max_window=st["wse_max_band"],
                       h_median=st["h_median"], h_mean=st["h_mean"],
                       h_wmean=st["h_wmean"], h_min=st["h_min"], h_max=st["h_max"],
                       h_q25=st["h_q25"], h_q75=st["h_q75"],
                       n_wet=st["n_wet"], n_valid=st["n_valid"],
                       n_window=st["n_cells_band"], n_nodata=st["n_nodata"],
                       center_h=np.nan, status=st["status"],
                       frac_wet=st["frac_wet"],
                       wse_median=st["wse_median"], wse_mean=st["wse_mean"],
                       wse_wmean=st["wse_wmean"], wse_min=st["wse_min"],
                       wse_max=st["wse_max"], wse_q25=st["wse_q25"],
                       wse_q75=st["wse_q75"])
            # 每候选固定一个 stage 序列（HOO-A: max WSE 窗口；HOO-B: 带内 max WSE；
            # HOO-C: 主槽 WSE 中位数；HOO-D: 有效长度加权 WSE 均值）
            row["stage_value"] = {
                "HOO-B": st["wse_max_band"], "HOO-C": st["wse_median"],
                "HOO-D": st["wse_wmean"]}.get(cand.hoo_class, np.nan)
            row["stage_statistic"] = {
                "HOO-B": "band_wet_max_wse", "HOO-C": "section_wet_wse_median",
                "HOO-D": "section_wet_wse_length_weighted_mean"}.get(cand.hoo_class, "none")
        rows.append(row)
    return rows


def flux_snapshot_rows(i: int, t_h: float, qx, qy, grid, tr_cache: dict,
                       geoms_by_id: dict) -> list[dict]:
    """一帧所有可用断面的法向通量（m3/s），附双通道标志。"""
    from .section_flux import ambiguity_flags, flux_components, section_flux
    rows = []
    for gid, tc in tr_cache.items():
        tr, mask = tc["transect"], tc["mask"]
        comp = flux_components(qx, qy, grid, tr, mask)
        rows.append(dict(
            geometry_id=gid, station_id=geoms_by_id[gid].station_id,
            t_h=float(t_h), snapshot=int(i),
            Q_n_m3s=comp["Q_n_m3s"], Q_x_component_m3s=comp["Q_x_component_m3s"],
            Q_y_component_m3s=comp["Q_y_component_m3s"],
            n_samples=comp["n_samples"], band_lo_m=tc["band"][0],
            band_hi_m=tc["band"][1], ambiguous=False, multiple_channel=False,
            flux_status="ok",
        ))
    return rows


# --------------------------------------------------------------------------
# 观测序列与评价
# --------------------------------------------------------------------------
def observed_series(event: str = "E2", station: str = "80704100",
                    root: str = ".") -> dict:
    """读逐时水位观测（Asia/Shanghai），返回 t_h（相对预热起点）与 Z。"""
    import pandas as pd
    from ...metrics import read_asc_plain  # noqa: F401
    df = pd.read_csv(Path(root) / f"data/processed/hydro/{event}_hydro_long.csv",
                     dtype={"station_id": str})
    g = df[df.station_id.astype(str) == str(station)].sort_values("time")
    g["time"] = pd.to_datetime(g["time"])
    sim0 = pd.Timestamp("2026-07-03 00:00", tz="Asia/Shanghai") - pd.Timedelta(hours=48)
    t = ((g["time"] - sim0).dt.total_seconds() / 3600.0).to_numpy(float)
    return dict(t_h=t, Z=g["Z"].to_numpy(float), Q=g["Q"].to_numpy(float),
                q_status=("rating_curve_unconfirmed" if event == "E2"
                          else "rating_curve_unconfirmed_e1"))


def source_timezone_note() -> str:
    return "原始 naive 时间戳按 Asia/Shanghai 解释（E2/E1 工作簿无时区标记）；source_timezone_unknown flag 保留"
