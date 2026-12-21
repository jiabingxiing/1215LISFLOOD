#!/usr/bin/env python3
"""WP12：无测站上游流量集合重建与完整传播窗口敏感性（DIAGNOSTIC_ONLY）。

设计（预注册于 config/experiments/plan24_r2/wp12_inflow_matrix.yaml）：
  总入流分解  T(t) = Q_obs_nakan(t) - Q_ref_1272(t) + Q_member(t)
  Q_ref_1272 = Q_obs_80703400 * (1269.4/1880)  （alpha=1.0）
  结构 A：事件降雨—径流（SCS-CN, CN∈{60,65,75}）+ Nash 单位线（k∈{5,9,14} h），
          IMERG 或 ERA5 面平均降雨；事件前（t<48 h）有效降雨置零；b0 锚定 t=48 h。
  结构 B：在妙实测流量的区域化（alpha=1.0 / 0.7）；alpha=1.0 与 C0 逐字节恒等（复用 C0）。
  单因素扰动：A_CN65_k9 异常过程上的峰值+20%、体积−20%、峰宽×1.5、提前/推后 4 h。
  组合：保留来源配对（IMERG 或 ERA5 内部组合）。

只改 upstream QVAR 之外的其他 C0 输入必须逐字节一致（单因素门禁）。
输出：runs/plan24_r2/P24R2-WP12-<member>/；汇总 CSV 写 reports/plan24_r2/WP12_*.csv。
"""
from __future__ import annotations

import json
import shutil
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import gamma

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402
from lfp.plan24_r2 import pipeline as P  # noqa: E402
from lfp.losses import scs_net_rain  # noqa: E402
from lfp.metrics import read_bdy, read_stage, window_wet_max, cumulative_inflow, evaluate_rise  # noqa: E402

C0 = ROOT / "runs/plan24_r2/P24R2-C0-E2-BASE"
WP = "P24R2-WP12-"
RUNS = ROOT / "runs/plan24_r2"
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
CACHE = ROOT / "runs/plan24_r2/P24R2-WP07-CACHE"
A_KM2 = 1269.4
F = A_KM2 * 1e6 / 3.6e6              # 净雨 mm × F = m³/s 的小时体积（A/3.6）
ALPHA_REF = 1269.4 / 1880.0
BASE_H = 48

A_SPECS = [(cn, k) for cn in (60, 65, 75) for k in (5, 9, 14)]
# 原样官方脚本（慢速读取）的交叉核对子集：基线成员 + 两端 + 扰动。其余成员用同一
# scripts/12_evaluate.py 的 evaluate_run（pipeline.evaluate，快读等价实现，测试保证等价）。
OFFICIAL_SUBSET = {"A_CN65_k9", "A_CN60_k5", "A_CN75_k5", "A_ERA5_CN65_k9", "B_alpha0.7", "P_PEAK_PLUS20"}
MEMBERS = [f"A_CN{cn}_k{k}" for cn, k in A_SPECS] + ["A_ERA5_CN65_k9", "B_alpha1.0", "B_alpha0.7"]
PERTURB = ["P_PEAK_PLUS20", "P_VOL_MINUS20", "P_WIDTH_X1P5", "P_EARLY4", "P_LATE4"]
COMBOS = ["C1_IMERG_CN65_PEAK20_WIDTH150", "C2_ERA5_CN65_PEAK20", "C3_IMERG_CN75_EARLY4"]
ALL = MEMBERS + PERTURB + COMBOS
NEW = [m for m in ALL if m != "B_alpha1.0"]


# ---------------------------------------------------------------- 观测/降雨
def _hourly_obs() -> tuple[np.ndarray, np.ndarray]:
    h = pd.read_csv(ROOT / "data/processed/hydro/E2_hydro_long.csv", dtype={"station_id": str})
    z = h[h.station_id == "80703400"].sort_values("time").Q.to_numpy(float)
    n = h[h.station_id == "80703500"].sort_values("time").Q.to_numpy(float)
    assert len(z) == 192 and len(n) == 192
    qz = np.r_[np.full(BASE_H, z[0]), z]
    qn = np.r_[np.full(BASE_H, n[0]), n]
    return np.r_[qz, qz[-1]], np.r_[qn, qn[-1]]          # 0..240 h


def _c0_upstream() -> np.ndarray:
    a = read_bdy(C0 / "model.bdy")["upstream"]
    q = a[:, 0] * C.RESOLUTION_M
    return np.r_[q, q[-1]]


def _rain() -> tuple[np.ndarray, np.ndarray]:
    im = np.load(CACHE / "imerg_catch_hourly.npy")[:288].astype(float) / 2.0
    er = np.load(CACHE / "era5_catch_hourly.npy")[:288].astype(float)
    return im, er


def _nash(q: np.ndarray, k: float, n: int = 2, hours: int = 200) -> np.ndarray:
    t = np.arange(hours)
    hh = gamma.pdf(t, a=n, scale=k)
    hh /= hh.sum()
    return np.convolve(q, hh)[: len(q)]


def build_series() -> dict:
    """返回 {name: dict(T=总入流 m3/s [0..240], q=成员分量, structure, params)} + 公共项。"""
    qzm, qnk = _hourly_obs()
    qobs = _c0_upstream()
    ref = qzm * ALPHA_REF
    b0 = float(ref[BASE_H])
    im, er = _rain()
    S = {}

    def member(name, q, structure, params):
        q = np.asarray(q, float)
        T = qobs - ref + q
        S[name] = dict(T=T[:241], q=q[:241], structure=structure, params=params, b0=b0)

    for cn, k in A_SPECS:
        e = scs_net_rain(im, cn)
        ep = e.copy(); ep[BASE_H:] = 0.0          # 事件前有效降雨置零
        resp = _nash(e, k) - _nash(ep, k)
        member(f"A_CN{cn}_k{k}", b0 + resp[:241] * F, "A_event_rainfall_runoff",
               dict(rain="IMERG_corrected", cn=cn, k_h=k, effective_rain_mm=float((e - ep)[:240].sum())))
    e = scs_net_rain(er, 65); ep = e.copy(); ep[BASE_H:] = 0.0
    member("A_ERA5_CN65_k9", b0 + (_nash(e, 9) - _nash(ep, 9))[:241] * F,
           "A_event_rainfall_runoff", dict(rain="ERA5", cn=65, k_h=9, effective_rain_mm=float((e - ep)[:240].sum())))
    member("B_alpha1.0", ref.copy(), "B_regionalization", dict(alpha=1.0, role="identity_control"))
    member("B_alpha0.7", b0 + (qzm - qzm[BASE_H]) * ALPHA_REF ** 0.7,
           "B_regionalization", dict(alpha=0.7))

    # 单因素扰动：在 A_CN65_k9 的事件异常上做
    a = np.where(np.arange(241) >= BASE_H, S["A_CN65_k9"]["q"] - b0, 0.0)
    tp = int(np.argmax(a)); V = float(a.sum())

    def stretch(x, f):
        tt = np.arange(241.0); tq = tp + (tt - tp) / f
        return np.interp(tq, tt, x, left=0.0, right=0.0)

    def shift(x, s):
        out = np.zeros_like(x)
        if s > 0:
            out[s:] = x[:-s]
        else:
            out[:s] = x[-s:]
        return out

    d = a.copy(); d[tp + 1:] *= 1 + 0.2 * V / d[tp + 1:].sum()
    pert = dict(P_PEAK_PLUS20=a * 1.2, P_VOL_MINUS20=d, P_WIDTH_X1P5=stretch(a, 1.5),
                P_EARLY4=shift(a, -4), P_LATE4=shift(a, 4))
    for nm, aa in pert.items():
        member(nm, b0 + aa, "A_perturbation", dict(base="A_CN65_k9", perturbation=nm))
    a75 = np.where(np.arange(241) >= BASE_H, S["A_CN75_k9"]["q"] - b0, 0.0)
    era = np.where(np.arange(241) >= BASE_H, S["A_ERA5_CN65_k9"]["q"] - b0, 0.0)
    comb = dict(C1_IMERG_CN65_PEAK20_WIDTH150=stretch(a * 1.2, 1.5),
                C2_ERA5_CN65_PEAK20=era * 1.2, C3_IMERG_CN75_EARLY4=shift(a75, -4))
    for nm, aa in comb.items():
        member(nm, b0 + aa, "A_interaction", dict(components=nm))
    meta = dict(b0=b0, ref=ref[:241], qobs=qobs[:241], qzm=qzm[:241], qnk=qnk[:241],
                imerg=im[:288], era5=er[:288], alpha_ref=ALPHA_REF)
    return dict(series=S, meta=meta)


# ---------------------------------------------------------------- 生成 bdy / 暂存
def _bdy_text(T: np.ndarray) -> str:
    lines = (C0 / "model.bdy").read_text().splitlines()
    head = lines[:3]                                    # 注记 + upstream + "240 seconds"
    body = "\n".join(f"{q / C.RESOLUTION_M:.4f}\t{3600.0 * i:.1f}" for i, q in enumerate(T[:240]))
    tail = lines[3 + 240:]                              # zuojiang / north 原样
    return "\n".join(head) + "\n" + body + "\n" + "\n".join(tail) + "\n"


def run_dir(name: str) -> Path:
    return RUNS / f"{WP}{name}"


def build_one(name: str, spec: dict) -> dict:
    """暂存一个成员（单因素门禁：仅 model.bdy 不同）。B_alpha1.0 恒等 C0，不暂存也不运行。"""
    d = run_dir(name)
    if name != "B_alpha1.0":
        assert d != C0
        txt = _bdy_text(spec["T"])
        tmp = RUNS / f".wp12_bdy_{name}.txt"
        tmp.write_text(txt)
        if not (d / "model.bdy").exists():
            st = C.stage_single_factor(d, "model.bdy", tmp)
            C.write_json(d / "staging_manifest.json",
                         dict(run_id=f"{WP}{name}", member=name, **st,
                              meta=dict(wp="WP12", structure=spec["structure"], params=spec["params"],
                                        status="DIAGNOSTIC_ONLY")))
        tmp.unlink(missing_ok=True)
    else:
        d.mkdir(parents=True, exist_ok=True)
        (d / "identity_note.json").write_text(json.dumps(dict(
            member=name, identical_to_C0_upstream=True,
            upstream_bdy_sha256=C.sha256(C0 / "model.bdy"), status="DIAGNOSTIC_ONLY"), indent=2))
        tmp = C0
    src = C0 if name == "B_alpha1.0" else d
    # 边界账本（逐成员）
    b = read_bdy(src / "model.bdy")
    q = spec["T"][:240]
    rain_lines = (src / "net_rain.rain").read_text().splitlines()
    n = int(rain_lines[1].split()[0])
    rain = np.array([[float(x) for x in l.split()] for l in rain_lines[2:2 + n]])
    area = 1485 * 1075 * 2500.0
    ledger = dict(
        member=name, structure=spec["structure"], params=spec["params"],
        bdy_upstream_block_sha256=_sha_bytes(_bdy_text(spec["T"]).encode()),
        formula="T(t)=Q_obs_nakan(t)-Q_ref_1272(t)+Q_member(t)",
        upstream_volume_m3=float(cumulative_inflow(b, 864000.0, 50.0)),
        zuojiang_volume_m3=float(cumulative_inflow({"zuojiang": b["zuojiang"]}, 864000.0, 50.0)),
        rain_volume_m3=float(rain[:, 0].sum() * area * 1e-3),
        east_boundary_volume_m3=0.0,
        east_rainfall_added=0.0,
        pre_event_upstream_m3s=206.0,
        upstream_at_48h_m3s=float(spec["T"][BASE_H]),
        q_member_peak_m3s=float(spec["q"][BASE_H:].max()),
        q_member_peak_t_h=int(spec["q"][BASE_H:].argmax() + BASE_H),
        q_member_volume_0_240_m3=float(spec["q"].sum() * 3600.0),
        total_peak_m3s=float(spec["T"][BASE_H:].max()),
        total_peak_t_h=int(spec["T"][BASE_H:].argmax() + BASE_H),
        no_double_count_rule="measured 1272.4 component removed from gauged total before inserting member",
        rain_file_sha256=C.sha256(src / "net_rain.rain"),
        status="DIAGNOSTIC_ONLY",
    )
    C.write_json(d / "wp12_boundary_ledger.json", ledger)
    return dict(member=name, dir=str(d.relative_to(ROOT)), upstream_at_48h=float(spec["T"][BASE_H]),
                peak=float(spec["T"][BASE_H:].max()), peak_t=int(spec["T"][BASE_H:].argmax() + BASE_H),
                vol=float(spec["T"].sum() * 0.0036))


# ---------------------------------------------------------------- 求解 + 后处理
def solve_many(names: list[str], workers: int = 2, bins: list[Path] | None = None) -> dict:
    """并发运行求解器（默认两两）。bins 为允许使用的 GPU（默认 [2,3]）。"""
    bins = bins or [2, 3]
    out = {}

    def one(args):
        i, name = args
        d = run_dir(name)
        if (d / "res.mass").exists():
            return name, "exists"
        man = C.run_solver(d.resolve(), C.SOLVER_PROD.resolve(), gpu=bins[i % len(bins)], log="run.log")
        return name, dict(rc=man["returncode"], wall=man["wall_s"], gpu=bins[i % len(bins)])

    with ThreadPoolExecutor(max_workers=workers) as ex:
        for name, r in ex.map(one, list(enumerate(names))):
            out[name] = r
            print("solve", name, r, flush=True)
    return out


def reach_context() -> dict:
    """加载/重建 NP-县城河段几何（不写回定义文件）。stored definition_sha256 必须与本进程
    重建的几何一致；不调用 build_reach_definition()，因为它会改写 created_utc 导致旧哈希失效。"""
    import geopandas as gpd
    import rasterio
    from lfp.plan24_r2 import reach as R
    from lfp.diagnostics.plan24_r1.section_geometry import corridor_fraction_50m, grid_from_asc
    grid = grid_from_asc(C.C0 / "dem.asc")
    with rasterio.open(ROOT / "data/processed/channel/corridor_12.5.tif") as ds:
        corridor50 = corridor_fraction_50m(ds.read(1) > 0, (grid.nrows, grid.ncols))
    g = gpd.read_file(ROOT / "data/processed/plan24_r1/hoo_candidates.gpkg", layer="candidate_geometries")
    w = g[(g.kind == "official_window") & (g.role == "baseline")].set_index("station_id")
    ends = [(float(w.loc[s, "center_x"]), float(w.loc[s, "center_y"])) for s in R.STATIONS]
    rch = R.define_reach(grid, corridor50, ends[0], ends[1])
    stored = json.loads((ROOT / "data/derived/plan24_r2/reach/reach_definition.json").read_text())
    assert abs(stored["length_m"] - rch["length_m"]) < 1e-6
    assert stored["n_sections"] == rch["n_sections"]
    assert stored["control_volume"]["n_cells"] == rch["control_volume"]["n_cells"]
    return dict(rch=rch, grid=grid, channel=corridor50 >= 0.25, faces=R.face_table(
        ROOT / "data/derived/plan24_r2/geometry/shortcut_faces_50m.csv"),
        definition_sha256=stored["definition_sha256"])


def post_one(name: str, n_proc: int = 8) -> dict:
    """评估 + HOO + 河段 + 自算指标；B_alpha1.0 复用 C0（只读）。幂等。"""
    from lfp.plan24_r2 import hoo_extract as H, reach as R
    d = C0 if name == "B_alpha1.0" else run_dir(name)
    out = run_dir(name)                       # 指标与账本写这里；B_alpha1.0 不写 C0
    out.mkdir(parents=True, exist_ok=True)
    if name != "B_alpha1.0":
        if not (d / "eval.json").exists():
            P.evaluate(d)
        if name in OFFICIAL_SUBSET and not (d / "eval_official.json").exists():
            P.official_script_raw(d)
        if not H.up_to_date(d / "hoo"):
            H.extract(d, d / "hoo", n_proc=n_proc)
        rd = reach_context()
        (d / "derived").mkdir(exist_ok=True)
        rm = d / "derived" / "reach_manifest.json"
        key = dict(definition_sha256=rd["definition_sha256"], reach_py_sha256=C.sha256(Path(R.__file__)))
        cur = json.loads(rm.read_text()) if rm.exists() else {}
        if any(cur.get(k) != v for k, v in key.items()) or not (d / "derived" / "reach_sections.parquet").exists():
            res = R.extract(d, rd["rch"]["pts"], rd["rch"]["secs"], rd["rch"]["masks"], rd["grid"],
                            C.read_asc_fast(d / "dem.asc")[0], rd["channel"], rd["grid"].dx,
                            C.snapshot_times_h(d), n_proc=n_proc, faces=rd["faces"])
            pd.concat(res["series"], ignore_index=True).to_parquet(d / "derived" / "reach_sections.parquet", index=False)
            res["ledger"].to_parquet(d / "derived" / "reach_ledger.parquet", index=False)
            C.write_json(rm, dict(**key, n_frames=int(len(res["ledger"])),
                                   n_section_rows=int(sum(len(x) for x in res["series"])), created_utc=C.now_utc()))
    m = member_metrics(d, out, name)
    C.write_json(out / "wp12_metrics.json", m)
    return m


def member_metrics(d: Path, out: Path, name: str) -> dict:
    """单成员：官方评分、WSE 过程统计、传播滞后、HOO、河段、账本、解释方差（相对 C0）。"""
    from lfp.plan24_r2 import hoo_extract as H, compare as CMP
    ev = json.loads((d / "eval.json").read_text())
    probes = json.loads((C0 / "stage_probes.json").read_text())
    arr, _ = read_stage(d / "res.stage")
    th = arr[:, 0] / 3600.0
    series = {}
    for st in probes["stations"]:
        h = window_wet_max(arr, st["window_probe_indices"])
        series[st["station"]] = h
        g = pd.read_csv(ROOT / "data/processed/hydro/E2_hydro_long.csv", dtype={"station_id": str})
        g = g[g.station_id == st["station"]].sort_values("time")
        t0 = pd.Timestamp("2026-07-03 00:00", tz="Asia/Shanghai") - pd.Timedelta(hours=48)
        tobs = ((pd.to_datetime(g["time"]) - t0).dt.total_seconds() / 3600.0).to_numpy()
        series[st["station"] + "_obs_t"] = tobs
        series[st["station"] + "_obs_z"] = g["Z"].to_numpy(float)
    sm = {}
    for sid in ("80704000", "80704100"):
        h = series[sid]; t = th
        i0 = int(np.argmin(np.abs(t - 48.0)))
        base = float(np.nanmean(h[max(i0 - 2, 0):i0 + 1]))
        k = int(np.nanargmax(h))
        rise = float(h[k] - base)
        # 涨水最大速率（48 h 后，%/h）与退水（峰后降到 50% 抬升的时间）
        i1 = int(np.argmin(np.abs(t - 48.0)))
        dt = np.diff(t[i1:k + 1]); dh = np.diff(h[i1:k + 1])
        rate = float(np.nanmax(dh / np.where(dt > 0, dt, np.nan))) if k > i1 else np.nan
        half = base + 0.5 * rise
        after = h[k:]
        fall = t[k + int(np.argmax(after <= half))] if np.any(after <= half) else np.nan
        # t50 涨水（原始离散帧）
        above = h[i1:k + 1] >= half
        t50 = float(t[i1 + int(np.argmax(above))]) if above.any() else np.nan
        sm[sid] = dict(base_m=base, peak_m=float(h[k]), peak_t_h=float(t[k]), rise_m=rise,
                       max_rise_rate_m_per_h=rate, t_rise50_h=t50, t_fall50_h=float(fall) if np.isfinite(fall) else None,
                       rise_duration_h=float(fall - t50) if np.isfinite(fall) and np.isfinite(t50) else None,
                       sim_peak_t_h=float(ev["stations"][sid]["sim_peak_t_h"]),
                       sim_peak_m=float(ev["stations"][sid]["sim_peak_m"]),
                       nse_rise=ev["stations"][sid]["nse_rise"], rmse_rise_m=ev["stations"][sid]["rmse_rise_m"],
                       peak_timing_h=ev["stations"][sid]["peak_timing_h"])
    lag = dict(peak_lag_h=sm["80704100"]["peak_t_h"] - sm["80704000"]["peak_t_h"],
               rise50_lag_h=(sm["80704100"]["t_rise50_h"] - sm["80704000"]["t_rise50_h"])
               if sm["80704100"]["t_rise50_h"] is not None and sm["80704000"]["t_rise50_h"] is not None else None,
               rise50_obs_lag_h=float(np.nanmax(series["80704100_obs_t"][(series["80704100_obs_z"] > 110.5)])
                                      - np.nanmax(series["80704000_obs_t"][(series["80704000_obs_z"] > 110.5)]))
               if False else None)
    # 观测 t50_rise（同口径）
    for sid in ("80704000", "80704100"):
        zo = series[sid + "_obs_z"]; to = series[sid + "_obs_t"]
        b = float(np.interp(48.0, to, zo))
        j = int(np.nanargmax(zo))
        half = b + 0.5 * (zo[j] - b)
        above = zo[:j + 1] >= half
        lag[f"{sid}_obs_t50_h"] = float(to[:j + 1][above][0]) if above.any() else None
        lag[f"{sid}_obs_peak_t_h"] = float(to[j])
        lag[f"{sid}_obs_base_m"] = b
    # HOO（全部候选并列，不选优）
    st, fl = H.load(d / "hoo")
    hm, hq = H.metrics(st, fl)
    with pd.option_context("display.max_columns", None):
        hm.to_csv(out / "wp12_hoo_metrics.csv", index=False)
    cls = H.class_summary(hm)
    # 河段
    led = pd.read_parquet(d / "derived" / "reach_ledger.parquet")
    sec = pd.read_parquet(d / "derived" / "reach_sections.parquet")
    area = float(1485 * 1075 * 2500.0)
    rsum = CMP.reach_summary(d, led, sec, area)
    sp = CMP.section_peaks(sec)
    rsum["qpeak_upstream_k0_m3s"] = float(sp.loc[sp.k == sp.k.min(), "Q_peak_m3s"].iloc[0])
    rsum["qpeak_downstream_m3s"] = float(sp.loc[sp.k == sp.k.max(), "Q_peak_m3s"].iloc[0])
    rsum["qpeak_lag_h"] = float(sp.loc[sp.k == sp.k.max(), "t_peak_event_h"].iloc[0]
                                - sp.loc[sp.k == sp.k.min(), "t_peak_event_h"].iloc[0])
    rsum["max_abs_Qn_m3s"] = float(np.nanmax(np.abs(sec.Q_n.to_numpy(float))))
    ledg = json.loads((out / "wp12_boundary_ledger.json").read_text())
    return dict(member=name, eval_emass=ev["emass"], eval_emass_pass=ev["emass_pass"],
                inflow_total_m3=ev["inflow"]["total_m3"], boundary_m3=ev["inflow"]["boundary_m3"],
                outflow_total_m3=ev["outflow"]["total_m3"], volume_dv_m3=ev["volume"]["dv"],
                stage=sm, transit=lag, reach=rsum,
                hoo_summary=cls.to_dict("records"), n_hoo_candidates=int(hm.candidate_id.nunique()),
                boundary_ledger=ledg)


def _sha_bytes(b: bytes) -> str:
    import hashlib
    return hashlib.sha256(b).hexdigest()


def _chain(args):
    name, n_proc = args
    t0 = time.time()
    m = post_one(name, n_proc=n_proc)
    print("post", name, f"{time.time()-t0:.0f}s", flush=True)
    return m


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    S = build_series()
    if cmd in ("build", "all"):
        rows = []
        for name in ALL:
            rows.append(build_one(name, S["series"][name]))
        pd.DataFrame(rows).to_csv(REP / "WP12_MEMBER_BUILD.csv", index=False)
        print("built", len(rows))
    if cmd in ("run", "all"):
        solve_many(NEW, workers=2)
    if cmd in ("post", "all"):
        names = ALL if cmd == "all" or len(sys.argv) < 3 else [n for n in sys.argv[2:] if n in ALL]
        with ProcessPoolExecutor(max_workers=int(os.environ.get("WP12_POST_WORKERS", "4"))) as ex:
            ms = list(ex.map(_chain, [(n, 8) for n in names]))
        store = REP / "WP12_MEMBER_METRICS.json"
        prev = json.loads(store.read_text()) if store.exists() else []
        keep = [m for m in prev if m.get("member") in ALL]
        w = {m["member"]: m for m in keep}
        for m in ms:
            w[m["member"]] = m
        C.write_json(store, [w[n] for n in ALL if n in w])


if __name__ == "__main__":
    main()
