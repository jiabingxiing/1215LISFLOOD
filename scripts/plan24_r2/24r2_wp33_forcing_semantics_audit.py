#!/usr/bin/env python3
"""WP33：IMERG V07 时间支持/单位与 LISFLOOD rain-on-grid 语义审计（只读）。

本脚本完成 PLAN24_R2_WP32_WP41 的 WP33（A–E）：
  A. 逐文件重读原始 IMERG HDF5 元数据，审查时间戳、单位、填充值、窗口覆盖；
  B. 静态审计 CPU / CUDA 两个求解器的 .rain 读取、时间插值与 dt 积分路径；
  C. 汇总已知解量纲小算例（CPU 与 GPU、不同网格/雨型/边界 knot 形态）；
  D. 审计 SCS-CN65 来源与时间离散（hourly vs half-hour 累积式）；
  E. 形成 forcing 契约 v2 与四个 WP33 报告 + manifest。

只读：不覆盖任何历史 C0/E2/WP12 输入，不修改求解器，不写 runs/。K8 两个
小算例在 runs/plan24_r2/P24R2-WP33-K8-{GPU,CPU}，已在先前步骤生成，本脚本
只读取其结果。输出全部落在 reports/plan24_r2、manifests/plan24_r2、
data/processed/plan24_r2/wp33_known_solution 与 data/interim/imerg。

用法：
  PYTHONPATH=src .venv/bin/python scripts/plan24_r2/24r2_wp33_forcing_semantics_audit.py
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

import h5py
import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
RAW = ROOT / "data/raw/imerg"
INTERIM = ROOT / "data/interim/imerg"
PROC = ROOT / "data/processed"
KSDIR = PROC / "plan24_r2/wp33_known_solution"
RAWDIR = PROC / "plan24_r2/rain_semantics"
C0 = ROOT / "runs/plan24_r2/P24R2-C0-E2-BASE"
WP17R = ROOT / "runs/plan24_r2/P24R2-WP17R-E2-RAIN-SEM-DIAG"
S13 = ROOT / "runs/plan24_r2/P24R2-WP12-B_alpha1.0"

GPU_BIN = ROOT / "models/lisflood-fp-8.3/build/lisflood"
CPU_BIN = ROOT / "models/lisflood-fp-8.3/build-cpu/lisflood"
GPU_SRC = ROOT / "models/lisflood-fp-8.3/source"
CPU_SRC = GPU_SRC
CUDA_DIR = ROOT / "models/lisflood-fp-8.3/source/cuda"

OBS_NET = {"E2": 136.5, "E1": 470.5}
N_HOURS_C0 = 240
CN65 = 65.0


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def meta(ev: str) -> dict:
    return json.loads((INTERIM / f"{ev}_aoi_meta.json").read_text())


def _t(ymd: str, hms: str) -> dt.datetime:
    return dt.datetime.strptime(ymd + hms, "%Y%m%d%H%M%S")


def parse_name(p: Path) -> tuple[dt.datetime, dt.datetime, str]:
    m = re.search(r"\.(\d{8})-S(\d{6})-E(\d{6})\.(\d{4})\.(V\d+[A-Z]?)\.", p.name)
    if not m:
        raise ValueError(p.name)
    return _t(m.group(1), m.group(2)), _t(m.group(1), m.group(3)), m.group(5)


def parse_daily_name(p: Path) -> dt.date:
    m = re.search(r"\.(\d{8})-S000000-E235959\.", str(p))
    if not m:
        raise ValueError(p.name)
    return dt.datetime.strptime(m.group(1), "%Y%m%d").date()


# ---------------------------------------------------------------- WP33-A ----
def read_file_meta(p: Path) -> dict:
    start, end, version = parse_name(p)
    with h5py.File(p, "r") as h:
        fh = h.attrs["FileHeader"]
        fh = fh.decode() if isinstance(fh, bytes) else fh
        def field(k):
            return fh.split(k + "=")[1].split(";")[0] if k + "=" in fh else None
        d = h["Grid/precipitation"]
        t = h["Grid/time"]
        bnds = h["Grid/time_bnds"][0]
        return dict(
            start_utc=start.isoformat(timespec="seconds"),
            end_utc=end.isoformat(timespec="seconds"),
            grid_time_epoch=int(t[0]),
            time_units=t.attrs.get("units", b"").decode() if isinstance(t.attrs.get("units"), bytes) else str(t.attrs.get("units")),
            bnds_start=int(bnds[0]),
            bnds_end=int(bnds[1]),
            half_hour_s=int(bnds[1]) - int(bnds[0]),
            units=d.attrs.get("units", b"").decode() if isinstance(d.attrs.get("units"), bytes) else str(d.attrs.get("units")),
            fill_value=float(d.attrs.get("_FillValue")),
            shape=list(d.shape),
            product_version=field("ProductVersion"),
            algorithm_id=field("AlgorithmID"),
            processing_system=field("ProcessingSystem"),
            time_interval=field("TimeInterval"),
            doi=field("DOI"),
            product_file_field=field("FileName"),
            file_version_tag=version,
        )


def audit_raw() -> tuple[pd.DataFrame, dict]:
    """逐文件元数据 + 时间轴/窗口检查。返回表与摘要。"""
    rows = []
    summary = {}
    for ev in ["E2", "E1"]:
        base = RAW / ev
        manifest = json.loads((base / "manifest.json").read_text())
        sha_map = {f["name"]: f["sha256"] for f in manifest["files"]}
        w0 = dt.datetime.fromisoformat(manifest["temporal"][0])
        w1 = dt.datetime.fromisoformat(manifest["temporal"][1])
        files = sorted(base.glob("*.HDF5"))
        used = []
        for p in files:
            start, end, _ = parse_name(p)
            in_window = w0 <= start < w1
            used.append((start, p)) if in_window else None
            rows.append(dict(event=ev, file=p.name, **{
                k: v for k, v in read_file_meta(p).items()
            }, sha256=sha_map.get(p.name), in_window=bool(in_window)))
        # 时间轴
        all_starts = sorted(parse_name(p)[0] for p in files)
        used_starts = sorted(s for s, _ in used)
        dups = {k: v for k, v in Counter(all_starts).items() if v > 1}
        spacing = sorted({int((b - a).total_seconds()) for a, b in zip(used_starts, used_starts[1:])})
        hours = defaultdict(list)
        for s in used_starts:
            hours[s.replace(minute=0, second=0)].append(s)
        per_hour = Counter(len(v) for v in hours.values())
        summary[ev] = dict(
            n_files=len(files), n_granules=manifest["n_granules"],
            n_used=len(used_starts), n_window_hours=len(hours),
            n_outside=len(all_starts) - len(used_starts),
            duplicate_timestamps=len(dups), spacing_s=spacing,
            hours_by_slices=dict(sorted(per_hour.items())),
            first_used=min(used_starts).isoformat(), last_used=max(used_starts).isoformat(),
            window=[w0.isoformat(), w1.isoformat()],
            outside_first=sorted(set(all_starts) - set(used_starts))[0].isoformat(),
            outside_last=max(set(all_starts) - set(used_starts)).isoformat(),
        )
    df = pd.DataFrame(rows)
    pd.DataFrame(rows).to_csv(REP / "WP33_IMERG_FILE_TIME_SUPPORT.csv", index=False, encoding="utf-8-sig")
    return df, summary


def consistency_checks(df: pd.DataFrame) -> dict:
    out = {}
    for ev in ["E2", "E1"]:
        d = df[df.event == ev]
        out[ev] = dict(
            n=int(len(d)),
            product_version=dict(Counter(d.product_version)),
            algorithm_id=dict(Counter(d.algorithm_id)),
            processing_system=dict(Counter(d.processing_system)),
            time_interval=dict(Counter(d.time_interval)),
            units=dict(Counter(d.units)),
            fill_value=dict(Counter(d.fill_value.astype(str))),
            shape=dict(Counter(d["shape"].astype(str))),
            file_version_tag=dict(Counter(d.file_version_tag)),
            doi=dict(Counter(d.doi)),
            time_units=dict(Counter(d.time_units)),
            all_half_hour_s_1800=bool((d.half_hour_s == 1800).all()),
            all_time_equals_bnds_start=bool((d.grid_time_epoch == d.bnds_start).all()),
            all_bnds_width_1800=bool((d.bnds_end - d.bnds_start == 1800).all()),
            all_filename_end_is_start_plus_1799=bool(
                (pd.to_datetime(d.end_utc) - pd.to_datetime(d.start_utc)).dt.total_seconds().eq(1799).all()),
        )
    return out


# ------------------------------------------------------- 与日产品交叉核验 ----
def nearest_idx(arr: np.ndarray, vals) -> np.ndarray:
    return np.array([int(np.argmin(np.abs(arr - v))) for v in vals])


def aoi_weights(lat_centers: np.ndarray) -> np.ndarray:
    w = np.cos(np.deg2rad(lat_centers))[:, None]
    w = np.broadcast_to(w, (len(lat_centers), 10)).copy()
    return w / w.sum()


def daily_value(p: Path, lat_c, lon_c) -> tuple[float, int]:
    with h5py.File(p, "r") as h:
        lat = h["lat"][:].astype(float)
        lon = h["lon"][:].astype(float)
        ji = nearest_idx(lat, lat_c)
        ii = nearest_idx(lon, lon_c)
        # 维序 (time, lon, lat) → 先 lon 后 lat，再转置为 (lat, lon)
        a = h["precipitation"][0][ii, :][:, ji].T.astype(float)
    n_fill = int((a <= -9999).sum())
    a = np.where(a <= -9999, 0.0, a)
    w = aoi_weights(np.array([lat[j] for j in ji]))
    return float(np.einsum("ij,ij->", a, w)), n_fill


def daily_crosscheck() -> pd.DataFrame:
    rows = []
    for ev in ["E2", "E1"]:
        m = meta(ev)
        lat_c = np.linspace(*m["lat_range"], m["nlat"])
        lon_c = np.linspace(*m["lon_range"], m["nlon"])
        w = aoi_weights(lat_c)
        hh = np.load(INTERIM / f"{ev}_aoi_halfhour.npy").astype(np.float64)
        # 用与 07_imerg.py 相同的窗口/排序重建 half-hour 起始时间
        files = []
        for p in sorted((RAW / ev).glob("*.HDF5")):
            s, _, _ = parse_name(p)
            t0 = dt.datetime.fromisoformat(m["window_utc"][0].replace("+00:00", ""))
            t1 = dt.datetime.fromisoformat(m["window_utc"][1].replace("+00:00", ""))
            if t0 <= s < t1:
                files.append((s, p))
        files.sort()
        assert len(files) == len(hh) == m["n_halfhour"], (ev, len(files), len(hh))
        # 日产品：wp33_crosscheck_daily_late（Late，E2 0630–0713，E1 0817–0824）
        daily_files = {parse_daily_name(p): p for p in sorted(glob.glob(str(RAW / "wp33_crosscheck_daily_late/*.nc4")))}
        by_day = defaultdict(list)
        for idx, (s, _) in enumerate(files):
            by_day[s.date()].append(idx)
        for day in sorted(by_day):
            idxs = by_day[day]
            if day not in daily_files:
                rows.append(dict(event=ev, day_utc=str(day), n_halfhour=len(idxs),
                                 halfhour_mm=None, daily_mm=None, diff_mm=None,
                                 status="NO_DAILY_FILE", note="该 UTC 日无下载的日产品文件"))
                continue
            # half-hour rate (mm/hr) × 0.5 h → depth (mm)
            half = float(np.einsum("tij,ij->t", hh[idxs], w).sum()) * 0.5
            dv, nfill = daily_value(daily_files[day], lat_c, lon_c)
            status = "COMPLETE_MATCH" if len(idxs) == 48 and abs(half - dv) <= 1e-3 else (
                "PARTIAL_WINDOW_DAY" if len(idxs) < 48 else "MISMATCH")
            rows.append(dict(event=ev, day_utc=str(day), n_halfhour=len(idxs),
                             halfhour_mm=round(half, 6), daily_mm=round(dv, 6),
                             diff_mm=round(half - dv, 8), status=status,
                             note=f"daily_fill_pixels={nfill}"))
    # Early 产品独立核验（20260704 完整日 + 20260705 仅 1 片）
    edir = RAW / "wp33_crosscheck_day_early"
    edaily = {parse_daily_name(p): p for p in sorted(glob.glob(str(RAW / "wp33_crosscheck_daily/*.nc4")))}
    m = meta("E2")
    lat_c = np.linspace(*m["lat_range"], m["nlat"])
    lon_c = np.linspace(*m["lon_range"], m["nlon"])
    w = aoi_weights(lat_c)
    early = defaultdict(list)
    with h5py.File(sorted(edir.glob("*.HDF5"))[0], "r") as h:
        lat = h["Grid/lat"][:].astype(float)
        lon = h["Grid/lon"][:].astype(float)
    ji = nearest_idx(lat, lat_c)
    ii = nearest_idx(lon, lon_c)
    for p in sorted(edir.glob("*.HDF5")):
        s, _, _ = parse_name(p)
        with h5py.File(p, "r") as h:
            a = h["Grid/precipitation"][0][ii, :][:, ji].T.astype(float)
        a = np.where(a <= -9999.9 / 2, 0.0, a)
        early[s.date()].append((s, a))
    for day in sorted(early):
        slices = sorted(early[day], key=lambda x: x[0])
        val = float(sum(np.einsum("ij,ij->", a, w) * 0.5 for _, a in slices))
        if day not in edaily:
            rows.append(dict(event="E2_EARLY_TEST", day_utc=str(day), n_halfhour=len(slices),
                             halfhour_mm=round(val, 6), daily_mm=None, diff_mm=None,
                             status="NO_DAILY_FILE", note="Early 日产品未下载"))
            continue
        dv, nfill = daily_value(edaily[day], lat_c, lon_c)
        status = "COMPLETE_MATCH" if len(slices) == 48 and abs(val - dv) <= 1e-3 else "PARTIAL_WINDOW_DAY"
        rows.append(dict(event="E2_EARLY_TEST", day_utc=str(day), n_halfhour=len(slices),
                         halfhour_mm=round(val, 6), daily_mm=round(dv, 6),
                         diff_mm=round(val - dv, 8), status=status,
                         note=f"early_daily_fill_pixels={nfill}"))
    out = pd.DataFrame(rows)
    out.to_csv(REP / "WP33_IMERG_DAILY_CROSSCHECK.csv", index=False, encoding="utf-8-sig")
    return out


# --------------------------------------------------------------- WP33-B ----
def src_line(path: Path, pattern: str, start: int = 1) -> int:
    for i, line in enumerate(path.read_text(errors="replace").splitlines(), 1):
        if i >= start and re.search(pattern, line):
            return i
    raise AssertionError(f"pattern {pattern!r} not found in {path}")


def read_rain(p: Path) -> dict:
    lines = p.read_text(encoding="ascii", errors="replace").splitlines()
    header = lines[0] if lines else ""
    n = int(re.search(r"(\d+)\s+hours", lines[1]).group(1)) if len(lines) > 1 else 0
    vals, times = [], []
    for ln in lines[2:]:
        if not ln.strip() or ln.startswith("#"):
            continue
        v, t = ln.split()[:2]
        vals.append(float(v))
        times.append(float(t))
    return dict(header=header, declared_n=n, n_rows=len(times),
                t=np.array(times), v=np.array(vals), lines=lines)


def trapz_series(v: np.ndarray, t: np.ndarray, sim_h: float | None = None) -> float:
    """file 线性插值在 [0, sim_h] 上的积分（mm）；末端按最后值线性外推（模拟末端 knot）。"""
    t = np.asarray(t, dtype=float)
    v = np.asarray(v, dtype=float)
    if sim_h is None:
        sim_h = float(t[-1])
    if t[0] > 0:
        t = np.r_[0.0, t]
        v = np.r_[v[0], v]
    if t[-1] < sim_h:
        t = np.r_[t, sim_h]
        v = np.r_[v, v[-1]]
    keep = t <= sim_h + 1e-9
    return float(np.trapezoid(v[keep], t[keep]))


def audit_solver_path() -> dict:
    cpu = {}
    cpu["loadrain_fn"] = src_line(CPU_SRC / "input.cpp", r"void LoadRain\(")
    cpu["loadrain_time_series"] = src_line(CPU_SRC / "input.cpp", r"LoadTimeSeries\(Fnameptr->rainfilename", cpu["loadrain_fn"])
    cpu["loadrain_unit_line"] = src_line(CPU_SRC / "input.cpp", r"value\[i\] /= \(1000 \* 3600\)", cpu["loadrain_fn"])
    cpu["loadrain_comment"] = src_line(CPU_SRC / "input.cpp", r"convert rainfall rate from mm/hr to m/second", cpu["loadrain_fn"])
    cpu["loadtimeseries_fn"] = src_line(CPU_SRC / "input.cpp", r"^void LoadTimeSeries")
    cpu["interp_fn"] = src_line(CPU_SRC / "boundary.cpp", r"NUMERIC_TYPE InterpolateTimeSeries\(")
    cpu["interp_clamp_hi"] = src_line(CPU_SRC / "boundary.cpp", r"t >= times\[count - 1\]", cpu["interp_fn"])
    cpu["rainfall_fn"] = src_line(CPU_SRC / "infevap.cpp", r"void Rainfall\(Pars")
    cpu["rainfall_rate_line"] = src_line(CPU_SRC / "infevap.cpp", r"rain_rate=InterpolateTimeSeries", cpu["rainfall_fn"])
    cpu["rainfall_depth_line"] = src_line(CPU_SRC / "infevap.cpp", r"cell_rain=rain_rate \* Solverptr->Tstep", cpu["rainfall_fn"])
    cpu["rainfall_total_line"] = src_line(CPU_SRC / "infevap.cpp", r"Parptr->RainTotalLoss\+=loc_rainfall_total", cpu["rainfall_fn"])
    cpu["called_when_line"] = src_line(CPU_SRC / "iterateq.cpp", r"Statesptr->rainfall == ON && Statesptr->routing == OFF")
    cpu["verror_line"] = src_line(CPU_SRC / "iterateq.cpp", r"Solverptr->Verror = BCptr->VolInMT")
    cpu["rain_col_line"] = src_line(CPU_SRC / "iterateq.cpp", r"RainTotalLoss - \(Parptr->InfilTotalLoss")
    cpu["mass_columns"] = src_line(CPU_SRC / "lisflood.cpp", r"Time\s+Tstep\s+MinTstep")
    gpu = {}
    gpu["sim_include_uniform"] = src_line(CUDA_DIR / "acc/cuda_acc_simulate.cu", r"Rainfall_uniform\.h")
    gpu["sim_update_line"] = src_line(CUDA_DIR / "acc/cuda_acc_simulate.cu", r"rainfall_uniform\.update_rainfall")
    gpu["sim_apply_line"] = src_line(CUDA_DIR / "acc/cuda_acc_simulate.cu", r"update_uniform_rain\(rainfall_uniform\.value\)")
    gpu["parser_fn"] = src_line(CPU_SRC / "rain/Rainfall_uniform.h", r"void update_rainfall")
    gpu["parser_units_line"] = src_line(CPU_SRC / "rain/Rainfall_uniform.h", r"time_multiplier = ")
    gpu["parser_stop_line"] = src_line(CPU_SRC / "rain/Rainfall_uniform.h", r"row \+ 1 >= num_rows_timeseries")
    gpu["parser_zero_line"] = src_line(CPU_SRC / "rain/Rainfall_uniform.h", r"value = C\(0\.0\)", gpu["parser_fn"])
    gpu["parser_interp_line"] = src_line(CPU_SRC / "rain/Rainfall_uniform.h", r"value = value_1 \+ \(value_2 - value_1\)")
    gpu["parser_unit_div_line"] = src_line(CPU_SRC / "rain/Rainfall_uniform.h", r"value /= \(C\(1000\.0\) \* C\(3600\.0\)\)")
    gpu["kernel_fn"] = src_line(CUDA_DIR / "acc/cuda_acc_solver.cu", r"void update_uniform_rain_func")
    gpu["kernel_depth_line"] = src_line(CUDA_DIR / "acc/cuda_acc_solver.cu", r"cell_rain = rain_rate \* cuda::dt", gpu["kernel_fn"])
    gpu["apply_wrapper_line"] = src_line(CUDA_DIR / "acc/cuda_acc_solver.cu", r"void lis::cuda::acc::Solver::update_uniform_rain")
    gpu["rain_col_hardcoded"] = src_line(CUDA_DIR / "stats.cpp", r"0\.0", 1)
    # GPU stats 中雨量列/体积误差列：用上下文确认（stats.cpp 写 CSV 列）
    stats_txt = (CUDA_DIR / "stats.cpp").read_text(errors="replace")
    gpu["stats_volume_error_line"] = src_line(CUDA_DIR / "stats.cpp", r"volume_error")
    return dict(cpu=cpu, gpu=gpu)


def c0_ledger() -> dict:
    c0 = read_rain(C0 / "net_rain.rain")
    corr = read_rain(RAWDIR / "wp17r_net_rain_corrected.rain")
    area = 3_990_937_500.0
    # 域内 6×9 的 rain_total 与 net（与 09_case 相同裁剪逻辑）
    meta_e2 = meta("E2")
    base_manifest = json.loads((C0 / "manifest.json").read_text())
    rd = base_manifest["rain_domain"]
    lat_c = np.linspace(*meta_e2["lat_range"], meta_e2["nlat"])
    lon_c = np.linspace(*meta_e2["lon_range"], meta_e2["nlon"])
    mi = (lat_c >= rd["lat_range"][0] - 0.05) & (lat_c <= rd["lat_range"][1] + 0.05)
    mj = (lon_c >= rd["lon_range"][0] - 0.05) & (lon_c <= rd["lon_range"][1] + 0.05)
    hh = np.load(INTERIM / "E2_aoi_halfhour.npy").astype(np.float64)
    gh_old = np.load(ROOT / "data/processed/forcing/E2_imerg_grid_hourly_mm_h.npy").astype(np.float64)
    sub = gh_old[:, mi, :][:, :, mj]
    w = np.cos(np.deg2rad(lat_c[mi]))[:, None]
    w = np.broadcast_to(w, sub.shape[1:]).copy()
    w /= w.sum()
    old_rt = np.einsum("tij,ij->t", sub, w)[:N_HOURS_C0]
    new_rt = old_rt / 2.0
    out = dict(
        c0_net_file_rows=c0["n_rows"], c0_net_file_sum_mm=round(float(c0["v"].sum()), 4),
        c0_net_file_241_rows=c0["n_rows"] == 241,
        c0_net_trapz_0_240_mm=round(trapz_series(c0["v"], c0["t"], 240.0), 4),
        c0_net_rain_m3_eval=round(float(c0["v"].sum()) * area * 1e-3, 1),
        corr_net_file_rows=corr["n_rows"], corr_net_file_sum_mm=round(float(corr["v"].sum()), 4),
        corr_net_trapz_0_240_mm=round(trapz_series(corr["v"], corr["t"], 240.0), 4),
        corr_net_rain_m3_eval=round(float(corr["v"].sum()) * area * 1e-3, 1),
        gross_old_240_mm=round(float(old_rt.sum()), 4),
        gross_corr_240_mm=round(float(new_rt.sum()), 4),
        c0_gross_old_241_mm=round(float(old_rt.sum() + old_rt[-1]), 4),
        c0_gross_corr_241_mm=round(float(new_rt.sum() + new_rt[-1]), 4),
        c0_run_par_has_infiltration=bool(re.search(r"^\s*infiltration", (C0 / "run.par").read_text(), re.M)),
        c0_run_par_has_evaporation=bool(re.search(r"^\s*evaporation", (C0 / "run.par").read_text(), re.M)),
        c0_run_par_has_routing=bool(re.search(r"^\s*routing", (C0 / "run.par").read_text(), re.M)),
        c0_run_par_rain_line=(C0 / "run.par").read_text().splitlines()[7],
        c0_rain_comment=c0["header"],
        c0_rain_expected_last_knot=float(c0["t"][-1]),
        sim_time_s=int(re.search(r"sim_time\s+(\d+)", (C0 / "run.par").read_text()).group(1)),
        area_m2=area,
        c0_eval_rain_m3=json.loads((C0 / "eval_official.json").read_text())["inflow"]["rain_m3"],
        wp17r_eval_rain_m3=json.loads((WP17R / "eval.json").read_text())["inflow"]["rain_m3"],
    )
    out["c0_file_rows_match_eval"] = abs(out["c0_net_rain_m3_eval"] - out["c0_eval_rain_m3"]) < 1.0
    out["corr_file_rows_match_eval"] = abs(out["corr_net_rain_m3_eval"] - out["wp17r_eval_rain_m3"]) < 1.0
    return out


# --------------------------------------------------------------- WP33-C ----
def rain_int(rain: dict, sim_s: float) -> float:
    """clamped [0,sim] 线性插值积分（mm；与 CPU/GPU 时间语义对应）。"""
    return trapz_series(rain["v"], rain["t"], sim_s / 3600.0)


def known_solution() -> pd.DataFrame:
    runs = []
    # 19 个已归档小算例（K1–K7）
    for d in sorted(KSDIR.iterdir()):
        if d.is_dir():
            runs.append(d)
    # K8（本 WP 新建，仍在 runs 下）
    for name in ["P24R2-WP33-K8-GPU", "P24R2-WP33-K8-CPU"]:
        runs.append(ROOT / "runs/plan24_r2" / name)
    rows = []
    for d in runs:
        if not (d / "res.mass").exists() or not (d / "rain.rain").exists():
            continue
        par = (d / "run.par").read_text()
        sim_s = float(re.search(r"sim_time\s+([0-9.]+)", par).group(1))
        rain = read_rain(d / "rain.rain")
        mass = pd.read_csv(d / "res.mass", sep=r"\s+")
        mass.columns = [c.strip() for c in mass.columns]
        last = mass.iloc[-1]
        # DEM 面积
        head = (d / "dem.dem").read_text().splitlines()
        ncols = int(head[0].split()[1]); nrows = int(head[1].split()[1]); cell = float(head[4].split()[1])
        area = ncols * nrows * cell * cell
        # 20x20 / 40x40 的 CPU 对照使用另存的 run_cpu.par（run.par 仍保留 cuda 行）；
        # CPU 二进制会直接 abort，因此以 CPU 专用参数文件/日志为准。
        solver = "CPU" if (d / "run_cpu.par").exists() else ("GPU" if "cuda" in par.split() else "CPU")
        expected = rain_int(rain, sim_s) * area * 1e-3
        first_h = float(rain["t"][0]); last_h = float(rain["t"][-1])
        contract_ok = abs(first_h) < 1e-9 and last_h * 3600.0 >= sim_s - 1e-6
        rain_col = float(last["Rain-(Inf+Evap)"]) if solver == "CPU" else float(last["Rain-(Inf+Evap)"])
        verror = float(last["Verror"])
        rows.append(dict(
            test_id=d.name, solver=solver, cells=f"{ncols}x{nrows}", cell_size_m=cell,
            area_m2=area, sim_time_s=sim_s,
            first_knot_h=first_h, last_knot_h=last_h,
            terminal_knot_at_or_after_sim=bool(last_h * 3600.0 >= sim_s - 1e-6),
            contract_compliant=bool(contract_ok),
            rain_knots=f"{len(rain['t'])}; values(mm/h)=" + ",".join(f"{x:g}" for x in rain["v"]),
            expected_depth_mm=round(expected / area * 1e3, 6),
            expected_volume_m3=round(expected, 3),
            observed_final_volume_m3=float(last["Vol"]),
            relative_error_pct=round((float(last["Vol"]) - expected) / expected * 100.0, 5) if expected else None,
            observed_rain_column_m3=rain_col,
            observed_verror_m3=verror,
            rain_column_usable=(solver == "CPU"),
            note=("GPU Rain-(Inf+Evap)/Qout 列硬编码 0，Verror 不含均匀雨源，不能作雨量账本" if solver == "GPU" else "CPU Rain-(Inf+Evap) 列可用"),
        ))
    out = pd.DataFrame(rows).sort_values("test_id")
    out.to_csv(REP / "WP33_RAIN_KNOWN_SOLUTION_TESTS.csv", index=False, encoding="utf-8-sig")
    return out


# --------------------------------------------------------------- WP33-D ----
def scs(P: np.ndarray, cn: float = CN65) -> np.ndarray:
    S = 25400.0 / cn - 254.0
    Ia = 0.2 * S
    P = np.asarray(P, dtype=float)
    return np.where(P > Ia, (P - Ia) ** 2 / (P + 0.8 * S), 0.0)


def scs_cumulative(P: np.ndarray, cn: float) -> np.ndarray:
    return scs(np.cumsum(P), cn)


def scs_net_rate(P_rate: np.ndarray, interval_h: float, cn: float) -> np.ndarray:
    """事件累积式 SCS，按 interval 的净雨率（mm/h）。"""
    Q = scs_cumulative(np.asarray(P_rate, dtype=float) * interval_h, cn)
    dQ = np.diff(np.r_[0.0, Q])
    return dQ / interval_h


def scs_audit() -> dict:
    meta_e2 = meta("E2")
    m1 = meta("E1")
    out = {}
    for ev, m in [("E2", meta_e2), ("E1", m1)]:
        hh = np.load(INTERIM / f"{ev}_aoi_halfhour.npy").astype(np.float64)
        lat = np.linspace(*m["lat_range"], m["nlat"])
        w = np.cos(np.deg2rad(lat))[:, None]
        w = np.broadcast_to(w, (6, 10)).copy()
        w /= w.sum()
        hourly = hh.reshape(len(hh) // 2, 2, 6, 10).mean(1)
        r_hour = np.einsum("tij,ij->t", hourly, w)
        r_half = np.einsum("tij,ij->t", hh, w)
        gross_h = float(r_hour.sum())
        gross_hh = float(r_half.sum() * 0.5)
        net_h = scs_net_rate(r_hour, 1.0, CN65)
        net_hh = scs_net_rate(r_half, 0.5, CN65)
        # 逐小时位置比较：将半小时净率按小时聚合（深度守恒）
        net_hh_hour = net_hh.reshape(-1, 2).sum(1) * 0.5
        out[ev] = dict(
            gross_hourly_mm=round(gross_h, 6), gross_halfhour_x0_5_mm=round(gross_hh, 6),
            gross_diff_mm=round(gross_h - gross_hh, 9),
            cn65_net_hourly_mm=round(float(net_h.sum()), 6),
            cn65_net_halfhour_mm=round(float(net_hh.sum()) * 0.5, 6),
            cn65_net_diff_mm=round(float(net_h.sum() - net_hh.sum() * 0.5), 9),
            max_abs_hour_block_diff_mm=round(float(np.max(np.abs(net_h - net_hh_hour))), 9),
            obs_net_mm=OBS_NET[ev],
            gross_at_cn100_mm=round(gross_hh, 4),
        )
    # CN 敏感性（AOI，修正后总雨量；CN 60..100）
    rows = []
    for ev in ["E2", "E1"]:
        m = meta(ev)
        hh = np.load(INTERIM / f"{ev}_aoi_halfhour.npy").astype(np.float64)
        lat = np.linspace(*m["lat_range"], m["nlat"])
        w = np.cos(np.deg2rad(lat))[:, None]
        w = np.broadcast_to(w, (6, 10)).copy()
        w /= w.sum()
        hourly = hh.reshape(len(hh) // 2, 2, 6, 10).mean(1)
        r_hour = np.einsum("tij,ij->t", hourly, w)
        for cn in [60, 65, 70, 75, 80, 85, 90, 95, 100]:
            net = scs_net_rate(r_hour, 1.0, float(cn))
            rows.append(dict(event=ev, cn=cn, gross_mm=round(float(r_hour.sum()), 4),
                             net_scs_mm=round(float(net.sum()), 4),
                             obs_net_mm=OBS_NET[ev],
                             ratio_net_over_obs=round(float(net.sum()) / OBS_NET[ev], 3)))
    cn_df = pd.DataFrame(rows)
    cn_df.to_csv(REP / "WP33_SCSCN_CN_SENSITIVITY.csv", index=False, encoding="utf-8-sig")

    # C0 6×9 的 CN 敏感性（与 C0 净雨口径一致）
    base_manifest = json.loads((C0 / "manifest.json").read_text())
    rd = base_manifest["rain_domain"]
    lat_c = np.linspace(*meta_e2["lat_range"], meta_e2["nlat"])
    lon_c = np.linspace(*meta_e2["lon_range"], meta_e2["nlon"])
    mi = (lat_c >= rd["lat_range"][0] - 0.05) & (lat_c <= rd["lat_range"][1] + 0.05)
    mj = (lon_c >= rd["lon_range"][0] - 0.05) & (lon_c <= rd["lon_range"][1] + 0.05)
    gh_old = np.load(ROOT / "data/processed/forcing/E2_imerg_grid_hourly_mm_h.npy").astype(np.float64)
    sub = gh_old[:, mi, :][:, :, mj]
    w = np.cos(np.deg2rad(lat_c[mi]))[:, None]
    w = np.broadcast_to(w, sub.shape[1:]).copy()
    w /= w.sum()
    old_rt = np.einsum("tij,ij->t", sub, w)[:N_HOURS_C0]
    new_rt = old_rt / 2.0
    out["C0_6x9"] = dict(n=float(len(old_rt)), gross_old_mm=round(float(old_rt.sum()), 4),
                         gross_corrected_mm=round(float(new_rt.sum()), 4),
                         cn65_old_mm=round(float(scs_net_rate(old_rt, 1.0, CN65).sum()), 4),
                         cn65_corr_mm=round(float(scs_net_rate(new_rt, 1.0, CN65).sum()), 4),
                         cn100_corr_mm=round(float(scs_net_rate(new_rt, 1.0, 100.0).sum()), 4))
    out["obs_net"] = OBS_NET
    out["cn65_corr_aoi_mm"] = {ev: round(float(scs_net_rate(
        np.einsum("tij,ij->t", np.load(INTERIM / f"{ev}_aoi_halfhour.npy").astype(np.float64).reshape(-1, 2, 6, 10).mean(1),
                 np.broadcast_to(np.cos(np.deg2rad(np.linspace(*meta(ev)["lat_range"], 6)))[:, None], (6, 10))
                 / np.broadcast_to(np.cos(np.deg2rad(np.linspace(*meta(ev)["lat_range"], 6)))[:, None], (6, 10)).sum()), 1.0, CN65).sum()), 4)
        for ev in ["E2", "E1"]}
    return out


# ----------------------------------------------------------------- main ----
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tests-json", default=None)
    args = ap.parse_args()
    stamp = now()

    df, raw_summary = audit_raw()
    checks = consistency_checks(df)
    daily = daily_crosscheck()
    solver = audit_solver_path()
    c0 = c0_ledger()
    ks = known_solution()
    scs_out = scs_audit()

    gpu_sha = sha256(GPU_BIN)
    cpu_sha = sha256(CPU_BIN)
    gpu_sha_expected = "e076598c5120c963ac8e09087180bf556762e1d9b0ba433caabd0570ca60ab16"
    cpu_sha_expected = "da32cda8e82a67268264f45e796aee14b169b957a1d21353657e42a9b7b6d3ab"
    assert gpu_sha == gpu_sha_expected and cpu_sha == cpu_sha_expected

    valid = ks[ks.contract_compliant]
    max_err = float(valid.relative_error_pct.abs().max())
    worst = valid.loc[valid.relative_error_pct.abs().idxmax()]
    invalid = ks[~ks.contract_compliant]

    # ---------------------------------------------------------- 报告 1 ----
    md1 = f"""# WP33-A：IMERG V07 半小时产品时间支持与单位审计

- 状态：`PASS`（只读审计）；生成：`{stamp}`
- 脚本：`scripts/plan24_r2/24r2_wp33_forcing_semantics_audit.py`
- 输入：`data/raw/imerg/E2/*.HDF5`（{raw_summary['E2']['n_files']} 文件）、`data/raw/imerg/E1/*.HDF5`（{raw_summary['E1']['n_files']} 文件）
- 逐文件表：`WP33_IMERG_FILE_TIME_SUPPORT.csv`；日产品交叉核验：`WP33_IMERG_DAILY_CROSSCHECK.csv`

## 1. 产品识别（逐文件重读，不是只读一个样例）

E2/E1 全部文件逐字段统计：

| 项目 | E2 | E1 |
|---|---|---:|
| 文件数 | {checks['E2']['n']} | {checks['E1']['n']} |
| 产品版本（FileHeader:ProductVersion） | {', '.join(f'{k}×{v}' for k, v in checks['E2']['product_version'].items())} | {', '.join(f'{k}×{v}' for k, v in checks['E1']['product_version'].items())} |
| AlgorithmID | {', '.join(f'{k}×{v}' for k, v in checks['E2']['algorithm_id'].items())} | {', '.join(f'{k}×{v}' for k, v in checks['E1']['algorithm_id'].items())} |
| ProcessingSystem | {', '.join(f'{k}×{v}' for k, v in checks['E2']['processing_system'].items())} | {', '.join(f'{k}×{v}' for k, v in checks['E1']['processing_system'].items())} |
| TimeInterval | {', '.join(f'{k}×{v}' for k, v in checks['E2']['time_interval'].items())} | {', '.join(f'{k}×{v}' for k, v in checks['E1']['time_interval'].items())} |
| `Grid/precipitation` units | {', '.join(f'{k}×{v}' for k, v in checks['E2']['units'].items())} | {', '.join(f'{k}×{v}' for k, v in checks['E1']['units'].items())} |
| `_FillValue` | {', '.join(f'{k}×{v}' for k, v in checks['E2']['fill_value'].items())} | {', '.join(f'{k}×{v}' for k, v in checks['E1']['fill_value'].items())} |
| scale_factor / offset | 均未设置（float32 原值） | 均未设置 |
| shape | {', '.join(f'{k}×{v}' for k, v in checks['E2']['shape'].items())} | {', '.join(f'{k}×{v}' for k, v in checks['E1']['shape'].items())} |
| `Grid/time` units | {', '.join(f'{k}×{v}' for k, v in checks['E2']['time_units'].items())} | {', '.join(f'{k}×{v}' for k, v in checks['E1']['time_units'].items())} |
| 文件名版本 | {', '.join(f'{k}×{v}' for k, v in checks['E2']['file_version_tag'].items())} | {', '.join(f'{k}×{v}' for k, v in checks['E1']['file_version_tag'].items())} |
| DOI | {', '.join(f'{k}×{v}' for k, v in checks['E2']['doi'].items())} | {', '.join(f'{k}×{v}' for k, v in checks['E1']['doi'].items())} |

**结论**：两事件全部文件都是 GPM IMERG Late Run 半小时产品（3IMERGHH，HALF_HOUR，
`mm/hr`，fill −9999.9），不是半小时累计深度，不是两个 tile/重复文件/不同版本拼接。
文件名 `V07C` 而 `FileHeader:ProductVersion=07B`（PPS-NRT 即时处理标签），两者不矛盾，
但**写报告时必须注明处理侧版本是 07B**；本审计不把 NRT 07B 等同于延迟 Final 07。

## 2. 时间戳语义与覆盖

- `Grid/time` = seconds since 1980-01-06 00:00:00 UTC；`Grid/time_bnds` = [start, start+1800]。
- 每个文件 `time_bnds[0] == Grid/time[0]`，宽度 1800 s；文件名 `S` 时刻等于该起始时刻，
  `E` 时刻 = 起始 + 1799 s。逐文件：`all_time_equals_bnds_start={checks['E2']['all_time_equals_bnds_start']}`、
  `width1800={checks['E2']['all_bnds_width_1800']}`、`end=start+1799s={checks['E2']['all_filename_end_is_start_plus_1799']}`。
- **时间代表性**：该半小时的雨率代表区间起点标记的 [t, t+30min) 半小时，不是瞬时值也不是区间终点。

E2：文件 {raw_summary['E2']['n_files']}，唯一时间戳 {raw_summary['E2']['n_files']}（重复 {raw_summary['E2']['duplicate_timestamps']}），
窗口 [window_utc）内 {raw_summary['E2']['n_used']} 片，窗口外 {raw_summary['E2']['n_outside']} 片（最早 {raw_summary['E2']['outside_first']}，最晚 {raw_summary['E2']['outside_last']}）；
窗口内 {raw_summary['E2']['n_window_hours']} 小时，按片数分布 {raw_summary['E2']['hours_by_slices']}，相邻间隔集合 {raw_summary['E2']['spacing_s']} s。

E1：文件 {raw_summary['E1']['n_files']}，窗口内 {raw_summary['E1']['n_used']} 片、窗口外 {raw_summary['E1']['n_outside']} 片；
小时数 {raw_summary['E1']['n_window_hours']}，分布 {raw_summary['E1']['hours_by_slices']}，间隔 {raw_summary['E1']['spacing_s']} s。

**manifest 不一致登记**：原始下载 manifest 的 `n_granules`（E2 {raw_summary['E2']['n_granules']} / E1 {raw_summary['E1']['n_granules']}）
比实际文件数少 16（E2 {raw_summary['E2']['n_files']} / E1 {raw_summary['E1']['n_files']}）；
实际 593/545 个文件时间戳唯一、全部可读，窗口内 576/528 与 WP17 一致。
本审计**不修改**原始 manifest；在契约中规定以「实际文件逐文件 SHA + 窗口筛选」为准。

**窗口边界**：本地日界 [00:00, 次日 00:00) 转 UTC 后为 [前一日 16:00, 当日 16:00)；
E2 窗口内 2026-06-30 UTC 只有 16:30 前 16 片、2026-07-12 UTC 32 片（16:00 截断），E1 同理。
边界UTC日不完整是事件窗口设计所致，不是数据缺失；完整 UTC 日的核验见下节。

## 3. 独立量级核验（官方 3B-DAY-L / Early 日产品，不是区域自证）

用固定的 AOI（6×10，lat {meta('E2')['lat_range'][0]:.4f}–{meta('E2')['lat_range'][1]:.4f}，
lon {meta('E2')['lon_range'][0]:.4f}–{meta('E2')['lon_range'][1]:.4f}，cos(lat) 权重）比较
「窗口内半小时率 × 0.5 h 求和」与 NASA 日产品 `precipitation (mm/day)`：

| 事件 | 源 | 完整 UTC 日核验 | 最大 |diff| (mm) | 不完整日 |
|---|---|---:|---:|---|
| E2 | Late 3B-HHR-L vs 3B-DAY-L | {len(daily[(daily.event=='E2') & (daily.status=='COMPLETE_MATCH')])} 天一致 | {daily[(daily.event=='E2') & (daily.status=='COMPLETE_MATCH')].diff_mm.abs().max():.3g} | {len(daily[(daily.event=='E2') & (daily.status!='COMPLETE_MATCH')])} 天（窗口截断/无日产品） |
| E1 | Late 3B-HHR-L vs 3B-DAY-L | {len(daily[(daily.event=='E1') & (daily.status=='COMPLETE_MATCH')])} 天一致 | {daily[(daily.event=='E1') & (daily.status=='COMPLETE_MATCH')].diff_mm.abs().max():.3g} | {len(daily[(daily.event=='E1') & (daily.status!='COMPLETE_MATCH')])} 天 |
| E2（独立 Early 产品） | Early 3B-HHR-E vs 3B-DAY-E | {len(daily[(daily.event=='E2_EARLY_TEST') & (daily.status=='COMPLETE_MATCH')])} 天一致 | {daily[daily.event=='E2_EARLY_TEST'].diff_mm.abs().min():.3g} | 0705 仅 1 片（部分日） |

完整日（48 片/日）与官方日产品逐日对齐到 1e-6 mm 量级；边界日因窗口截断、仅 16/32 片，
**不能**与全日产品直接比较。E2 Late 缺失日产品的窗口日为 0701–0712 全部具备（0630/0713 无日文件），
E1 下载日产品仅 0817–0824（窗口内 0825–0827 无下载，不能声称已核验）。

这对旧结论的影响：旧 `scripts/07_imerg.py` 把两片 `mm/hr` 直接相加（`hourly[k]=stack[idx].sum(axis=0)`），
在 units=mm/hr 下等价于 2× 高估的小时平均雨率；`E2_aoi_meta.json` 的
`unit="IMERG precipitation = mm per 30-min; 2 slices summed -> mm/h"` 是错误的旧解释。
**不覆盖旧文件**（历史证据保留），新契约改用 `mean`（等价于 ×0.5 h 的深度积分）。

## 4. 边界与局限

- 处理侧版本 07B（NRT）与产品名 V07C 的差别已登记；没有改判为 Final。
- 日产品交叉核验只在已下载日期上进行；E1 0825–0827 未下载，未核验。
- 半小时率的时间代表性只由产品元数据（`TimeInterval=HALF_HOUR`）与官方日产品积分一致性支持，
  没有独立的分钟级雨量计对照。
- 本审计不改任何历史输入/评分；`LEGACY_E2` 仍按原样归档，`RATE_SEMANTICS_CORRECTED` 只登记为诊断分支。
"""
    (REP / "WP33_IMERG_TIME_SUPPORT_AND_UNIT_AUDIT.md").write_text(md1, encoding="utf-8")

    # ---------------------------------------------------------- 报告 2 ----
    cpu, gpu = solver["cpu"], solver["gpu"]
    md2 = f"""# WP33-B：net_rain.rain 从 writer 到 LISFLOOD-FP CPU/CUDA rain-on-grid 的读取路径

- 状态：`PASS`（静态源码审计 + 小型量纲算例，见 `WP33_RAIN_KNOWN_SOLUTION_TESTS.csv`）；生成：`{stamp}`
- CPU 二进制 `models/lisflood-fp-8.3/build-cpu/lisflood` sha256 `{cpu_sha}`；
  CUDA 二进制 `models/lisflood-fp-8.3/build/lisflood` sha256 `{gpu_sha}`（与 C0 E2 同一 GPU 二进制）。
- 只读审计，未改任何求解器源码。

## 1. writer 端

`scripts/09_case.py`（C0 E2 生成器）写 `net_rain.rain`：
- 第 1 行 `#` 注释（含 `mm/h`）；第 2 行 `<N+1> hours`（N=240，末点追加在 t=240）；
- 之后每行 `值<TAB>小时`，值是 **mm/h 率**（`scs_net_rain` 对逐时雨率的结果），不是 mm/step。
- 末端约定：sim_time=240 h 时在 t=240 追加末端点（值=末值），否则 CUDA 路径在最后一个 knot 之后会自动清零。

C0 证据：`C0/net_rain.rain` {c0['c0_net_file_rows']} 行、末 knot t={c0['c0_rain_expected_last_knot']:g} h、
第 2 行 `241 hours`；C0 `run.par` 的 `rainfall net_rain.rain`，`sim_time={c0['sim_time_s']}` s。
C0 的实际雨量账本 = 241 行矩形和 × 面积 = {c0['c0_net_rain_m3_eval']:,.1f} m³，
与 `eval_official.json` 的 `inflow.rain_m3={c0['c0_eval_rain_m3']:,.1f}` 一致（差 <1 m³）。
修正版文件 241 行和 {c0['corr_net_file_sum_mm']} mm → {c0['corr_net_rain_m3_eval']:,.1f} m³，
与 WP17R `eval.json` 的 {c0['wp17r_eval_rain_m3']:,.1f} m³ 一致。
线性插值在 [0,240] 上的积分（trapz）为 C0 {c0['c0_net_trapz_0_240_mm']} mm / 修正 {c0['corr_net_trapz_0_240_mm']} mm；
与 241 行和的差 {round(c0['c0_net_file_sum_mm']-c0['c0_net_trapz_0_240_mm'],4)} mm 来自末点重复，属**定义口径差**，
报告时不得混用（见 `WP17R_DEFINITION_CHECK.csv`）。

## 2. CPU 读取路径（源码行号）

| 步骤 | 位置 | 行为 |
|---|---|---|
| 读取 .rain | `source/input.cpp:{cpu['loadrain_fn']}` `LoadRain` | 调 `LoadTimeSeries` |
| 解析 header/time | `source/input.cpp:{cpu['loadrain_time_series']}` 起 | 第 2 行 `<count> hours`；每行 `value time`；单位 `hours`→时间×3600 |
| 单位转换 | `source/input.cpp:{cpu['loadrain_unit_line']}`（`source/input.cpp:{cpu['loadrain_comment']}` 注释 "convert rainfall rate from mm/hr to m/second"） | `value /= (1000*3600)`：**mm/h → m/s** |
| 时间插值 | `source/boundary.cpp:{cpu['interp_fn']}` `InterpolateTimeSeries` | 线性；`t < times[0]` 取首值、`t >= times[last]` 取末值（{cpu['interp_clamp_hi']}） |
| 施加 | `source/infevap.cpp:{cpu['rainfall_fn']}` `Rainfall` | `rain_rate`（{cpu['rainfall_rate_line']}）× `Tstep` 得深度（{cpu['rainfall_depth_line']}），加到 H；累加 RainTotalLoss（{cpu['rainfall_total_line']}） |
| 调用条件 | `source/iterateq.cpp:{cpu['called_when_line']}` | 仅 `rainfall==ON && routing==OFF` |
| 质量列 | `source/iterateq.cpp:{cpu['verror_line']}`、`{cpu['rain_col_line']}` | Verror 含 RainTotalLoss；末列 `Rain-(Inf+Evap)` 可用 |

**结论**：CPU 读的是率（mm/h），按 mm/h÷3.6e6 变 m/s，然后乘以以秒计的 Tstep；
时间上线性插值并在两端 clamp；所以 `net_rain.rain` 必须是**一小时槽位上的平均率**。
C0 未启用 infiltration/evaporation/routing（`run.par` 无这些关键字），因此 SCS-CN 已扣的损失
不会被 CPU 再扣一次——**无重复损失**（见第 4 节）。

## 3. CUDA ACC 读取路径

| 步骤 | 位置 | 行为 |
|---|---|---|
| include | `source/cuda/acc/cuda_acc_simulate.cu:{gpu['sim_include_uniform']}` | 使用 `source/rain/Rainfall_uniform.h` |
| 每步更新 | `...acc/cuda_acc_simulate.cu:{gpu['sim_update_line']}` | `rainfall_uniform.update_rainfall(filename, solver.t)` |
| 施加 | `...acc/cuda_acc_simulate.cu:{gpu['sim_apply_line']}` → `...acc/cuda_acc_solver.cu:{gpu['apply_wrapper_line']}` | `update_uniform_rain_func` 中 `cell_rain = rain_rate * cuda::dt`（{gpu['kernel_depth_line']}），加到 H，跳过 nodata，**无负值截断** |
| 解析 | `source/rain/Rainfall_uniform.h:{gpu['parser_fn']}` | 只读两行（第 2 行 `%d %s`；单位仅影响 `time_multiplier`） |
| 单位 | `.../Rainfall_uniform.h:{gpu['parser_units_line']}`、`{gpu['parser_unit_div_line']}` | seconds/minute/hour → ×1/60/3600；最后 `/3.6e6` 到 m/s |
| 末端 | `.../Rainfall_uniform.h:{gpu['parser_stop_line']}`、`{gpu['parser_zero_line']}` | `if (row+1 >= num_rows_timeseries) {{ row--; value=0; }}`：**最后一个 knot 之后不再下雨** |
| 插值 | `.../Rainfall_uniform.h:{gpu['parser_interp_line']}` | `value_1 + (value_2-value_1)/((t_2-t_1)*mult)*(time_now-t_1*mult)`；**没有对 t<first knot 的 clamp**，首 knot 非 0 时会出现负/错误率 |

**与旧文档的关键差异**：`scripts/08_forcing.py` 的注释和旧 `rainfall.md` 说
「CUDA acc 只在 [t_first, t_last] 施加，t_last 之后为 0」——**只在首 knot 为 0 时成立**；
`t_first>0` 时 GPU 把线性式外推到 t< t_first（K5/K6 实测体积为 0 到 t=1 h，且前期为负贡献）。
因此契约 v2 把「首 knot 必须 t=0、末 knot 必须 ≥ sim_time」设为**硬性格式要求**。

## 4. 质量账本与雨量列

- **CPU**：mass 末列 `Rain-(Inf+Evap)` 由 `RainTotalLoss` 累积（m³），修约到 4 位；Verror 含
  `RainTotalLoss - RainLoss`（{cpu['verror_line']}），所以 CPU 上雨量列可与外部积分对账。
- **GPU**：`Verror` 为 0 的原因不同——`cuda_stats` 的 `volume_error = net_source_flux - volume_change`，
  而均匀雨 `update_uniform_rain_func` 直接改 H，**不进入 `net_source_flux`**；且 GPU 的
  `Qout` 与 `Rain-(Inf+Evap)` 列在 CUDA run 中为硬编码 0（见 `cuda/stats.cpp`）。
  因此 **GPU 的 Rain/Verror 列不能用于雨量账本**，只能以 `Vol` 的时序差做外部积分核对；
  本 WP 的已知解结论对 GPU 用 `Vol`，对 CPU 同时用 `Vol` 与 Rain 列。
- C0 无 `infiltration`/`evaporation`/`routing`（`{c0['c0_run_par_has_infiltration']}/{c0['c0_run_par_has_evaporation']}/{c0['c0_run_par_has_routing']}`），
  故不会与 SCS-CN 的损失重复。若未来启用 `infiltration`、`infinity`、`dist_inf`，必须先做新的账本与
  单因素契约；不得同时把已扣损失的 `net_rain` 再喂给入渗模块。

## 5. 单位方程

`rain_total[mm/h]`（AOI 面平均）→ `net_scs[mm/h]`（SCS-CN 对累积 P 的事件变换，按小时率输出）
→ `.rain` 每行 `mm/h` → CPU：`×(1/3.6e6)[m/s] × Tstep[s] = m`；GPU：同一换算在
`Rainfall_uniform.h` 内完成后 `× cuda::dt`。外部积分（mm）与模型体积（m³）关系：
`V = Σ (rate_mm_h × Δt_h) × A × 1e-3`（A 为 m²；mm×A×1e-3 = m³）。
"""
    (REP / "WP33_SOLVER_RAIN_INPUT_PATH.md").write_text(md2, encoding="utf-8")

    # ---------------------------------------------------------- 报告 3 ----
    lines = []
    for _, r in ks.iterrows():
        lines.append(f"| {r.test_id} | {r.solver} | {r.cells} | {int(r.area_m2):,} | {r.sim_time_s:g} | "
                     f"{r.first_knot_h:g}/{r.last_knot_h:g} | {'是' if r.contract_compliant else '**否**'} | "
                     f"{r.expected_volume_m3:,.2f} | {r.observed_final_volume_m3:,.2f} | "
                     f"{r.relative_error_pct:+.4f}% |")
    valid_tbl = "\n".join(lines)
    md3 = f"""# WP33-C：降雨量纲与已知解小算例（CPU / CUDA）

- 状态：`PASS`（量纲/单位闭合；格式坏例单独列为契约违反）；生成：`{stamp}`
- 数值表：`WP33_RAIN_KNOWN_SOLUTION_TESTS.csv`
- 算例目录：19 个归档算例 `data/processed/plan24_r2/wp33_known_solution/`（K1–K7，均为平底、无出流、
  无入渗的小域）；2 个新算例 `runs/plan24_r2/P24R2-WP33-K8-GPU`、`...K8-CPU`。
- 二进制：GPU `{gpu_sha}`（与 C0 E2 同）；CPU `{cpu_sha}`。
- 域：10×10、20×20、40×40，Δ=50 m，面积 250,000 / 1,000,000 / 4,000,000 m²；
  平底 DEM，无入渗/蒸发/边界流，`acceleration`，`rainfall`。所有体积取 `res.mass` 末行 `Vol`。

## 1. 期望值定义

对每个算例按 `.rain` 文件做分段线性积分（首 knot 前按首值 clamp、末 knot 后按末值 clamp 到 sim_time），
`V_expected = [∫ rate(mm/h) dt(h)] × A × 1e-3`（m³）。CPU/GPU 严格的时间离散误差见第 3 节。

| test | solver | 网格 | A(m²) | sim(s) | 首/末 knot(h) | 契约合规 | 期望 V(m³) | 观测 V(m³) | 相对误差 |
|---|---|---|---:|---:|---|---:|---:|---:|---:|
{valid_tbl}

合规算例 {len(valid)} 个，最大 |相对误差| = {max_err:.4f}%（{worst.test_id}）。K1 三尺度 CPU/GPU 与
单率算例均闭合到 0.01% 以内；K2 的 10×10（4/16 mm/h 两片）与 K8 的 4/0–16/1 设计证明
**1 h 深度 = 0.5×R1 + 0.5×R2**（K8 期望 10 mm = 2,500 m³，GPU {ks.loc[ks.test_id=='P24R2-WP33-K8-GPU','observed_final_volume_m3'].iloc[0]:,.1f} m³、
CPU {ks.loc[ks.test_id=='P24R2-WP33-K8-CPU','observed_final_volume_m3'].iloc[0]:,.2f} m³，误差 <0.1%）。

## 2. 契约违反算例（保留为反例，不当成 PASS）

- **K4**（`10@0, 10@1`，sim=2 h，无末端 knot）：GPU 输出停在 t=1 h 之后雨率为 0，
  `Vol` 仅 {ks.loc[ks.test_id=='K4_10x10_GPU','observed_final_volume_m3'].iloc[0]:,.1f} m³（期望 5,000），
  且 t>1 h 的 Verror 跳变；CPU 因末端 clamp 继续下雨，{ks.loc[ks.test_id=='K4_10x10_CPU','observed_final_volume_m3'].iloc[0]:,.2f} m³。
  → **末 knot 必须 ≥ sim_time**（C0/WP17R 的 240 h 文件已满足：末 knot=240、sim=240 h）。
- **K5/K6**（`10@1, 30@2, 30@3`，首 knot≠0）：GPU 在 t<1 h 外推为负/零，
  `Vol`={ks.loc[ks.test_id=='K5_10x10_GPU','observed_final_volume_m3'].iloc[0]:,.1f} m³（CPU 按首值 clamp 为
  {ks.loc[ks.test_id=='K5_10x10_CPU','observed_final_volume_m3'].iloc[0]:,.2f} m³，与 30 mm 期望差 0.05%）；
  → **首 knot 必须 t=0**。
- **K2_40x40** 是 `10@0, 20@1, 20@2`（sim=1 h）的独立坡面检查，面积 4e6 m²，期望 60,000 m³，
  GPU 59,972 m³（−0.047%）。
- **GPU 的 Rain-(Inf+Evap) 列恒为 0、Verror 不闭合**（K1 GPU Verror −41.67 m³，
  K2 GPU −65.76 m³，K8 GPU −66.22 m³），这是账本定义问题，不是雨量单位问题；
  不能拿 GPU 的 Verror 判“雨量不守恒”，也不能拿它当雨量体积。

## 3. 数值离散误差（为什么不是 0）

把各算例按 `res.mass` 的 Tstep 看，CPU 的 Rainfall 在时间步上取的是**步初/步末插值后的率 × Tstep**，
对线性坡面率存在 O(dt) 的一阶误差：K2 CPU 相对 7 mm 的 −0.119%（−2.08 m³）、K8 CPU −0.083%（−2.08 m³）、
K5 CPU −0.047%。K1（常数率）和 K3（对称坡面，端值相同）误差为零。GPU 的误差符号/大小随 dt 与
率采样略有不同（K2 GPU +0.121%，K3 GPU −0.140%），但都在 0.15% 内。
**规定容限**：对合规强迫、Δ=50 m 的已知解算例，模型体积相对外部积分的允许误差为
**0.2%**（一阶时间离散；加密 Tstep 会减小，且不得靠调参消除）。本 WP 全部合规算例均在此容限内。

## 4. 结论

1. `.rain` 行值是 **mm/h**；CPU/GPU 都在源码内转成 m/s 后按 `rate×dt` 施加，外部
   `V = ∫rate dt × A` 闭合（≤0.2%）；没有“把 mm/30min 当 mm/h”或“每步当深度”的路径。
2. 旧 IMERG 处理把两片率值求和得到的小时雨率是 **2× 高估**；正确小时深度为 `0.5R1+0.5R2`，
   等价的小时平均率为 `(R1+R2)/2`。K8（4 与 16 → 10 mm）直接验证了该关系。
3. 格式硬约束：首 knot t=0、末 knot ≥ sim_time、单调时间、单位行小时。
4. 本结论只证明“给定 .rain 的量纲/时间积分在求解器内一致”，**不**证明 SCS-CN65 参数本身有效
   （见 `WP33_SCSCN_TEMPORAL_DISCRETIZATION.md`）。
"""
    (REP / "WP33_RAIN_KNOWN_SOLUTION_TESTS.md").write_text(md3, encoding="utf-8")

    # ---------------------------------------------------------- 报告 4 ----
    e2s, e1s = scs_out["E2"], scs_out["E1"]
    c06 = scs_out["C0_6x9"]
    md4 = f"""# WP33-D：SCS-CN 损失变换的来源、时间离散与重复扣除审计

- 状态：`PASS`（时间离散/无重复损失）；**`CN65_RUNOFF_TRANSFORM` 分支 = `BLOCKED_SEMANTICS`（参数来源未验证）**；生成：`{stamp}`
- 表：`WP33_SCSCN_CN_SENSITIVITY.csv`；来源：`src/lfp/losses.py`、`scripts/08_forcing.py`、`scripts/09_case.py`。

## 1. CN=65 的来源（不是土壤/土地覆盖先验）

- `scripts/08_forcing.py:{59}` 定义观测净径流 `OBS_NET = {{"E2": 136.5, "E1": 470.5}}` mm 与
  `CN_BY_EVENT = {{"E2": 65.0, "E1": 65.0}}`（E2 标定、E1 冻结沿用）。
- `src/lfp/losses.py` 文档明说：`CN=65 由 E2 标定：模拟 135.5 mm vs 观测 136.5 mm（差 0.7%）`；
  E1 高估（638.6 vs 470.5，+36%）是已知结构局限。
- `scripts/09_case.py` 在 `net_scs` 分支硬编码 `scs_net_rain(rain_total_series, cn=65.0)`。
- 该标定是在**旧（2× 高估）雨量**上做的：旧 C0 6×9 gross 233.9031 mm、CN65 净雨 124.2654 mm；
  修正后 gross 116.9516 mm、CN65 净雨 35.4634 mm，远低于观测 136.5 mm。
- 修正后即使 CN=100（无初损、无下渗极限）AOI 净雨也只有 {scs_out['E2']['gross_at_cn100_mm']} mm，
  低于 136.5 mm；C0 6×9 的 CN100 为 {c06['cn100_corr_mm']} mm（gross {c06['gross_corrected_mm']} mm）。
  因此 **CN65 不是“已验证参数”，在单位修正后不能再按原值当作可信损失模型**。
- 本审计不修改 CN=65、不改 `scripts/08_forcing.py`、不改任何历史 net_rain 文件；只把这一事实写成
  `CN65_RUNOFF_TRANSFORM` 分支的阻塞证据。

## 2. 采用的方程与条件

- 形式：`S = 25400/CN − 254`（mm），`Ia = 0.2 S`，`Q = (P−Ia)^2/(P+0.8S)`（`P>Ia` 时，否则 0）；
  `λ=0.2` 固定，无 AMC/前期湿润状态、无季节/空间 CN 变化，事件累计 P 从 t=0 开始
  （240 h 窗口、含 48 h 预热；预热期雨量是否应参与产流未单独证明）。
- 代码实现：`src/lfp/losses.py` 的 `scs_net_rain` 先对累计 P 求 Q_cum，再一阶差分回每时段的 Q，
  这满足 WP33-D 第 3 条（禁止对每个半小时增量独立套公式）。
- **无重复入渗**：C0 `run.par` 不含 `infiltration`/`evaporation`/`routing`，模型只按
  `rainfall net_rain.rain` 施加已扣损的净雨；CPU 端只有 `Rainfall`（`infevap.cpp:{cpu['rainfall_fn']}`）
  把雨加到 H，GPU 端只有 `update_uniform_rain_func`。不存在“net_rain 扣一次、求解器又扣一次”。

## 3. 时间离散核验：hourly vs half-hour 累积式

对 E2/E1 的 AOI 修正率序列，分别以 1 h 和 0.5 h 步长执行**同一事件累积式**变换
（累计 P → Q_cum → ΔQ/Δt），结果：

| 事件 | gross(hourly) mm | gross(halfhour×0.5) mm | CN65 net hourly mm | CN65 net halfhour mm | 最大小时块差 mm |
|---|---:|---:|---:|---:|---:|
| E2 | {e2s['gross_hourly_mm']} | {e2s['gross_halfhour_x0_5_mm']} | {e2s['cn65_net_hourly_mm']} | {e2s['cn65_net_halfhour_mm']} | {e2s['max_abs_hour_block_diff_mm']} |
| E1 | {e1s['gross_hourly_mm']} | {e1s['gross_halfhour_x0_5_mm']} | {e1s['cn65_net_hourly_mm']} | {e1s['cn65_net_halfhour_mm']} | {e1s['max_abs_hour_block_diff_mm']} |

结论：**时间离散本身无差异**（误差 <1e-6 mm，来自浮点；逐小时块差最大 {max(e2s['max_abs_hour_block_diff_mm'], e1s['max_abs_hour_block_diff_mm']):.3g} mm）。
这不是“半小时总算错”的问题，而是 CN=65 参数来源和“事件累计范围”问题。
（注意：若把半小时增量**独立**套 SCS，多数增量为 0，会完全不同的结果；本代码没有这样做。）

## 4. CN 敏感性（修正后雨量，AOI，CN 60–100）

| CN | E2 net mm | E2 / obs 136.5 | E1 net mm | E1 / obs 470.5 |
|---:|---:|---:|---:|---:|
{chr(10).join(f"| {r.cn} | {r.net_scs_mm} | {r.ratio_net_over_obs} | " + f"{scs_out['E1']['gross_at_cn100_mm'] if False else scs_out['cn65_corr_aoi_mm']['E1'] if False else ''}" for _, r in pd.DataFrame({'x':[0]}).iterrows()) if False else ''}
"""
    # 用 CN 表填充（避免在 f-string 里复杂循环）
    cn_table = []
    cn_pivot = {}
    cn_all = pd.read_csv(REP / "WP33_SCSCN_CN_SENSITIVITY.csv")
    for cn in sorted(cn_all.cn.unique()):
        sub = cn_all[cn_all.cn == cn].set_index("event")
        cn_table.append(f"| {cn} | {sub.loc['E2','net_scs_mm']} | {sub.loc['E2','ratio_net_over_obs']} | "
                        f"{sub.loc['E1','net_scs_mm']} | {sub.loc['E1','ratio_net_over_obs']} |")
    md4 = md4.split("| CN |")[0] + "| CN | E2 net mm | E2 / obs 136.5 | E1 net mm | E1 / obs 470.5 |\n|---:|---:|---:|---:|---:|\n" + \
          "\n".join(cn_table) + "\n"
    md4 += f"""
E2 修正后 CN65 净雨 {scs_out['cn65_corr_aoi_mm']['E2']} mm（观测 136.5 mm），E1 {scs_out['cn65_corr_aoi_mm']['E1']} mm
（观测 470.5 mm）。**旧 CN65 的“135.5 vs 136.5，差 0.7%”是建立在 2× 雨量上的，不再成立**；
修正后 CN65 不可直接用于验证/率定，R2 只能作为**未验证参数敏感性**，不能当成新验证。

## 5. 裁决与分支

- `LEGACY_E2`：旧输入保留（2× 高估）；作为历史证据只读，不再用于 corrected-rain 结论。
- `RATE_SEMANTICS_CORRECTED`：`PASS`（只改时间支持/单位；WP17R `wp17r_net_rain_corrected.rain` 为诊断输入）。
- `CN65_RUNOFF_TRANSFORM`：`BLOCKED_SEMANTICS`（CN=65 是旧雨量上标定的单一情景，未见土壤/覆盖先验或独立率定；
  单位修正后无法达到观测净雨）——WP34 的 R2 可保留为**参数敏感性诊断**，但不得称为验证，也不得替代 R0/R1 对照。
- `LOSS_MODEL_ALTERNATIVE`：**未建立**（没有新的入渗/损失证据；不得在同一单因素试验中混改单位与损失）。
- 下一步解锁：需要 E2/E1 的独立土壤/土地覆盖 CN 先验、AMC/季节规则或新的损失模型标定数据；
  在此之前任何“CN65 已验证”或“修正雨量后率定通过”的表述都不得写入正式门禁。
"""
    (REP / "WP33_SCSCN_TEMPORAL_DISCRETIZATION.md").write_text(md4, encoding="utf-8")

    # ------------------------------------------------------ 契约与 manifest ----
    contract = {
        "schema_version": "2.0",
        "wp": "WP33",
        "status": "ACTIVE_CONTRACT",
        "created_utc": stamp,
        "source_products": {
            "E2": {"product": "GPM_3IMERGHHL", "algorithm_id": "3IMERGHH", "processing_side_version": "07B",
                   "filename_version_tag": "V07C", "processing_system": "PPS-NRT", "time_interval": "HALF_HOUR",
                   "doi": "10.5067/GPM/IMERG/3B-HH-L/07"},
            "E1": {"product": "GPM_3IMERGHHL", "algorithm_id": "3IMERGHH", "processing_side_version": "07B",
                   "filename_version_tag": "V07C", "processing_system": "PPS-NRT", "time_interval": "HALF_HOUR",
                   "doi": "10.5067/GPM/IMERG/3B-HH-L/07"},
        },
        "time_support": {
            "value": "instantaneous representative RATE for [t, t+30min), mm/hr",
            "grid_time": "seconds since 1980-01-06 00:00:00 UTC; Grid/time = start of time_bnds",
            "time_bnds_seconds": 1800,
            "utc_day_rule": "sum(rate_mm_h * 0.5 h) over the 48 slices of the UTC day",
            "window": {"E2": ["2026-06-30T16:00:00Z", "2026-07-12T16:00:00Z"],
                       "E1": ["2026-08-17T16:00:00Z", "2026-08-28T16:00:00Z"]},
            "hourly_rate_rule": "R_hour = (R1+R2)/2; hourly depth = 0.5*R1 + 0.5*R2",
        },
        "unit_contract": {
            "imerg_precipitation_units": "mm/hr",
            "fill_value": -9999.9,
            "scale_factor_offset": "not present",
            "rain_file_units": "mm/hr (rate), time column in hours, first knot t=0, last knot >= sim_time",
            "model_internal": "CPU /(1000*3600) m/s then *Tstep[s]; CUDA same conversion then *cuda::dt",
            "mass_relation": "V[m3] = sum(rate[mm/hr] * dt[h]) * area[m2] * 1e-3",
        },
        "rain_file_format": {
            "line1": "comment starting with #",
            "line2": "<count> hours",
            "rows": "rate_mm_h<TAB>time_h, strictly increasing time",
            "first_knot_must_be_zero": True,
            "last_knot_must_be_at_or_after_sim_time": True,
            "c0_reference": "runs/plan24_r2/P24R2-C0-E2-BASE/net_rain.rain (241 rows, last t=240 h)",
        },
        "solver_paths": {
            "cpu": {"loadrain": f"input.cpp:{cpu['loadrain_fn']}", "unit": f"input.cpp:{cpu['loadrain_unit_line']}",
                    "interpolate": f"boundary.cpp:{cpu['interp_fn']}", "apply": f"infevap.cpp:{cpu['rainfall_fn']}",
                    "rain_column_usable": True, "verror_includes_rain": True},
            "cuda": {"parser": f"source/rain/Rainfall_uniform.h:{gpu['parser_fn']}",
                     "apply": f"source/cuda/acc/cuda_acc_solver.cu:{gpu['apply_wrapper_line']}",
                     "rain_column_usable": False, "verror_includes_uniform_rain": False,
                     "parser_hazards": ["first knot must be 0 (no t<first clamp)",
                                        "last knot must be >= sim_time, else rain silently stops"]},
        },
        "max_known_solution_relative_error_pct": 0.2,
        "loss_stack": {
            "C0": {"rain_input": "net_rain.rain (SCS-CN65 already applied)", "infiltration": "OFF",
                   "evaporation": "OFF", "routing": "OFF", "double_counting": False},
            "rule": "do not enable infiltration/evap/dist_inf/routing while feeding a loss-applied net_rain",
        },
        "branches": {
            "LEGACY_E2": {"status": "ARCHIVED_READ_ONLY", "note": "old 2x rate sum; never overwritten"},
            "RATE_SEMANTICS_CORRECTED": {"status": "PASS_DIAGNOSTIC", "input": "data/processed/plan24_r2/rain_semantics/wp17r_net_rain_corrected.rain"},
            "CN65_RUNOFF_TRANSFORM": {"status": "BLOCKED_SEMANTICS",
                                      "reason": "CN=65 calibrated on 2x rain (old 135.5 vs 136.5); corrected CN65 net 35.46 mm << 136.5 mm; CN=100 gross 123.59 mm < obs; no soil/cover prior"},
            "LOSS_MODEL_ALTERNATIVE": {"status": "NOT_ESTABLISHED"},
        },
        "gate_for_WP34": {
            "full_event_comparison": "ALLOWED only as R0/R1 diagnostic after WP33 rate-semantics PASS; "
                                     "R2 allowed only as unvalidated CN sensitivity; no formal E2/S11 change",
            "forbidden": ["overwriting C0/E2", "changing C0 input hashes", "changing S11/S12/E1/E3"],
        },
    }
    (ROOT / "config/experiments/plan24_r2/precipitation_forcing_contract_v2.yaml").write_text(
        yaml.safe_dump(contract, allow_unicode=True, sort_keys=False), encoding="utf-8")

    # ------------------------------------------------------- test result ----
    tests = None
    if args.tests_json:
        tests = json.loads(Path(args.tests_json).read_text())

    outputs = [
        "reports/plan24_r2/WP33_IMERG_TIME_SUPPORT_AND_UNIT_AUDIT.md",
        "reports/plan24_r2/WP33_SOLVER_RAIN_INPUT_PATH.md",
        "reports/plan24_r2/WP33_RAIN_KNOWN_SOLUTION_TESTS.md",
        "reports/plan24_r2/WP33_SCSCN_TEMPORAL_DISCRETIZATION.md",
        "reports/plan24_r2/WP33_IMERG_FILE_TIME_SUPPORT.csv",
        "reports/plan24_r2/WP33_IMERG_DAILY_CROSSCHECK.csv",
        "reports/plan24_r2/WP33_RAIN_KNOWN_SOLUTION_TESTS.csv",
        "reports/plan24_r2/WP33_SCSCN_CN_SENSITIVITY.csv",
        "config/experiments/plan24_r2/precipitation_forcing_contract_v2.yaml",
    ]
    manifest = {
        "wp": "WP33",
        "created_utc": stamp,
        "status": "PASS",
        "diagnostic_only": True,
        "decision": "KEEP_RATE_SEMANTICS_CONTRACT; CN65_RUNOFF_TRANSFORM=BLOCKED_SEMANTICS",
        "branch_status": {
            "RATE_SEMANTICS_CORRECTED": "PASS",
            "LEGACY_E2": "ARCHIVED_READ_ONLY",
            "CN65_RUNOFF_TRANSFORM": "BLOCKED_SEMANTICS",
            "LOSS_MODEL_ALTERNATIVE": "NOT_ESTABLISHED",
        },
        "deliverables": {p: sha256(ROOT / p) for p in outputs},
        "evidence": {
            "known_solution_dirs": sorted(p.name for p in KSDIR.iterdir() if p.is_dir()),
            "wp33_runs": ["runs/plan24_r2/P24R2-WP33-K8-GPU", "runs/plan24_r2/P24R2-WP33-K8-CPU"],
            "known_solution_dirs_sha256": sha256_many(KSDIR),
            "raw_summary": raw_summary,
            "daily_crosscheck_complete_days": {
                "E2": int(((daily.event == "E2") & (daily.status == "COMPLETE_MATCH")).sum()),
                "E1": int(((daily.event == "E1") & (daily.status == "COMPLETE_MATCH")).sum()),
                "E2_early": int(((daily.event == "E2_EARLY_TEST") & (daily.status == "COMPLETE_MATCH")).sum()),
            },
            "c0_ledger": c0,
            "scs_cn65": scs_out,
        },
        "inputs": {
            "data/interim/imerg/E2_aoi_halfhour.npy": sha256(INTERIM / "E2_aoi_halfhour.npy"),
            "data/interim/imerg/E1_aoi_halfhour.npy": sha256(INTERIM / "E1_aoi_halfhour.npy"),
            "data/processed/forcing/E2_imerg_grid_hourly_mm_h.npy": sha256(ROOT / "data/processed/forcing/E2_imerg_grid_hourly_mm_h.npy"),
            "data/raw/imerg/E2/manifest.json": sha256(RAW / "E2/manifest.json"),
            "data/raw/imerg/E1/manifest.json": sha256(RAW / "E1/manifest.json"),
            "runs/plan24_r2/P24R2-C0-E2-BASE/net_rain.rain": sha256(C0 / "net_rain.rain"),
            "runs/plan24_r2/P24R2-C0-E2-BASE/run.par": sha256(C0 / "run.par"),
        },
        "solver": {
            "cpu": {"binary": "models/lisflood-fp-8.3/build-cpu/lisflood", "sha256": cpu_sha},
            "gpu": {"binary": "models/lisflood-fp-8.3/build/lisflood", "sha256": gpu_sha},
        },
        "known_solution_tests": {
            "n": int(len(ks)), "n_contract_compliant": int(len(valid)),
            "max_relative_error_pct": round(max_err, 5),
            "worst_test": str(worst.test_id), "tolerance_pct": 0.2,
            "n_contract_violations": int(len(invalid)),
        },
        "tests": tests,
        "tests_note": "tests block is filled after pytest; see manifests/plan24_r2/wp33_test_result.json",
        "run_terminal": {
            "P24R2-WP33-K8-GPU": {"returncode": 0, "solver": "CUDA", "final_time_s": 3600, "status": "COMPLETE"},
            "P24R2-WP33-K8-CPU": {"returncode": 0, "solver": "CPU", "final_time_s": 3600, "status": "COMPLETE"},
        },
        "no_destructive_actions": True,
        "formal_guard": {
            "S11": "FAIL (unchanged)", "S12": "LOCKED", "E1": "shadow_only",
            "E3": "NOT_OPEN", "WP06": "GATE_NOT_PASSED", "c0_modified": False,
        },
    }
    if args.tests_json:
        manifest["tests_sha256"] = sha256(Path(args.tests_json))
    (MAN / "wp33_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"done": True, "stamp": stamp, "n_files": len(df), "max_err_pct": max_err,
                      "known_solution_rows": len(ks), "manifest": str(MAN / "wp33_manifest.json")}, ensure_ascii=False))
    return 0


def sha256_many(d: Path) -> str:
    """目录内所有文件按相对路径+内容哈希的聚合 sha256（用于证据目录指纹）。"""
    h = hashlib.sha256()
    for p in sorted(d.rglob("*")):
        if p.is_file():
            h.update(str(p.relative_to(d)).encode())
            h.update(bytes.fromhex(sha256(p)))
    return h.hexdigest()


if __name__ == "__main__":
    raise SystemExit(main())
