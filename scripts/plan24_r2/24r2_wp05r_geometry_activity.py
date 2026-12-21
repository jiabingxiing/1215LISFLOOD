#!/usr/bin/env python3
"""WP05R：复核 C0/C2a 几何结果的物理含义（只读既有 run 输出，不新跑全事件 GPU）。

问题：C2a 相对 C0 的 95 个床面抬升格点在 E2 中是否真正参与河道输水？
产出：
1. WP05R_C2A_ACTIVE_CELL_ATTRIBUTION.csv —— 95 格空间清单 + E2 活动统计 + 分类。
2. WP05R_CROSS_SECTION_RATING_CURVES.parquet / .csv —— 93 个最近中心线站点
   与 109 个官方断面的 A/P/R/K/V(η) 曲线（C0 vs C2a）。
3. WP05R_SECTION_STAGE_METRICS.csv —— 洪峰前/峰值/退水三个水位下的 A/P/R/K/V。
4. WP05R_RUN_PROVENANCE_AUDIT.md —— 6 个全事件 run 的来源复核（缓存复用 vs 新算）。
5. WP05R_DECISION.md —— 按预注册裁定规则出结论。
6. manifest + 图。

用法：.venv/bin/python scripts/plan24_r2/24r2_wp05r_geometry_activity.py [--reuse-cache]
"""
from __future__ import annotations

import json
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402
from lfp.diagnostics.plan24_r1.section_geometry import (  # noqa: E402
    build_transect, grid_from_asc, main_run, runs_from_wet, sample_cell_centered,
)
from lfp.diagnostics.plan24_r1.section_flux import section_flux  # noqa: E402

RUN_C0 = C.RUNS / "P24R2-C0-E2-BASE"
RUN_C2A = C.RUNS / "P24R2-C2A-E2-GEOM"
DIFF_TIF = ROOT / "data/derived/plan24_r2/geometry/diff_C2a_minus_C0_50m_E2.tif"
CORR_TIF = ROOT / "data/derived/plan24_r2/geometry/channel_protection_mask_50m_C0.tif"
SITES_PQ = ROOT / "data/derived/plan24_r2/geometry/centerline_sites_12p5.parquet"
REACH_JSON = ROOT / "data/derived/plan24_r2/reach/reach_definition.json"
CS = 50.0
HALF_W = 400.0
MARGIN = 150.0
STEP = 2.5
WET_THRESHOLD = 0.05
N_SITES = 93
N_CELLS = 95
N_FRAMES = 481

# 供 fork 子进程共享的只读上下文
_CTX: dict = {}


# ---------------------------------------------------------------- 几何工具
def centerline_tangents(S: pd.DataFrame) -> pd.DataFrame:
    """沿中心线站点按 chainage 求切线（重复 chainage 先取均值），返回 (reach_id, chainage_m, tx, ty)。"""
    rows = []
    for rid, g in S.groupby("reach_id"):
        gg = g.groupby("chainage_m", as_index=False)[["x", "y"]].mean().sort_values("chainage_m")
        tx = np.gradient(gg.x.to_numpy(), gg.chainage_m.to_numpy())
        ty = np.gradient(gg.y.to_numpy(), gg.chainage_m.to_numpy())
        nn = np.hypot(tx, ty)
        for c, xx, yy in zip(gg.chainage_m, tx / nn, ty / nn):
            rows.append((rid, float(c), float(xx), float(yy)))
    return pd.DataFrame(rows, columns=["reach_id", "chainage_m", "tx", "ty"])


def main_band(grid, corridor: np.ndarray, x: float, y: float, tx: float, ty: float) -> dict:
    """WP03 口径：走廊占比≥0.25 的主槽连续段 ±150 m。"""
    tr = build_transect(grid, x, y, tx, ty, HALF_W, STEP)
    cf = sample_cell_centered(corridor, grid, tr["x"], tr["y"])
    wet = np.isfinite(cf) & (cf >= 0.25) & tr["inside"]
    main = main_run(runs_from_wet(tr["offsets"], wet, max_gap_m=5.0))
    if main is None:
        return dict(valid=False, transect=tr)
    lo = max(main["start_offset_m"] - MARGIN, -HALF_W)
    hi = min(main["end_offset_m"] + MARGIN, HALF_W)
    m = tr["inside"] & (tr["offsets"] >= lo) & (tr["offsets"] <= hi)
    return dict(valid=True, transect=tr, mask=m, band=(lo, hi), main_run=main)


def section_curves(dem: np.ndarray, man: np.ndarray, grid, corridor: np.ndarray,
                   x: float, y: float, tx: float, ty: float, eta_max: float, n_lev: int = 80,
                   etas: np.ndarray | None = None) -> pd.DataFrame | None:
    """A(η)、P(η)、R(η)=A/P、K(η)=A·R^(2/3)/n、V(η)（断面单位长度储水 m²）曲线。

    etas 给定时只用该组水位（用于三水位点的精确评估）。
    """
    b = main_band(grid, corridor, x, y, tx, ty)
    if not b["valid"]:
        return None
    tr, m = b["transect"], b["mask"]
    z = sample_cell_centered(dem, grid, tr["x"], tr["y"])
    nm = sample_cell_centered(man, grid, tr["x"], tr["y"])
    cf = sample_cell_centered(corridor, grid, tr["x"], tr["y"])
    off, zz, nn, cc = tr["offsets"][m], z[m], nm[m], cf[m]
    ok = np.isfinite(zz)
    off, zz, nn, cc = off[ok], zz[ok], nn[ok], cc[ok]
    if zz.size == 0:
        return None
    n_use = float(np.nanmedian(nn[np.isfinite(cc) & (cc >= 0.25)])) if np.isfinite(cc).any() else float(np.nanmedian(nn))
    if not np.isfinite(n_use) or n_use <= 0:
        n_use = 0.03
    if etas is None:
        etas = np.linspace(float(zz.min()) + 0.05, float(eta_max), n_lev)
    rows = []
    for eta in etas:
        w = zz < eta
        if not w.any():
            rows.append((eta, 0.0, 0.0, np.nan, 0.0, 0.0, 0.0, n_use))
            continue
        idx = np.where(w)[0]
        segs = np.split(idx, np.where(np.diff(idx) > 1)[0] + 1)
        # 过水面积 = 带内全部湿采样点积分；湿周 = 各湿段床面长度 + 每段两端竖向水深
        A = float(((eta - zz[w]) * STEP).sum())
        P = float(w.sum() * STEP)
        for seg in segs:
            P += float((eta - zz[seg[0]]) + (eta - zz[seg[-1]]))
        R = A / P if P > 0 else np.nan
        K = A * R ** (2.0 / 3.0) / n_use if R == R else 0.0
        V = A * 250.0  # 250 m 河段单元储水体积（m³）；A 为断面过水面积（m²）
        Ww = float(w.sum() * STEP)
        rows.append((eta, A, P, R, K, V, Ww, n_use))
    return pd.DataFrame(rows, columns=["eta", "A", "P", "R", "K", "V", "W_wet", "n_used"])


def stage_levels(wse: np.ndarray) -> dict:
    """洪峰前/峰值/退水三水位：以 WSE 起涨段半幅（初始+0.5×涨幅）定义。"""
    ipk = int(np.argmax(wse))
    init = float(wse[0])
    rise = float(wse[ipk] - init)
    pre = np.where(wse[: ipk + 1] >= init + 0.5 * rise)[0]
    ipre = int(pre[0]) if pre.size else 0
    post = np.where(wse[ipk:] <= init + 0.5 * rise)[0]
    irec = int(ipk + post[0]) if post.size else len(wse) - 1
    return dict(pre=ipre, peak=ipk, rec=irec, rise=rise, init=init)


# ---------------------------------------------------------------- 帧提取（fork 子进程）
def _frame_task(i: int) -> dict:
    """读取第 i 帧：95 格水深、95 格四向单宽通量、93 站点水深。"""
    run = _CTX["run"]
    from lfp.plan24_r2 import common as CC
    from lfp.diagnostics.plan24_r1.section_geometry import sample_cell_centered as sc
    h, _ = CC.read_asc_fast(Path(run) / f"res-{i:04d}.wd")
    qx, _ = CC.read_asc_fast(Path(run) / f"res-{i:04d}.Qx")
    qy, _ = CC.read_asc_fast(Path(run) / f"res-{i:04d}.Qy")
    r, c = _CTX["r"], _CTX["c"]
    q = np.stack([qx[r, c], qx[r, c + 1], qy[r, c], qy[r + 1, c]], 1).astype(np.float32)
    hh = np.where(np.isfinite(h), h, 0.0)
    hs = sc(hh, _CTX["grid"], _CTX["site_x"], _CTX["site_y"]).astype(np.float32)
    return dict(i=i, h95=h[r, c].astype(np.float32), q95=q, h93=hs)


def extract_run(run: Path, grid, r, c, site_x, site_y) -> dict:
    import multiprocessing as mp
    global _CTX
    _CTX = dict(run=str(run), grid=grid, r=r, c=c, site_x=site_x, site_y=site_y)
    with mp.get_context("fork").Pool(8) as pool:
        res = pool.map(_frame_task, range(N_FRAMES), chunksize=4)
    res.sort(key=lambda d: d["i"])
    return dict(H95=np.stack([d["h95"] for d in res]), Q95=np.stack([d["q95"] for d in res]),
                H93=np.stack([d["h93"] for d in res]))


def section_flux_at(run: Path, frames: list[int], grid, secs: dict, key: str) -> np.ndarray:
    """指定帧的断面法向通量 Q_n（m³/s）。"""
    out = np.zeros((len(frames), len(secs)), float)
    for fi, i in enumerate(frames):
        qx, _ = C.read_asc_fast(run / f"res-{i:04d}.Qx")
        qy, _ = C.read_asc_fast(run / f"res-{i:04d}.Qy")
        for j, (sid, s) in enumerate(secs.items()):
            out[fi, j] = section_flux(qx, qy, grid, s["transect"], s["mask"])
    return out


# ---------------------------------------------------------------- 来源审计
def provenance(run_ids: list[str]) -> pd.DataFrame:
    """逐 run 汇总 manifest/哈希/时间；时间同时给 naive 本地字符串与 UTC（本地=CST, UTC+8）。"""
    rows = []
    for rid in run_ids:
        d = C.RUNS / rid
        m = json.loads((d / "run_manifest.json").read_text())
        start_naive = m.get("started")
        utc = None
        if start_naive:
            utc = (pd.Timestamp(start_naive) - pd.Timedelta(hours=8)).strftime("%Y-%m-%dT%H:%M:%SZ")
        rows.append(dict(
            run_id=rid, binary=m.get("binary"), binary_sha256=m.get("binary_sha256"),
            gpu_index=m.get("gpu_index"), returncode=m.get("returncode"), wall_s=m.get("wall_s"),
            started_naive_local=start_naive, finished_naive_local=m.get("finished"),
            started_utc_if_local_CST=utc,
            dem_sha256=m.get("solver_input_sha256", {}).get(f"{m.get('run_dir')}/dem.asc"),
            run_par_sha256=m.get("solver_input_sha256", {}).get(f"{m.get('run_dir')}/run.par"),
            n_inputs_hashed=len(m.get("solver_input_sha256", {})),
            n_wd=len(list(d.glob("res-*.wd"))), meta=m.get("meta"),
            has_eval_official=(d / "eval_official.json").exists(),
            eval_official_sha256=C.sha256(d / "eval_official.json") if (d / "eval_official.json").exists() else None,
            run_log_last_line=(d / "run.log").read_text(errors="ignore").strip().splitlines()[-1][:80],
            run_log_wall_s=next((float(l.split("loop time")[1].split()[0]) for l in
                                 (d / "run.log").read_text(errors="ignore").splitlines() if "loop time" in l), None),
        ))
    return pd.DataFrame(rows)


def peak_timing_audit() -> pd.DataFrame:
    """官方峰时差 = 模拟峰时 − 观测峰时（有符号）；同时报告绝对峰时误差。"""
    runs = ["P24R2-C0-E2-BASE", "P24R2-C0-E2-BASE-FIXAB", "P24R2-C2-E2-GEOM", "P24R2-C2-E2-GEOM-FIXAB",
            "P24R2-C2A-E2-GEOM", "P24R2-C2A-E2-GEOM-FIXAB"]
    rows = []
    for rid in runs:
        ev = json.loads((C.RUNS / rid / "eval_official.json").read_text())
        for sid, st in ev["stations"].items():
            rows.append(dict(run_id=rid, station_id=sid, station=st["name"],
                             nse_rise=st["nse_rise"], rmse_rise_m=st["rmse_rise_m"],
                             peak_timing_signed_h=st["peak_timing_h"], peak_timing_abs_h=abs(st["peak_timing_h"]),
                             sim_peak_t_h=st["sim_peak_t_h"], obs_peak_t_h=st["obs_peak_t_h"],
                             emass=ev["emass"]))
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- 主流程
def main() -> int:
    t0 = time.time()
    cache = ROOT / "runs/plan24_r2/P24R2-WP05R-CACHE"
    cache.mkdir(parents=True, exist_ok=True)
    reuse = "--reuse-cache" in sys.argv

    # ---------- 锁定输入
    dem0, _ = C.read_asc_fast(RUN_C0 / "dem.asc")
    demA, _ = C.read_asc_fast(RUN_C2A / "dem.asc")
    man0, _ = C.read_asc_fast(RUN_C0 / "manning.asc")
    manA, _ = C.read_asc_fast(RUN_C2A / "manning.asc")
    assert dem0.shape == demA.shape and np.array_equal(man0, manA), "manning 应逐位一致（单因素）"
    grid = grid_from_asc(RUN_C0 / "dem.asc")
    with rasterio.open(CORR_TIF) as ds:
        corridor = ds.read(1).astype(float)
    with rasterio.open(DIFF_TIF) as ds:
        diff = ds.read(1).astype(float)
        tr_aff = ds.transform
    rc, cc = np.nonzero(np.abs(diff) > 1e-9)
    x95 = tr_aff.c + (cc + 0.5) * tr_aff.a
    y95 = tr_aff.f + (rc + 0.5) * tr_aff.e
    dz = diff[rc, cc]
    assert len(rc) == N_CELLS and (dz > 0).all(), (len(rc), dz.min())

    S = pd.read_parquet(SITES_PQ)
    T = centerline_tangents(S)
    from scipy.spatial import cKDTree
    dist_site, idx_site = cKDTree(np.c_[S.x, S.y]).query(np.c_[x95, y95])
    uniq_sites = np.unique(idx_site)
    assert len(uniq_sites) == N_SITES, len(uniq_sites)
    # 站点坐标（93 个）
    site_tbl = S.iloc[uniq_sites].reset_index().rename(columns={"index": "site_row"})
    site_tbl["site_id"] = uniq_sites
    site_tbl = site_tbl.merge(T, on=["reach_id", "chainage_m"], how="left")
    assert site_tbl.tx.notna().all()
    site_x = site_tbl.x.to_numpy()
    site_y = site_tbl.y.to_numpy()

    # 官方断面
    rd = json.loads(REACH_JSON.read_text())
    secs_official = rd["sections"]

    # ---------- 提取（读既有 run 输出，不跑求解器）
    ck = cache / "extract.npz"
    if reuse and ck.exists():
        z = np.load(ck)
        ex = {k: z[k] for k in ("H95_C0", "Q95_C0", "H93_C0", "H95_C2a", "Q95_C2a", "H93_C2a")}
        print("[cache] reuse", ck, flush=True)
    else:
        ex = {}
        for lab, run in (("C0", RUN_C0), ("C2a", RUN_C2A)):
            t1 = time.time()
            d = extract_run(run, grid, rc, cc, site_x, site_y)
            ex[f"H95_{lab}"] = d["H95"]
            ex[f"Q95_{lab}"] = d["Q95"]
            ex[f"H93_{lab}"] = d["H93"]
            print(f"[extract] {lab} {time.time() - t1:.0f}s", flush=True)
        np.savez_compressed(ck, **ex)

    t_h = C.snapshot_times(RUN_C0) / 3600.0
    assert len(t_h) == N_FRAMES, len(t_h)

    # ---------- 95 格活动统计
    tx95 = T.set_index(["reach_id", "chainage_m"]).loc[
        list(zip(S.reach_id.to_numpy()[idx_site], S.chainage_m.to_numpy()[idx_site]))].tx.to_numpy()
    ty95 = T.set_index(["reach_id", "chainage_m"]).loc[
        list(zip(S.reach_id.to_numpy()[idx_site], S.chainage_m.to_numpy()[idx_site]))].ty.to_numpy()

    def cell_stats(H, Q, lab):
        wet = H > WET_THRESHOLD
        nwet = wet.sum(0)
        wdur = nwet * 0.5
        wfrac = wdur / 240.0
        hmax = H.max(0)
        hmean_wet = np.where(nwet > 0, H.sum(0) / np.maximum(nwet, 1), 0.0)
        hmean_all = H.mean(0)
        qx_m = 0.5 * (Q[:, :, 0] + Q[:, :, 1])          # 东向单宽 m²/s
        qy_m = -0.5 * (Q[:, :, 2] + Q[:, :, 3])         # 北向单宽（Qy 数组正=北→南）
        u = np.where(H > WET_THRESHOLD, qx_m / np.maximum(H, 1e-6), np.nan)
        v = np.where(H > WET_THRESHOLD, qy_m / np.maximum(H, 1e-6), np.nan)
        spd = np.hypot(u, v)
        qn = CS * (qx_m * tx95 + qy_m * ty95)           # 顺切向法向通量 m³/s（正=下游）
        qn_abs = np.abs(qn)
        # 湿润进入/退出时间与段数
        first, last, nseg = np.full(N_CELLS, np.nan), np.full(N_CELLS, np.nan), np.zeros(N_CELLS, int)
        for j in range(N_CELLS):
            s = wet[:, j].astype(int)
            d = np.diff(np.r_[0, s, 0])
            st, en = np.where(d == 1)[0], np.where(d == -1)[0]
            nseg[j] = len(st)
            if len(st):
                first[j] = t_h[st[0]]
                last[j] = t_h[en[-1] - 1]
        cls = np.where(nwet == 0, "always_dry",
                       np.where(wfrac < 0.25, "occasional_wet",
                                np.where(wfrac < 0.9, "flood_peak_active", "main_channel_persistent_active")))
        return {
            f"wet_duration_h_{lab}": wdur, f"wet_fraction_{lab}": wfrac, f"n_wet_intervals_{lab}": nseg,
            f"first_wet_h_{lab}": first, f"last_wet_h_{lab}": last,
            f"max_depth_m_{lab}": hmax, f"mean_depth_wet_m_{lab}": hmean_wet, f"mean_depth_all_m_{lab}": hmean_all,
            f"max_speed_mps_{lab}": np.nanmax(spd, axis=0), f"max_abs_qn_m3s_{lab}": qn_abs.max(0),
            f"max_qn_m3s_{lab}": qn.max(0), f"class_{lab}": cls,
        }

    stC = cell_stats(ex["H95_C0"], ex["Q95_C0"], "C0")
    stA = cell_stats(ex["H95_C2a"], ex["Q95_C2a"], "C2a")

    # 断面 id：最近中心线站点的 segment_id；另给 250 m 聚类与最近官方断面 k
    seg_ids = S.segment_id.to_numpy()[idx_site]
    reach_ids = S.reach_id.to_numpy()[idx_site]
    chain = S.chainage_m.to_numpy()[idx_site]
    cluster = [f"{int(r)}:{int(c // 250)}" for r, c in zip(reach_ids, chain)]
    sx_o = np.array([s["x"] for s in secs_official])
    sy_o = np.array([s["y"] for s in secs_official])
    d_off, i_off = cKDTree(np.c_[sx_o, sy_o]).query(np.c_[x95, y95])

    att = pd.DataFrame(dict(
        cell_id=[f"r{int(a):04d}c{int(b):04d}" for a, b in zip(rc, cc)],
        cell_row=rc.astype(int), cell_col=cc.astype(int),
        x=np.round(x95, 2), y=np.round(y95, 2),
        z_C0=np.round(dem0[rc, cc], 3), z_C2a=np.round(demA[rc, cc], 3), dz=np.round(dz, 3),
        reach_id=reach_ids.astype(np.int64), section_id=seg_ids.astype(np.int64),
        site_id=idx_site.astype(int), site_chainage_m=np.round(chain, 1),
        dist_to_centerline_m=np.round(dist_site, 1),
        cluster_id=cluster,
        official_reach_k=i_off.astype(int), official_reach_dist_m=np.round(d_off, 0),
    ))
    for d_ in (stC, stA):
        for k, v in d_.items():
            att[k] = np.round(v, 4) if v.dtype.kind == "f" else v
    att["dz_minus_max_depth_m"] = np.round(att.dz - att["max_depth_m_C0"], 3)
    att["q_exceeds_depth_C0"] = att.dz > att["max_depth_m_C0"]
    att.to_csv(C.REP / "WP05R_C2A_ACTIVE_CELL_ATTRIBUTION.csv", index=False, encoding="utf-8-sig")

    cls_tab = pd.DataFrame({
        "class": ["always_dry", "occasional_wet", "flood_peak_active", "main_channel_persistent_active"],
        "C0_n": [int((att["class_C0"] == c).sum()) for c in
                 ["always_dry", "occasional_wet", "flood_peak_active", "main_channel_persistent_active"]],
        "C2a_n": [int((att["class_C2a"] == c).sum()) for c in
                  ["always_dry", "occasional_wet", "flood_peak_active", "main_channel_persistent_active"]],
    })
    cls_tab["C0_dz_median"] = [float(att.loc[att["class_C0"] == c, "dz"].median()) for c in cls_tab["class"]]
    cls_tab["C0_max_depth_median"] = [float(att.loc[att["class_C0"] == c, "max_depth_m_C0"].median()) for c in cls_tab["class"]]
    cls_tab.to_csv(C.REP / "WP05R_ACTIVITY_CLASSES.csv", index=False, encoding="utf-8-sig")

    # ---------- 断面 A/P/R/K/V 曲线与三水位
    # 站点水位序列：站点处 DEM(C0) + 水深采样
    Z0_site = sample_cell_centered(dem0, grid, site_x, site_y)
    ZA_site = sample_cell_centered(demA, grid, site_x, site_y)
    wseC = Z0_site[None, :] + ex["H93_C0"]
    wseA = ZA_site[None, :] + ex["H93_C2a"]
    stg = [stage_levels(wseC[:, j]) for j in range(N_SITES)]
    eta_max = float(np.nanmax(wseC)) + 5.0

    # 93 站点曲线
    curve_rows, stage_rows = [], []
    site_secs = {}
    for j in range(N_SITES):
        s = site_tbl.iloc[j]
        shared = None
        for lab, dem in (("C0", dem0), ("C2a", demA)):
            c = section_curves(dem, man0, grid, corridor, s.x, s.y, s.tx, s.ty, eta_max,
                               n_lev=80, etas=shared)
            if c is None:
                print("WARN no band", lab, s.site_id)
                continue
            if shared is None:
                shared = c.eta.to_numpy()
            c["site_id"] = int(s.site_id)
            c["section_kind"] = "changed_cell_site"
            c["label"] = f"site{s.site_id}"
            c["geometry"] = lab
            curve_rows.append(c)
        # 三水位
        sl = stg[j]
        for nm, it in (("pre", sl["pre"]), ("peak", sl["peak"]), ("rec", sl["rec"])):
            eta = float(wseC[it, j])
            for lab, dem in (("C0", dem0), ("C2a", demA)):
                c = section_curves(dem, man0, grid, corridor, s.x, s.y, s.tx, s.ty, eta, etas=np.array([eta]))
                if c is None:
                    continue
                r = c.iloc[0]
                stage_rows.append(dict(section_kind="changed_cell_site", site_id=int(s.site_id), section_k=int(i_off[0]) if False else -1,
                                       reach_id=int(s.reach_id), chainage_m=float(s.chainage_m),
                                       stage=nm, t_h=float(t_h[it]), eta=eta, geometry=lab,
                                       A_m2=r.A, P_m=r.P, R_m=r.R, K_m3s=r.K, V_m2=r.V, W_wet_m=r.W_wet,
                                       n_used=r.n_used, Q_n_m3s=np.nan, velocity_mps=np.nan))

    # 109 官方断面曲线（与 WP03 同断面几何）
    rsC = pd.read_parquet(RUN_C0 / "derived/reach_sections.parquet")
    rsA = pd.read_parquet(RUN_C2A / "derived/reach_sections.parquet")
    for s in secs_official:
        k = int(s["k"])
        sc_ = rsC[rsC.k == k].sort_values("t_h")
        sa_ = rsA[rsA.k == k].sort_values("t_h")
        if sc_.WSE.isna().all():
            continue
        shared = None
        for lab, dem in (("C0", dem0), ("C2a", demA)):
            c = section_curves(dem, man0, grid, corridor, s["x"], s["y"], s["tx"], s["ty"], eta_max,
                               n_lev=80, etas=shared)
            if c is None:
                print("WARN no band k", k, lab)
                continue
            if shared is None:
                shared = c.eta.to_numpy()
            c["site_id"] = -1
            c["section_kind"] = "official_reach_section"
            c["label"] = f"k{k:03d}"
            c["geometry"] = lab
            c["section_k"] = k
            curve_rows.append(c)
        sl = stage_levels(sc_.WSE.to_numpy())
        for nm, it in (("pre", sl["pre"]), ("peak", sl["peak"]), ("rec", sl["rec"])):
            eta = float(sc_.WSE.iloc[it])
            for lab, dem, rs in (("C0", dem0, sc_), ("C2a", demA, sa_)):
                c = section_curves(dem, man0, grid, corridor, s["x"], s["y"], s["tx"], s["ty"], eta, etas=np.array([eta]))
                if c is None:
                    continue
                r = c.iloc[0]
                stage_rows.append(dict(section_kind="official_reach_section", site_id=-1, section_k=k,
                                       reach_id=18272846, chainage_m=float(s["s_m"]),
                                       stage=nm, t_h=float(t_h[it]), eta=eta, geometry=lab,
                                       A_m2=r.A, P_m=r.P, R_m=r.R, K_m3s=r.K, V_m2=r.V, W_wet_m=r.W_wet,
                                       n_used=r.n_used,
                                       Q_n_m3s=float(rs.Q_n.iloc[it]),
                                       velocity_mps=float(rs.Q_n.iloc[it]) / r.A if r.A > 0 else np.nan))

    cur = pd.concat(curve_rows, ignore_index=True)
    # 宽表：同 label+eta 的 C0/C2a 并列
    key = ["section_kind", "label", "eta"]
    piv = cur.pivot_table(index=key, columns="geometry", values=["A", "P", "R", "K", "V", "W_wet", "n_used"], aggfunc="first")
    piv.columns = [f"{a}_{b}" for a, b in piv.columns]
    piv = piv.reset_index()
    for a in ("A", "P", "R", "K", "V", "W_wet"):
        piv[f"d{a}"] = piv[f"{a}_C2a"] - piv[f"{a}_C0"]
        piv[f"rel{a}"] = piv[f"d{a}"] / piv[f"{a}_C0"].replace(0, np.nan)
    piv["section_kind"] = piv["section_kind"].astype(str)
    piv.to_parquet(C.REP / "WP05R_CROSS_SECTION_RATING_CURVES.parquet", index=False)
    piv.to_csv(C.REP / "WP05R_CROSS_SECTION_RATING_CURVES.csv", index=False, encoding="utf-8-sig")

    stg_df = pd.DataFrame(stage_rows)
    # 三水位并排比较
    sp = stg_df.pivot_table(index=["section_kind", "site_id", "section_k", "reach_id", "chainage_m", "stage", "t_h", "eta"],
                            columns="geometry", values=["A_m2", "P_m", "R_m", "K_m3s", "V_m2", "W_wet_m", "n_used",
                                                         "Q_n_m3s", "velocity_mps"],
                            aggfunc="first")
    sp.columns = [f"{a}_{b}" for a, b in sp.columns]
    sp = sp.reset_index()
    for a in ("A_m2", "P_m", "R_m", "K_m3s", "V_m2", "W_wet_m"):
        sp[f"d{a}"] = sp[f"{a}_C2a"] - sp[f"{a}_C0"]
        sp[f"rel{a}"] = sp[f"d{a}"] / sp[f"{a}_C0"].replace(0, np.nan)
    sp.to_csv(C.REP / "WP05R_SECTION_STAGE_METRICS.csv", index=False, encoding="utf-8-sig")

    # ---------- 输水份额：95 格所在 250 m 截面通量 vs 该处中心线断面的局地 Q_n（同点同时）
    qn95 = CS * (0.5 * (ex["Q95_C0"][:, :, 0] + ex["Q95_C0"][:, :, 1]) * tx95
                 - 0.5 * (ex["Q95_C0"][:, :, 2] + ex["Q95_C0"][:, :, 3]) * ty95)
    clusters = np.array(cluster)
    uni = np.unique(clusters)
    q_cl = np.zeros((N_FRAMES, len(uni)))
    for m_, cid in enumerate(uni):
        q_cl[:, m_] = np.maximum(qn95[:, clusters == cid], 0).sum(1)
    # 每个站点的局地断面（同一断面几何）在 pre/peak/rec 三帧的 Q_n
    site_secs = {}
    for j in range(N_SITES):
        s = site_tbl.iloc[j]
        b = main_band(grid, corridor, s.x, s.y, s.tx, s.ty)
        if b["valid"]:
            site_secs[j] = dict(transect=b["transect"], mask=b["mask"])
    peak_frames = sorted({int(stg[j]["peak"]) for j in range(N_SITES)})
    fl = {}
    for fi in peak_frames:
        qx_, _ = C.read_asc_fast(RUN_C0 / f"res-{fi:04d}.Qx")
        qy_, _ = C.read_asc_fast(RUN_C0 / f"res-{fi:04d}.Qy")
        for j, s_ in site_secs.items():
            fl[(fi, j)] = section_flux(qx_, qy_, grid, s_["transect"], s_["mask"])
    share = pd.DataFrame(dict(t_h=t_h, Q95_pos_sum=np.maximum(qn95, 0).sum(1), Q95_net_sum=qn95.sum(1)))
    # 逐站点：本簇在站点峰时帧的格点通量和 / 该站局地断面 Q_n
    rows_s = []
    for j in range(N_SITES):
        s = site_tbl.iloc[j]
        it = int(stg[j]["peak"])
        cid = f"{int(s.reach_id)}:{int(s.chainage_m // 250)}"
        m_ = np.where(uni == cid)[0]
        q_loc = fl.get((it, j), np.nan)
        q_cells = float(q_cl[it, m_].sum()) if len(m_) else 0.0
        rows_s.append(dict(site_id=int(s.site_id), reach_id=int(s.reach_id), chainage_m=float(s.chainage_m),
                           cluster_id=cid, t_peak_h=float(t_h[it]), Q_cells_pos_sum_m3s=q_cells,
                           Q_local_section_m3s=float(q_loc),
                           share_of_local_section=(q_cells / q_loc if q_loc and q_loc > 0 else np.nan),
                           n_changed_cells=int((clusters == cid).sum())))
    share_site = pd.DataFrame(rows_s)
    share_site.to_csv(C.REP / "WP05R_95CELL_FLUX_SHARE.csv", index=False, encoding="utf-8-sig")

    # ---------- 来源审计
    runs6 = ["P24R2-C0-E2-BASE", "P24R2-C0-E2-BASE-FIXAB", "P24R2-C2-E2-GEOM",
             "P24R2-C2-E2-GEOM-FIXAB", "P24R2-C2A-E2-GEOM", "P24R2-C2A-E2-GEOM-FIXAB"]
    prov = provenance(runs6 + ["P24R2-WP01-REP6H", "P24R2-WP05-C2A-REP6H"])
    prov.to_csv(C.REP / "WP05R_RUN_PROVENANCE.csv", index=False, encoding="utf-8-sig")
    pt = peak_timing_audit()
    pt.to_csv(C.REP / "WP05R_PEAK_TIMING_SIGN_AUDIT.csv", index=False, encoding="utf-8-sig")

    # ---------- 图
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(10, 8))
    colors = {"always_dry": "0.6", "occasional_wet": "#8ecae6", "flood_peak_active": "#fb8500",
              "main_channel_persistent_active": "#023047"}
    for c, col in colors.items():
        m = att["class_C0"] == c
        ax.scatter(att.x[m], att.y[m], s=22, c=col, label=f"{c} (n={int(m.sum())})")
    ax.set_xlabel("x (m, EPSG:32648)")
    ax.set_ylabel("y (m)")
    ax.set_title("WP05R：C2a 95 个改动格点在 E2 中的活动分类（C0 输出，湿阈值 0.05 m）")
    ax.legend(fontsize=8)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(C.FIG / "WP05R_cells_activity_map.png", dpi=130)
    plt.close(fig)

    fig, axs = plt.subplots(1, 2, figsize=(13, 4.5))
    axs[0].scatter(att.dz, att["wet_fraction_C0"], s=20, alpha=0.8)
    axs[0].set_xlabel("dz (m)")
    axs[0].set_ylabel("C0 湿时比例（0–1）")
    axs[0].set_title("床面抬升幅度 vs 湿时比例")
    axs[0].grid(alpha=0.3)
    axs[1].hist([att["max_depth_m_C0"], att["max_depth_m_C2a"]], bins=30, label=["C0", "C2a"])
    axs[1].set_xlabel("最大水深 (m)")
    axs[1].set_ylabel("格点数")
    axs[1].set_title("95 格最大水深分布")
    axs[1].legend()
    axs[1].grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(C.FIG / "WP05R_dz_vs_activity.png", dpi=130)
    plt.close(fig)

    # 代表断面 K(η)
    rel = stg_df.copy()
    rel["relK"] = np.nan
    for i in rel.index:
        k0 = sp[(sp.section_kind == rel.section_kind[i]) & (sp.site_id == rel.site_id[i]) &
                (sp.section_k == rel.section_k[i]) & (sp.stage == rel.stage[i])]
        if len(k0):
            rel.loc[i, "relK"] = float(k0.relK_m3s.iloc[0])
    top = rel[(rel.geometry == "C0") & rel.relK.notna()].assign(ar=rel.relK.abs()).sort_values("ar", ascending=False)
    picks = []
    for kind in ("official_reach_section", "changed_cell_site"):
        sub = top[top.section_kind == kind].head(3)
        picks += list(zip(sub.section_kind, sub.label if "label" in sub else sub.site_id, sub.site_id, sub.section_k))
    fig, axs = plt.subplots(2, 3, figsize=(15, 8))
    for ax_, (kind, _, sid, sk) in zip(axs.ravel(), picks[:6]):
        lab = f"k{int(sk):03d}" if kind == "official_reach_section" else f"site{int(sid)}"
        sub = piv[(piv.section_kind == kind) & (piv.label == lab)]
        if sub.empty:
            ax_.set_axis_off()
            continue
        ax_.plot(sub.eta, sub.K_C0 / 1e3, label="C0")
        ax_.plot(sub.eta, sub.K_C2a / 1e3, "--", label="C2a")
        ax_.set_title(f"{lab} K(η) (×10³ m³/s)")
        ax_.set_xlabel("η (m)")
        ax_.set_ylabel("K (×10³ m³/s)")
        ax_.grid(alpha=0.3)
        ax_.legend(fontsize=8)
    fig.suptitle("WP05R：代表断面输水能力曲线 C0 vs C2a")
    fig.tight_layout()
    fig.savefig(C.FIG / "WP05R_rating_curves_representative.png", dpi=130)
    plt.close(fig)

    # ---------- 汇总统计
    relK_all = sp.relK_m3s.abs()
    site_relK = sp[sp.section_kind == "changed_cell_site"].groupby("site_id").relK_m3s.apply(lambda v: v.abs().max())
    official_relK = sp[sp.section_kind == "official_reach_section"].groupby("section_k").relK_m3s.apply(lambda v: v.abs().max())
    summary = dict(
        created_utc=C.now_utc(), wp="WP05R",
        changed_cells=dict(n=95, dz_min=float(dz.min()), dz_max=float(dz.max()),
                           volume_Mm3=float(dz.sum() * CS * CS / 1e6), all_raised=True),
        location=dict(n_sites=N_SITES, dist_to_centerline_m=dict(
            min=float(dist_site.min()), median=float(np.median(dist_site)), max=float(dist_site.max())),
            n_clusters=int(att.cluster_id.nunique()),
            n_reaches=int(att.reach_id.nunique()),
            official_reach_cells_within_500m=int((d_off < 500).sum()),
            official_reach_cells_within_2km=int((d_off < 2000).sum())),
        activity_C0=dict(
            class_counts={c: int((att["class_C0"] == c).sum()) for c in cls_tab["class"]},
            wet_fraction_mean=float(att["wet_fraction_C0"].mean()),
            max_depth_median=float(att["max_depth_m_C0"].median()),
            max_depth_max=float(att["max_depth_m_C0"].max()),
            max_speed_max=float(att["max_speed_mps_C0"].max()),
            max_abs_qn_median=float(att["max_abs_qn_m3s_C0"].median()),
            max_abs_qn_max=float(att["max_abs_qn_m3s_C0"].max()),
            n_cells_with_peak_abs_qn_gt_1=int((att["max_abs_qn_m3s_C0"] > 1).sum()),
            n_cells_dz_exceeds_peak_depth=int(att["q_exceeds_depth_C0"].sum()),
        ),
        activity_C2a=dict(
            class_counts={c: int((att["class_C2a"] == c).sum()) for c in cls_tab["class"]},
            wet_fraction_mean=float(att["wet_fraction_C2a"].mean()),
            max_depth_median=float(att["max_depth_m_C2a"].median()),
            max_depth_max=float(att["max_depth_m_C2a"].max()),
        ),
        storage_change=dict(
            max_cum_storage_delta_Mm3=float(((ex["H95_C0"] - ex["H95_C2a"]).sum(1) * CS * CS).max() / 1e6),
            at_peak_t_h=float(t_h[int(((ex["H95_C0"] - ex["H95_C2a"]).sum(1)).argmax())]),
            final_storage_delta_Mm3=float(((ex["H95_C0"] - ex["H95_C2a"]).sum(1) * CS * CS)[-1] / 1e6),
        ),
        rating_curves=dict(
            n_curve_rows=int(len(piv)),
            n_stage_rows=int(len(sp)),
            n_sites=93, n_official_sections=int(sp[sp.section_kind == "official_reach_section"].section_k.nunique()),
            relK_abs_median_site=float(site_relK.median()),
            relK_abs_p90_site=float(site_relK.quantile(0.9)),
            relK_abs_max_site=float(site_relK.max()),
            n_sites_relK_gt_5pct=int((site_relK > 0.05).sum()),
            n_sites_relK_gt_10pct=int((site_relK > 0.10).sum()),
            relK_abs_median_official=float(official_relK.median()),
            relK_abs_max_official=float(official_relK.max()),
            relV_abs_median=float(sp.relV_m2.abs().median()),
            relK_abs_median_all=float(relK_all.median()),
            relK_abs_p90_all=float(relK_all.quantile(0.9)),
            n_curve_rows_dK_positive=int((piv.dK > 1e-6).sum()),
            n_curve_rows_dK_nonnull=int(piv.dK.notna().sum()),
            relK_positive_max=float(piv.loc[piv.dK > 1e-6, "relK"].max()) if (piv.dK > 1e-6).any() else 0.0,
            n_stage_rows_dK_positive=int((sp.dK_m3s > 1e-9).sum()),
            relK_positive_stage_max=float(sp.loc[sp.dK_m3s > 1e-9, "relK_m3s"].max()) if (sp.dK_m3s > 1e-9).any() else 0.0,
            note="抬升使 A 不增，但湿周可因抬升缩短使 R 增大，故少数水位下 K 可小幅上升；K 不保证单调于 z",
        ),
        flux_share=dict(
            n_clusters=int(len(uni)),
            max_Q95_pos_sum_m3s=float(share.Q95_pos_sum.max()),
            t_h_at_max=float(share.t_h.iloc[int(share.Q95_pos_sum.argmax())]),
            site_peak_Q_cells_sum_median_m3s=float(share_site.Q_cells_pos_sum_m3s.median()),
            site_peak_Q_local_section_median_m3s=float(share_site.Q_local_section_m3s.median()),
            site_share_median=float(share_site.share_of_local_section.median()),
            site_share_p10=float(share_site.share_of_local_section.quantile(0.1)),
            site_share_p90=float(share_site.share_of_local_section.quantile(0.9)),
            site_share_max=float(share_site.share_of_local_section.max()),
            n_sites_share_gt_1=int((share_site.share_of_local_section > 1.0).sum()),
            note="分子=同一 250 m 截面内改动格点顺流向正通量之和；分母=该站点局地断面 Q_n（同断面几何，C0 峰时帧）",
        ),
        provenance=dict(
            wp05_manifest_created_utc="2026-12-20T10:01:48+00:00",
            full_event_runs_started_naive_local=dict(zip(prov.run_id, prov.started_naive_local)),
            full_event_runs_started_utc_if_local_CST=dict(zip(prov.run_id, prov.started_utc_if_local_CST)),
            wp05_6h_run="P24R2-WP05-C2A-REP6H",
            note="run_manifest.started 为无时区本地时间（服务器 TZ=Asia/Shanghai, UTC+8）；WP05 manifest created_utc 为 UTC。",
        ),
        inputs=dict(
            diff_tif=C.sha256(DIFF_TIF), corridor_tif=C.sha256(CORR_TIF),
            dem_C0=C.sha256(RUN_C0 / "dem.asc"), dem_C2a=C.sha256(RUN_C2A / "dem.asc"),
            manning_C0=C.sha256(RUN_C0 / "manning.asc"),
            reach_definition=C.sha256(REACH_JSON),
            sites_pq=C.sha256(SITES_PQ),
            run_manifest_C0=C.sha256(RUN_C0 / "run_manifest.json"),
            run_manifest_C2a=C.sha256(RUN_C2A / "run_manifest.json"),
            eval_official_C0=C.sha256(RUN_C0 / "eval_official.json"),
            eval_official_C2a=C.sha256(RUN_C2A / "eval_official.json"),
            evaluate_script=C.sha256(ROOT / "scripts/12_evaluate.py"),
        ),
        outputs={}, git_head=C.git_state()["head"] if hasattr(C, "git_state") else None,
    )
    for f in ["WP05R_C2A_ACTIVE_CELL_ATTRIBUTION.csv", "WP05R_CROSS_SECTION_RATING_CURVES.parquet",
              "WP05R_SECTION_STAGE_METRICS.csv", "WP05R_RUN_PROVENANCE.csv",
              "WP05R_PEAK_TIMING_SIGN_AUDIT.csv", "WP05R_95CELL_FLUX_SHARE.csv",
              "WP05R_ACTIVITY_CLASSES.csv"]:
        summary["outputs"][f] = C.sha256(C.REP / f)
    C.write_json(C.MAN / "P24R2_WP05R_geometry_activity.json", summary)
    print(json.dumps({k: summary[k] for k in ("activity_C0", "rating_curves", "flux_share")}, ensure_ascii=False, indent=1))
    print("elapsed_s", round(time.time() - t0, 1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
