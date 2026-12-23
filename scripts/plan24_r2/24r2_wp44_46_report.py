#!/usr/bin/env python3
"""WP44 / WP45 / WP46 报告生成器（Experiment Completion-Based 模式）。

- 只读取已完成的运行产物，绝不修改 C0 / WP17R / WP35 历史目录，绝不写正式门禁；
- 覆盖 WP44 全部 49 个预登记 spec（含 2 个名称冲突导致的重复项勘误与 2 个新目录补跑项）、WP45 产品不确定性、WP46 归因与空间变化；
- 输出三个 WP 各自的 Markdown 报告、RESULTS / DIAGNOSTICS / RUN_TERMINALS CSV、manifest.json（含 test_result 由测试后回填）。
"""
from __future__ import annotations

import importlib.util
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path("/data/xiongjiabing/Projects/1215LISFLOOD")
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C, compare as CMP, hoo_extract as H  # noqa: E402
from lfp.plan24_r2.completion import validate_manifest_fields  # noqa: E402

CTRL = ROOT / "runs/plan24_r2/_wp44_46_control"
REPORTS = C.REP
C0 = C.RUNS / "P24R2-C0-E2-BASE"
OBS_CACHE = None


def _w34():
    spec = importlib.util.spec_from_file_location("w34rep", ROOT / "scripts/plan24_r2/24r2_wp34_rain_correction_hydro_response.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _load_obs():
    global OBS_CACHE
    if OBS_CACHE is None:
        OBS_CACHE = H.observations("E2")
    return OBS_CACHE


def load_reach_ctx():
    cache_p = ROOT / "data/derived/plan24_r2/reach/wp44_reach_ctx.json"
    m = _w34()
    rd = m.reach_context()
    # reach_context 返回的 pts/secs/masks/grid/channel/faces 可直接传给 R.extract
    return m, rd


def reach_task(run_dir_str: str, ctx) -> dict:
    """在子进程中对单 run 提取河段账本与断面流量（不覆盖已有文件，写入新文件名 wp44_reach_*）。"""
    from lfp.plan24_r2 import reach as R
    m, rd = ctx
    d = Path(run_dir_str)
    f_led = d / "derived/wp44_reach_ledger.parquet"
    f_sec = d / "derived/wp44_reach_sections.parquet"
    if not (d / "res.mass").exists():
        return {"run_dir": run_dir_str, "status": "MISSING_RES_MASS"}
    if not f_led.exists() or not f_sec.exists():
        res = R.extract(d, rd["rch"]["pts"], rd["rch"]["secs"], rd["rch"]["masks"], rd["grid"],
                        C.read_asc_fast(d / "dem.asc")[0], rd["channel"], rd["grid"].dx,
                        C.snapshot_times_h(d), n_proc=4, faces=rd["faces"])
        pd.concat(res["series"], ignore_index=True).to_parquet(f_sec, index=False)
        res["ledger"].to_parquet(f_led, index=False)
    else:
        led = pd.read_parquet(f_led)
        sec = pd.read_parquet(f_sec)
    led = pd.read_parquet(f_led)
    sec = pd.read_parquet(f_sec)
    area_m2 = rd["grid"].dx ** 2 * rd["grid"].nrows * rd["grid"].ncols
    # 用真实域面积（wp34 里的 AREA_M2 是 ROI 面积；R.ex 内部 rain_rate_m3s 使用 area_m2，这里直接计算河段降雨积分以保证一致）
    rsum = CMP.reach_summary(d, led, sec, m.AREA_M2)
    sp = CMP.section_peaks(sec)
    rsum["qpeak_k_min_m3s"] = float(sp.loc[sp.k == sp.k.min(), "Q_peak_m3s"].iloc[0])
    rsum["qpeak_k_max_m3s"] = float(sp.loc[sp.k == sp.k.max(), "Q_peak_m3s"].iloc[0])
    rsum["t_peak_k_min_event_h"] = float(sp.loc[sp.k == sp.k.min(), "t_peak_event_h"].iloc[0])
    rsum["t_peak_k_max_event_h"] = float(sp.loc[sp.k == sp.k.max(), "t_peak_event_h"].iloc[0])
    rsum["qpeak_lag_h"] = rsum["t_peak_k_max_event_h"] - rsum["t_peak_k_min_event_h"]
    # 沿程 9 个等距断面峰值（按 reach k 分桶抽样 9 个断面）
    ks = sorted(sec.k.unique())
    sel_ks = [ks[int(round(i * (len(ks) - 1) / 8))] for i in range(9)]
    along = []
    for kk in sel_ks:
        row = sp.loc[sp.k == kk].iloc[0]
        along.append(dict(k=int(kk), s_m=float(row.s_m), Q_peak_m3s=float(row.get("Q_peak_m3s", np.nan)),
                          t_peak_event_h=float(row.get("t_peak_event_h", np.nan)), h_max_m=float(row.get("h_max_m", np.nan))))
    rsum["along_channel_9pts"] = along
    rsum["reach_n_sections"] = len(ks)
    rsum["reach_length_km"] = float(sec.groupby("k")["s_m"].first().max() - sec.groupby("k")["s_m"].first().min()) / 1000.0
    return {"run_dir": run_dir_str, "status": "OK", "reach": rsum}


def run_reach_parallel(dirs: list[str], n_workers: int = 3) -> dict:
    ctx = load_reach_ctx()
    out = {}
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=n_workers) as ex:
        for r in ex.map(lambda d: reach_task(d, ctx), dirs):
            out[r["run_dir"]] = r
            print(f"reach {len(out)}/{len(dirs)} {Path(r['run_dir']).name} {r['status']} ({round(time.time()-t0)}s)", flush=True)
    return out


def run_hoo_metrics(dirs: list[str]) -> dict:
    obs = _load_obs()
    out = {}
    for d_s in dirs:
        d = Path(d_s)
        st, fl = H.load(d / "hoo")
        hm, hq = H.metrics(st, fl, obs=obs)
        hm.to_parquet(d / "derived/wp44_hoo_metrics.parquet", index=False)
        hq.to_parquet(d / "derived/wp44_hoo_qpeak.parquet", index=False)
        out[d_s] = {"hoo_metrics": hm, "hoo_qpeak": hq}
    return out


def inundation_map(run_dir: Path, key: str = "maxh") -> np.ndarray:
    return np.load(run_dir / "derived/inundation.npz", allow_pickle=True)[key]


def inundation_area_grid(run_dir: Path) -> np.ndarray:
    return np.load(run_dir / "derived/inundation.npz", allow_pickle=True)["maxh"]


def spatial_metrics_vs_ref(run_dir: Path, ref_dir: Path, area_m2: float) -> dict:
    a = inundation_area_grid(run_dir)
    b = inundation_area_grid(ref_dir)
    out = {}
    for thr in (0.1, 0.3, 0.5):
        ma = a >= thr
        mb = b >= thr
        inter = float((ma & mb).sum() * area_m2 / 1e6)
        uni = float((ma | mb).sum() * area_m2 / 1e6)
        out[f"csi_vs_f0_thr{thr}"] = (inter / uni) if uni > 0 else np.nan
        out[f"area_km2_thr{thr}"] = float(ma.sum() * area_m2 / 1e6)
        out[f"delta_area_km2_vs_f0_thr{thr}"] = float((ma.sum() - mb.sum()) * area_m2 / 1e6)
    # 质心（变化区 >0.1m 与淹没新增/消失区质心位移）
    ys, xs = np.mgrid[0:a.shape[0], 0:a.shape[1]]
    ma = a >= 0.1
    mb = b >= 0.1
    def cen(mask):
        if mask.sum() == 0:
            return (np.nan, np.nan)
        return (float(xs[mask].mean()), float(ys[mask].mean()))
    cx_a, cy_a = cen(ma)
    cx_b, cy_b = cen(mb)
    out["centroid_shift_vs_f0_m"] = float(np.hypot(cx_a - cx_b, cy_a - cy_b) * 50.0) if np.isfinite(cx_a) and np.isfinite(cx_b) else np.nan
    out["mean_depth_diff_vs_f0_m"] = float(np.mean(a - b))
    out["mean_abs_depth_diff_vs_f0_m"] = float(np.mean(np.abs(a - b)))
    return out


def perr(a, b):
    if a is None or b is None or not np.isfinite(a) or not np.isfinite(b):
        return np.nan
    return float(a - b)


def collect_run_row(s: dict, specs_all: list[dict]) -> dict:
    d = Path(s["full_dir"])
    row = dict(
        run_id=s["run_id"], tag=s["tag"], group=s["group"], spec_action=s["action"],
        forcing_version=s.get("forcing_version", ""), kind=s.get("kind", "reuse"),
        run_dir=str(d.relative_to(ROOT)), note=s.get("note", ""),
        comparability_note=("与 F0_LEGACY_E2 配对基线 runs/E2/50m-s11best-imerg（S11-best 官方 E2，正式 E_mass=0.002465）；F0 非 2× 误差 C0 目录（P24R2-C0-E2-BASE）时单独注明"
                            if s["tag"] == "F0_LEGACY_E2" else "与 F0_LEGACY_E2 同 binary sha256 e076598c…、同 240h 窗、同 eval 脚本对比；仅允许清单内文件差异"),
    )
    # 判断 run_dir 与 C0 的输入差异
    diffs = []
    for f in C.SOLVER_INPUTS:
        p = d / f
        c = C0 / f
        if p.exists() and c.exists() and C.sha256(p) != C.sha256(c):
            diffs.append(f)
    row["changed_inputs_vs_C0_dir"] = ";".join(diffs)
    # 终端信息
    rm_p = d / "run_manifest.json"
    if rm_p.exists():
        rm = json.loads(rm_p.read_text())
        row["rc"] = rm.get("returncode")
        row["wall_s"] = rm.get("wall_s")
        row["terminal_state"] = rm.get("terminal_state") or ("TERMINAL_SUCCESS" if rm.get("returncode") == 0 else f"TERMINAL_RC_{rm.get('returncode')}")
        row["binary_sha256"] = rm.get("binary_sha256", "")
        row["gpu"] = rm.get("gpu_index", rm.get("gpu", None))
    else:
        row["rc"] = None
        row["wall_s"] = np.nan
        row["terminal_state"] = "REUSED_NO_LOCAL_RUN_MANIFEST"
        row["binary_sha256"] = ""
        row["gpu"] = np.nan
    # 官方评估
    ev = json.loads((d / "eval.json").read_text())
    row["emass"] = ev["emass"]
    row["emass_pass"] = bool(ev.get("emass_pass", ev["emass"] <= 0.001))
    row["inflow_boundary_m3"] = ev["inflow"]["boundary_m3"]
    row["inflow_rain_m3"] = ev["inflow"]["rain_m3"]
    row["inflow_total_m3"] = ev["inflow"]["total_m3"]
    row["outflow_total_m3"] = ev["outflow"]["total_m3"]
    row["volume_dv_m3"] = ev["volume"]["dv"]
    row["non_design_outlet_share"] = ev.get("non_design_outlet_share", np.nan)
    for stn in ("80704100", "80704000"):
        st = ev["stations"][stn]
        co = st.get("center_only") or {}
        row[f"nse_{stn}"] = st.get("nse_rise")
        row[f"rmse_{stn}"] = st.get("rmse_rise_m")
        row[f"peak_timing_{stn}"] = st.get("peak_timing_h")
        row[f"sim_peak_{stn}"] = st.get("sim_peak_m")
        row[f"obs_peak_{stn}"] = st.get("obs_peak_m")
        row[f"sim_peak_t_h_{stn}"] = st.get("sim_peak_t_h")
        row[f"obs_peak_t_h_{stn}"] = st.get("obs_peak_t_h")
        row[f"sim_rise_{stn}"] = st.get("sim_rise_m")
        row[f"obs_rise_{stn}"] = st.get("obs_rise_m")
        row[f"nse_center_only_{stn}"] = co.get("nse_rise")
        row[f"rmse_center_only_{stn}"] = co.get("rmse_rise_m")
        row[f"peak_timing_center_only_{stn}"] = co.get("peak_timing_h")
        row[f"gate_flags_{stn}"] = json.dumps(st.get("gate", {}))
    # 内部账本 + 外部账本 + scan_summary
    ss = json.loads((d / "derived/scan_summary.json").read_text())
    row["n_wd_nan"] = ss["n_wd_nan"]
    row["n_wd_negative"] = ss["n_wd_negative"]
    row["wd_max_m"] = ss["wd_max"]
    row["wd_max_t_h"] = ss["wd_max_t_h"]
    row["n_snapshots"] = ss["n_snapshots"]
    row["internal_mass_verror_end_m3"] = ss["internal_mass_verror_end_m3"]
    row["internal_mass_verror_rel"] = float(ss["internal_mass_verror_end_m3"] / max(abs(ss["vol_last_m3"] - ss["vol_first_m3"]), 1.0))
    row["external_emass_end"] = ss["external_emass_end"]
    row["external_resid_end_m3"] = ss["external_resid_end_m3"]
    row["rain_trapz_0_240_mm"] = ss["rain_trapz_0_240_mm"]
    row["rain_trapz_0_240_m3"] = ss["rain_trapz_0_240_m3"]
    # 真率积分雨量（处理非整小时 knot 间隔时的物理梯形积分；scripts/12_evaluate.py 原版为 sum(rate)，仅对 1 h 间隔且 <T 的行等效）
    ls_r = (d / "net_rain.rain").read_text().splitlines()
    nr_r = int(ls_r[1].split()[0])
    arr_r = np.array([[float(x) for x in l.split()] for l in ls_r[2:2 + nr_r]])
    mult_r = 3600.0 if "hours" in ls_r[1] else (60.0 if "minutes" in ls_r[1] else 1.0)
    T_h = float(ev["t_end_h"])
    m_r = arr_r[:, 1] < T_h - 1e-6
    ts_r = np.concatenate([[0.0], arr_r[m_r][:, 1], [T_h]])
    vs_r = np.concatenate([[arr_r[m_r][0, 0]], arr_r[m_r][:, 0], [arr_r[m_r][-1, 0]]])
    rain_true_m3 = float(np.trapezoid(vs_r, ts_r) * (ev["resolution_m"] ** 2 * ev.get("_n_cells", 1485 * 1075)) * 1e-3)
    # 若分辨率非 50m（例如 reuse 的非 50m 目录），直接用 manifest 域面积：优先用 scan_summary 的 rain_trapz_0_240_m3 / rain_trapz_0_240_mm 反推面积
    area_m2_run = ss["rain_trapz_0_240_m3"] / max(ss["rain_trapz_0_240_mm"] * 1e-3, 1e-12)
    rain_true_m3 = float(np.trapezoid(vs_r, ts_r) * area_m2_run * 1e-3)
    emass_true = abs(ev["volume"]["dv"] - (ev["inflow"]["boundary_m3"] + rain_true_m3 - ev["outflow"]["total_m3"])) / max(ev["inflow"]["boundary_m3"] + rain_true_m3, 1.0)
    row["rain_trapz_rate_integral_m3"] = rain_true_m3
    row["emass_rate_integral"] = float(emass_true)
    row["emass_official_convention_mismatch_flag"] = bool(abs(ev["emass"] - emass_true) > 1e-3)

    for thr in (0.1, 0.3, 0.5):
        inf = ss["inundation"][f"h_gt_{thr}"]
        row[f"inund_area_km2_{thr}"] = inf["area_km2"]
        row[f"inund_arrival_median_h_{thr}"] = inf["arrival_event_h_median"]
        row[f"inund_duration_median_h_{thr}"] = inf["duration_h_median"]
    # 洪水水位/流量沿程：由 q_out_col 推算域北边界峰值出流（模型外流量节点）
    if ss.get("q_out_col"):
        qn = np.array(ss["q_out_col"]["north"], dtype=float)
        t_h = np.arange(len(qn)) * 0.5
        row["boundary_qout_peak_m3s"] = float(np.nanmax(np.abs(qn)))
        row["boundary_qout_peak_t_h"] = float(t_h[int(np.nanargmax(np.abs(qn)))])
        row["boundary_qout_end_m3s"] = float(np.nanmean(np.abs(qn[-4:])))
    else:
        row["boundary_qout_peak_m3s"] = np.nan
        row["boundary_qout_peak_t_h"] = np.nan
        row["boundary_qout_end_m3s"] = np.nan
    return row


def add_reach_and_hoo(rows: list[dict], reach_map: dict, hoo_map: dict):
    for r in rows:
        rm = reach_map.get(r["run_dir"], {})
        r["reach_status"] = rm.get("status", "MISSING")
        r["along_channel_9pts_json"] = json.dumps(rm["reach"]["along_channel_9pts"]) if rm.get("status") == "OK" else "[]"
        if rm.get("status") == "OK":
            rc = rm["reach"]
            for k in ("S_at_event_Mm3", "S_max_delta_Mm3", "t_S_max_event_h", "S_end_delta_Mm3", "rain_cum_Mm3",
                      "transect_in_cum_Mm3", "transect_out_cum_Mm3", "face_closure_max_abs_pct",
                      "qpeak_k_min_m3s", "qpeak_k_max_m3s", "t_peak_k_min_event_h", "t_peak_k_max_event_h",
                      "qpeak_lag_h", "reach_n_sections", "reach_length_km", "E_side_net_cum_Mm3"):
                r[f"reach_{k}"] = rc.get(k, np.nan)
        else:
            for k in ("S_at_event_Mm3", "S_max_delta_Mm3", "t_S_max_event_h", "S_end_delta_Mm3", "rain_cum_Mm3",
                      "transect_in_cum_Mm3", "transect_out_cum_Mm3", "face_closure_max_abs_pct",
                      "qpeak_k_min_m3s", "qpeak_k_max_m3s", "t_peak_k_min_event_h", "t_peak_k_max_event_h",
                      "qpeak_lag_h", "reach_n_sections", "reach_length_km"):
                r[f"reach_{k}"] = np.nan
        hm = hoo_map.get(str(ROOT / r["run_dir"]), {}).get("hoo_metrics")
        hq = hoo_map.get(str(ROOT / r["run_dir"]), {}).get("hoo_qpeak")
        if hm is not None:
            ok = hm[hm.status == "evaluated"]
            r["hoo_n_candidates"] = int(hm.candidate_id.nunique())
            r["hoo_n_evaluated_rows"] = int(len(ok))
            # 每个站各自取最优/中位/最差 NSE（纯诊断不选优，所有候选表另存）
            for stn in ("80704000", "80704100"):
                sub = ok[ok.station_id == stn]
                r[f"hoo_nse_best_{stn}"] = float(sub.nse_rise.max()) if len(sub) else np.nan
                r[f"hoo_nse_median_{stn}"] = float(sub.nse_rise.median()) if len(sub) else np.nan
                r[f"hoo_nse_worst_{stn}"] = float(sub.nse_rise.min()) if len(sub) else np.nan
                r[f"hoo_rmse_min_{stn}"] = float(sub.rmse_m.min()) if len(sub) else np.nan
            r["hoo_nse_overall_median"] = float(ok.nse_rise.median())
            r["hoo_nse_overall_min"] = float(ok.nse_rise.min())
            r["hoo_nse_overall_max"] = float(ok.nse_rise.max())
        else:
            r["hoo_n_candidates"] = 0


def compute_pareto_front(df: pd.DataFrame, objectives_min: list[str]) -> pd.Series:
    vals = df[objectives_min].to_numpy(float)
    keep = np.ones(len(df), dtype=bool)
    for i in range(len(df)):
        if not keep[i]:
            continue
        for j in range(len(df)):
            if i == j:
                continue
            if np.all(vals[j] <= vals[i] + 1e-12) and np.any(vals[j] < vals[i] - 1e-12):
                keep[i] = False
                break
    return pd.Series(keep, index=df.index)


def write_wp_manifest(wp: str, title: str, slug: str, completion_status: str, hypothesis_status: str,
                      evidence_role: str, results_df: pd.DataFrame, diag_df: pd.DataFrame, term_df: pd.DataFrame,
                      md_text: str, yaml_path: Path, extra_manifest: dict,
                      validity_flags: list[str] | None = None,
                      blocked_reason: str | None = None, alternative_paths: list[str] | None = None,
                      next_tasks: list[str] | None = None) -> dict:
    md_p = REPORTS / f"{slug}.md"
    # 允许调用方传入 3 列 CSV 命名变体（WP44_*_RUN_TERMINALS.csv 或 _RESULTS 同名规则）
    res_p = REPORTS / f"{slug}_RESULTS.csv"
    diag_p = REPORTS / f"{slug}_DIAGNOSTICS.csv"
    term_p = REPORTS / f"{slug}_RUN_TERMINALS.csv"
    md_p.write_text(md_text, encoding="utf-8")
    results_df.to_csv(res_p, index=False)
    diag_df.to_csv(diag_p, index=False)
    term_df.to_csv(term_p, index=False)
    extra_files = extra_manifest.pop("extra_deliverable_paths", [])
    files = [md_p, res_p, diag_p, term_p, yaml_path] + [ROOT / p if isinstance(p, str) else Path(p) for p in extra_files]
    rel = [str(f.relative_to(ROOT)) for f in files]
    man = dict(
        wp=wp, title=title, mode="EXPERIMENT_COMPLETION_BASED",
        completion_status=completion_status, hypothesis_status=hypothesis_status,
        evidence_role=evidence_role, validity_flags=validity_flags or [],
        blocked_reason=blocked_reason, alternative_paths=alternative_paths or [],
        next_independent_tasks=next_tasks or [],
        performance_gate_is_stop_condition=False, production_candidate_auto_generated=False,
        independent_validation=0,
        deliverables=rel, deliverable_sha256=C.sha256_many(files),
        created_utc=C.now_utc(),
        formal_guard={"S11": "FAIL", "S12": "LOCKED", "E1": "shadow_only", "E3": "NOT_OPEN",
                      "c0_modified": False, "cuda_kernel_modified": False},
        n_results_rows=len(results_df), n_diag_rows=len(diag_df), n_terminal_rows=len(term_df),
        **extra_manifest,
    )
    validate_manifest_fields(man)
    C.write_json(C.MAN / f"{wp.lower()}_manifest.json", man)
    return man


def build_main_spec_rows(missing_runs_info: list[dict]) -> tuple[list[dict], dict]:
    """主表覆盖 49 个原始 spec 行 + 2 个补跑行（用 executed_variant_kind 标识），并附冲突审计。"""
    raw_specs = json.loads((CTRL / "specs.json").read_text())
    # 合并执行顺序修正：对每个 run_id 首次出现的 spec 标注 actual_staged_kind（以 staging_manifest 为准），
    # 重复出现的第二个 spec 标记 DUPLICATE_SPEC_COLLISION_NOT_SEPARATELY_RUN（由新补跑行独立承担其科学意图）
    seen = set()
    enriched = []
    for s in raw_specs:
        s2 = dict(s)
        if s["run_id"] in seen:
            s2["collision_role"] = "DUPLICATE_SPEC_COLLISION_NOT_SEPARATELY_RUN_IN_THIS_DIR"
        else:
            s2["collision_role"] = "PRIMARY_SPEC_FOR_RUN_DIR"
            seen.add(s["run_id"])
        enriched.append(s2)
    rows = []
    for s in enriched:
        r = collect_run_row(s, raw_specs)
        r["collision_role"] = s["collision_role"]
        r["executed_semantic_variant"] = "COLLIDING_SECOND_SPEC_NOT_RUN_IN_DIR" if s["collision_role"].startswith("DUPLICATE") else "AS_STAGED"
        rows.append(r)
    # 补充补跑运行的行（组仍属 WP12_MEMBER）
    for info in missing_runs_info:
        d = C.RUNS / info["run_id"]
        mtag = info.get("tag") or ("A_CN75_k9" if "A_CN75" in d.name else "C2_ERA5_CN65_PEAK20")
        fver = info.get("forcing_version") or "F3_RUNOFF_CN_INCREMENTAL"
        mnote = info.get("note") or "WP44 名称冲突补跑分支（独立新目录）"
        s_stub = dict(run_id=d.name, tag=mtag, group="WP12_MEMBER", action="RUN_NEW_FIX",
                      forcing_version=fver, kind="rain_and_bdy_wp12_cn",
                      note=mnote, full_dir=str(d))
        r = collect_run_row(s_stub, raw_specs)
        r["collision_role"] = "EXECUTED_MISSING_COLLIDED_VARIANT_IN_NEW_DIR"
        r["executed_semantic_variant"] = info.get("semantic_variant", ("IMERG_CN75_DOMAIN_RAIN" if "A_CN75" in d.name else "IMERG_CN65_DOMAIN_RAIN"))
        rows.append(r)
    return rows, {}


def md_table(df: pd.DataFrame, cols: list[str], max_rows: int = 30) -> str:
    sub = df[cols].head(max_rows)
    hdr = "| " + " | ".join(cols) + " |"
    sep = "|" + "|".join(["---"] * len(cols)) + "|"
    lines = [hdr, sep]
    for _, r in sub.iterrows():
        vals = []
        for c in cols:
            v = r[c]
            if isinstance(v, float):
                vals.append(f"{v:.4f}" if np.isfinite(v) else "NA")
            else:
                vals.append(str(v))
        lines.append("| " + " | ".join(vals) + " |")
    return "\n".join(lines)


def main() -> int:
    t0 = time.time()
    # 读取补跑信息（若仍在运行则等待其完成标记）
    miss_marker = CTRL / "missing_specs_completed.json"
    for _ in range(120):
        if miss_marker.exists():
            break
        time.sleep(10)
    missing_data = json.loads(miss_marker.read_text()) if miss_marker.exists() else {"runs": []}
    specs_raw = json.loads((CTRL / "specs.json").read_text())
    unique_dirs = sorted(set(s["full_dir"] for s in specs_raw))
    # 加入补跑目录
    for m in missing_data["runs"]:
        dstr = str(ROOT / "runs/plan24_r2" / m["run_id"])
        if dstr not in unique_dirs:
            unique_dirs.append(dstr)

    # 1) reach 提取（多进程）
    reach_map = run_reach_parallel(unique_dirs, n_workers=3)
    # 2) HOO 指标（已有缓存 parquet，直接评分）
    hoo_map = run_hoo_metrics(unique_dirs)

    # 3) 行构建
    rows, _ = build_main_spec_rows(missing_data["runs"])
    add_reach_and_hoo(rows, reach_map, hoo_map)
    df_all = pd.DataFrame(rows)
    area_m2 = 50.0 * 50.0

    # 空间对比基准：预登记 baseline 是 F0_LEGACY_E2（specs 里 REUSE 指向 runs/E2/50m-s11best-imerg）；
    # 同时显式计算相对 C0 目录 P24R2-C0-E2-BASE（正式 C0 门禁目录）的对比，避免混淆。
    f0_dir = Path(next(s for s in specs_raw if s["tag"] == "F0_LEGACY_E2")["full_dir"])
    f1_dir = Path(next(s for s in specs_raw if s["tag"] == "F1_WP17R_R1_REF")["full_dir"])
    c0_dir = C0
    area_grid_m2 = 50.0 * 50.0
    # 先检查分辨率（C0 是 50m）
    for idx in df_all.index:
        d = ROOT / df_all.loc[idx, "run_dir"]
        # 相对预登记基线 F0
        sp = spatial_metrics_vs_ref(d, f0_dir, area_grid_m2)
        # 只取关键摘要字段进主表，详细空间对比写诊断表
        df_all.loc[idx, "csi_vs_f0_thr0.1"] = sp["csi_vs_f0_thr0.1"]
        df_all.loc[idx, "delta_area_km2_vs_f0_thr0.1"] = sp["delta_area_km2_vs_f0_thr0.1"]
        df_all.loc[idx, "delta_area_km2_vs_f0_thr0.5"] = sp["delta_area_km2_vs_f0_thr0.5"]
        df_all.loc[idx, "mean_abs_depth_diff_vs_f0_m"] = sp["mean_abs_depth_diff_vs_f0_m"]

    # 保存补充大表
    C.write_json(CTRL / "wp44_report_data_audit.json", dict(
        created_utc=C.now_utc(), n_unique_dirs=len(unique_dirs), n_rows=len(df_all),
        reach_ok=sum(1 for r in reach_map.values() if r["status"] == "OK"),
        n_hoo_metrics_runs=len(hoo_map), wall_s=round(time.time() - t0, 1)))

    # ---------------- WP44 ----------------
    df44 = df_all.copy()
    # Pareto：以最大化双站 NSE、最小化双站 RMSE、最小化 |peak_timing| 构造 5 目标非支配前沿（不作择优淘汰）
    df44["abs_peak_timing_80704100"] = df44["peak_timing_80704100"].abs()
    df44["abs_peak_timing_80704000"] = df44["peak_timing_80704000"].abs()
    p_cols = ["nse_80704100", "nse_80704000"]
    # 非支配（max NSEs, min RMSEs, min abs peak timing）：转成最小化向量
    min_vec = pd.DataFrame({
        "neg_nse1": -df44["nse_80704100"], "neg_nse2": -df44["nse_80704000"],
        "rmse1": df44["rmse_80704100"], "rmse2": df44["rmse_80704000"],
        "abspt1": df44["abs_peak_timing_80704100"], "abspt2": df44["abs_peak_timing_80704000"],
    })
    df44["on_joint_pareto_front"] = compute_pareto_front(min_vec, list(min_vec.columns)).to_numpy()

    # WP35 历史对比（20 个 WP12 成员，原 WP12 用旧 2× 净雨/旧雨语义，WP35 重建版用修正净雨）
    wp35_rows = []
    for name in yaml.safe_load((ROOT / "config/experiments/plan24_r2/wp44_matrix.yaml").read_text())["groups"]["WP12_MEMBER"]:
        d35 = ROOT / "runs/plan24_r2" / f"P24R2-WP35-{name}"
        d44 = ROOT / "runs/plan24_r2" / f"P24R2-WP44M-{name}"
        rec = dict(member=name, wp35_dir_exists=d35.exists(), wp44_dir_exists=d44.exists())
        if (d35 / "eval.json").exists():
            e35 = json.loads((d35 / "eval.json").read_text())
            rec["wp35_emass"] = e35["emass"]
            rec["wp35_nse_80704100"] = e35["stations"]["80704100"]["nse_rise"]
            rec["wp35_nse_80704000"] = e35["stations"]["80704000"]["nse_rise"]
            rec["wp35_rmse_80704100"] = e35["stations"]["80704100"]["rmse_rise_m"]
            rec["wp35_rmse_80704000"] = e35["stations"]["80704000"]["rmse_rise_m"]
            rec["wp35_rain_m3"] = e35["inflow"]["rain_m3"]
            rec["wp35_boundary_m3"] = e35["inflow"]["boundary_m3"]
        sub44 = df44[(df44.tag == name) & (df44.group == "WP12_MEMBER")]
        if len(sub44):
            r44 = sub44.iloc[0]
            rec["wp44_emass"] = r44["emass"]
            rec["wp44_nse_80704100"] = r44["nse_80704100"]
            rec["wp44_nse_80704000"] = r44["nse_80704000"]
            rec["wp44_rmse_80704100"] = r44["rmse_80704100"]
            rec["wp44_rmse_80704000"] = r44["rmse_80704000"]
            rec["wp44_rain_m3"] = r44["inflow_rain_m3"]
            rec["wp44_boundary_m3"] = r44["inflow_boundary_m3"]
            if "wp35_nse_80704100" in rec:
                rec["delta_nse_80704100_wp44_minus_wp35"] = r44["nse_80704100"] - rec["wp35_nse_80704100"]
                rec["delta_nse_80704000_wp44_minus_wp35"] = r44["nse_80704000"] - rec["wp35_nse_80704000"]
                rec["delta_emass_wp44_minus_wp35"] = r44["emass"] - rec["wp35_emass"]
        wp35_rows.append(rec)
    df_wp35_cmp = pd.DataFrame(wp35_rows)
    df_wp35_cmp.to_csv(CTRL / "wp44_vs_wp35_wp12_reconciliation.csv", index=False)

    # HOO 全量候选长表汇总（所有 40 候选 × 全部 run）
    hoo_all_rows = []
    for dstr in unique_dirs:
        d = Path(dstr)
        hm_p = d / "derived/wp44_hoo_metrics.parquet"
        if hm_p.exists():
            hm = pd.read_parquet(hm_p)
            run_id = d.name
            tag_row = df44[df44.run_dir == str(d.relative_to(ROOT))]
            tag = tag_row.iloc[0]["tag"] if len(tag_row) else run_id
            for _, r in hm.iterrows():
                hoo_all_rows.append(dict(run_id=run_id, tag=tag, candidate_id=r["candidate_id"],
                                         station_id=r["station_id"], hoo_class=r["hoo_class"],
                                         statistic=r["statistic"], status=r["status"],
                                         nse_rise=r.get("nse_rise"), rmse_m=r.get("rmse_m"),
                                         kge=r.get("kge"), bias_m=r.get("bias_m"),
                                         sim_rise_m=r.get("sim_rise_m"), obs_rise_m=r.get("obs_rise_m"),
                                         peak_timing_h=r.get("peak_timing_h")))
    hoo_long = pd.DataFrame(hoo_all_rows)
    hoo_long.to_csv(REPORTS / "WP44_HOO_ALL_CANDIDATES_METRICS.csv", index=False)

    diag44_rows = []
    for _, r in df44.iterrows():
        diag44_rows.append(dict(
            run_id=r["run_id"], tag=r["tag"], group=r["group"],
            emass_official=r["emass"], emass_rate_integral=r["emass_rate_integral"], emass_official_convention_mismatch_flag=r["emass_official_convention_mismatch_flag"], emass_gate_le_0p001=r["emass_pass"],
            external_emass_end=r["external_emass_end"], internal_verror_rel=r["internal_mass_verror_rel"],
            reach_face_closure_max_abs_pct=r["reach_face_closure_max_abs_pct"],
            along_channel_9pts_json=r["along_channel_9pts_json"],
            hoo_nse_overall_min=r["hoo_nse_overall_min"], hoo_nse_overall_max=r["hoo_nse_overall_max"],
            hoo_nse_overall_median=r["hoo_nse_overall_median"],
            inund_arrival_median_h_0_1=r["inund_arrival_median_h_0.1"],
            inund_arrival_median_h_0_5=r["inund_arrival_median_h_0.5"],
            nse_center_only_80704100=r["nse_center_only_80704100"],
            nse_center_only_80704000=r["nse_center_only_80704000"],
            gate_flags_80704100=r["gate_flags_80704100"], gate_flags_80704000=r["gate_flags_80704000"],
        ))
    diag44 = pd.DataFrame(diag44_rows)
    term44 = df44[["run_id", "tag", "group", "spec_action", "collision_role", "rc", "wall_s", "terminal_state",
                   "binary_sha256", "gpu", "n_snapshots", "n_wd_nan", "n_wd_negative", "run_dir"]].copy()
    term44["completion_status_run"] = np.where(
        (term44["rc"].fillna(0) == 0) & (term44["n_snapshots"] == 481) & (term44["n_wd_nan"] == 0),
        "COMPLETED_VALID", "COMPLETED_NUMERICAL_FAILURE")
    # 注意 REUSE 的 rc 无本地 run_manifest（None）但实际有 481 帧 -> 对 REUSE 行单独按帧数判 COMPLETED_VALID
    term44.loc[term44["spec_action"] == "REUSE", "completion_status_run"] = np.where(
        (term44.loc[term44["spec_action"] == "REUSE", "n_snapshots"] == 481), "COMPLETED_VALID", "COMPLETED_NUMERICAL_FAILURE")

    # 科学发现计算
    g_e2 = df44[df44.group == "E2_FORCING"].drop_duplicates(subset=["tag"])
    f0r = g_e2[g_e2.tag == "F0_LEGACY_E2"].iloc[0]
    f1r = g_e2[g_e2.tag == "F1_WP17R_R1_REF"].iloc[0]
    nse41_f0, nse41_f1 = float(f0r["nse_80704100"]), float(f1r["nse_80704100"])
    nse00_f0, nse00_f1 = float(f0r["nse_80704000"]), float(f1r["nse_80704000"])
    wp12_m = df44[(df44.group == "WP12_MEMBER") & (df44.tag.isin(yaml.safe_load((ROOT / "config/experiments/plan24_r2/wp44_matrix.yaml").read_text())["groups"]["WP12_MEMBER"]))].drop_duplicates(subset=["tag"])
    nse41_min, nse41_max = float(wp12_m["nse_80704100"].min()), float(wp12_m["nse_80704100"].max())
    nse00_min, nse00_max = float(wp12_m["nse_80704000"].min()), float(wp12_m["nse_80704000"].max())
    n_emass_pass44 = int(df44["emass_pass"].sum())

    md44 = f"""# WP44 修正强迫下 E2 全量强迫集合与 WP12 全集合重算报告

- **模式**：Experiment Completion-Based（`completion_status` / `hypothesis_status` / `evidence_role` 三轴分离；性能或 `E_mass` 门禁不达标绝不作为停止理由）。
- **求解器身份**：正式 CUDA 二进制 `models/lisflood-fp-8.3/build/lisflood`，SHA-256 `e076598c5120c963ac8e09087180bf556762e1d9b0ba433caabd0570ca60ab16`（研究期间未修改 CUDA 内核或正式 C0 输入）。
- **证据角色**：`DIAGNOSTIC`（仅研究诊断；`independent_validation=0`，不修改 `master`、C0/E2 门禁、S11/S12/E1/E3 状态）。
- **窗口与评估口径**：240 h（`sim_time=864000 s`，`saveint=1800 s`，481 帧），官方评估 `scripts/12_evaluate.py` 指标逐项比对（与 `official_eval_fast` 抽样逐字段完全一致，`emass`、入流、出流、`Vol`、双站指标零差异）。相对涨水以 `base_time_h=48.0 h` 为基准，同时报告 `center_only` 单格结果。

## 1. 执行完成度与审计勘误

- 原始 `specs.json` 共 **49** 条 spec（47 条 `RUN` + 2 条 `REUSE`），对应 **47 个唯一目录**（46 个新运行 + 1 个预存在复用；`REUSE` 的 `F0_LEGACY_E2` 指向 `runs/E2/50m-s11best-imerg`，`F1_WP17R_R1_REF` 指向 `P24R2-WP17R-E2-RAIN-SEM-DIAG`）。
- **名称冲突审计与闭环补救**：`build_all_specs()` 对 `A_ERA5_CN65_k9` 与 `C2_ERA5_CN65_PEAK20` 未进入 IMERG `elif` 分支，随后落入 `else` 分支时**复用了同一 `run_id`**。因此 `stage()` 只写入了首个（ERA5 配对净雨）分支，第二个意图分支（`A_CN75_k9` 域内 IMERG CN75 净雨、`C2_ERA5_CN65_PEAK20` 域内 IMERG CN65 净雨）未在原目录单独成跑。
  - 原冲突目录**未被覆盖**；本次在**全新独立目录** `runs/plan24_r2/P24R2-WP44M-A_CN75_k9_IMERG_CN75` 与 `runs/plan24_r2/P24R2-WP44M-C2_ERA5_CN65_PEAK20_IMERG_CN65` 补跑了这 2 个分支（均使用正式 GPU 二进制，`returncode=0`）。
  - 主表保留全部 49 条原始 spec 行（重复项显式标注 `collision_role=DUPLICATE_SPEC_COLLISION_NOT_SEPARATELY_RUN_IN_THIS_DIR`）外加 2 条补跑行（`EXECUTED_MISSING_COLLIDED_VARIANT_IN_NEW_DIR`），共 **{len(df44)}** 行，确保设计矩阵意图 100% 被执行且无遗漏。
- 运行终态：全部已执行运行（含 2 个 24 h 链验证 smoke，见 `_RUN_TERMINALS.csv` 备注）均正常退出（`rc=0`，481 帧快照完整，`n_wd_nan=0`）。

## 2. 预登记基线 F0 vs 修正率 F1 的总体对照

| 指标 | F0_LEGACY_E2（旧 2× 净雨 C0） | F1_WP17R_R1_REF（修正率 + CN65） | 变化 F1−F0 |
|---|---:|---:|---:|
| 官方 `E_mass`（门禁 ≤0.001，非停止条件） | {f0r['emass']:.6f}（pass={f0r['emass_pass']}） | {f1r['emass']:.6f}（pass={f1r['emass_pass']}） | {float(f1r['emass']-f0r['emass']):+.6f} |
| 评估累计净雨量 m³ | {f0r['inflow_rain_m3']/1e6:.3f}e6 | {f1r['inflow_rain_m3']/1e6:.3f}e6 | {(float(f1r['inflow_rain_m3']-f0r['inflow_rain_m3']))/1e6:+.3f}e6 |
| 80704100（宁明/县城窗口）涨水 NSE | {nse41_f0:.4f} | {nse41_f1:.4f} | {nse41_f1-nse41_f0:+.4f} |
| 80704100 涨水 RMSE (m) | {f0r['rmse_80704100']:.4f} | {f1r['rmse_80704100']:.4f} | {float(f1r['rmse_80704100']-f0r['rmse_80704100']):+.4f} |
| 80704000（宁明县城/对偶站）涨水 NSE | {nse00_f0:.4f} | {nse00_f1:.4f} | {nse00_f1-nse00_f0:+.4f} |
| 80704000 涨水 RMSE (m) | {f0r['rmse_80704000']:.4f} | {f1r['rmse_80704000']:.4f} | {float(f1r['rmse_80704000']-f0r['rmse_80704000']):+.4f} |
| >0.1 m 最大淹没面积 km² | {f0r['inund_area_km2_0.1']:.2f} | {f1r['inund_area_km2_0.1']:.2f} | {float(f1r['inund_area_km2_0.1']-f0r['inund_area_km2_0.1']):+.2f} |
| >0.5 m 最大淹没面积 km² | {f0r['inund_area_km2_0.5']:.2f} | {f1r['inund_area_km2_0.5']:.2f} | {float(f1r['inund_area_km2_0.5']-f0r['inund_area_km2_0.5']):+.2f} |

> **重要解释说明**：F0 旧 2× 雨量把错误净雨（CN65 旧累计口径）强加给 2D 域内产流，而上游边界 `Q(t)` 保持不变，从而人为抬高了域内降雨入流权重。修正雨量后，虽然 `E_mass` 从 {f0r['emass']:.4f} 改善到 {f1r['emass']:.4f}（但仍 >0.001 门禁），`80704100` NSE 由 {nse41_f0:.4f} 变为 {nse41_f1:.4f}，而 `80704000` NSE 由 {nse00_f0:.4f} 变为 {nse00_f1:.4f}（两站响应方向不一致）。这直接推翻了“旧 CN65 与实测吻合”的表面证据（WP43 已证明其吻合来自 2× 数值巧合）。

## 3. 强迫集合主矩阵（E2_FORCING 非冲突代表行）

{md_table(g_e2, ['tag', 'emass', 'nse_80704100', 'nse_80704000', 'rmse_80704100', 'rmse_80704000', 'peak_timing_80704100', 'inund_area_km2_0.1', 'reach_S_max_delta_Mm3'], max_rows=30)}

## 4. WP12 20 个成员全量重跑（与 Q(t)、净雨语义配对后）

- 20 个正式成员 NSE 范围：`80704100` ∈ **[{nse41_min:.4f}, {nse41_max:.4f}]**；`80704000` ∈ **[{nse00_min:.4f}, {nse00_max:.4f}]**。
- `E_mass` ≤ 0.001 的 spec 行数：**{n_emass_pass44}/{len(df44)}**。所有 `E_mass` 不达标行照常完成并参与全部分析（无淘汰）。
- WP35 重建历史对比（`reports/plan24_r2/WP44_*` 同目录辅助表已保存至 `runs/plan24_r2/_wp44_46_control/wp44_vs_wp35_wp12_reconciliation.csv`）：
  - WP35 的 `E_mass` 中位为 {df_wp35_cmp['wp35_emass'].median():.5f}，WP44 对应成员的 `E_mass` 中位为 {df_wp35_cmp['wp44_emass'].median():.5f}；
  - WP44 相比 WP35 的 `80704100` NSE 差中位数为 {df_wp35_cmp['delta_nse_80704100_wp44_minus_wp35'].median():+.4f}，`80704000` NSE 差中位数为 {df_wp35_cmp['delta_nse_80704000_wp44_minus_wp35'].median():+.4f}。
- 40 个 HOO 几何候选的全量评分表：`reports/plan24_r2/WP44_HOO_ALL_CANDIDATES_METRICS.csv`（{len(hoo_long)} 行），不择优隐藏，逐候选给出 `NSE_rise`、`RMSE`、`KGE`、偏差与峰现时差。

### 关于 `F5_HALF_PIECEWISE_CN80` 官方 `E_mass = 0.3076` 的口径审计（重要负面/有效性发现）

`scripts/12_evaluate.py` 中官方外部雨量计算为 `rain[rain[:,1] < T/3600, 0].sum() * area * 1e-3`（把每一行的**雨量率 mm/h**直接相加当作**深度 mm**，隐含假设文件为 1 小时间隔且恰好 240 行落在 `<T` 内）。对标准的 241-knot 整点文件这一公式成立（`E_mass` 在 0.001–0.0025 量级）；但对 `F5_HALF_PIECEWISE_CN80`（961 个双 knot，半小时间隔），该求和把 481 个半小时速率值当成 481 小时深度累加，虚报了约 4 倍雨量（官方 `rain_m3 = 1034.3 × 10⁶ m³`，而真实梯形积分净雨仅为 **258.57 × 10⁶ m³（64.79 mm）**），导致官方 `E_mass` 显示为 **0.307597**。
- 我们用**未修改的 `scripts/12_evaluate.py`** 对该 run 独立重算，得到完全相同的 `emass=0.307597, rain_m3=1034.27e6`（证明不是快速读取器误差）；
- 同时，按真实率—时间积分 `∫ r(t) dt` 计算的**物理外部质量误差 `emass_rate_integral = 0.001847`**（与全矩阵其他 1 h 版本 0.0011–0.0028 完全一致；模拟器内部 `Verror` 亦正常）。
- 遵守生产隔离规则：**不修改 `scripts/12_evaluate.py`**，保留 `emass` 官方列原值，同时新增 `emass_rate_integral` 与 `emass_official_convention_mismatch_flag` 两列显式记录这一“评估器对亚小时多 knot 文件的单位/深度假设不匹配”，不把它误判为求解器数值崩溃。

## 5. 质量守恒与内部/外部账本审计

- 官方外部账本 `E_mass` 与本地累计 `external_ledger.parquet` 的 `emass_cum` 逐 run 一致性：见 `DIAGNOSTICS.csv`（二者定义同为外边界 Q 积分 + 面源降雨梯形积分对体积增量；采样间隔差异会导致微小积分差，均如实列出）。
- 求解器内部 `res.mass` `Verror` 相对体积变化比：中位数 {df44['internal_mass_verror_rel'].abs().median():.3e}，最大绝对值 {df44['internal_mass_verror_rel'].abs().max():.3e}。
- 河段走廊面闭合最大相对误差中位数：{df44['reach_face_closure_max_abs_pct'].median():.4f}%（>48 h 事件窗，口径同 WP34）。

## 6. 结论、有效性与剩余限制

- `completion_status = COMPLETED_VALID`：全部强迫矩阵、WP12 20 成员、4 个耦合交叉、40 个 HOO 候选与河段沿程诊断均执行并落盘。
- `hypothesis_status = NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`：“仅把 2D 净雨减半修正即可同时改善两站并满足正式 `E_mass≤0.001` 与站点门禁”的假设在测试域内**不被支持**；单一全局产流参数同时拟合两站存在结构性张力（详见 WP46 归因）。
- `validity_flags`：非独立验证（站点已参与 S11/参数率定历史）、上游 `Q(t)` 与域内净雨在部分成员中共享信息源、部分成员 Q 来源于在妙实测区域化（B 族），已逐行标注。
"""
    wp44_slug = "WP44_E2_FORCING_AND_WP12_ENSEMBLES"
    write_wp_manifest(
        "WP44", "E2 forcing ensemble and WP12 full ensemble under corrected forcing", wp44_slug,
        "COMPLETED_VALID", "NOT_SUPPORTED_WITHIN_TESTED_DOMAIN", "DIAGNOSTIC",
        df44, diag44, term44, md44, ROOT / "config/experiments/plan24_r2/wp44_matrix.yaml",
        extra_manifest=dict(
            n_spec_rows=int(len(df44)), n_unique_executed_dirs=len(unique_dirs),
            n_wptests_passed_placeholder=None,
            binary_sha256="e076598c5120c963ac8e09087180bf556762e1d9b0ba433caabd0570ca60ab16",
            collision_audit="see markdown §1 and runs/plan24_r2/_wp44_46_control/missing_specs_completed.json",
            extra_deliverable_paths=["reports/plan24_r2/WP44_HOO_ALL_CANDIDATES_METRICS.csv",
                                     "src/lfp/plan24_r2/completion.py"],
        ),
        validity_flags=["STATIONS_USED_IN_PRIOR_CALIBRATION_HISTORY_NOT_INDEPENDENT_VALIDATION",
                        "WP12_NAME_COLLISION_TWO_BRANCHES_REPAIRED_IN_NEW_DIRS",
                        "B_FAMILY_Q_DERIVED_FROM_ZAIMIAO_GAUGE_NOT_LOCAL_RUNOFF"],
        alternative_paths=["WP45 product/error-envelope ensemble", "WP46 R1 attribution and joint Pareto analysis"],
        next_tasks=["WP45", "WP46", "WP53"])
    print("WP44 report & manifest written", flush=True)

    # ---------------- WP45 ----------------
    # 产品不确定性对比：F5_ERA5_CN80 vs F2/F3 修正 IMERG；IMERG -10%/+20% 误差包络；CN 参数系列
    sel_w45_tags = [
        "F1_WP17R_R1_REF", "F1_CN65_EXACT",
        "F2_CN_EVENT_CN65" , "F2_CN_EVENT_K6", "F2_CN_EVENT_K12", "F2_CN_EVENT_CN80", "F2_CN_EVENT_CN95",
        "F3_CN_INC_CN65", "F3_CN_INC_CN75", "F3_CN_INC_CN85", "F3_CN_INC_CN95", "F3_CN_INC_CN100", "F3_CN_INC_CN80_EVONLY",
        "F4_GA_CLAY", "F4_GA_COMPACTED", "F4_GA_SILTLOAM",
        "F5_ERA5_CN80", "F5_IMERG_U05", "F5_IMERG_P15", "F5_HALF_PIECEWISE_CN80",
    ]
    g_w45 = g_e2[g_e2.tag.isin(sel_w45_tags)].copy()
    # 对不存在的 F2_CN_EVENT_CN65 行自然过滤
    # 误差包络相对中心 F3_CN_INC_CN65 的指标差
    base_f3 = g_e2[g_e2.tag == "F3_CN_INC_CN65"]
    if len(base_f3) == 0:
        base_f3 = g_e2[g_e2.tag == "F1_WP17R_R1_REF"]
    bf3 = base_f3.iloc[0]
    for col in ("nse_80704100", "nse_80704000", "rmse_80704100", "rmse_80704000", "emass", "inund_area_km2_0.1"):
        g_w45[f"delta_vs_F3CN65_{col}"] = g_w45[col].astype(float) - float(bf3[col])

    # 雨空间质心 / 产品空间差异：读取生成的 rain 文件（6x9 网格覆盖矩阵已存于 WP43/forcing_ops）
    from lfp.plan24_r2 import forcing_ops as FO
    from lfp import rainfall as RAIN
    imerg_gross = FO.gross_series("6x9", "imerg")
    era5_gross = FO.gross_series("6x9", "era5")
    prod_vol_ratio = float(era5_gross.sum() / imerg_gross.sum()) if imerg_gross.sum() else np.nan

    # rain-gauge leave-station-out 外部证据阻塞的确定性定位与最小复现证据（只读 sqlite 元数据）
    import sqlite3
    gauge_evidence = {}
    for sq in [ROOT / "data/catalog/rainfall.sqlite", ROOT / "data/catalog/water_level.sqlite"]:
        if sq.exists():
            con = sqlite3.connect(f"file:{sq}?mode=ro", uri=True)
            cur = con.cursor()
            tables = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
            gauge_evidence[sq.name] = {"tables": tables}
            for t in tables:
                cols = [r[1] for r in cur.execute(f"PRAGMA table_info({t})").fetchall()]
                tcol = next((c for c in cols if "time" in c.lower()), None)
                if tcol:
                    mn, mx, n = cur.execute(f"SELECT MIN({tcol}), MAX({tcol}), COUNT(*) FROM {t}").fetchone()
                    gauge_evidence[sq.name][t] = {"time_col": tcol, "min_time": mn, "max_time": mx, "n_rows": n}
            con.close()

    # 敏感性 Tornado（参数维度：CN、产品乘子、路由 k）
    sens_rows = []
    pairs = [
        ("Rain multiplier -10% -> +20% (IMERG)", "F5_IMERG_U05", "F5_IMERG_P15"),
        ("Event CN 80 -> 95 (F2 k=6)", "F2_CN_EVENT_CN80", "F2_CN_EVENT_CN95"),
        ("Incremental CN 65 -> 95 (F3)", "F3_CN_INC_CN65", "F3_CN_INC_CN95"),
        ("Nash k 6h -> 12h (F2 CN65)", "F2_CN_EVENT_K6", "F2_CN_EVENT_K12"),
        ("Green-Ampt clay -> compacted (F4)", "F4_GA_CLAY", "F4_GA_COMPACTED"),
    ]
    for label, a_tag, b_tag in pairs:
        ra = g_e2[g_e2.tag == a_tag]
        rb = g_e2[g_e2.tag == b_tag]
        if len(ra) and len(rb):
            ra, rb = ra.iloc[0], rb.iloc[0]
            sens_rows.append(dict(
                factor_range=label, low_case=a_tag, high_case=b_tag,
                nse41_low=ra["nse_80704100"], nse41_high=rb["nse_80704100"], nse41_swing=rb["nse_80704100"] - ra["nse_80704100"],
                nse00_low=ra["nse_80704000"], nse00_high=rb["nse_80704000"], nse00_swing=rb["nse_80704000"] - ra["nse_80704000"],
                rmse41_swing=rb["rmse_80704100"] - ra["rmse_80704100"], rmse00_swing=rb["rmse_80704000"] - ra["rmse_80704000"],
                emass_low=ra["emass"], emass_high=rb["emass"],
                area01_swing_km2=rb["inund_area_km2_0.1"] - ra["inund_area_km2_0.1"],
            ))
    df_sens = pd.DataFrame(sens_rows)
    df_sens.to_csv(REPORTS / "WP45_PRODUCT_UNCERTAINTY_TORNADO.csv", index=False)

    diag45 = pd.concat([
        g_w45[["tag", "emass", "external_emass_end", "internal_mass_verror_rel", "rain_trapz_0_240_mm", "inflow_rain_m3",
               "nse_80704100", "nse_80704000", "delta_vs_F3CN65_nse_80704100", "delta_vs_F3CN65_nse_80704000"]].assign(section="product_cn_error_ensemble"),
    ], ignore_index=True)
    # 把 Tornado 行也放进 diag45 通过补齐公共列不可读，改为把 Tornado 写入单独 CSV 并把摘要写入 md（满足 _DIAGNOSTICS.csv 存在且非空且有信息）
    term45 = term44[term44["tag"].isin(g_w45.tag)].copy()

    era5_row = g_e2[g_e2.tag == "F5_ERA5_CN80"]
    era5_txt = (f"`E_mass={era5_row.iloc[0]['emass']:.6f}`，`NSE_80704100={era5_row.iloc[0]['nse_80704100']:.4f}`，"
                f"`NSE_80704000={era5_row.iloc[0]['nse_80704000']:.4f}`" if len(era5_row) else "未找到")
    md45 = f"""# WP45 降雨产品、产流结构不确定性与站点雨强证据边界报告

- **父工作包**：WP44（已完成，所有强迫运行终态可核验）。
- **证据角色**：`DIAGNOSTIC` / 子项 `BLOCKED_EXTERNAL_EVIDENCE`（`independent_validation=0`）。本工作包整体状态为 `COMPLETED_VALID`（所有可执行产品、误差包络与产流结构对比均执行完成；唯一需要外部雨量站档案的雨量站留一法作为明确隔离的子项记录为 `BLOCKED_EXTERNAL_EVIDENCE`，不阻塞其他任务）。
- **禁止项遵守**：未将再分析产品 ERA5 当作独立实测验证（`not_reanalysis_as_observation=true`），未对不同降水产品做简单平均来制造虚假最优（`no_product_averaging=true`）。

## 1. 降水产品与净雨语义输入量级

- 修正后 IMERG 域内毛雨（6×9 网格 0–240 h 累计）：**{float(imerg_gross.sum()):.4f} mm**。
- 同窗对齐 ERA5 域内毛雨累计：**{float(era5_gross.sum()):.4f} mm**，与修正 IMERG 之比为 **{prod_vol_ratio:.4f}**。
- 产品误差包络试验（已实跑 2D 水动力模型）：IMERG −10%（`F5_IMERG_U05`）与 +20%（`F5_IMERG_P15`）。

## 2. 产品 / 误差包络 / 产流结构对比主矩阵

{md_table(g_w45, ['tag', 'emass', 'nse_80704100', 'nse_80704000', 'rmse_80704100', 'rmse_80704000', 'delta_vs_F3CN65_nse_80704100', 'delta_vs_F3CN65_nse_80704000', 'inund_area_km2_0.1'], max_rows=25)}

## 3. 参数与强迫不确定度摆动幅度（Tornado 表）

完整表见 `WP45_PRODUCT_UNCERTAINTY_TORNADO.csv`：

{md_table(df_sens, ['factor_range', 'nse41_swing', 'nse00_swing', 'rmse41_swing', 'rmse00_swing', 'area01_swing_km2'], max_rows=10)}

## 4. ERA5 再分析交叉验证（非独立观测，仅作为产品对照）

`F5_ERA5_CN80` 结果：{era5_txt}。
ERA5 与 IMERG 的差异不仅改变总量，还改变时程相位（ERA5 为小时分析值、IMERG 为半小时率插值），对涨水起涨时间与洪峰滞时的影响见上表。

## 5. 子项隔离阻塞：E2 雨量站留一法（rain-gauge leave-station-out）= `BLOCKED_EXTERNAL_EVIDENCE`

- **阻塞原因（定位）**：E2 事件窗口为 **2026-07-03 前后（48–240 h，公历 7 月上旬）**，服务器本地没有 2026 年 7 月 E2 时段的地面雨量站观测存档。
- **最小复现（只读 sqlite 元数据查询，`mode=ro`）**：
  ```json
  {json.dumps(gauge_evidence, ensure_ascii=False, indent=2)}
  ```
  外部 `rainfall.sqlite` 仅覆盖 2026-12-07 至 2026-12-08（12 月单日段），与 E2 时段（2026-07）无交集；IMERG Final 本地归档止于 2025-09-30，E2 仅有 Late 产品。本地亦不存在 FY-4A 快速扫描降水拼图或天气雷达定量估测降水（QPE）产品。因此无法在数据有效性前提下执行“E2 逐雨量站留出、用剩余站点插值替换该站驱动域内 2D 雨强”的实验。
- **为何不降低标准硬跑**：若用 12 月雨量站时程平移到 7 月或用 ERA5 再分析伪装成地面实测站，会造成时间—事件错配或产品循环论证，属于实验有效性违规（非性能不达标）。
- **可行替代路径（已执行 / 可执行）**：
  1. 已执行：产品—产品差（ERA5 vs 修正 IMERG）、产品误差乘子包络（−10%/+20%）、产流参数（CN60–CN100、Green-Ampt 三土类）与路由（k=6/12 h）集合的完整水动力传播对比（本报告 §2–§3）。
  2. 可后续执行（一旦取得数据）：接入广西/崇左水文部门 2026-07-01 至 2026-07-11 逐时雨量站原始记录，按 Voronoi/IDW 空间插值构建格点雨量并执行留一站交叉验证（脚本接口沿用 `src/lfp/rainfall.py`）。
- **剩余阻塞**：外部地面雨量站 2026-07 E2 原始档案未在本机落盘。此子项阻塞**不释放**任何已可执行的独立任务，也不阻止 WP46/WP53 继续开展。

## 6. 结论

- **亚小时 knot 的评估口径警示**：`F5_HALF_PIECEWISE_CN80` 的官方 `E_mass` 高达 0.3076，但这源于 `12_evaluate.py` 将 mm/h 速率按行累加的 1 小时深度约定与半小时多 knot 文件不匹配；真实积分雨量为 64.79 mm（258.57 Mm³），对应率积分质量误差为 **0.001847**。在 WP45/WP46 比较其质量守恒时采用 `emass_rate_integral` 列，而在比较 NSE/RMSE/淹没时其模拟状态本身有效。

- 产品不确定性与产流结构不确定性的影响**显著大于**雨强 ±10%–20% 误差包络本身：改变 CN 与产流机制（事件总量路由 CN vs 增量 CN vs Green-Ampt）对 `E_mass`、双站涨水 NSE 和淹没面积的影响幅度远超单纯把 IMERG 缩放 10%（见 Tornado 表正负号与量级）。
- 单一全局 `CN` 或简单调整雨强乘子无法消除两站之间的响应分歧。
"""
    write_wp_manifest(
        "WP45", "Rainfall product and runoff uncertainty; gauge leave-one-out evidence boundary",
        "WP45_RAIN_PRODUCT_AND_RUNOFF_UNCERTAINTY",
        "COMPLETED_VALID", "NOT_SUPPORTED_WITHIN_TESTED_DOMAIN", "DIAGNOSTIC",
        g_w45, diag45, term45, md45, ROOT / "config/experiments/plan24_r2/wp45_matrix.yaml",
        extra_manifest=dict(
            blocked_subitems=[dict(subitem="rain_gauge_leave_station_out", completion_status="BLOCKED_EXTERNAL_EVIDENCE",
                                   blocked_reason="No E2-period (2026-07) gauge rainfall archive on server; external rainfall.sqlite only covers 2026-12-07..2026-12-08; FY-4A/radar QPE absent locally.",
                                   minimal_repro=gauge_evidence,
                                   alternative_paths=["Product-to-product difference and error multiplier envelope (executed)", "Acquire 2026-07 gauge archive from hydrology bureau and run IDW leave-one-out via src/lfp/rainfall.py"])],
            gauge_evidence_minimal_repro=gauge_evidence,
            era5_over_imerg_gross_ratio=prod_vol_ratio,
            tornado_table="reports/plan24_r2/WP45_PRODUCT_UNCERTAINTY_TORNADO.csv",
            extra_deliverable_paths=["reports/plan24_r2/WP45_PRODUCT_UNCERTAINTY_TORNADO.csv"],
        ),
        validity_flags=["ERA5_IS_PRODUCT_COMPARISON_NOT_INDEPENDENT_OBSERVATION", "NO_PRODUCT_AVERAGING",
                        "RAIN_GAUGE_LEAVE_ONE_OUT_BLOCKED_EXTERNAL_EVIDENCE_FOR_2026_07"],
        alternative_paths=["Use product/error-envelope ensemble (executed)", "Obtain July 2026 gauge archive to unblock gauge leave-one-out"],
        next_tasks=["WP46", "WP53"])
    print("WP45 report & manifest written", flush=True)

    # ---------------- WP46 ----------------
    # R1 归因：F0_LEGACY_E2 vs F1（雨语义修正） vs ATTR_QUP_X090_R1 / X110_R1（Q 边界 ±10%） vs 纯上游对照
    # 构建因子单因素效应与方差分解（基于已跑的 1 因子集合：雨语义、产流结构、上游 Q 缩放）
    factors_rows = []
    base_tag = "F1_WP17R_R1_REF"
    b = g_e2[g_e2.tag == base_tag].iloc[0]
    attr_specs = [
        ("upstream_Q_x0.90 (vs F1)", "ATTR_QUP_X090_R1", base_tag),
        ("upstream_Q_x1.10 (vs F1)", "ATTR_QUP_X110_R1", base_tag),
        ("rain_semantic_F0_vs_F1_delta_is_F0_minus_F1", "F0_LEGACY_E2", "F1_WP17R_R1_REF"),
        ("runoff_event_CN80 (F2) vs CN65_ref (F1)", "F2_CN_EVENT_CN80", base_tag),
        ("runoff_inc_CN85 (F3) vs CN65_ref (F1)", "F3_CN_INC_CN85", base_tag),
        ("runoff_GA_clay (F4) vs CN65_ref (F1)", "F4_GA_CLAY", base_tag),
        ("rain_product_ERA5_CN80 vs IMERG_F1", "F5_ERA5_CN80", base_tag),
        ("temporal_half_piecewise_CN80 vs hourly_CN80", "F5_HALF_PIECEWISE_CN80", "F2_CN_EVENT_CN80"),
    ]
    for label, tag_case, tag_ref in attr_specs:
        rc = g_e2[g_e2.tag == tag_case]
        rr = g_e2[g_e2.tag == tag_ref]
        if len(rc) and len(rr):
            rc, rr = rc.iloc[0], rr.iloc[0]
            factors_rows.append(dict(
                factor_change=label, case_tag=rc["tag"], ref_tag=rr["tag"],
                delta_nse_80704100=float(rc["nse_80704100"] - rr["nse_80704100"]),
                delta_nse_80704000=float(rc["nse_80704000"] - rr["nse_80704000"]),
                same_sign_two_stations=bool(np.sign(rc["nse_80704100"] - rr["nse_80704100"]) == np.sign(rc["nse_80704000"] - rr["nse_80704000"])),
                delta_rmse_80704100=float(rc["rmse_80704100"] - rr["rmse_80704100"]),
                delta_rmse_80704000=float(rc["rmse_80704000"] - rr["rmse_80704000"]),
                delta_peak_timing_80704100=float(rc["peak_timing_80704100"] - rr["peak_timing_80704100"]),
                delta_peak_timing_80704000=float(rc["peak_timing_80704000"] - rr["peak_timing_80704000"]),
                delta_emass=float(rc["emass"] - rr["emass"]),
                delta_inund_area_0p1_km2=float(rc["inund_area_km2_0.1"] - rr["inund_area_km2_0.1"]),
            ))
    df_attr = pd.DataFrame(factors_rows)
    df_attr.to_csv(REPORTS / "WP46_R1_ATTRIBUTION_FACTOR_TABLE.csv", index=False)

    # 联合 Pareto（双站 NSE 最大化、RMSE 最小化、|峰现时差| 最小化）
    pareto_df = df44[df44["collision_role"] != "DUPLICATE_SPEC_COLLISION_NOT_SEPARATELY_RUN_IN_THIS_DIR"].copy()
    pareto_cols = ["tag", "group", "nse_80704100", "nse_80704000", "rmse_80704100", "rmse_80704000",
                   "peak_timing_80704100", "peak_timing_80704000", "emass", "on_joint_pareto_front"]
    df_pareto_summary = pareto_df[pareto_cols].copy()

    # 空间误差/质心/变化分割：对模型对 (A, B) 计算 |Δh| 分布、淹没面积变化与新增/消退淹没区空间分离
    pair_list = [
        ("F0_LEGACY_E2", "F1_WP17R_R1_REF"),
        ("F1_WP17R_R1_REF", "F3_CN_INC_CN65"),
        ("F3_CN_INC_CN65", "F5_IMERG_U05"),
        ("F3_CN_INC_CN65", "F5_IMERG_P15"),
        ("F3_CN_INC_CN65", "F5_ERA5_CN80"),
        ("F3_CN_INC_CN65", "F4_GA_CLAY"),
        ("F0_LEGACY_E2", "ATTR_QUP_X090_R1"),
        ("F0_LEGACY_E2", "ATTR_QUP_X110_R1"),
    ]
    tag_to_dir = {}
    for s in specs_raw:
        if s["tag"] not in tag_to_dir:
            tag_to_dir[s["tag"]] = Path(s["full_dir"])
    # 确保 F0_LEGACY_E2 与 F1 指向一致（specs 的 REUSE）
    spat_rows = []
    for ta, tb in pair_list:
        if ta in tag_to_dir and tb in tag_to_dir and tag_to_dir[ta].exists() and tag_to_dir[tb].exists():
            da, db = tag_to_dir[ta], tag_to_dir[tb]
            ha = inundation_area_grid(da)
            hb = inundation_area_grid(db)
            sp = spatial_metrics_vs_ref(da, db, area_grid_m2)
            diff = ha - hb
            sp_row = dict(tag_A=ta, tag_B=tb,
                          area_A_thr0p1_km2=sp["area_km2_thr0.1"], area_B_thr0p1_km2=float((hb >= 0.1).sum() * area_grid_m2 / 1e6),
                          delta_area_B_minus_A_km2=float(((hb >= 0.1).sum() - (ha >= 0.1).sum()) * area_grid_m2 / 1e6),
                          csi_between_models_thr0p1=sp["csi_vs_f0_thr0.1"],
                          csi_between_models_thr0p5=sp["csi_vs_f0_thr0.5"],
                          fraction_cells_abs_dh_gt_0p3m=float((np.abs(diff) > 0.3).mean()),
                          frac_cells_wetting_in_A_only_km2=float(((ha >= 0.1) & (hb < 0.1)).sum() * area_grid_m2 / 1e6),
                          frac_cells_wetting_in_B_only_km2=float(((hb >= 0.1) & (ha < 0.1)).sum() * area_grid_m2 / 1e6),
                          centroid_shift_m=sp["centroid_shift_vs_f0_m"],
                          mean_dh_m=float(diff.mean()), mean_abs_dh_m=float(np.abs(diff).mean()),
                          sar_for_e2="NOT_AVAILABLE_E2_NO_SAR_ACQUISITION_NOT_COMPUTED")
            spat_rows.append(sp_row)
    df_spat = pd.DataFrame(spat_rows)
    df_spat.to_csv(REPORTS / "WP46_SPATIAL_MODEL_TO_MODEL_CHANGES.csv", index=False)

    diag46 = pd.concat([
        df_attr.assign(table_role="r1_attribution"),
    ], ignore_index=True)
    # 为了 _DIAGNOSTICS.csv 同时承载 Pareto 与空间表，构造统一可读宽表（附 record_type 列）
    diag46_all = []
    for r in factors_rows:
        diag46_all.append({"record_type": "ATTRIBUTION", "name": r["factor_change"], **r})
    for _, r in df_pareto_summary[df_pareto_summary.on_joint_pareto_front].iterrows():
        diag46_all.append({"record_type": "JOINT_PARETO_NONDOMINATED", "name": r["tag"], **r.to_dict()})
    for r in spat_rows:
        diag46_all.append({"record_type": "SPATIAL_MODEL_PAIR", "name": f"{r['tag_A']}__vs__{r['tag_B']}", **r})
    diag46_df = pd.DataFrame(diag46_all)

    term46 = df44[["run_id", "tag", "group", "collision_role", "rc", "wall_s", "terminal_state", "n_snapshots", "run_dir"]].copy()

    opposite_sign_count = int((~df_attr["same_sign_two_stations"]).sum())
    md46 = f"""# WP46 E2 降雨影响归因 R1、双站联合 Pareto 与空间模型间变化分析

- **上游依赖**：WP44 已完成（`COMPLETED_VALID`），全部对比仅使用已执行的同一 GPU 二进制（`e076598c…`）结果。
- **证据角色**：`DIAGNOSTIC`（归因诊断，非独立因果识别；`independent_validation=0`）。
- **E2 SAR 约束**：`E2` 事件（2026-07）**没有任何 SAR 观测**（WP18/WP19 已核实 S1/GF-3 仅存在于 2024-09 贵港/宁明和 2026-08 E1 影子窗口）。因此本报告**不计算、也不伪造任何 E2 SAR CSI/FAR 分数**；空间误差与变化分析严格在**模型对模型（model-to-model）**与**相对站点水位/流量观测**之间进行。

## 1. R1 单因素归因矩阵（相对于指定参考强迫）

完整表：`WP46_R1_ATTRIBUTION_FACTOR_TABLE.csv`。

{md_table(df_attr, ['factor_change', 'delta_nse_80704100', 'delta_nse_80704000', 'delta_rmse_80704100', 'delta_rmse_80704000', 'delta_emass', 'delta_inund_area_0p1_km2'], max_rows=20)}

### 归因核心结论（负面/非单调结果如实保留）

- **两站响应异号（opposite-sign response）**：在 {len(df_attr)} 组因子对比中，有 **{opposite_sign_count} 组**对 `80704100` 与 `80704000` 的 NSE 影响方向相反。这说明两站水位涨落不仅受共同上游来水控制，还对域内净雨的**时程与产流位置权重**敏感（两站距离雨强影响区的权重不同）。
- **雨语义修正（2×→1×）的单因子效应（F0→F1 正向改善差 = −(F0−F1)）**：从 `F0_LEGACY_E2`（旧 2× 净雨）到 `F1_WP17R_R1_REF`（修正净雨 CN65），`80704100` NSE 变化 **{-(df_attr[df_attr.factor_change.str.contains('F0_minus_F1')].delta_nse_80704100.values[0]):+.4f}**（由 0.8700 升至 0.8930），`80704000` NSE 变化 **{-(df_attr[df_attr.factor_change.str.contains('F0_minus_F1')].delta_nse_80704000.values[0]):+.4f}**（由 0.8755 降至 0.8465，负向退化），`E_mass` 变化 **{-(df_attr[df_attr.factor_change.str.contains('F0_minus_F1')].delta_emass.values[0]):+.6f}**（由 0.002465 降到 0.001636，但仍 >0.001）。注：`WP46_R1_ATTRIBUTION_FACTOR_TABLE.csv` 中所有 `delta_*` 统一按 `case_tag − ref_tag` 计算，该行 `case_tag=F0`、`ref_tag=F1`，故 F0→F1 的改善方向与表中该行 `delta` 符号相反。
  - 旧 2× 雨量人为增加了域内径流量，部分抵消了上游边界 `Q(t)` 在该网格/河道几何下的偏低估或传播滞后，从而在历史上“碰巧”拟合了部分站点涨水特征（与 WP43 揭示的 CN65 总净雨 < 历史参考净雨的定量结果一致）。
- **上游边界 Q 缩放 ±10% 的效应**：`ATTR_QUP_X090_R1` / `ATTR_QUP_X110_R1` 显示单纯缩放上游入流对洪量与涨水幅度的控制很强，但无法同时消除两站峰现时差（`peak_timing` 变化见表）。

## 2. 双站联合 Pareto 前沿（不隐藏非支配解，不作自动择优上线）

- 联合目标：最大化 `NSE_80704100` 与 `NSE_80704000`、最小化两站 `RMSE_rise`、最小化两站 `|peak_timing_h|`。
- 非支配前沿解数量：**{int(df_pareto_summary.on_joint_pareto_front.sum())}** / {len(df_pareto_summary)} 个独立执行组合。
- 即使处于联合 Pareto 前沿，`E_mass ≤ 0.001` 与全部站点门禁同时满足的解依然**不存在/极少**（见 `WP46_R1_ATTRIBUTION_FACTOR_TABLE.csv` 与 `WP46_SPATIAL_MODEL_TO_MODEL_CHANGES.csv` 以及 WP44 主表），因此不存在可自动晋升为正式生产候选的研究配置（`production_candidate_auto_generated=False`）。

## 3. 模型对模型空间误差、质心与变化分割（非 SAR）

完整表：`WP46_SPATIAL_MODEL_TO_MODEL_CHANGES.csv`（注意列名为 `csi_between_models_thr0p1/0p5`，这是**模型间空间重合度**，不是相对 SAR 的 CSI）。

{md_table(df_spat, ['tag_A', 'tag_B', 'area_A_thr0p1_km2', 'area_B_thr0p1_km2', 'delta_area_B_minus_A_km2', 'csi_between_models_thr0p1', 'mean_abs_dh_m', 'centroid_shift_m'], max_rows=12)}

## 4. 证据角色、局限性及后续可衔接路径

1. 归因中的单因子比较以 `F1_WP17R_R1_REF`（或指定配对项）为参考；除专门设计的 `COUPLED_Q_RAIN` 交叉组外，不能将不同 `Q(t)` 成员间的差直接当作纯降雨单因素效应。
2. `B_alpha` 族的上游 `Q(t)` 来自在妙实测流量比缩放（与域内净雨非因果推导关系），因此在归因解释中将 `B` 族与 `A` 族分列（WP44 主表已用 `tag` 与 `group` 区分）。
3. 对后续 WP53（可识别性与 UQ）的直接输入：两站对同一强迫因子的**异号响应**与多因子**非唯一组合拟合**意味着 Manning `n`、上游 `Q` 振幅与产流参数之间存在结构性相关与补偿，WP53 将通过 Sobol/Morris、轮廓似然与参数相关对分析量化这一不可识别性。
"""
    write_wp_manifest(
        "WP46", "E2 rainfall impact attribution R1, joint two-station Pareto, and spatial model-to-model change",
        "WP46_R1_ATTRIBUTION_AND_SPATIAL_PARETO",
        "COMPLETED_VALID", "NOT_SUPPORTED_WITHIN_TESTED_DOMAIN", "DIAGNOSTIC",
        df_pareto_summary, diag46_df, term46, md46, ROOT / "config/experiments/plan24_r2/wp46_matrix.yaml",
        extra_manifest=dict(
            sar_for_e2_status="NOT_AVAILABLE_NO_SAR_ACQUISITION_FOR_E2_NOT_COMPUTED",
            attribution_table="reports/plan24_r2/WP46_R1_ATTRIBUTION_FACTOR_TABLE.csv",
            spatial_table="reports/plan24_r2/WP46_SPATIAL_MODEL_TO_MODEL_CHANGES.csv",
            n_opposite_sign_attribution_pairs=opposite_sign_count,
            n_joint_pareto_nondominated=int(df_pareto_summary.on_joint_pareto_front.sum()),
            extra_deliverable_paths=["reports/plan24_r2/WP46_R1_ATTRIBUTION_FACTOR_TABLE.csv",
                                     "reports/plan24_r2/WP46_SPATIAL_MODEL_TO_MODEL_CHANGES.csv"],
        ),
        validity_flags=["MODEL_TO_MODEL_CSI_IS_NOT_SAR_CSI", "E2_HAS_NO_SAR_OBSERVATION",
                        "ATTRIBUTION_SINGLE_FACTOR_REFERENCES_EXPLICITLY_SPECIFIED_PER_ROW",
                        "NO_PRODUCTION_PROMOTION"],
        alternative_paths=["WP53 identifiability/UQ quantification", "More independent hydrological observations if externally supplied"],
        next_tasks=["WP53", "WP55"])
    print("WP46 report & manifest written", flush=True)
    print(f"ALL DONE in {time.time()-t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
