#!/usr/bin/env python3
"""P24R2-04：固定糙率/降雨/边界/初始场的河槽几何单因素水动力对照（C0 / C2 / C2a）。

C3 与 C2 共用同一走廊栅格（P24-R1 冻结矩阵中 C2=E2、C3=E1 影子事件），对 E2 不是两个几何，不重复运行（P24R2-12 复核）。
C2a 是 P24R2-03 按“任何修正创建新版本”规则派生的单因素候选（R1 候选走廊 12.5 m + C0 同一构建器聚合规则）。

1. 矩阵：C0、C2、C2a × {生产二进制, -FIXAB 数值稳健性}；串行、每次只占一台实时空闲 GPU。
2. 每次运行前比对除 `dem.asc` 外全部求解器输入 SHA-256（不同即拒绝启动）。
3. 运行后检查日志、退出码、NaN/Inf/负水深、质量账本、稳定性。
4. 两站既有指标 + 全部 HOO 候选过程线差异（真实测验断面 UNKNOWN 的表述保持）。
5. 宁明河曲关键断面 `Q_n`、洪峰流量、峰现时刻、断面水位、涨落水传播时间、河段存储变化。
6. 宁明—县城 27.3 km 河段沿程水位、流速/流量、最大水深、洪峰传播时间、河道—漫滩交换；非物理捷径、局部水体孤立、数值振荡。
7. 全域最大淹没范围/最大水深/到达时间/持续时间（描述性；无独立 E2 淹没观测）。
8–9. 候选相对 C0 的变化：是否在预期河段、是否符合连续方程机制、两站同向与否；多指标并列，不以单一 NSE/RMSE 排名。

差值是否“可分辨”用同一二进制下的数值包络判定：|Δ| 超过 C0(prod)↔C0(FIXAB) 之差，且两种二进制下同号。

用法：.venv/bin/python scripts/plan24_r2/24r2_04_geometry_hydro.py [--skip-run] [--gpu N] [--n-proc 12]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402
from lfp.plan24_r2 import compare as X  # noqa: E402
from lfp.plan24_r2 import hoo_extract as H  # noqa: E402
from lfp.plan24_r2 import pipeline as P  # noqa: E402
from lfp.plan24_r2 import reach as R  # noqa: E402
from lfp.plan24_r2 import scenarios as S  # noqa: E402

BASE = dict(prod="P24R2-C0-E2-BASE", fixAB="P24R2-C0-E2-BASE-FIXAB")
PAIRS = dict(C2=("P24R2-C2-E2-GEOM", "P24R2-C2-E2-GEOM-FIXAB"), C2a=("P24R2-C2A-E2-GEOM", "P24R2-C2A-E2-GEOM-FIXAB"))
ORDER = [BASE["prod"], BASE["fixAB"], *PAIRS["C2"], *PAIRS["C2a"]]
COL = dict(C0="black", C2="#d62728", C2a="#1f77b4")
ORDER_PLOT = [(BASE["prod"], COL["C0"], 1.9, "-"), (PAIRS["C2"][0], COL["C2"], 1.4, "-"), (PAIRS["C2a"][0], COL["C2a"], 1.4, "-"),
              (BASE["fixAB"], COL["C0"], 1.0, "--"), (PAIRS["C2"][1], COL["C2"], 1.0, "--"), (PAIRS["C2a"][1], COL["C2a"], 1.0, "--")]
STATIONS = ("80704000", "80704100")
KEY_SECTIONS = ("80704000_WEST_LEG", "80704000_EAST_LEG", "80704000_WEST_LEG_DOWNSTREAM_1KM", "80704100_NEAREST_SECTION")
TWO = ("80704000 宁明", "80704100 宁明县城")


def gates(data: dict, g3: dict) -> dict:
    exp_sha = dict(C0=g3["ascii_dem_sha256"]["C0"], C2=g3["ascii_dem_sha256"]["C2"], C2a=g3["ascii_dem_sha256"]["C2a"])
    bin_sha = {rid: data[rid]["run_manifest"]["binary_sha256"] for rid in data}
    out = {}
    for rid, d in data.items():
        st, lab, sc = d["staging"], d["spec"]["label"], d["scan"]
        no_factor = d["spec"]["factor"] is None
        out[rid] = dict(
            staging_passed=bool(st["passed"]), other_inputs_identical=bool(st["all_other_inputs_identical"]),
            only_factor_differs=bool(no_factor or st["factor_file"] == "dem.asc"),
            factor_sha_matches_wp03_audit=bool((no_factor and st.get("factor_file") is None) or (
                st["factor_file"] == "dem.asc" and st.get("replacement_sha256") == exp_sha[lab] and C.sha256(d["dir"] / "dem.asc") == exp_sha[lab])),
            health_pass=bool(d["run_manifest"].get("returncode", 0) == 0 and len(d["reach_ledger"]) == sc["n_snapshots"]),
            no_nan_inf_negative=bool(sc["n_wd_nan"] == 0 and sc["n_wd_inf"] == 0 and sc["n_wd_negative"] == 0),
            binary_consistent=bool(bin_sha[rid] == bin_sha[BASE[d["spec"]["binary"]]]),
            binary_sha256=bin_sha[rid], emass=d["eval"]["emass"])
    checks = dict(registry_consistent=True, only_geometry_differs=all(v["staging_passed"] and v["other_inputs_identical"] and v["only_factor_differs"]
                                                                     and v["factor_sha_matches_wp03_audit"] for v in out.values()),
                  manifests_complete=all((data[r]["dir"] / f).exists() for r in data for f in ("run_manifest.json", "staging_manifest.json", "run.log")),
                  runs_healthy=all(v["health_pass"] and v["no_nan_inf_negative"] and v["binary_consistent"] for v in out.values()),
                  all_runs_present=len(data) == len(ORDER))
    return dict(runs=out, checks=checks)


def station_deltas(st: pd.DataFrame) -> pd.DataFrame:
    b = {bn: st[st.run_id == BASE[bn]].set_index("station_id") for bn in BASE}
    rows = []
    for lab, (rp, rf) in PAIRS.items():
        for bn, rid in zip(("prod", "fixAB"), (rp, rf)):
            c = st[st.run_id == rid].set_index("station_id")
            for sid in c.index.intersection(b["prod"].index):
                for col, better in (("nse_rise", "↑"), ("rmse_rise_m", "↓"), ("peak_timing_h", "|.|↓")):
                    adj = (lambda v: abs(v)) if col == "peak_timing_h" else (lambda v: v)
                    if not all(isinstance(v, (int, float, np.floating)) and np.isfinite(v) for v in (c.loc[sid, col], b[bn].loc[sid, col])):
                        continue
                    rows.append(dict(label=lab, binary=bn, station_id=sid, metric=col, better=better,
                                     base=b[bn].loc[sid, col], cand=c.loc[sid, col], delta=adj(c.loc[sid, col]) - adj(b[bn].loc[sid, col])))
    df = pd.DataFrame(rows)
    env = []
    for r in df.itertuples():
        f = abs if r.metric == "peak_timing_h" else (lambda v: v)
        env.append(abs(f(b["fixAB"].loc[r.station_id, r.metric]) - f(b["prod"].loc[r.station_id, r.metric])))
    df["envelope"] = env
    piv = df.pivot_table(index=["label", "station_id", "metric", "better", "envelope"], columns="binary", values=["base", "cand", "delta"]).reset_index()
    piv.columns = ["_".join([a for a in c if a]) if isinstance(c, tuple) else c for c in piv.columns]
    ok = np.isfinite(piv["delta_prod"]) & np.isfinite(piv["delta_fixAB"])
    same = ok & (np.sign(piv.delta_prod) == np.sign(piv.delta_fixAB)) & (piv.delta_prod != 0)
    bs = np.where(piv.better.str.startswith("↑"), 1.0, -1.0)
    piv["robust"] = same & (piv[["delta_prod", "delta_fixAB"]].abs().min(axis=1) > piv.envelope.abs())
    piv["verdict"] = np.where(~piv.robust, "within_envelope", np.where(np.sign(piv.delta_prod) == bs, "improved", "worsened"))
    return piv


def changed_cells(label: str, dense: dict, grid) -> dict:
    """WP-03 差值栅格的非零格 → 沿程链程与到路径的横向距离。"""
    with rasterio.open(ROOT / f"data/derived/plan24_r2/geometry/diff_{label}_minus_C0_50m_E2.tif") as ds:
        d = ds.read(1)
    rr, cc = np.nonzero(d)
    if rr.size == 0:
        return dict(n=0, s=np.array([]), dist=np.array([]), dz=np.array([]))
    dist, idx = dense["tree"].query(np.c_[grid.col_center_x(cc.astype(float)), grid.row_center_y(rr.astype(float))])
    return dict(n=int(rr.size), s=dense["s"][idx], dist=dist, dz=d[rr, cc], row=rr, col=cc)


def expected_sections(ch: dict, pts: list, pk_base: pd.DataFrame, pk: pd.DataFrame, pk_env: pd.DataFrame) -> dict:
    """几何改变格附近的断面 = 预期断面；比较 ΔWSE_max 是否超出包络，并归类（预期段/其上游/其他）。"""
    rows = []
    s_sec = pk_base.s_m.to_numpy(float)
    for i, p in enumerate(pts):
        near = ch["n"] > 0 and bool(((np.abs(ch["s"] - p["s_m"]) <= 250) & (ch["dist"] <= 400)).any())
        d = float(pk.WSE_max_m.iloc[i] - pk_base.WSE_max_m.iloc[i])
        e = float(pk_env.WSE_max_m.iloc[i] - pk_base.WSE_max_m.iloc[i])
        dq = float(pk.Q_peak_m3s.iloc[i] - pk_base.Q_peak_m3s.iloc[i])
        rows.append(dict(k=p["k"], s_km=p["s_m"] / 1000, near_changed_cell=near, dWSE_max_m=d, env_WSE_max_m=e,
                         changed=bool(np.isfinite(d) and abs(d) > max(abs(e), 1e-9)), dQ_peak_m3s=dq))
    df = pd.DataFrame(rows)
    exp_s = [p["s_m"] for p, r in zip(pts, rows) if r["near_changed_cell"]]
    chg = df[df.changed]
    first_exp = min(exp_s) if exp_s else None
    last_exp = max(exp_s) if exp_s else None
    cls = []
    for r in chg.itertuples():
        if r.near_changed_cell:
            cls.append("at_expected")
        elif first_exp is None:
            cls.append("no_expected_section")
        elif r.s_km * 1000 < first_exp:
            cls.append("upstream_of_expected")
        elif r.s_km * 1000 > last_exp:
            cls.append("downstream_of_expected")
        else:
            cls.append("between_expected")
    df.loc[df.changed, "class"] = cls
    return dict(table=df, n_changed_cells=ch["n"], n_changed_within_400m=int((ch["dist"] <= 400).sum()) if ch["n"] else 0,
                n_expected_sections=int(df.near_changed_cell.sum()), n_sections_changed=int(df.changed.sum()),
                n_at_expected=int((df["class"] == "at_expected").sum()) if "class" in df else 0,
                n_upstream=int((df["class"] == "upstream_of_expected").sum()) if "class" in df else 0,
                n_between=int((df["class"] == "between_expected").sum()) if "class" in df else 0,
                n_downstream=int((df["class"] == "downstream_of_expected").sum()) if "class" in df else 0,
                n_no_expected=int((df["class"] == "no_expected_section").sum()) if "class" in df else 0,
                max_abs_dWSE_changed_m=float(df.loc[df.changed, "dWSE_max_m"].abs().max()) if df.changed.any() else 0.0,
                max_abs_env_m=float(df.env_WSE_max_m.abs().max()))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-run", action="store_true")
    ap.add_argument("--gpu", type=int, default=None)
    ap.add_argument("--n-proc", type=int, default=12)
    args = ap.parse_args()
    t0 = time.time()
    reg = S.check_registry()
    if not reg["registered"]:
        raise SystemExit(f"算例未登记：{reg['missing']}")
    reach = R.build_reach_definition()
    if not args.skip_run:
        C.write_json(C.RUNS / "P24R2_04_gpu_status.json", dict(created_utc=C.now_utc(), gpus=C.gpu_status(), processes=C.gpu_processes()))
    done = {}
    for rid in ORDER:
        done[rid] = S.ensure(rid, gpu=args.gpu, do_run=not args.skip_run, reach=reach, n_proc=args.n_proc)
        print(f"{rid}: {'ok' if done[rid] else 'NOT RUN'} computed={done[rid]['computed'] if done[rid] else None} {time.time()-t0:.0f}s", flush=True)
    data = {rid: S.load(rid) for rid in ORDER if done[rid]}
    if len(data) < len(ORDER):
        print("有用例未运行，停止后处理")
        return 2
    g3 = json.loads((C.MAN / "P24R2_03_geometry_manifest.json").read_text())
    g = gates(data, g3)
    g["checks"]["registry_consistent"] = reg["registered"]
    area = reach["rch"]["control_volume"]["n_cells"] * reach["grid"].dx ** 2
    for rid, d in data.items():
        d["reach_peaks"] = X.section_peaks(d["reach_sections"])
        d["reach_summary"] = X.reach_summary(d["dir"], d["reach_ledger"], d["reach_sections"], area)

    # ---- 表
    st = X.station_table(data)
    st.to_csv(C.REP / "P24R2_04_station_metrics.csv", index=False, encoding="utf-8-sig")
    sd = station_deltas(st)
    sd.to_csv(C.REP / "P24R2_04_station_deltas.csv", index=False, encoding="utf-8-sig")
    hoo = X.hoo_long(data)
    hoo.to_csv(C.REP / "P24R2_04_hoo_metrics.csv", index=False, encoding="utf-8-sig")
    dl = X.hoo_delta(data, PAIRS, BASE["prod"], BASE["fixAB"])
    dl.to_csv(C.REP / "P24R2_04_hoo_delta.csv", index=False, encoding="utf-8-sig")
    hsum = (dl.groupby(["label", "station_id", "hoo_class", "metric", "verdict"]).size().unstack("verdict", fill_value=0)
            .reset_index().rename(columns={"improved": "n_improved", "worsened": "n_worsened", "within_envelope": "n_within_envelope"}))
    for c in ("n_improved", "n_worsened", "n_within_envelope"):
        if c not in hsum:
            hsum[c] = 0
    hsum["n"] = hsum[["n_improved", "n_worsened", "n_within_envelope"]].sum(axis=1)
    hmed = dl.groupby(["label", "station_id", "hoo_class", "metric"]).delta_prod.median().rename("median_delta_prod").reset_index()
    hsum = hsum.merge(hmed, on=["label", "station_id", "hoo_class", "metric"])
    hsum.to_csv(C.REP / "P24R2_04_hoo_delta_summary.csv", index=False, encoding="utf-8-sig")
    pk = pd.concat([d["reach_peaks"].assign(run_id=rid, label=d["spec"]["label"], binary=d["spec"]["binary"]) for rid, d in data.items()], ignore_index=True)
    pk.to_csv(C.REP / "P24R2_04_section_peaks.csv", index=False, encoding="utf-8-sig")
    rs = pd.DataFrame([dict(run_id=rid, label=d["spec"]["label"], binary=d["spec"]["binary"], **d["reach_summary"]) for rid, d in data.items()])
    rs.to_csv(C.REP / "P24R2_04_reach_summary.csv", index=False, encoding="utf-8-sig")
    for rid, d in data.items():
        d["reach_ledger"].to_csv(C.REP / f"P24R2_04_reach_ledger_{d['spec']['label']}_{d['spec']['binary']}.csv", index=False, encoding="utf-8-sig")
    fl = pd.concat([d["hoo_flux"].assign(run_id=rid) for rid, d in data.items()], ignore_index=True)
    fl[fl.geometry_id.isin(KEY_SECTIONS)].to_csv(C.REP / "P24R2_04_key_section_Qn.csv", index=False, encoding="utf-8-sig")
    fl.to_csv(C.REP / "P24R2_04_hoo_section_flux.csv", index=False, encoding="utf-8-sig")
    stg = pd.concat([d["hoo_stage"].loc[d["hoo_stage"].hoo_class.isin(["HOO-A", "HOO-B"]),
                                        ["candidate_id", "station_id", "hoo_class", "t_h", "stage_value"]].assign(run_id=rid)[
        ["run_id", "candidate_id", "station_id", "hoo_class", "t_h", "stage_value"]] for rid, d in data.items()], ignore_index=True)
    stg.to_csv(C.REP / "P24R2_04_hoo_stage_series.csv", index=False, encoding="utf-8-sig")
    # 淹没
    inun = pd.DataFrame([dict(run_id=rid, label=d["spec"]["label"], binary=d["spec"]["binary"], wd_max_m=d["scan"]["wd_max"],
                              t_wd_max_h=d["scan"]["t_wd_max_h"],
                              **{f"area_h_gt_{t}_km2": v["area_km2"] for t, v in d["scan"]["inundation"].items()},
                              **{f"arrival_med_h_gt_{t}": v.get("arrival_event_h_median") for t, v in d["scan"]["inundation"].items()},
                              **{f"dur_med_h_gt_{t}": v.get("duration_h_median") for t, v in d["scan"]["inundation"].items()})
                         for rid, d in data.items()])
    inun.to_csv(C.REP / "P24R2_04_inundation.csv", index=False, encoding="utf-8-sig")
    icmp = {}
    for lab, (rp, rf) in PAIRS.items():
        for bn, a, b in (("prod", BASE["prod"], rp), ("fixAB", BASE["fixAB"], rf)):
            icmp[f"{lab}|{bn}"] = dict(label=lab, binary=bn, a=a, b=b, **X.inundation_compare(data[a]["dir"], data[b]["dir"]))
    icmp["C0|envelope"] = dict(label="envelope", binary="C0-FIXAB − C0", a=BASE["prod"], b=BASE["fixAB"], **X.inundation_compare(data[BASE["prod"]]["dir"], data[BASE["fixAB"]]["dir"]))
    pd.DataFrame([dict(k=k, **{k2: v for k2, v in val.items() if not isinstance(v, dict)},
                       **{f"{t}_{k2}": v2 for t, v in val.items() if isinstance(v, dict) for k2, v2 in v.items()}) for k, val in icmp.items()]
                 ).to_csv(C.REP / "P24R2_04_inundation_compare.csv", index=False, encoding="utf-8-sig")
    odiff = {f"{lab}|{bn}": dict(a=a, b=b, **X.output_diff(data[a]["dir"], data[b]["dir"]))
             for lab, (rp, rf) in PAIRS.items() for bn, a, b in (("prod", BASE["prod"], rp), ("fixAB", BASE["fixAB"], rf))}
    odiff["C0|envelope"] = dict(a=BASE["prod"], b=BASE["fixAB"], **X.output_diff(data[BASE["prod"]]["dir"], data[BASE["fixAB"]]["dir"]))
    pd.DataFrame([dict(k=k, **v) for k, v in odiff.items()]).to_csv(C.REP / "P24R2_04_output_diff.csv", index=False, encoding="utf-8-sig")
    # 变化是否在预期河段
    pts = reach["rch"]["pts"]
    exp = {}
    for lab in PAIRS:
        exp[lab] = expected_sections(changed_cells(lab, reach["rch"]["dense"], reach["grid"]), pts,
                                     data[BASE["prod"]]["reach_peaks"], data[PAIRS[lab][0]]["reach_peaks"], data[BASE["fixAB"]]["reach_peaks"])
        exp[lab]["table"].to_csv(C.REP / f"P24R2_04_expected_sections_{lab}.csv", index=False, encoding="utf-8-sig")

    # ---- 图
    obs = H.observations()
    X.fig_hydro(data, ORDER_PLOT, obs, C.FIG / "P24R2_04_hydrographs.png", "C0 / C2 / C2a，实线=生产二进制，虚线=FIXAB")
    X.fig_qn(data, ORDER_PLOT, C.FIG / "P24R2_04_key_section_Qn.png", "实线=生产，虚线=FIXAB", KEY_SECTIONS)
    X.fig_along(data, ORDER_PLOT[:3], C.FIG / "P24R2_04_along_reach.png", "生产二进制")
    X.fig_reach(data, ORDER_PLOT, C.FIG / "P24R2_04_reach_ledger.png", "实线=生产，虚线=FIXAB")
    X.fig_hoo_delta(dl, C.FIG / "P24R2_04_hoo_delta.png", "HOO 候选指标差值（候选 − 同二进制 C0）")
    mh = {rid: P.max_depth_map(data[rid]["dir"]) for rid in ORDER}
    env_map = mh[BASE["fixAB"]] - mh[BASE["prod"]]
    vmax = float(max(0.5, np.ceil(4 * float(np.abs(env_map).max())) / 2))
    X.fig_inundation([("C0 最大水深 (m)", np.where(mh[BASE["prod"]] > 0.05, mh[BASE["prod"]], np.nan), 0, 3, "viridis"),
                      ("数值包络：|C0-FIXAB − C0| (m)", np.abs(env_map), 0, vmax, "magma"),
                      (f"C2 − C0 最大水深 (m)", mh[PAIRS["C2"][0]] - mh[BASE["prod"]], -vmax, vmax, "RdBu_r"),
                      (f"C2a − C0 最大水深 (m)", mh[PAIRS["C2a"][0]] - mh[BASE["prod"]], -vmax, vmax, "RdBu_r")],
                     C.FIG / "P24R2_04_inundation_diff.png", "最大水深与候选差别（红=候选更深，蓝=候选更浅；生产二进制）")

    # ---- 汇总
    def pick(df: pd.DataFrame, rid: str, col: str):
        return df[df.run_id == rid][col].iloc[0]

    summ = dict(wp="P24R2-04", created_utc=C.now_utc(), registry=reg, gates=g, reach=dict(path=reach["rch"]["path_info"], length_m=reach["rch"]["length_m"],
                         n_sections=reach["rch"]["n_sections"], n_sections_multiple=reach["rch"]["n_sections_multiple"],
                         control_volume=reach["rch"]["control_volume"], definition_sha256=reach["definition_sha256"],
                         vector_file="data/derived/plan24_r2/reach/reach_sections.gpkg"),
                emass={rid: data[rid]["eval"]["emass"] for rid in ORDER},
                station_metrics=st.to_dict("records"), station_deltas=sd.to_dict("records"),
                hoo_delta_robust_counts=dl.groupby(["label", "verdict"]).size().unstack(fill_value=0).to_dict("index"),
                reach_summary=rs.to_dict("records"), section_peaks=pk.to_dict("records"),
                inundation_compare=icmp, output_diff=odiff, expected_sections={k: {k2: v for k2, v in val.items() if k2 != "table"} for k, val in exp.items()},
                input_hashes={rid: data[rid]["staging"]["files"] for rid in ORDER},
                binary_sha256={rid: data[rid]["run_manifest"]["binary_sha256"] for rid in ORDER},
                run_manifests={rid: data[rid]["run_manifest"] for rid in ORDER},
                software=C.env_versions(), git=C.git_state(),
                scripts={p: C.sha256(ROOT / p) for p in ("scripts/plan24_r2/24r2_04_geometry_hydro.py", "scripts/12_evaluate.py",
                                                          "src/lfp/plan24_r2/scenarios.py", "src/lfp/plan24_r2/compare.py", "src/lfp/plan24_r2/reach.py",
                                                          "src/lfp/plan24_r2/hoo_extract.py", "src/lfp/plan24_r2/pipeline.py")})
    status = "PASS" if all(g["checks"].values()) else "FAIL"
    summ["status"] = status
    C.write_json(C.MAN / "P24R2_04_geometry_hydro_manifest.json", summ)
    write_report(summ, data, hsum, rs, pk, reach)
    print(json.dumps(dict(status=status, checks=g["checks"], emass=summ["emass"], wall_s=round(time.time() - t0, 1)), ensure_ascii=False, indent=1))
    return 0 if status == "PASS" else 1


def write_report(m: dict, data: dict, hsum: pd.DataFrame, rs: pd.DataFrame, pk: pd.DataFrame, reach: dict) -> None:
    gc, g = m["gates"]["checks"], m["gates"]["runs"]
    st = pd.DataFrame(m["station_metrics"])
    sd = pd.DataFrame(m["station_deltas"])
    rc = m["hoo_delta_robust_counts"]
    ic, od, ex = m["inundation_compare"], m["output_diff"], m["expected_sections"]
    f = lambda v, n=3: ("—" if v is None or (isinstance(v, float) and not np.isfinite(v)) else (f"{v:.{n}f}" if isinstance(v, (float, np.floating)) else str(v)))  # noqa: E731
    fails = [k for k, v in gc.items() if not v]
    L = ["# P24R2-04 固定其他参数的河槽几何单因素水动力对照（C0 / C2 / C2a）", "",
         "## 0. 工作包交付格式（10 项）", "",
         f"1. **状态：** `{m['status']}`" + ("" if not fails else f"（未通过项：{fails}）"),
         "2. **实际执行命令与退出码：** `.venv/bin/python scripts/plan24_r2/24r2_04_geometry_hydro.py`（rc=" + ("0" if m["status"] == "PASS" else "1") + "）；求解器逐算例串行运行：" +
         "；".join(f"`{rid}`：`{m['run_manifests'][rid]['binary']}`，CUDA_VISIBLE_DEVICES={m['run_manifests'][rid].get('CUDA_VISIBLE_DEVICES')}，rc={m['run_manifests'][rid].get('returncode')}，{m['run_manifests'][rid].get('wall_s', 0):.0f} s" for rid in ORDER) + "。",
         "3. **代码与配置：** 新增 `src/lfp/plan24_r2/{reach,compare,scenarios}.py`、`scripts/plan24_r2/24r2_04_geometry_hydro.py`；登记表新增派生候选 `P24R2-C2A-E2-GEOM{,-FIXAB}`；未改任何求解器输入生成口径以外的配置。",
         "4. **正式文件未改证明：** 冻结 C0 目录 `runs/E2/50m-s11best-imerg` 只读（P24R2-02 已核对其 8 个输入哈希与输出摘要）；本包全部运行写入新目录 `runs/plan24_r2/P24R2-C{2,2A}-E2-GEOM{,-FIXAB}`；"
         "暂存门禁：除 `dem.asc` 外全部求解器输入与 C0 逐位一致=" + str(gc["only_geometry_differs"]) + "；候选 `dem.asc` SHA-256 与 P24R2-03 审计对象一致（见 §1）。",
         "5. **输入/输出 SHA-256：** `manifests/plan24_r2/P24R2_04_geometry_hydro_manifest.json`（逐算例输入哈希、二进制哈希、脚本哈希、运行清单）。",
         "6. **测试：** `tests/plan24_r2/test_geometry_hydro.py`（单因素门禁、包络判定、河段闭合、Pareto/决策规则）；全量结果见 P24R2-11。",
         "7. **量化结果：** 见 §2–§8；要点：E_mass " + "，".join(f"{data[r]['spec']['label']}/{data[r]['spec']['binary']}={m['emass'][r]:.6f}" for r in ORDER) + "；"
         "两站官方指标差值判读（联合 prod/fixAB 包络判定）：" + "；".join(f"{lab} 宁明 {verdict(sd, lab, '80704000')} / 县城 {verdict(sd, lab, '80704100')}" for lab in PAIRS) + "。",
         "8. **证据等级：** `OBSERVED`（GPU 实跑输出）；`DIAGNOSTIC`（全部对照——正式 E_mass=" + f"{m['emass'][BASE['prod']]:.6f}" + " > 1e-3，`DIAGNOSTIC_ONLY`）；河段/淹没量为 `DIAGNOSTIC`，无独立观测；真实测验断面 `UNKNOWN`。",
         "9. **未解决问题：** E_mass 门禁未达；RMSE_rise 与县城峰时差未达；见 §9。",
         "10. **下一步允许性：** " + ("允许进入 P24R2-05（几何决策与冻结）；S11 保持 FAIL，S12 LOCKED，E1 不解锁。" if m["status"] == "PASS" else "未通过，停止后续依赖工作包，先解决门禁失败项。"), "",
         "## 1. 实验矩阵与单因素门禁", "",
         "C3 与 C2 共用同一走廊栅格（P24-R1 冻结矩阵中 C2=E2 事件、C3=E1 影子事件），对 E2 水动力不是两个几何，E2 不重复运行。"
         "C2a 为 P24R2-03 派生的新版本（R1 候选走廊 12.5 m + C0 同一构建器聚合规则），是只改走廊几何的单因素候选；C2（R1 冻结 50 m partitioned）额外叠加了“占比<0.25 改用均值”的聚合规则，用于说明该规则的影响。", "",
         "| run_id | 二进制 | 因子 | dem.asc SHA-256 | 其余输入一致 | 健康 | NaN/Inf/负 |",
         "|---|---|---|---|---|---|---|"]
    for rid in ORDER:
        d, gg = data[rid], g[rid]
        L.append(f"| `{rid}` | {d['spec']['binary']} `{gg['binary_sha256'][:12]}…` | {'无' if d['spec']['factor'] is None else 'dem.asc'} | "
                 f"`{C.sha256(d['dir'] / 'dem.asc')[:16]}…` | {gg['other_inputs_identical']}（门禁通过={gg['staging_passed']}，与 P24R2-03 一致={gg['factor_sha_matches_wp03_audit']}） | {gg['health_pass']} | "
                 f"{d['scan']['n_wd_nan']}/{d['scan']['n_wd_inf']}/{d['scan']['n_wd_negative']} |")
    L += ["", f"宁明—县城河段：MERIT D8 顺流行进 {m['reach']['path']['n_steps']} 步、长 {m['reach']['length_m'] / 1000:.2f} km；沿程每 {m['reach'].get('spacing_m', 250):.0f} m 布法向断面 {m['reach']['n_sections']} 个"
          f"（多主槽段断面 {m['reach']['n_sections_multiple']} 个）；控制体 = 走廊占比≥0.25 的河槽格 ∩ 距路径 ≤200 m，共 {m['reach']['control_volume']['n_cells']} 格（{m['reach']['control_volume']['area_km2']} km²）。"
          f"断面位置与法向：`data/derived/plan24_r2/reach/reach_sections.gpkg`；`Q_n = Σ(qx·tx − qy·ty)·dl`，顺链程为正。", "",
          "数值包络（同一指标下 |C0-FIXAB − C0-prod|，13 个抽检快照）：" + "; ".join(f"{k}={f(v['max_abs_dh'])} m" for k, v in [("max|Δh|", od['C0|envelope'])]) +
          f"，{od['C0|envelope']['frac_cells_dh_diff'] * 100:.2f} % 格次水深不同。候选—C0 差值小于该包络时不可归因于几何。", "",
          "## 2. 两站既有指标（`scripts/12_evaluate.py::evaluate_run`；全部同脚本同口径）", "",
          "| run | E_mass | 站 | NSE_rise | RMSE_rise (m) | 峰时差 (h) | 模拟/观测涨幅 (m) |", "|---|---:|---|---:|---:|---:|---|"]
    for r in st.itertuples():
        L.append(f"| {r.label}/{r.binary} | {r.emass:.6f} | {r.station_id} {X.STATION_NAMES.get(r.station_id, '')} | {f(r.nse_rise, 4)} | {f(r.rmse_rise_m, 4)} | {f(r.peak_timing_h, 2)} | {f(r.sim_rise_m)}/{f(r.obs_rise_m)} |")
    L += ["", "差值判读（候选 − 同二进制 C0；↑越大越好，↓越小越好，|峰时差|↓；每行已含 prod/fixAB 两套差值与联合判读）：", "",
          "| 候选 | 站 | 指标 | C0(prod) | 候选(prod) | Δprod | ΔFIXAB | 包络 | 判读 |", "|---|---|---|---:|---:|---:|---:|---:|---|"]
    for r in sd.itertuples():
        L.append(f"| {r.label} | {r.station_id} {X.STATION_NAMES.get(r.station_id, '')} | {r.metric} {r.better} | {f(r.base_prod)} | {f(r.cand_prod)} | {f(r.delta_prod, 4)} | {f(r.delta_fixAB, 4)} | {f(abs(r.envelope), 4)} | {r.verdict} |")
    L += ["", "峰时差为既有定义（正=模型偏晚）。是否“只是把误差从一个站移到另一个站”：见上表两站判读是否一改善一恶化。", "",
          "## 3. 全部 HOO 候选过程线差异（并列；真实测验断面 UNKNOWN）", "",
          "| 候选 | 站 | HOO 类 | 指标 | 候选数 | 改善 | 恶化 | 包络内 | Δ 中位 (prod) |", "|---|---|---|---|---:|---:|---:|---:|---:|"]
    for r in hsum.itertuples():
        L.append(f"| {r.label} | {r.station_id} {X.STATION_NAMES.get(r.station_id, '')} | {r.hoo_class} | {r.metric} | {r.n} | {r.n_improved} | {r.n_worsened} | {r.n_within_envelope} | {f(r.median_delta_prod, 4)} |")
    L += ["", "逐候选差值：`P24R2_04_hoo_delta.csv`；指标全集：`P24R2_04_hoo_metrics.csv`；过程线：`P24R2_04_hoo_stage_series.csv`（HOO-A/B）；"
          "图 `figures/plan24_r2/P24R2_04_hydrographs.png`、`P24R2_04_hoo_delta.png`。宁明河曲的真实测验断面仍 UNKNOWN，各候选并列报告，不选优。", "",
          "## 4. 宁明河曲关键断面 `Q_n`（局部法向通量）", "",
          "| run | 断面 | Q 峰 (m³/s) | 峰时 (h，自事件起点) | 事件期 Q_n<0 占比 |", "|---|---|---:|---:|---:|"]
    for rid in ORDER:
        d = data[rid]
        for gid in KEY_SECTIONS:
            q = d["hoo_flux"][d["hoo_flux"].geometry_id == gid].sort_values("t_h")
            ev = q[q.t_h >= X.PRE_H]
            L.append(f"| {d['spec']['label']}/{d['spec']['binary']} | {gid.split('_', 1)[1]} | {f(ev.Q_n_m3s.max(), 1)} | {f(ev.t_h[ev.Q_n_m3s.idxmax()] - X.EVENT_T0_H, 2)} | {f((ev.Q_n_m3s < 0).mean(), 3)} |")
    L += ["", "过程线 CSV：`P24R2_04_key_section_Qn.csv`；全部候选断面：`P24R2_04_hoo_section_flux.csv`；图 `P24R2_04_key_section_Qn.png`。", "",
          "## 5. 宁明—县城河段：沿程量、传播时间、槽蓄与河道—漫滩交换", "",
          "沿程（生产二进制，每 ~2.5 km 一行；全表 `P24R2_04_section_peaks.csv`；图 `P24R2_04_along_reach.png`）：", "",
          "| run | s (km) | Q 峰 (m³/s) | 峰到达 (h) | 涨水 50% 到达 (h) | 落水 50% (h) | 峰时流速 (m/s) | 最大水深 (m) | 最高水位 (m) |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for rid in ORDER[:4]:
        d = data[rid]
        p = d["reach_peaks"]
        sel = p[(p.k % 10 == 0) | (p.k == p.k.max())]
        for r in sel.itertuples():
            L.append(f"| {d['spec']['label']}/{d['spec']['binary']} | {r.s_m / 1000:.2f} | {f(r.Q_peak_m3s, 1)} | {f(r.t_peak_event_h, 2)} | {f(getattr(r, 't_rise50_event_h', np.nan), 2)} | {f(getattr(r, 't_fall50_event_h', np.nan), 2)} | {f(r.v_peak_m_s, 3)} | {f(r.h_max_m)} | {f(r.WSE_max_m)} |")
    L += ["", "河段账本（`P24R2_04_reach_ledger_<label>_<binary>.csv`；汇总 `P24R2_04_reach_summary.csv`；图 `P24R2_04_reach_ledger.png`）：", "",
          "| run | 事件起点槽蓄 (Mm³) | 最大槽蓄增量 (Mm³) | 侧向净出流累计 (Mm³) | 侧向出/入 (Mm³) | 端断面入/出累计 (Mm³) | 面闭合最大误差 (Mm³ / %) | 断面口径闭合 (Mm³) | 峰值传播时间 (h) |", "|---|---:|---:|---:|---|---|---:|---:|---:|"]
    for r in rs.itertuples():
        p0, p1 = data[r.run_id]["reach_peaks"].iloc[0], data[r.run_id]["reach_peaks"].iloc[-1]
        L.append(f"| {r.label}/{r.binary} | {r.S_at_event_Mm3:.3f} | {r.S_max_delta_Mm3:.3f} | {r.side_net_cum_Mm3:.3f} | {r.side_out_cum_Mm3:.2f}/{r.side_in_cum_Mm3:.2f} | "
                 f"{r.transect_in_cum_Mm3:.2f}/{r.transect_out_cum_Mm3:.2f} | {r.face_closure_max_abs_Mm3:.4f} / {r.face_closure_max_abs_pct:.2f} | {r.transect_closure_max_abs_Mm3:.3f} | "
                 f"{f(p1.t_peak_event_h - p0.t_peak_event_h, 2)} |")
    L += ["", "面闭合 = 控制体全部边界面（Qx/Qy）净流出 + 降雨与槽蓄变化的累计差（梯形积分）；断面口径闭合 = 用上/下端断面 `Q_n` 代替端面通量。两者都只检验连续方程一致性，不是观测量。", "",
          "## 6. 非物理捷径、局部水体孤立与数值振荡", "",
          "| run | 逆链程穿面流量累计 全域/ROI (Mm³) | 逆链程穿面峰值 全域 (m³/s) | 跳 bin 面顺链程累计 (Mm³) | 跨 reach 面累计 (Mm³) | 孤立水体 最多/事件均 (个) | 孤立水体最大面积 (km²) | 断面 WSE 振荡数（上端/中/下端） |", "|---|---:|---:|---:|---:|---:|---:|---|"]
    for rid in ORDER:
        d, r_, p = data[rid], data[rid]["reach_summary"], data[rid]["reach_peaks"]
        mid = p.iloc[len(p) // 2]
        L.append(f"| {d['spec']['label']}/{d['spec']['binary']} | {r_.get('face_all_up_cum_Mm3', np.nan):.4f}/{r_.get('face_roi_up_cum_Mm3', np.nan):.4f} | {r_.get('face_all_up_peak', np.nan):.3f} | "
                 f"{r_.get('face_all_skip_down_cum_Mm3', np.nan):.3f} | {r_.get('face_all_cross_abs_cum_Mm3', np.nan):.3f} | {r_.get('iso_max_components', np.nan)}/{r_.get('iso_mean_components_event', np.nan):.1f} | {r_.get('iso_max_area_km2', np.nan):.3f} | "
                 f"{p.osc_WSE.iloc[0]}/{mid.osc_WSE}/{p.osc_WSE.iloc[-1]} |")
    L += ["", "穿面清单 = P24R2-03 的 50 m 非相邻接触面（C0 清单，所有算例同一测量位置）；“逆链程”= 同一 reach 内从链程较大的格流向较小的格，正常下游输水不应出现；“跳 bin”面为歧义类，单列。"
          "孤立水体 = 湿格（h>0.1 m）8 邻域连通分量中不含任何主槽格者；振荡数 = 断面最高水位过程的一阶差分符号翻转次数（|Δ|>0.01 m）。", "",
          "## 7. 全域淹没统计（描述性；E2 无独立遥感淹没观测，不得表述为已验证范围）", "",
          "| run | 最大水深 (m) | 面积 h>0.1 / >0.3 / >0.5 m (km²) | 到达中位 h>0.1 (h) | 历时中位 h>0.1 (h) |", "|---|---:|---|---:|---:|"]
    for rid in ORDER:
        d, s_ = data[rid], data[rid]["scan"]
        L.append(f"| {d['spec']['label']}/{d['spec']['binary']} | {s_['wd_max']:.2f} | " + " / ".join(f"{s_['inundation'][f'h_gt_{t}']['area_km2']}" for t in (0.1, 0.3, 0.5)) +
                 f" | {f(s_['inundation']['h_gt_0.1'].get('arrival_event_h_median'), 2)} | {f(s_['inundation']['h_gt_0.1'].get('duration_h_median'), 2)} |")
    L += ["", "候选相对同二进制 C0 的差别（`P24R2_04_inundation_compare.csv`；图 `P24R2_04_inundation_diff.png`）：", "",
          "| 对照 | max|Δh| (m) | |Δh|≥0.1 m 格数 / 面积 (km²) | 变深/变浅格数 | h>0.1 新湿/新干格 | h>0.3 新湿/新干格 | 到达中位差 h>0.1 (h) | 历时中位差 (h) |", "|---|---:|---:|---|---|---|---:|---:|"]
    for k in list(PAIRS.keys()) + ["C0"]:
        for bn in (("prod", "fixAB") if k != "C0" else ("envelope",)):
            key = f"{k}|{bn}"
            v = ic[key]
            L.append(f"| {k} ({v['binary']}) | {v['max_abs_dh']:.3f} | {v['n_cells_abs_dh_gt_thr']} / {v['area_abs_dh_gt_thr_km2']:.3f} | {v['n_raised_gt_thr']}/{v['n_lowered_gt_thr']} | "
                     f"{v['h_gt_0.1']['newly_wet_cells']}/{v['h_gt_0.1']['newly_dry_cells']} | {v['h_gt_0.3']['newly_wet_cells']}/{v['h_gt_0.3']['newly_dry_cells']} | {f(v['h_gt_0.1']['median_d_arrival_h'], 2)} | {f(v['h_gt_0.1']['median_d_duration_h'], 2)} |")
    L += ["", "## 8. 变化是否发生在预期河段、是否符合连续方程机制", "",
          "预期河段 = 几何改变格（P24R2-03 差值栅格非零格）上下游 ±250 m、横向 ≤400 m 内的沿程断面；断面“改变” = 最高水位差超过同断面数值包络。", "",
          "| 候选 | 改变格数 | 距路径≤400 m 的改变格 | 预期断面数 | 水位改变断面数 | 其中：预期段 / 其上游 / 之间 / 下游 / 无预期段 | 改变断面 max|ΔWSE| (m) | 同断面包络 max (m) |", "|---|---:|---:|---:|---:|---|---:|---:|"]
    for lab in PAIRS:
        e = ex[lab]
        L.append(f"| {lab} | {e['n_changed_cells']} | {e['n_changed_within_400m']} | {e['n_expected_sections']} | {e['n_sections_changed']} | {e['n_at_expected']} / {e['n_upstream']} / {e['n_between']} / {e['n_downstream']} / {e['n_no_expected']} | {e['max_abs_dWSE_changed_m']:.3f} | {e['max_abs_env_m']:.3f} |")
    L += ["", "逐断面表：`P24R2_04_expected_sections_<label>.csv`。连续方程机制：各算例的面闭合误差（§5）应与 C0 同量级；若候选槽蓄变化不能由端断面通量与侧向交换解释，则该候选不被采纳。", "",
          "## 9. 结论", ""]
    L += conclusions(m, data, sd, rs, ex, ic)
    (C.REP / "P24R2_04_geometry_hydrodynamic_comparison.md").write_text("\n".join(L), encoding="utf-8")


def verdict(sd: pd.DataFrame, lab: str, sid: str) -> str:
    s = sd[(sd.label == lab) & (sd.station_id == sid)]
    return ",".join(f"{r.metric}={r.verdict}" for r in s.itertuples())


def conclusions(m: dict, data: dict, sd: pd.DataFrame, rs: pd.DataFrame, ex: dict, ic: dict) -> list[str]:
    out = []
    for lab in PAIRS:
        v = {sid: {r.metric: r for r in sd[(sd.label == lab) & (sd.station_id == sid)].itertuples()} for sid in STATIONS}
        parts = []
        for sid, nm in zip(STATIONS, TWO):
            parts.append(nm + "：" + "，".join(f"{k} {x.verdict}（Δ={x.delta_prod:+.4g}）" for k, x in v[sid].items()))
        r_ = rs[(rs.label == lab) & (rs.binary == "prod")].iloc[0]
        e = ex[lab]
        k = f"{lab}|prod"
        out.append(f"- **{lab} vs C0（生产二进制）：** " + "；".join(parts) + f"。E_mass {m['emass'][PAIRS[lab][0]]:.6f}（C0 {m['emass'][BASE['prod']]:.6f}）；"
                   f"max|Δh| {ic[k]['max_abs_dh']:.3f} m（包络 {ic['C0|envelope']['max_abs_dh']:.3f} m），|Δh|≥0.1 m 面积 {ic[k]['area_abs_dh_gt_thr_km2']:.3f} km²；"
                   f"几何改变格 {e['n_changed_cells']}，水位改变断面 {e['n_sections_changed']}（预期段 {e['n_at_expected']}、其上游 {e['n_upstream']}、其他 {e['n_between'] + e['n_downstream'] + e['n_no_expected']}）；"
                   f"面闭合最大误差 {r_.get('face_closure_max_abs_Mm3', np.nan):.4f} Mm³（{r_.get('face_closure_max_abs_pct', np.nan):.2f} %）。")
    return out


if __name__ == "__main__":
    raise SystemExit(main())
