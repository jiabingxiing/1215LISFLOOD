#!/usr/bin/env python3
"""WP44–WP46 后处理 v2：使用已验证逐位等价的 C++ mmap/from_chars 读取器，一次读取同时完成正式 eval、scan、ledger 与 HOO。

正式 eval 逻辑逐行同 `scripts/12_evaluate.py::evaluate_run`（同一 GATE、evaluate_rise、gate_check、cumulative_inflow、window_wet_max），
只把 481 帧 .Qx/.Qy/.wd 的磁盘解析换成 `lfp.fast_asc.read_asc`（与 np.loadtxt 逐位一致已验证），并用 12 进程并行读取。
HOO 的 `stage_snapshot_rows` 与 `flux_snapshot_rows` 同样直接复用原函数，不做近似。
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import multiprocessing as mp
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402
from lfp.plan24_r2 import pipeline as P  # noqa: E402
from lfp.plan24_r2 import hoo_extract as H  # noqa: E402
from lfp.fast_asc import read_asc as fast_asc  # noqa: E402
from lfp.metrics import (GATE, cumulative_inflow, emass, evaluate_rise, gate_check,
                         read_bdy, read_mass, read_stage, window_wet_max)  # noqa: E402
from lfp.diagnostics.plan24_r1.stage_anomaly import (  # noqa: E402
    flux_snapshot_rows, stage_snapshot_rows,
)

STATE_DIR = ROOT / "runs/plan24_r2/_wp44_46_control"
_THR = (0.1, 0.3, 0.5)
_DX2 = 2500.0
_CTX = {}


def _init_ctx(d_str: str):
    global _CTX
    d = Path(d_str)
    grid, dem, valid_ids, geoms_by_id, cell_cache, tr_cache = H.prepare_sections(d)
    times_h = C.snapshot_times_h(d)
    _CTX = dict(d=d, grid=grid, dem=dem, valid_ids=valid_ids, geoms_by_id=geoms_by_id,
                cell_cache=cell_cache, tr_cache=tr_cache, times_h=times_h)


def _one_frame(i: int):
    d, times_h = _CTX["d"], _CTX["times_h"]
    h = fast_asc(d / f"res-{i:04d}.wd")
    qx = fast_asc(d / f"res-{i:04d}.Qx")
    qy = fast_asc(d / f"res-{i:04d}.Qy")
    # 与 scripts/12_evaluate.py::outlet_fluxes 同口径（乘 res=50）
    qn = float(qy[0, :].sum() * 50.0)
    qs = float(qy[-1, :].sum() * 50.0)
    qw = float(qx[:, 0].sum() * 50.0)
    qe = float(qx[:, -1].sum() * 50.0)
    # scan 同口径（pipeline._scan_chunk：n_neg = (wd < -1e-9).sum()）
    w_f = np.where(np.isfinite(h), h, 0.0)
    srow = dict(i=i, t_h=times_h[i], n_nan=int(np.isnan(h).sum()), n_inf=int(np.isinf(h).sum()),
                n_neg=int((h < -1e-9).sum()), w_min=float(h.min()), w_max=float(h.max()),
                w_sum=float(h.sum()), qn=qn, qs=qs, qw=qw, qe=qe,
                north_unit=float(qy[0, :].sum()), south_unit=float(qy[-1, :].sum()),
                west_unit=float(qx[:, 0].sum()), east_unit=float(qx[:, -1].sum()))
    # HOO rows
    st_rows = stage_snapshot_rows(i, float(times_h[i]), h, _CTX["dem"], _CTX["valid_ids"],
                                  _CTX["geoms_by_id"], _CTX["cell_cache"])
    fl_rows = flux_snapshot_rows(i, float(times_h[i]), qx, qy, _CTX["grid"], _CTX["tr_cache"], _CTX["geoms_by_id"])
    # 湿格掩膜压缩成 bit 数组传给主进程（1075×1485 uint8 才 1.6 MB × 481 → 不要全传，传 mx 增量由主进程处理）：
    # 为省 IPC，只传三阈值下的计数与摘要？主进程需要 first/dur/maxh——传 wet flags packed bits：
    wet01 = (w_f > 0.1).astype(np.uint8)
    return srow, st_rows, fl_rows, np.packbits(w_f > 0.1), np.packbits(w_f > 0.3), np.packbits(w_f > 0.5)


_WD_DIR_FOR_UNPACK = ""


def _unpack_wd(idx):
    h = fast_asc(Path(_WD_DIR_FOR_UNPACK) / f"res-{idx:04d}.wd")
    w = np.where(np.isfinite(h), h, 0.0)
    return w, w > 0.1, w > 0.3, w > 0.5


def official_eval_fast(d: Path, scan_res: dict) -> dict:
    man = json.loads((d / "manifest.json").read_text())
    res = float(man["resolution_m"])
    mass = read_mass(d / "res.mass")
    start_wd, _ = C.read_asc_fast(d / "start.wd")
    v0 = float(start_wd.sum() * res * res)
    times = C.snapshot_times(d)  # 单位秒
    T = float(times[-1])
    bdy = read_bdy(d / "model.bdy")
    qin = cumulative_inflow(bdy, T, res)
    rain_lines = (d / "net_rain.rain").read_text().splitlines()
    n_rain = int(rain_lines[1].split()[0])
    rain = np.array([[float(x) for x in l.split()] for l in rain_lines[2:2 + n_rain]])
    area = float(start_wd.size * res * res)
    rain_vol_T = float(rain[rain[:, 1] < T / 3600.0, 0].sum() * area * 1e-3)
    qn, qs, qw, qe = (np.array(scan_res["q_out_col"][k]) for k in ("north", "south", "west", "east"))
    vout = {k: -float(np.trapezoid(q, times)) for k, q in
            (("north", qn), ("south", qs), ("west", qw), ("east", qe))}
    vout_total = sum(vout.values())
    dv = float(mass["V"].iloc[-1]) - v0
    total_in = qin + rain_vol_T
    e_mass = emass(dv, total_in, vout_total)
    shares = {k: (vout[k] / vout_total if abs(vout_total) > 1e-9 else 0.0) for k in vout}
    design_edges = {o["edge"] for o in man.get("outlets", [])}
    non_design = sum(vout[k] for k in vout if k not in design_edges)
    out = dict(
        run=str(d), event="E2", resolution_m=res, t_end_h=round(T / 3600.0, 2),
        volume=dict(v0=round(v0, 1), v_end=round(float(mass["V"].iloc[-1]), 1), dv=round(dv, 1)),
        inflow=dict(boundary_m3=round(qin, 1), rain_m3=round(rain_vol_T, 1), total_m3=round(total_in, 1)),
        outflow=dict(total_m3=round(vout_total, 1), by_edge={k: round(float(vout[k]), 1) for k in vout},
                     share_by_edge={k: round(float(shares[k]), 4) for k in vout}),
        emass=round(float(e_mass), 6), emass_pass=bool(e_mass <= GATE["emass"]),
        non_design_outlet_share=round(float(non_design / vout_total) if abs(vout_total) > 1e-9 else 0.0, 4),
        design_edges=sorted(design_edges), stations={},
    )
    probes = json.loads((d / "stage_probes.json").read_text())
    arr, _ = read_stage(d / "res.stage")
    t_sim_h = arr[:, 0] / 3600.0
    obs = pd.read_csv(ROOT / "data/processed/hydro/E2_hydro_long.csv")
    obs["time"] = pd.to_datetime(obs["time"])
    sim0 = pd.Timestamp("2026-07-03 00:00", tz="Asia/Shanghai") - pd.Timedelta(hours=48)
    for st in probes["stations"]:
        h = window_wet_max(arr, st["window_probe_indices"])
        g = obs[obs.station_id == st["station"]].sort_values("time")
        if g.empty:
            out["stations"][st["station"]] = dict(name=st["name"], status="no_obs")
            continue
        t_obs_h = ((g["time"] - sim0).dt.total_seconds() / 3600.0).to_numpy()
        z = g["Z"].to_numpy(float)
        m = evaluate_rise(t_sim_h, h, t_obs_h, z, base_time_h=48.0)
        m["gate"] = gate_check(m)
        m["name"] = st["name"]
        m["probe"] = dict(center_cell=st["center_cell"], raw_cell=st["raw_cell"], snap_dist_m=st["snap_dist_m"])
        cr, cc = st["center_cell"]
        ci = [k for k in st["window_probe_indices"] if probes["probes"][k]["row"] == cr and probes["probes"][k]["col"] == cc]
        if ci:
            hc = arr[:, 1 + ci[0]]
            m["center_only"] = evaluate_rise(t_sim_h, hc, t_obs_h, z, base_time_h=48.0)
        out["stations"][st["station"]] = m
    return out


def process_run(d: Path) -> str:
    t0 = time.time()
    if not (d / "res.mass").exists():
        return "NO_RES_MASS"
    need_eval = not (d / "eval.json").exists()
    need_scan = not (d / "derived/scan_summary.json").exists()
    need_hoo = not H.up_to_date(d / "hoo")
    if not (need_eval or need_scan or need_hoo):
        return "CACHED"
    # 对缺少 q_out_col 的旧 scan_summary 也强制重算本 run 全部指标
    if (not need_scan) and need_eval:
        _ss_old = json.loads((d / "derived/scan_summary.json").read_text())
        if "q_out_col" not in _ss_old:
            need_scan = True

    # 若 scan_summary 已存在且 HOO 已最新，但 eval.json 未生成：只读 Qx/Qy（用 _one_frame 简版）
    n_frames = len(C.snapshot_times(d))
    with mp.get_context("fork").Pool(12, initializer=_init_ctx, initargs=(str(d),)) as pool:
        results = list(pool.imap(_one_frame, range(n_frames), chunksize=8))
    results.sort(key=lambda r: r[0]["i"])
    srows = [r[0] for r in results]
    times_h = np.array([s["t_h"] for s in srows])

    if need_scan or need_eval:
        b_flux = dict(north=[s["north_unit"] for s in srows], south=[s["south_unit"] for s in srows],
                      west=[s["west_unit"] for s in srows], east=[s["east_unit"] for s in srows])
        scan_res_for_ledger = dict(
            n_snapshots=n_frames, n_wd_nan=sum(s["n_nan"] for s in srows), n_wd_inf=sum(s["n_inf"] for s in srows),
            n_wd_negative=sum(s["n_neg"] for s in srows), wd_min=min(s["w_min"] for s in srows),
            wd_max=max(s["w_max"] for s in srows), t_wd_max_h=float(times_h[int(np.argmax([s["w_max"] for s in srows]))]),
            volume_grid_m3=dict(first=srows[0]["w_sum"] * _DX2, last=srows[-1]["w_sum"] * _DX2,
                                max=max(s["w_sum"] for s in srows) * _DX2, min=min(s["w_sum"] for s in srows) * _DX2,
                                series=[s["w_sum"] * _DX2 for s in srows]),
            boundary_unit_flux_m2s=b_flux, times_h=times_h.tolist())
        (d / "derived").mkdir(exist_ok=True)
        C.write_json(d / "scan.json", dict(scan=scan_res_for_ledger))
        led = P.ledger(d, scan_res_for_ledger)
        led.to_parquet(d / "derived/external_ledger.parquet", index=False)

        # 计算 mx / first / dur（unpack bits）
        gshape = (1075, 1485)
        mx = np.zeros(gshape, dtype=np.float32)
        first = {t: np.full(gshape, -1, dtype=np.int32) for t in _THR}
        dur = {t: np.zeros(gshape, dtype=np.int32) for t in _THR}
        dt_h = float(np.median(np.diff(times_h)))
        global _WD_DIR_FOR_UNPACK
        _WD_DIR_FOR_UNPACK = str(d)
        with mp.get_context("fork").Pool(12) as p2:
            for i, (w, f1, f2, f3) in enumerate(p2.imap(_unpack_wd, range(n_frames), chunksize=16)):
                mx = np.maximum(mx, w.astype(np.float32))
                for k, (t, fl) in enumerate(((0.1, f1), (0.3, f2), (0.5, f3))):
                    newly = fl & (first[t] < 0)
                    first[t][newly] = i
                    dur[t] += fl
        inun = {}
        for t in _THR:
            f = first[t]; ext = f >= 0
            if ext.any():
                arr_t = times_h[f[ext]] - P.EVENT_START_H
                dd = dur[t][ext] * dt_h
                inun[f"h_gt_{t}"] = dict(n_cells=int(ext.sum()), area_km2=round(float(ext.sum() * _DX2 / 1e6), 3),
                                         arrival_event_h_median=round(float(np.median(arr_t)), 2),
                                         arrival_event_h_p10=round(float(np.percentile(arr_t, 10)), 2),
                                         arrival_event_h_p90=round(float(np.percentile(arr_t, 90)), 2),
                                         n_wet_before_event=int((arr_t < 0).sum()),
                                         duration_h_median=round(float(np.median(dd)), 2), duration_h_max=round(float(dd.max()), 2))
            else:
                inun[f"h_gt_{t}"] = dict(n_cells=0, area_km2=0.0)
        np.savez_compressed(d / "derived/inundation.npz", maxh=mx,
                            **{f"first_{t}": first[t] for t in _THR},
                            **{f"dur_{t}": dur[t] for t in _THR}, times_h=times_h)
        mass = read_mass(d / "res.mass")
        ls = (d / "net_rain.rain").read_text().splitlines()
        nr_ = int(ls[1].split()[0])
        arr_r = np.array([[float(x) for x in l.split()] for l in ls[2:2 + nr_]])
        tt = np.arange(0, 240.0, 1 / 120.0)
        rt = np.interp(tt, arr_r[:, 1], arr_r[:, 0])
        rain_trapz_mm = float(np.trapezoid(rt, tt))
        C.write_json(d / "derived/scan_summary.json", dict(
            n_wd_nan=scan_res_for_ledger["n_wd_nan"], n_wd_negative=scan_res_for_ledger["n_wd_negative"],
            wd_max=scan_res_for_ledger["wd_max"], wd_max_t_h=scan_res_for_ledger["t_wd_max_h"],
            inundation=inun, vol_first_m3=scan_res_for_ledger["volume_grid_m3"]["first"],
            vol_last_m3=scan_res_for_ledger["volume_grid_m3"]["last"],
            vol_max_m3=scan_res_for_ledger["volume_grid_m3"]["max"], n_snapshots=n_frames,
            rain_trapz_0_240_mm=rain_trapz_mm, rain_trapz_0_240_m3=rain_trapz_mm * 1485 * 1075 * 2500 * 1e-3,
            internal_mass_verror_end_m3=float(mass["Verror"].iloc[-1]),
            external_resid_end_m3=float(led.residual_m3.iloc[-1]),
            external_emass_end=float(led.emass_cum.iloc[-1]),
            q_out_col=dict(north=[s["qn"] for s in srows], south=[s["qs"] for s in srows],
                           west=[s["qw"] for s in srows], east=[s["qe"] for s in srows])))
        sc = json.loads((d / "derived/scan_summary.json").read_text())
        ev = official_eval_fast(d, sc)
        C.write_json(d / "eval.json", ev)

    if need_hoo:
        st_all = [r for _, s, _, *_ in sorted(results, key=lambda x: x[0]["i"]) for r in s]
        fl_all = [r for _, _, f, *_ in sorted(results, key=lambda x: x[0]["i"]) for r in f]
        out_dir = d / "hoo"
        out_dir.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(st_all).to_parquet(out_dir / "hoo_station_timeseries.parquet", index=False)
        pd.DataFrame(fl_all).to_parquet(out_dir / "hoo_section_flux.parquet", index=False)
        C.write_json(out_dir / "hoo_manifest.json", dict(
            extractor="lfp/plan24_r2/hoo_extract.py (via fast_post_v2 exact rows)",
            extractor_sha256=C.sha256(Path(H.__file__)), operator_gpkg_sha256=C.sha256(H.HOO_GPKG),
            time_base="t_h = hours since simulation start", n_frames=n_frames,
            n_stage_rows=len(st_all), n_flux_rows=len(fl_all), created_utc=C.now_utc()))
    return f"DONE in {round(time.time() - t0, 1)}s"


def main():
    specs = json.loads((STATE_DIR / "specs.json").read_text())
    dirs = sorted(set(Path(s["full_dir"]) for s in specs), key=str)
    t0 = time.time()
    out = []
    for idx, d in enumerate(dirs):
        r = process_run(d)
        out.append(dict(run_dir=str(d), status=r))
        print(f"[{idx+1}/{len(dirs)}] {d.name}: {r} (elapsed {round(time.time()-t0)}s)", flush=True)
        C.write_json(STATE_DIR / "fast_eval_progress.json", dict(done=idx + 1, total=len(dirs), results=out, updated_utc=C.now_utc()))
    C.write_json(STATE_DIR / "eval_done.json", dict(done=True, wall_s=round(time.time() - t0, 1), n=len(out)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
