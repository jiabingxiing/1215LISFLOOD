#!/usr/bin/env python3
"""WP50：M0–M4 糙率/输水闭合模型全量矩阵（离线自研守恒局部惯性 2D 求解器，不改任何 CUDA/求解器源码）。

严格预登记隔离：
- family-level split 读取 config/experiments/plan24_r2/WP40_FAMILY_SPLIT.yaml；
- 所有闭合超参数只在 train 族场景上拟合，拟合完成后冻结并**一次性**在 validation 与 holdout 族上评估；
- 判据 P1–P5 原文引用 WP06（不修改阈值），同时报告 300 s 原始/插值 t50 误差；
- PARTIAL_WET_Qlow 在 WP40 中 `fine_mass_closure=0.005356 > 1e-3` 被标 `INVALID_REFERENCE`：本矩阵照跑该场景所有闭合，但显式将其细参考标记为 `REFERENCE_VALID=False`，其 PASS 不参与模型通过率统计（也不删除、不篡改）。
"""
from __future__ import annotations

import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path("/data/xiongjiabing/Projects/1215LISFLOOD")
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402
from lfp.plan24_r2.completion import validate_manifest_fields  # noqa: E402
from lfp import closures as CL  # noqa: E402

REPORTS = C.REP
STATE = ROOT / "runs/plan24_r2/_wp50_control"
SCENARIOS_19 = [
    "UNI_LOW", "UNI_HIGH", "PAR", "SER", "MOSAIC", "ROT90", "OFFSET",
    "PARTIAL_WET_Qlow", "PARTIAL_WET_Qmid", "PARTIAL_WET_Qhigh",
    "SLOPE_S001", "SLOPE_S005",
    "ANGLE_A00", "ANGLE_A15", "ANGLE_A30", "ANGLE_A45", "ANGLE_A60", "ANGLE_A75", "ANGLE_A90",
]
TRAIN_SCENS = ["UNI_LOW", "UNI_HIGH", "PAR", "OFFSET", "ROT90", "SLOPE_S001", "SLOPE_S005"]

# 待拟合超参数（全部只在 TRAIN_SCENS 上最小化目标函数）
CALIB_SPECS = {
    "M0_ORACLE": dict(grid={"p_exponent": [-2.0, -1.0, -0.5, 0.0, 0.5, 1.0, 2.0]}),
    "M1_DIAGONAL": dict(grid={"tensor_series_weight": [0.0, 0.25, 0.5, 0.75, 1.0]}),
    "M2_TENSOR": dict(grid={"tensor_series_weight": [0.0, 0.25, 0.5, 0.75, 1.0]}),
    "M3_POROSITY": dict(grid={"m3_h_weight": [0.0, 0.5, 1.0], "m3_th_c_power": [0.5, 1.0, 2.0]}),
    "M4_MULTICHANNEL": dict(grid={"m4_exchange_kappa": [0.0, 0.25, 0.5, 0.75, 1.0]}),
}

# 固定基线模型（零拟合参数或文献/标准标量定义）
FIXED_METHODS = ["M0_HARMONIC", "M0_RMS", "M0_ARITHMETIC"]


def _itertools_product(d: dict):
    import itertools
    keys = list(d.keys())
    for vals in itertools.product(*(d[k] for k in keys)):
        yield dict(zip(keys, vals))


def load_split_map() -> dict[str, str]:
    y = yaml.safe_load((ROOT / "config/experiments/plan24_r2/WP40_FAMILY_SPLIT.yaml").read_text())
    out = {}
    for split, fams in y["split"].items():
        for f in fams:
            for sc in y["families"].get(f, []):
                out[sc] = split
    return out


def build_fine_ref_cache() -> dict:
    """只读 WP06 细参考文件一次（25 帧 Q 与 h），计算 Q_out、h_mean、t50、hp、h_last_agg、fine_mass_closure、steady。"""
    from lfp.fast_asc import read_asc
    w06 = ROOT / "runs/plan24_r2/P24R2-WP06_roughness_benchmark"
    cache = {}
    for scen in SCENARIOS_19:
        rd = w06 / f"{scen}_fine"
        bci = (rd / "model.bci").read_text().strip()
        flow_x = 0 if bci.startswith("N") else 1
        dx_f = 10.0
        qs, hps = [], []
        for k in range(25):
            if flow_x == 1:
                qf = read_asc(rd / f"res-{k:04d}.Qx")[:, -1].sum() * dx_f
                hk = read_asc(rd / f"res-{k:04d}.wd")
                hps.append(float(hk[:, -1].mean()))
            else:
                qf = read_asc(rd / f"res-{k:04d}.Qy")[-1, :].sum() * dx_f
                hk = read_asc(rd / f"res-{k:04d}.wd")
                hps.append(float(hk[-1, :].mean()))
            qs.append(float(qf))
        t_s = np.arange(25) * 300.0
        t_s[0] = 0.166667
        q_arr = np.array(qs)
        half = 0.5 * q_arr[-1]
        ii = np.where(q_arr >= half)[0]
        if len(ii) and ii[0] > 0:
            i = int(ii[0])
            t50 = float(t_s[i - 1] + (half - q_arr[i - 1]) / (q_arr[i] - q_arr[i - 1]) * (t_s[i] - t_s[i - 1]))
            t50_snap = float(t_s[i])
        else:
            t50 = float(t_s[ii[0]]) if len(ii) else np.nan
            t50_snap = t50
        hl = read_asc(rd / "res-0024.wd")
        import sys as _sys
        from lfp.plan24_r2 import common as _C
        lines_m = (rd / "res.mass").read_text().splitlines()
        hdr_m = lines_m[0].split()
        arr_m = np.array([[float(x) for x in l.split()] for l in lines_m[1:] if l.strip()])
        v = arr_m[:, hdr_m.index("Vol")]
        t = arr_m[:, hdr_m.index("Time")]
        i0 = int(np.searchsorted(t, t[-1] - 600.0))
        dVdt = (v[-1] - v[i0]) / max(t[-1] - t[i0], 1e-9)
        ls_b = (rd / "model.bdy").read_text().splitlines()
        q_unit = float(ls_b[3].split()[0])
        q_in_true = q_unit * (12.0 * 10.0 * 5.0 if flow_x == 0 else 6.0 * 10.0 * 5.0)
        mclose = abs(q_in_true - q_arr[-1] - dVdt) / max(abs(q_in_true), 1e-9)
        dv_rel = abs(v[-1] - v[i0]) / max(abs(v[-1]), 1e-9)
        cache[scen] = dict(
            Q_out=q_arr[-1], h_mean=float(hl.mean()), t50=t50, t50_snap=t50_snap, hp=float(max(hps)),
            h_last_agg=hl.reshape(12, 5, 24, 5).mean(axis=(1, 3)),
            mass_closure=mclose, steady=bool(dv_rel < 0.01), dV_rel_600s=dv_rel)
    return cache


def metrics_from_result(r: dict, fc: dict) -> dict:
    h_rmse = float(np.sqrt(np.mean((r["h_field"] - fc["h_last_agg"]) ** 2)))
    # t50_snap（300s 量化档）同步计算
    # 用 r['t50_s'] 已由插值给出；t50_snap 从 h_field? 已在 simulate_coarse_closure 算 t50_s；另存 t50_snap_rel 可近似由最近 300s 档推导，精确版下面重算不需要 I/O：
    t50_snap = r["t50_snap_s"]
    qrel = r["Q_rel_err"]
    qimb = r["Q_imbalance"]
    t50rel = abs(r["t50_s"] - fc["t50"]) / fc["t50"] if np.isfinite(fc["t50"]) and fc["t50"] > 0 else np.nan
    t50snaprel = abs(t50_snap - fc["t50_snap"]) / fc["t50_snap"] if np.isfinite(fc["t50_snap"]) and fc["t50_snap"] > 0 else np.nan
    hp_rel = abs(r["h_out_peak"] - fc["hp"]) / fc["hp"] if fc["hp"] > 0 else np.nan
    ref_valid = bool(fc["steady"] and fc["mass_closure"] <= 1e-3)
    p1 = qrel <= 0.05
    p2 = h_rmse <= 0.05
    p3 = qimb <= 1e-3
    p4 = (t50rel <= 0.10) and (hp_rel <= 0.10)
    p5 = (qrel <= 0.01) if r["scenario"].startswith("UNI_") else None
    pass_all = bool(p1 and p2 and p3 and p4 and ref_valid)
    return dict(
        Q_rel_err=qrel, h_rmse_m=h_rmse, Q_imbalance=qimb, mass_closure_coarse=r["mass_closure"],
        t50_s=r["t50_s"], t50_snap_s=t50_snap, t50_rel_err=t50rel, t50_snap_rel_err=t50snaprel,
        h_out_peak_rel_err=hp_rel, h_mean_m=r["h_mean"], h_mean_fine=fc["h_mean"],
        fine_Q=fc["Q_out"], Q_out=r["Q_out"], fine_t50_s=fc["t50"], fine_t50_snap_s=fc["t50_snap"],
        ref_valid=ref_valid, fine_mass_closure=fc["mass_closure"],
        P1_Q_rel_err_le5pct=bool(p1), P2_h_rmse_le0p05m=bool(p2), P3_mass_imbalance_le1e3=bool(p3),
        P4_t50_le10pct_and_peak_le10pct=bool(p4), P5_uniform_no_degradation=p5,
        PASS=pass_all, wall_s=r["wall_s"], n_steps=r["n_steps"],
        negative_depth_clip_vol_m3=r["negative_depth_clip_vol_m3"], n_face_x_mean=r["n_face_x_mean"],
    )


def _eval_task(args):
    scen, method, params_dict, cross_scale, forced_theta = args
    mp = CL.ModelParams(method=method, **params_dict)
    r = CL.simulate_coarse_closure(scen, method, factor=5, params=mp,
                                   forced_theta_deg=forced_theta, cross_scale=cross_scale)
    # 不携带大数组跨进程
    r.pop("h_field")
    return scen, method, params_dict, cross_scale, forced_theta, r


def score_single_raw(r: dict, fc: dict) -> float:
    """train 拟合目标：h_rmse + 0.5*Q_rel_err*h_scale + 0.0005*|t50_err|，尺度无量纲化。"""
    h_err = np.sqrt(np.mean((r["h_field"] - fc["h_last_agg"]) ** 2)) if "h_field" in r else r["h_rmse_m"]
    t_err = abs(r["t50_s"] - fc["t50"]) / max(fc["t50"], 1.0)
    q_err = r["Q_rel_err"]
    return float(h_err / 0.5 + 2.0 * q_err + 0.5 * t_err)


def main() -> int:
    t0 = time.time()
    STATE.mkdir(parents=True, exist_ok=True)
    # 预加载缓存到每个 worker（fork 共享只读内存，避免重复读盘）
    global FINE_CACHE
    FINE_CACHE = build_fine_ref_cache()
    split_map = load_split_map()
    for sc in SCENARIOS_19:
        if sc not in split_map:
            split_map[sc] = "train"  # 由 yaml 结构核对后不应触发

    # 包装全局缓存给 worker
    import lfp.closures as _cl
    orig_sim = _cl.simulate_coarse_closure

    # 1) 拟合（只在 TRAIN_SCENS 上）：串行+ProcessPool 并行候选
    best_params = {}
    fit_log = []

    def run_batch(tasks, workers=10):
        results = []
        with ProcessPoolExecutor(max_workers=workers, initializer=_worker_init) as ex:
            futs = [ex.submit(_eval_task_init, t) for t in tasks]
            for f in as_completed(futs):
                results.append(f.result())
        return results

    # 拟合辅助：直接子进程内用全局 FINE_CACHE
    calib_details = []

    # 固定基线 + M0_ORACLE + M1/M2/M3/M4 标定
    fit_tasks = []
    for m, spec in CALIB_SPECS.items():
        for pd_dict in _itertools_product(spec["grid"]):
            for scen in TRAIN_SCENS:
                fit_tasks.append((scen, m, pd_dict, 0.0, None))
    print(f"Fitting {len(fit_tasks)} train-model combinations...", flush=True)
    fit_res = run_batch_init(fit_tasks, FINE_CACHE, workers=12)
    # 汇总每个 (m, param_dict) 在全部 train 场景的得分（对 INVALID 参考如 Qlow 不在 train 故无问题）
    by_mp = {}
    for scen, m, pd_dict, cs, ft, r in fit_res:
        fc = FINE_CACHE[scen]
        sc_val = score_single_raw(r, fc)
        key = (m, json.dumps(pd_dict, sort_keys=True))
        by_mp.setdefault(key, []).append((pd_dict, scen, sc_val, r["Q_rel_err"], r["h_rmse_m"]))
    frozen = {}
    for m, spec in CALIB_SPECS.items():
        cand = []
        for (mk, pjson), vals in by_mp.items():
            if mk != m:
                continue
            mean_loss = float(np.mean([v[2] for v in vals]))
            mean_qrel = float(np.mean([v[3] for v in vals]))
            mean_hrmse = float(np.mean([v[4] for v in vals]))
            cand.append((mean_loss, pjson, mean_qrel, mean_hrmse))
        cand.sort(key=lambda x: (x[0], x[1]))
        best = cand[0]
        frozen[m] = json.loads(best[1])
        calib_details.append(dict(method=m, chosen_params_json=best[1], train_objective=best[0],
                                  train_mean_Q_rel_err=best[2], train_mean_h_rmse_m=best[3],
                                  n_candidates=len(cand), n_train_scenarios=len(TRAIN_SCENS)))
        print(f"Fitted {m}: params={best[1]} train_obj={best[0]:.4f} Qrel={best[2]:.4f} h_rmse={best[3]:.4f}", flush=True)
    C.write_json(STATE / "frozen_closure_parameters.json", dict(
        frozen_parameters=frozen, train_scenarios=TRAIN_SCENS, train_only_fit=True,
        calibration_details=calib_details, fitted_utc=C.now_utc()))

    # 2) 全量评估：全部 19 场景 × 全部 9 模型（3 固定 M0 + M0_ORACLE + M1 + M2 + M3 + M4 = 8? 3+1+1+1+1+1 = 8，再加 M2_cross 对照 = 9）
    all_methods = FIXED_METHODS + ["M0_ORACLE", "M1_DIAGONAL", "M2_TENSOR", "M3_POROSITY", "M4_MULTICHANNEL"]
    eval_tasks = []
    for scen in SCENARIOS_19:
        for m in all_methods:
            pd_dict = frozen.get(m, {})
            eval_tasks.append((scen, m, pd_dict, 0.0, None))
        # 额外对照：M0_HARMONIC 固定角度扰动 / M2 张量方向偏角鲁棒性（不用于拟合，仅诊断旋转敏感性）在主要角度场景补 3 个方向对照
        if scen in ("PAR", "ROT90", "ANGLE_A45", "SER", "MOSAIC"):
            eval_tasks.append((scen, "M2_TENSOR_THETA_SENS", dict(frozen["M2_TENSOR"]), 0.0, 45.0))
            eval_tasks.append((scen, "M2_TENSOR_CROSS", dict(frozen["M2_TENSOR"]), 0.02, None))

    print(f"Evaluating {len(eval_tasks)} frozen model x scenario combinations...", flush=True)
    raw_eval = run_batch_init(eval_tasks, FINE_CACHE, workers=14, frozen_map=frozen)
    rows = []
    for scen, m_label, pd_dict, cs, ft, r in raw_eval:
        m_eval = m_label  # 标签保留变体后缀用于区分
        m_base = "M2_TENSOR" if m_label.startswith("M2_TENSOR_") else m_label
        mrow = metrics_from_result(r, FINE_CACHE[scen])
        row = dict(scenario=scen, method=m_eval, base_method=m_base, family=_family_of(split_map, scen),
                   split=split_map[scen], variant_params_json=json.dumps(pd_dict, sort_keys=True),
                   forced_theta_deg=ft if ft is not None else np.nan, cross_scale=cs)
        row.update(mrow)
        rows.append(row)
    df = pd.DataFrame(rows)
    # 旋转不变性诊断：PAR（train）vs ROT90（train）之间的相对差异（同一场景旋转后物理场应一致，但注意 WP06 ROT90 域宽 1200m 与 PAR 宽 600m 不同 -> 比较粗格平均水深与无量纲 t50/单位宽流量更合理，显式标注）
    par_row = df[(df.scenario == "PAR") & (df.method == "M0_HARMONIC")].iloc[0]
    rot_row = df[(df.scenario == "ROT90") & (df.method == "M0_HARMONIC")].iloc[0]
    rot_invar = dict(
        note="WP06 ROT90 域宽 Lx=1200m、Ly=600m，PAR 为 Lx=1200m, Ly=600m（ROT90 Q_in=600 因 q_unit=0.5 m²/s 作用于 1200m 北边长，WP06/WP40 固有设置；此处比较水深均值与 h_rmse 差异而非绝对 Q_out）",
        PAR_h_mean=float(par_row.h_mean_m), ROT90_h_mean=float(rot_row.h_mean_m),
        PAR_vs_ROT90_h_mean_rel_diff=float(abs(par_row.h_mean_m - rot_row.h_mean_m) / par_row.h_mean_m),
        PAR_h_rmse=float(par_row.h_rmse_m), ROT90_h_rmse=float(rot_row.h_rmse_m),
        method_by_method=[]
    )
    for m in all_methods:
        a = df[(df.scenario == "PAR") & (df.method == m)].iloc[0]
        b = df[(df.scenario == "ROT90") & (df.method == m)].iloc[0]
        rot_invar["method_by_method"].append(dict(
            method=m, PAR_h_mean=float(a.h_mean_m), ROT90_h_mean=float(b.h_mean_m),
            rel_diff_h_mean=float(abs(a.h_mean_m - b.h_mean_m) / max(a.h_mean_m, 1e-6)),
            PAR_Qrel=float(a.Q_rel_err), ROT90_Qrel=float(b.Q_rel_err)))

    # WP40 342 GPU n-scan 交叉引用（只读，不修改）
    wp40_nscan_csv = REPORTS / "WP40_FULL_N_GRID_CONVERGENCE.csv"
    wp40_cmp_csv = REPORTS / "WP40_M0_M2_M3_M4_COMPARISON.csv"
    wp40_summary = {}
    if wp40_nscan_csv.exists():
        ns = pd.read_csv(wp40_nscan_csv)
        wp40_summary["n_rows"] = int(len(ns))
        wp40_summary["n_pass_rows"] = int(ns.PASS.sum())
        wp40_summary["n_scenarios_pass_any"] = int(ns.groupby("scenario").PASS.any().sum())
        wp40_summary["invalid_reference_scenarios"] = vd_invalid_list()
    df.to_csv(STATE / "wp50_full_matrix_rows.csv", index=False)
    C.write_json(STATE / "wp50_rot_invariance_and_wp40.json", dict(rotation=rot_invar, wp40_cross_reference=wp40_summary))
    print(f"WP50 compute done in {time.time()-t0:.1f}s, rows={len(df)}", flush=True)
    return 0


_FINE_CACHE_GLOBAL = None


def _worker_init():
    pass


def _eval_task_init(args):
    return _eval_task(args)


def run_batch_init(tasks, fine_cache, workers=12, frozen_map=None):
    # 使用 fork + 全局只读 FINE_CACHE，并在子任务内替换 simulate_coarse_closure 的缓存读取（传入 fine_ref_cache）
    global _FINE_CACHE_GLOBAL
    _FINE_CACHE_GLOBAL = fine_cache
    results = []
    with ProcessPoolExecutor(max_workers=workers, initializer=_pool_init, initargs=(fine_cache, frozen_map)) as ex:
        futs = [ex.submit(_pool_eval, t) for t in tasks]
        for f in as_completed(futs):
            results.append(f.result())
    return results


_FC = None
_FROZEN = None


def _pool_init(fc, frozen_map):
    global _FC, _FROZEN
    _FC = fc
    _FROZEN = frozen_map or {}


def _pool_eval(t):
    scen, method_label, pd_dict, cross_scale, forced_theta = t
    method_real = "M2_TENSOR" if method_label.startswith("M2_TENSOR_") else method_label
    mp = CL.ModelParams(method=method_real, **pd_dict)
    r = CL.simulate_coarse_closure(scen, method_real, factor=5, params=mp,
                                   forced_theta_deg=forced_theta, cross_scale=cross_scale,
                                   fine_ref_cache=_FC)
    return scen, method_label, pd_dict, cross_scale, forced_theta, r


def _family_of(split_map: dict, scen: str) -> str:
    if scen.startswith("UNI_"): return "UNIFORM"
    if scen in ("PAR", "OFFSET"): return "PARALLEL_STRIPE"
    if scen == "SER": return "SERIES_STRIPE"
    if scen.startswith("ANGLE_"): return "OBLIQUE_STRIPE"
    if scen == "MOSAIC": return "CHECKERBOARD"
    if scen == "ROT90": return "FLOW_ROTATION"
    if scen.startswith("PARTIAL_WET"): return "WET_DRY_FRONT"
    if scen.startswith("SLOPE_"): return "SLOPE_VARIANT"
    return "UNKNOWN"


def vd_invalid_list() -> list[str]:
    p = REPORTS / "WP40_M0_M2_M3_M4_COMPARISON.csv"
    if p.exists():
        vd = pd.read_csv(p)
        return vd.loc[vd.status == "INVALID_REFERENCE", "scenario"].tolist()
    return ["PARTIAL_WET_Qlow"]


if __name__ == "__main__":
    raise SystemExit(main())
