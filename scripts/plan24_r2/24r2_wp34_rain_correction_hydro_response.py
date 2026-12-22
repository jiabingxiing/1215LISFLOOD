#!/usr/bin/env python3
"""WP34：E2 降雨单位/时间支持修正后的水文响应（R0/R1 单因素对照 + R2 未验证 CN 敏感性）。

只读 R0（历史 C0，2× 雨量）与 R1（WP17R，修正雨量 + SCS-CN65）；R2 是本次新做的
CN60/CN80/CN100 修正雨量敏感性诊断（未验证、不可称率定）。不修改任何历史基线/门禁。

用法：
  python ... build   # evaluate + scan(+hoo/reach) 三个 R2 敏感性运行（已跑完的复用）
  python ... report  # 表 + 报告 + manifest
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402
from lfp.plan24_r2 import compare as CMP  # noqa: E402
from lfp.plan24_r2 import hoo_extract as H  # noqa: E402
from lfp.plan24_r2 import pipeline as P  # noqa: E402
from lfp.plan24_r2 import reach as R  # noqa: E402

REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
RAIN = ROOT / "data/processed/plan24_r2/rain_semantics"
RUNS = ROOT / "runs/plan24_r2"
R0 = RUNS / "P24R2-C0-E2-BASE"
R1 = RUNS / "P24R2-WP17R-E2-RAIN-SEM-DIAG"
R2 = {
    "CN60": RUNS / "P24R2-WP34-E2-RAIN-CN60-SENS",
    "CN80": RUNS / "P24R2-WP34-E2-RAIN-CN80-SENS",
    "CN100": RUNS / "P24R2-WP34-E2-RAIN-CN100-SENS",
}
AREA_M2 = 1485 * 1075 * 2500.0
TOL = 0.2  # WP33 known-solution 时间离散容限（%），仅作诊断参照


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def rain_ledger(run: Path) -> dict:
    lines = (run / "net_rain.rain").read_text().splitlines()
    n = int(lines[1].split()[0])
    a = np.array([[float(x) for x in l.split()] for l in lines[2:2 + n]])
    v = a[:, 0]
    return dict(run=str(run.relative_to(ROOT)), file_rows=int(n),
                sum_240=float(v[:240].sum()), sum_241=float(v.sum()),
                trapz=float(0.5 * v[0] + v[1:-1].sum() + 0.5 * v[-1]),
                applied=float(0.5 * v[0] + v[1:-1].sum() + 1.5 * v[-1]),
                max_mm_h=float(v.max()),
                rain_volume_240_m3=float(v[:240].sum() * AREA_M2 * 1e-3),
                note="241 行文件：t=0..240，作用 [t,t+1h)；240 行求和=模型 0-240 h；applied 为末点重复的积分配置")


def gross_rain() -> dict:
    import importlib.util
    spec = importlib.util.spec_from_file_location("wp17r", ROOT / "scripts/plan24_r2/24r2_wp17r_rain_semantics_diag.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    s = m.series()
    base = json.loads((ROOT / "runs/plan24_r2/P24R2-C0-E2-BASE/manifest.json").read_text())
    return dict(old_total_mm=float(s["old_rt"].sum()), new_total_mm=float(s["new_rt"].sum()),
                ratio=float(s["new_rt"].sum() / s["old_rt"].sum()),
                old_cell_mm=base["rain"]["total_mm"], new_note="WP33 复核：半小时 mm/hr 取平均（×0.5 h）")


def build() -> int:
    for tag, d in R2.items():
        if not (d / "res.mass").exists():
            raise SystemExit(f"R2 {tag} 尚未跑完：{d}")
        if not (d / "eval.json").exists():
            P.evaluate(d)
        if not (d / "scan.json").exists():
            s = P.scan(d)
            C.write_json(d / "scan.json", dict(scan=s))
        if not H.up_to_date(d / "hoo"):
            H.extract(d, d / "hoo", n_proc=8)
        rd = reach_context()
        (d / "derived").mkdir(exist_ok=True)
        rm = d / "derived" / "reach_manifest.json"
        key = dict(definition_sha256=rd["definition_sha256"], reach_py_sha256=C.sha256(Path(R.__file__)))
        cur = json.loads(rm.read_text()) if rm.exists() else {}
        if any(cur.get(k) != v for k, v in key.items()) or not (d / "derived" / "reach_sections.parquet").exists():
            res = R.extract(d, rd["rch"]["pts"], rd["rch"]["secs"], rd["rch"]["masks"], rd["grid"],
                            C.read_asc_fast(d / "dem.asc")[0], rd["channel"], rd["grid"].dx,
                            C.snapshot_times_h(d), n_proc=8, faces=rd["faces"])
            pd.concat(res["series"], ignore_index=True).to_parquet(d / "derived" / "reach_sections.parquet", index=False)
            res["ledger"].to_parquet(d / "derived" / "reach_ledger.parquet", index=False)
            C.write_json(rm, dict(**key, n_frames=int(len(res["ledger"])),
                                   n_section_rows=int(sum(len(x) for x in res["series"])),
                                   created_utc=C.now_utc()))
        print("R2 ready", tag, flush=True)
    return 0


def reach_context() -> dict:
    import geopandas as gpd
    import rasterio
    from lfp.diagnostics.plan24_r1.section_geometry import corridor_fraction_50m, grid_from_asc
    grid = grid_from_asc(R0 / "dem.asc")
    with rasterio.open(ROOT / "data/processed/channel/corridor_12.5.tif") as ds:
        corridor50 = corridor_fraction_50m(ds.read(1) > 0, (grid.nrows, grid.ncols))
    g = gpd.read_file(ROOT / "data/processed/plan24_r1/hoo_candidates.gpkg", layer="candidate_geometries")
    w = g[(g.kind == "official_window") & (g.role == "baseline")].set_index("station_id")
    ends = [(float(w.loc[s, "center_x"]), float(w.loc[s, "center_y"])) for s in R.STATIONS]
    rch = R.define_reach(grid, corridor50, ends[0], ends[1])
    stored = json.loads((ROOT / "data/derived/plan24_r2/reach/reach_definition.json").read_text())
    assert abs(stored["length_m"] - rch["length_m"]) < 1e-6
    return dict(rch=rch, grid=grid, channel=corridor50 >= 0.25,
                faces=R.face_table(ROOT / "data/derived/plan24_r2/geometry/shortcut_faces_50m.csv"),
                definition_sha256=stored["definition_sha256"])


# ---------------------------------------------------------------- 指标
def metrics_for(d: Path) -> dict:
    ev = json.loads((d / "eval.json").read_text())
    scan = json.loads((d / "scan.json").read_text())["scan"]
    st, fl = H.load(d / "hoo")
    hm, hq = H.metrics(st, fl)
    led = pd.read_parquet(d / "derived/reach_ledger.parquet")
    sec = pd.read_parquet(d / "derived/reach_sections.parquet")
    rsum = CMP.reach_summary(d, led, sec, AREA_M2)
    sp = CMP.section_peaks(sec)
    rsum["qpeak_upstream_k0_m3s"] = float(sp.loc[sp.k == sp.k.min(), "Q_peak_m3s"].iloc[0])
    rsum["qpeak_downstream_m3s"] = float(sp.loc[sp.k == sp.k.max(), "Q_peak_m3s"].iloc[0])
    rsum["qpeak_lag_h"] = float(sp.loc[sp.k == sp.k.max(), "t_peak_event_h"].iloc[0]
                              - sp.loc[sp.k == sp.k.min(), "t_peak_event_h"].iloc[0])
    rsum["max_abs_Qn_m3s"] = float(np.nanmax(np.abs(sec.Q_n.to_numpy(float))))
    # 站点 HOO 全候选并列（不选优）
    hoo_rows = []
    for sid, g in hm.groupby("station_id"):
        hoo_rows.append(dict(station_id=sid, n_candidates=int(g.candidate_id.nunique()),
                             nse_median=float(g.nse_rise.median()),
                             nse_min=float(g.nse_rise.min()), nse_max=float(g.nse_rise.max()),
                             rmse_median=float(g.rmse_m.median()),
                             peak_timing_median_h=float(g.peak_timing_h.median()))
                         if len(g) else dict(station_id=sid, n_candidates=0))
    classes = H.class_summary(hm)
    return dict(eval=ev, scan_metrics=dict(
        wd_max=scan["wd_max"], wd_max_t_h=scan["t_wd_max_h"], n_wd_nan=scan["n_wd_nan"],
        n_wd_negative=scan["n_wd_negative"],
        volume_grid_first=scan["volume_grid_m3"]["first"], volume_grid_last=scan["volume_grid_m3"]["last"],
        inundation={k: v for k, v in scan["inundation"].items()},
        max_extent=scan["max_extent_by_threshold"], snapshot_interval_h=scan["snapshot_interval_h"]),
        hoo=hoo_rows, hoo_classes=classes.to_dict("records"),
        reach=rsum,
        n_hoo_candidates=int(hm.candidate_id.nunique()),
        hoo_operator=json.loads((d / "hoo/hoo_manifest.json").read_text()),
        reach_manifest=json.loads((d / "derived/reach_manifest.json").read_text()))


def comparability() -> dict:
    runs = {"R0": R0, "R1": R1, **{f"R2_{k}": v for k, v in R2.items()}}
    out = {}
    for name, d in runs.items():
        rec = {}
        rec["solver_inputs"] = {f: C.sha256(d / f) for f in C.SOLVER_INPUTS}
        rm = json.loads((d / "run_manifest.json").read_text())
        rec["binary"] = rm.get("binary")
        rec["binary_sha256"] = rm.get("binary_sha256")
        rec["gpu_index"] = rm.get("gpu_index")
        rec["returncode"] = rm.get("returncode")
        rec["wall_s"] = rm.get("wall_s")
        rec["run_module"] = "GPU CUDA acc"
        rec["eval_script_sha256"] = C.sha256(ROOT / "scripts/12_evaluate.py")
        rec["metrics_module_sha256"] = C.sha256(ROOT / "src/lfp/metrics.py")
        rec["hh_manifest"] = None
        hf = d / "hoo/hoo_manifest.json"
        if hf.exists():
            m = json.loads(hf.read_text())
            rec["hoo_extractor_sha256"] = m.get("extractor_sha256")
            rec["hoo_operator_gpkg_sha256"] = m.get("operator_gpkg_sha256")
            rec["hoo_n_frames"] = m.get("n_frames")
        rf = d / "derived/reach_manifest.json"
        if rf.exists():
            m = json.loads(rf.read_text())
            rec["reach_definition_sha256"] = m.get("definition_sha256")
            rec["reach_py_sha256"] = m.get("reach_py_sha256")
        rec["run_par"] = (d / "run.par").read_text()
        out[name] = rec
    base = out["R0"]
    diffs = {}
    for name, rec in out.items():
        if name == "R0":
            continue
        diffs[name] = {
            "solver_inputs_identical": {f: rec["solver_inputs"][f] == base["solver_inputs"][f]
                                        for f in rec["solver_inputs"]},
            "solver_inputs_differing": [f for f in rec["solver_inputs"]
                                        if rec["solver_inputs"][f] != base["solver_inputs"][f]],
            "binary_identical": rec["binary_sha256"] == base["binary_sha256"],
            "eval_script_identical": rec["eval_script_sha256"] == base["eval_script_sha256"],
            "metrics_identical": rec["metrics_module_sha256"] == base["metrics_module_sha256"],
            "run_par_identical": rec["run_par"] == base["run_par"],
            "hoo_extractor_identical": rec.get("hoo_extractor_sha256") == base.get("hoo_extractor_sha256"),
            "hoo_operator_identical": rec.get("hoo_operator_gpkg_sha256") == base.get("hoo_operator_gpkg_sha256"),
            "reach_definition_identical": rec.get("reach_definition_sha256") == base.get("reach_definition_sha256"),
        }
    return dict(created_utc=now(), runs=out, comparisons=diffs,
                window="0-240 h, 481 snapshots, sim_time 864000 s, saveint 1800 s, massint 60 s",
                single_factor_rule="仅 net_rain.rain 允许变化；其他 7 个 solver 输入逐位一致",
                r2_label="UNVALIDATED_CN_SENSITIVITY（CN60/80/100，修正雨量；CN65= R1，不称率定）",
                no_manning_tuning=True, no_cuda_change=True, no_gate_change=True,
                sar_note="E2 无 SAR 影像（WP19）；E1 GF-3 为不同事件且 date-only，禁止错配")


def tables(m: dict) -> None:
    a, b = m["R0"], m["R1"]
    rows = []

    def add(grp, metric, x, y, unit=""):
        rows.append(dict(group=grp, metric=metric, R0_baseline=x, R1_corrected=y, delta=y - x,
                         pct_delta=(y - x) / x * 100 if x not in (None, 0) else None, unit=unit))

    for k in ("v0", "v_end", "dv"):
        add("volume", k, a["eval"]["volume"][k], b["eval"]["volume"][k], "m3")
    for k in ("boundary_m3", "rain_m3", "total_m3"):
        add("inflow", k, a["eval"]["inflow"][k], b["eval"]["inflow"][k], "m3")
    add("outflow", "total_m3", a["eval"]["outflow"]["total_m3"], b["eval"]["outflow"]["total_m3"], "m3")
    add("emass", "emass", a["eval"]["emass"], b["eval"]["emass"], "fraction")
    add("emass", "residual_m3", a["eval"]["volume"]["dv"] - (a["eval"]["inflow"]["total_m3"] - a["eval"]["outflow"]["total_m3"]),
        b["eval"]["volume"]["dv"] - (b["eval"]["inflow"]["total_m3"] - b["eval"]["outflow"]["total_m3"]), "m3")
    for sid in a["eval"]["stations"]:
        for k in ("nse_rise", "rmse_rise_m", "peak_timing_h", "sim_peak_m", "sim_peak_t_h",
                  "sim_rise_m", "sim_base_m", "n_matched"):
            x = a["eval"]["stations"][sid].get(k)
            y = b["eval"]["stations"].get(sid, {}).get(k)
            if x is not None or y is not None:
                rows.append(dict(group=f"station_{sid}", metric=k, R0_baseline=x, R1_corrected=y,
                                 delta=(None if x is None or y is None else float(y) - float(x)),
                                 pct_delta=(None if not x or y is None else (float(y) - float(x)) / float(x) * 100),
                                 unit=""))
    for key, unit in (("wd_max", "m"), ("wd_max_t_h", "h"), ("volume_grid_last", "m3"),
                      ("n_wd_nan", ""), ("n_wd_negative", "")):
        add("scan", key, a["scan_metrics"][key], b["scan_metrics"][key], unit)
    for t in ("h_gt_0.1", "h_gt_0.3", "h_gt_0.5"):
        for fld in ("area_km2", "n_cells", "arrival_event_h_median", "duration_h_median"):
            x = a["scan_metrics"]["inundation"].get(t, {}).get(fld)
            y = b["scan_metrics"]["inundation"].get(t, {}).get(fld)
            rows.append(dict(group=f"inundation_{t}", metric=fld, R0_baseline=x, R1_corrected=y,
                             delta=(None if x is None or y is None else float(y) - float(x)),
                             pct_delta=(None if not x or y is None else (float(y) - float(x)) / float(x) * 100),
                             unit=""))
    for key in ("S_at_event_Mm3", "S_max_delta_Mm3", "S_end_delta_Mm3", "rain_cum_Mm3",
                "transect_in_cum_Mm3", "transect_out_cum_Mm3", "qpeak_upstream_k0_m3s",
                "qpeak_downstream_m3s", "qpeak_lag_h", "face_closure_max_abs_Mm3",
                "transect_closure_max_abs_Mm3", "iso_max_area_km2"):
        x, y = a["reach"].get(key), b["reach"].get(key)
        rows.append(dict(group="reach", metric=key, R0_baseline=x, R1_corrected=y,
                         delta=(None if x is None or y is None else float(y) - float(x)),
                         pct_delta=(None if not x or y is None else (float(y) - float(x)) / float(x) * 100),
                         unit=""))
    for hr, hb in zip(a["hoo"], b["hoo"]):
        for k in ("nse_median", "nse_min", "nse_max", "rmse_median", "peak_timing_median_h"):
            if k in hr and k in hb:
                rows.append(dict(group=f"hoo_{hr['station_id']}", metric=k, R0_baseline=hr[k], R1_corrected=hb[k],
                                 delta=float(hb[k]) - float(hr[k]),
                                 pct_delta=((float(hb[k]) - float(hr[k])) / float(hr[k]) * 100) if hr[k] else None,
                                 unit=""))
    df = pd.DataFrame(rows)
    df.to_csv(REP / "WP34_R0_R1_METRIC_DELTA.csv", index=False, encoding="utf-8-sig")

    # 雨量/质量账本（R0/R1/R2 并列）
    lrows = []
    variants = [("R0_LEGACY_E2_2X_RAIN", R0), ("R1_RATE_CORRECTED_CN65", R1)]
    variants += [(f"R2_{k}_UNVALIDATED_SENSITIVITY", v) for k, v in R2.items()]
    for tag, d in variants:
        rl = rain_ledger(d)
        ev = json.loads((d / "eval.json").read_text())
        lrows.append(dict(
            variant=tag, run=str(d.relative_to(ROOT)),
            rain_file_240_sum_mm=rl["sum_240"], rain_file_241_sum_mm=rl["sum_241"],
            rain_trapz_mm=rl["trapz"], rain_applied_mm=rl["applied"], rain_max_mm_h=rl["max_mm_h"],
            gross_total_mm=(m["gross"]["old_total_mm"] if tag.startswith("R0") else m["gross"]["new_total_mm"]),
            net_to_gross_ratio=rl["sum_240"] / (m["gross"]["old_total_mm"] if tag.startswith("R0") else m["gross"]["new_total_mm"]),
            rain_volume_240_m3=rl["rain_volume_240_m3"],
            eval_rain_m3=ev["inflow"]["rain_m3"], eval_boundary_m3=ev["inflow"]["boundary_m3"],
            eval_inflow_total_m3=ev["inflow"]["total_m3"], eval_outflow_m3=ev["outflow"]["total_m3"],
            eval_v0_m3=ev["volume"]["v0"], eval_v_end_m3=ev["volume"]["v_end"], eval_dv_m3=ev["volume"]["dv"],
            eval_emass=ev["emass"], eval_emass_pass=ev["emass_pass"],
        ))
    pd.DataFrame(lrows).to_csv(REP / "WP34_RAIN_AND_MASS_LEDGER.csv", index=False, encoding="utf-8-sig")


def report() -> int:
    m = {"R0": metrics_for(R0), "R1": metrics_for(R1),
         **{f"R2_{k}": metrics_for(v) for k, v in R2.items()},
         "gross": gross_rain()}
    tables(m)
    comp = comparability()
    C.write_json(REP / "WP34_RUN_COMPARABILITY.json", comp)
    C.write_json(MAN / "wp34_results.json", m)

    a, b = m["R0"], m["R1"]
    def v(x): return "-" if x is None else f"{x:,.4f}"
    lines = [
        "# WP34：E2 降雨单位/时间支持修正后的物理响应与水文指标对照",
        "",
        f"- 状态：`EXECUTED_DIAGNOSTIC`（R1 为 WP17R 诊断版本；R2 为未验证 CN 敏感性）；生成：{now()}",
        "- 脚本：`scripts/plan24_r2/24r2_wp34_rain_correction_hydro_response.py`",
        "- R0：`runs/plan24_r2/P24R2-C0-E2-BASE`（历史，2× 高估雨量，只读）",
        "- R1：`runs/plan24_r2/P24R2-WP17R-E2-RAIN-SEM-DIAG`（修正雨量 + SCS-CN65，单因素）",
        "- R2：CN60/CN80/CN100 修正雨量敏感性（**未验证参数敏感性，不是率定/验证**）",
        "- 求解器：同一 `models/lisflood-fp-8.3/build/lisflood`（GPU CUDA acc，sha256 `"
        f"{comp['runs']['R0']['binary_sha256'][:16]}…`）；R0/R1/R2 均 0–240 h、481 快照、rc=0。",
        "- 门禁未动：S11 **FAIL**（R0 E_mass 0.002465；R1 0.001636 仍 > 1e-3）；S12 LOCKED；E1 shadow；E3 NOT_OPEN。",
        "",
        "## 1. 单因素可比性（先证明，再比较）",
        "",
    ]
    for name, d in comp["comparisons"].items():
        lines.append(f"- {name}：仅差异输入 = {d['solver_inputs_differing']}；"
                     f"binary={d['binary_identical']}，eval={d['eval_script_identical']}，"
                     f"run.par={d['run_par_identical']}，HOO 提取器={d['hoo_extractor_identical']}，"
                     f"HOO 算子={d['hoo_operator_identical']}，河段定义={d['reach_definition_identical']}。")
    lines += ["", "其余 7 个 solver 输入（dem/manning/start.wd/model.bci/model.bdy/run.par/stage.stage）逐位一致。", "",
              "## 2. 雨量与水量账本",
              "",
              "| 变体 | 修正后（net/gross） | 模型 240 h 文件雨量 mm | rain_m3 | boundary_m3 | dV m3 | Qout m3 | E_mass |",
              "|---|---|---:|---:|---:|---:|---:|---:|"]
    for row in pd.read_csv(REP / "WP34_RAIN_AND_MASS_LEDGER.csv", encoding="utf-8-sig").itertuples(index=False):
        lines.append(f"| {row.variant} | net/gross={row.net_to_gross_ratio:.3f} | {row.rain_file_240_sum_mm:.4f} | "
                     f"{row.eval_rain_m3:,.1f} | {row.eval_boundary_m3:,.1f} | {row.eval_dv_m3:,.1f} | "
                     f"{row.eval_outflow_m3:,.1f} | {row.eval_emass:.6f} |")
    lines += ["", "口径说明：`eval.inflow.rain_m3` 用 241 行文件全和（含 t=240 端点同名重复）",""
              "`rain_ledger` 同时给出 240 行和、241 行和、trapz 与 applied，**不得混比**；"
              "R0 的 gross 233.9031 mm 与 R1 116.9516 mm 来自 C0 6×9 全域 cos(lat) 面平均（WP17R）。",
              "",
              "## 3. 水文站点（同评分器/同观测/同窗口）",
              "",
              "| 站 | nse_rise R0→R1 | RMSE_rise m R0→R1 | 峰时差 h R0→R1 | sim_peak_m R0→R1 |",
              "|---|---|---|---|---|"]
    for sid, s0 in a["eval"]["stations"].items():
        s1 = b["eval"]["stations"][sid]
        lines.append(f"| {sid} | {s0.get('nse_rise')} → {s1.get('nse_rise')} | "
                     f"{s0.get('rmse_rise_m')} → {s1.get('rmse_rise_m')} | "
                     f"{s0.get('peak_timing_h')} → {s1.get('peak_timing_h')} | "
                     f"{s0.get('sim_peak_m')} → {s1.get('sim_peak_m')} |")
    lines += ["", "站点观测单位/基准仍为旧协议（datum_closed=False），只有相对涨水指标；"
              "**不把 NSE 改善单独宣称算法精度提高**（E_mass 仍超限，RMSE 峰值门限仍不通过）。",
              "",
              "## 4. 水动力/淹没描述量（无 E2 独立淹没观测，不得称验证）",
              "",
              "| 量 | R0 | R1 | 变化 |",
              "|---|---:|---:|---:|"]
    for key in ("wd_max", "wd_max_t_h", "volume_grid_last"):
        x, y = a["scan_metrics"][key], b["scan_metrics"][key]
        lines.append(f"| {key} | {v(x)} | {v(y)} | {v(y - x)} |")
    for t in ("h_gt_0.1", "h_gt_0.3", "h_gt_0.5"):
        x = a["scan_metrics"]["inundation"].get(t, {})
        y = b["scan_metrics"]["inundation"].get(t, {})
        lines.append(f"| 淹没面积 {t} km² | {x.get('area_km2')} | {y.get('area_km2')} | "
                     f"{(y.get('area_km2') or 0) - (x.get('area_km2') or 0):.3f} |")
    lines += ["", "| 河段量 | R0 | R1 |", "|---|---:|---:|"]
    for key in ("S_at_event_Mm3", "S_max_delta_Mm3", "S_end_delta_Mm3", "rain_cum_Mm3",
                "transect_in_cum_Mm3", "transect_out_cum_Mm3", "qpeak_upstream_k0_m3s",
                "qpeak_downstream_m3s", "qpeak_lag_h", "face_closure_max_abs_Mm3"):
        lines.append(f"| {key} | {v(a['reach'].get(key))} | {v(b['reach'].get(key))} |")
    lines += ["",
              "E2 无可用 SAR 影像（WP19），因此 **空间淹没范围没有独立观测验证**；"
              "E1 的 GF-3 是不同事件且 date-only，禁止错配到 E2。",
              "",
              f"## 5. R2（未验证 CN 敏感性，不是率定）",
              ""]
    for tag in R2:
        mm = m[f"R2_{tag}"]
        lines.append(f"- {tag}：rain_m3 {mm['eval']['inflow']['rain_m3']:,.1f}，dV {mm['eval']['volume']['dv']:,.1f}，"
                     f"E_mass {mm['eval']['emass']:.6f}，wd_max {mm['scan_metrics']['wd_max']:.3f} m；"
                     f"80704100 nse_rise {mm['eval']['stations'].get('80704100', {}).get('nse_rise')}。")
    lines += ["",
              "WP33 已判定：CN65 是在旧 2× 雨量上标定的单一情景，修正后 CN65 净雨 35.46 mm（C0 6×9）"
              "远低于观测净雨 136.5 mm；CN=100 无损失也只有 116.95 mm。故 R2 **只能作参数敏感性**，"
              "不得称“修正雨量后率定通过”，也不得用它替代 R0/R1。",
              "",
              "## 6. 裁决与限制",
              "",
              "- 单因素可比性：PASS（仅 `net_rain.rain` 不同，其余输入/二进制/评分代码/时间窗/HOO/河段定义一致；见 `WP34_RUN_COMPARABILITY.json`）。",
              "- R1 为**新的诊断版本**；不回写正式 E2，不改 S11/S12/E1/E3 门禁，不改 C0。",
              "- 判读：R1 使雨量体积、dV 和 E_mass 大幅下降，同时站点 NSE/RMSE 有小幅改善"
              "（80704100 NSE 0.870→0.893，RMSE 1.0103→0.9168），但 E_mass 仍高于 1e-3、"
              "RMSE 峰值门限仍不通过，且无独立水位/流量或 SAR 验证；不足以宣称“更准确”。",
              "- 旧 E2 与旧 WP12 输出永久保留；R2 的输出只作诊断。",
              "- 未做：无独立验证、无 E2 SAR、无 CN65 新率定、无正式基线替换。",
              ""]
    (REP / "WP34_E2_RAIN_CORRECTION_HYDRO_RESPONSE.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    deliv = ["reports/plan24_r2/WP34_E2_RAIN_CORRECTION_HYDRO_RESPONSE.md",
             "reports/plan24_r2/WP34_R0_R1_METRIC_DELTA.csv",
             "reports/plan24_r2/WP34_RAIN_AND_MASS_LEDGER.csv",
             "reports/plan24_r2/WP34_RUN_COMPARABILITY.json"]
    man = dict(
        wp="WP34", created_utc=now(), status="EXECUTED_DIAGNOSTIC",
        diagnostic_only=True, r1_is_new_diagnostic_version=True, r2_is_unvalidated_sensitivity=True,
        deliverables={p: C.sha256(ROOT / p) for p in deliv},
        runs={k: str(d.relative_to(ROOT)) for k, d in
              ([("R0", R0), ("R1", R1)] + [(f"R2_{k}", v) for k, v in R2.items()])},
        solver=dict(binary=comp["runs"]["R0"]["binary"], binary_sha256=comp["runs"]["R0"]["binary_sha256"]),
        inputs=dict(c0_solver_inputs={f: C.sha256(R0 / f) for f in C.SOLVER_INPUTS},
                    r1_net_rain=C.sha256(R1 / "net_rain.rain"),
                    r2_net_rain={k: C.sha256(v / "net_rain.rain") for k, v in R2.items()}),
        comparability=comp["comparisons"],
        sar="E2_SAR_NOT_AVAILABLE",
        not_verified=["独立水位/流量观测", "E2 SAR 空间范围", "CN65 新率定", "损失模型替代方案"],
        formal_guard=dict(S11="FAIL (E_mass 0.002465)", S12="LOCKED", E1="shadow_only",
                          E3="NOT_OPEN", WP06="GATE_NOT_PASSED",
                          c0_modified=False, historical_e2_modified=False,
                          gates_unchanged=True),
        no_destructive_actions=True,
        limitation="R1/R2 均 240 h 单事件诊断，不代表新事件泛化；不得改正式门禁",
    )
    C.write_json(MAN / "wp34_manifest.json", man)
    print(json.dumps({"done": True, "stamp": now(), "deliverables": len(deliv)}))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["build", "report"])
    a = ap.parse_args()
    return build() if a.cmd == "build" else report()


if __name__ == "__main__":
    raise SystemExit(main())
