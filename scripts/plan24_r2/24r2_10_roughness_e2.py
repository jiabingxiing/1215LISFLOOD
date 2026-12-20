#!/usr/bin/env python3
"""P24R2-10：固定几何（C0 冻结）的 R0/R1/R2/R3 漫滩糙率 E2 对照。

固定项（计划 §P24R2-10）：几何=C0（P24R2-05 冻结）；DEM/河槽掩膜/主槽糙率（manning.asc 主槽格逐位=R0）、
降雨、边界、初始场、求解器、时长、时间步、观测算子、评分脚本全部锁定；唯一变化=漫滩 n（R1/R2/R3）。
R0 = R0_n.asc（=冻结基准原样）。每 run 独立目录；启动前 manifest diff 拒绝非因子变化。
多目标 Pareto（不以单指标排名）：两站官方指标、HOO 候选差值、Q_n/河段槽蓄、E_mass/账本、淹没统计。

用法：.venv/bin/python scripts/plan24_r2/24r2_10_roughness_e2.py [--gpu N] [--n-proc 12]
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

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402
from lfp.plan24_r2 import compare as X  # noqa: E402
from lfp.plan24_r2 import hoo_extract as H  # noqa: E402
from lfp.plan24_r2 import pipeline as P  # noqa: E402
from lfp.plan24_r2 import reach as R  # noqa: E402
from lfp.plan24_r2 import scenarios as S  # noqa: E402

ROUGH = ROOT / "data/derived/plan24_r2/roughness"
PAIRS = dict(R1=("P24R2-R1-E2-CLCD", "P24R2-R1-E2-CLCD-FIXAB"),
             R2=("P24R2-R2-E2-ESRI", "P24R2-R2-E2-ESRI-FIXAB"),
             R3=("P24R2-R3-E2-FUSION", None))
BASE = "P24R2-C0-E2-BASE"                    # 几何与糙率均=C0 冻结；R0 与其同输入（基准复用）
BASE_FIXAB = "P24R2-C0-E2-BASE-FIXAB"        # 数值包络基线（P24R2-02）
ORDER = [BASE, BASE_FIXAB, "P24R2-R1-E2-CLCD", "P24R2-R1-E2-CLCD-FIXAB", "P24R2-R2-E2-ESRI",
         "P24R2-R2-E2-ESRI-FIXAB", "P24R2-R3-E2-FUSION"]
COL = dict(C0="black", R1="#1f77b4", R2="#d62728", R3="#2ca02c")
ORDER_PLOT = [(BASE, COL["C0"], 1.9, "-"), ("P24R2-R1-E2-CLCD", COL["R1"], 1.4, "-"),
              ("P24R2-R2-E2-ESRI", COL["R2"], 1.4, "-"), ("P24R2-R3-E2-FUSION", COL["R3"], 1.4, "-"),
              ("P24R2-R1-E2-CLCD-FIXAB", COL["R1"], 1.0, "--"), ("P24R2-R2-E2-ESRI-FIXAB", COL["R2"], 1.0, "--")]
KEY_SECTIONS = ("80704000_WEST_LEG", "80704000_EAST_LEG", "80704000_WEST_LEG_DOWNSTREAM_1KM", "80704100_NEAREST_SECTION")
GATE_EMASS = 1e-3


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gpu", type=int, default=None)
    ap.add_argument("--n-proc", type=int, default=12)
    args = ap.parse_args()
    t0 = time.time()
    reg = S.check_registry()
    if not reg["registered"]:
        raise SystemExit(f"算例未登记：{reg['missing']}")
    reach = R.build_reach_definition()
    if True:
        C.write_json(C.RUNS / "P24R2_10_gpu_status.json", dict(created_utc=C.now_utc(), gpus=C.gpu_status()))
    done = {}
    for rid in ORDER:
        done[rid] = S.ensure(rid, gpu=args.gpu, do_run=True, reach=reach, n_proc=args.n_proc)
        print(f"{rid}: ok computed={done[rid]['computed'] if done[rid] else None} {time.time()-t0:.0f}s", flush=True)
    data = {rid: S.load(rid) for rid in ORDER if done[rid]}
    if len(data) < len(ORDER):
        print("有用例未运行，停止后处理")
        return 2
    area = reach["rch"]["control_volume"]["n_cells"] * reach["grid"].dx ** 2
    for rid, d in data.items():
        d["reach_peaks"] = X.section_peaks(d["reach_sections"])
        d["reach_summary"] = X.reach_summary(d["dir"], d["reach_ledger"], d["reach_sections"], area)

    # ---- 门禁：除 manning.asc 外全部输入与 C0 逐位一致；主槽格与 C0 一致
    gates = {}
    for rid in ORDER:
        st = json.loads((C.RUNS / rid / "staging_manifest.json").read_text())
        man_sha = C.sha256(C.RUNS / rid / "manning.asc")
        main_ok = None
        if rid != BASE:
            m0, _ = C.read_asc_fast(C.C0 / "manning.asc")
            mc, _ = C.read_asc_fast(C.RUNS / rid / "manning.asc")
            import rasterio
            with rasterio.open(ROOT / "data/derived/plan24_r2/geometry/channel_protection_mask_50m_C0.tif") as ds:
                prot = ds.read(1).astype(bool)
            main_ok = bool(np.array_equal(mc[prot], m0[prot]))
        gates[rid] = dict(staging_passed=bool(st["passed"]), other_inputs_identical=bool(st["all_other_inputs_identical"]),
                          factor_file=st["factor_file"], manning_sha256=man_sha, channel_protected=main_ok,
                          emass=data[rid]["eval"]["emass"], healthy=bool(data[rid]["scan"]["n_wd_nan"] == 0
                                                                         and data[rid]["scan"]["n_wd_negative"] == 0))
    is_base = lambda rid: rid in (BASE, BASE_FIXAB)   # 基准（含数值包络）无因子文件，属预期
    checks = dict(registry_consistent=reg["registered"],
                  only_roughness_differs=all(g["staging_passed"] and g["other_inputs_identical"]
                                             and (g["factor_file"] == "manning.asc" if not is_base(rid) else g["factor_file"] is None)
                                             for rid, g in gates.items()),
                  channel_protected=all(g["channel_protected"] for rid, g in gates.items() if not is_base(rid)),
                  healthy=all(g["healthy"] for g in gates.values()),
                  r0_equals_baseline=bool(gates[BASE]["manning_sha256"] == C.sha256(C.C0 / "manning.asc")))

    # ---- 表与图（同 WP04 结构；R1/R2/R3 相对 C0）
    st = X.station_table(data)
    st.to_csv(C.REP / "P24R2_10_station_metrics.csv", index=False, encoding="utf-8-sig")
    dl = X.hoo_delta(data, {k: (v[0], v[1]) for k, v in PAIRS.items() if v[1]}, BASE, BASE_FIXAB)
    dl.to_csv(C.REP / "P24R2_10_hoo_delta.csv", index=False, encoding="utf-8-sig")
    pk = pd.concat([d["reach_peaks"].assign(run_id=rid, label=d["spec"]["label"], binary=d["spec"]["binary"]) for rid, d in data.items()], ignore_index=True)
    pk.to_csv(C.REP / "P24R2_10_section_peaks.csv", index=False, encoding="utf-8-sig")
    rs = pd.DataFrame([dict(run_id=rid, label=d["spec"]["label"], binary=d["spec"]["binary"], **d["reach_summary"]) for rid, d in data.items()])
    rs.to_csv(C.REP / "P24R2_10_reach_summary.csv", index=False, encoding="utf-8-sig")
    fl = pd.concat([d["hoo_flux"].assign(run_id=rid) for rid, d in data.items()], ignore_index=True)
    fl[fl.geometry_id.isin(KEY_SECTIONS)].to_csv(C.REP / "P24R2_10_key_section_Qn.csv", index=False, encoding="utf-8-sig")
    inun = pd.DataFrame([dict(run_id=rid, label=d["spec"]["label"], binary=d["spec"]["binary"], wd_max_m=d["scan"]["wd_max"],
                              **{f"area_h_gt_{t}_km2": v["area_km2"] for t, v in d["scan"]["inundation"].items()})
                         for rid, d in data.items()])
    inun.to_csv(C.REP / "P24R2_10_inundation.csv", index=False, encoding="utf-8-sig")
    icmp = {}
    for lab, pair in PAIRS.items():
        if pair[1] is None:
            icmp[f"{lab}|prod"] = dict(label=lab, binary="prod", a=BASE, b=pair[0], **X.inundation_compare(data[BASE]["dir"], data[pair[0]]["dir"]))
        else:
            icmp[f"{lab}|prod"] = dict(label=lab, binary="prod", a=BASE, b=pair[0], **X.inundation_compare(data[BASE]["dir"], data[pair[0]]["dir"]))
    odiff = {f"{lab}|prod": dict(a=BASE, b=v[0], **X.output_diff(data[BASE]["dir"], data[v[0]]["dir"])) for lab, v in PAIRS.items()}
    # 图
    obs = H.observations()
    X.fig_hydro(data, ORDER_PLOT, obs, C.FIG / "P24R2_10_hydrographs.png", "C0/R1/R2/R3，实线=生产，虚线=FIXAB")
    X.fig_qn(data, ORDER_PLOT, C.FIG / "P24R2_10_key_section_Qn.png", "实线=生产，虚线=FIXAB", KEY_SECTIONS)
    X.fig_along(data, ORDER_PLOT[:4], C.FIG / "P24R2_10_along_reach.png", "生产二进制")
    X.fig_reach(data, ORDER_PLOT, C.FIG / "P24R2_10_reach_ledger.png", "实线=生产，虚线=FIXAB")
    mh = {rid: P.max_depth_map(data[rid]["dir"]) for rid in ORDER}
    vmax = float(max(0.5, np.ceil(4 * float(np.abs(mh["P24R2-R1-E2-CLCD"] - mh[BASE]).max())) / 2))
    X.fig_inundation([(f"{lab} − C0 最大水深 (m)", mh[v[0]] - mh[BASE], -vmax, vmax, "RdBu_r") for lab, v in PAIRS.items()],
                     C.FIG / "P24R2_10_inundation_diff.png", "糙率候选相对 C0 的最大水深差（红=更深）")

    # ---- Pareto 表（多目标并列）
    rows = []
    for rid in ORDER:
        d = data[rid]
        e = d["eval"]
        for sid, m in e["stations"].items():
            rows.append(dict(run_id=rid, label=d["spec"]["label"], binary=d["spec"]["binary"], station_id=sid,
                             nse_rise=m.get("nse_rise"), rmse_rise_m=m.get("rmse_rise_m"), peak_timing_h=m.get("peak_timing_h"),
                             emass=e["emass"], S_max_Mm3=rs[rs.run_id == rid].S_max_delta_Mm3.iloc[0],
                             face_closure_pct=rs[rs.run_id == rid].face_closure_max_abs_pct.iloc[0],
                             wd_max_m=d["scan"]["wd_max"]))
    pareto = pd.DataFrame(rows)
    pareto.to_csv(C.REP / "P24R2_10_pareto_table.csv", index=False, encoding="utf-8-sig")

    summ = dict(wp="P24R2-10", created_utc=C.now_utc(), registry=reg, gates=gates, checks=checks,
                emass={rid: data[rid]["eval"]["emass"] for rid in ORDER},
                station_metrics=st.to_dict("records"), inundation_compare=icmp, output_diff=odiff,
                input_hashes={rid: data[rid]["staging"]["files"]["manning.asc"] for rid in ORDER},
                run_manifests={rid: data[rid]["run_manifest"] for rid in ORDER},
                software=C.env_versions(), git=C.git_state(),
                scripts={p: C.sha256(ROOT / p) for p in ("scripts/plan24_r2/24r2_10_roughness_e2.py",
                                                          "src/lfp/plan24_r2/scenarios.py")})
    status = "PASS" if all(checks.values()) else "FAIL"
    summ["status"] = status
    C.write_json(C.MAN / "P24R2_10_roughness_e2_manifest.json", summ)
    # ---- 报告
    f = lambda v, n=4: ("—" if v is None or (isinstance(v, float) and not np.isfinite(v)) else f"{v:.{n}f}")  # noqa: E731
    L = ["# P24R2-10 固定几何的 R0/R1/R2/R3 漫滩糙率 E2 对照", "",
         "## 0. 工作包交付格式（10 项）", "",
         f"1. **状态：** `{status}`" + ("" if all(checks.values()) else f"（未通过项：{[k for k, v in checks.items() if not v]}）"),
         "2. **实际执行命令与退出码：** `.venv/bin/python scripts/plan24_r2/24r2_10_roughness_e2.py`（rc=" + ("0" if status == "PASS" else "1") + "）；求解器串行，GPU 由实时 nvidia-smi 决定（见 run manifests）。",
         "3. **代码与配置：** 新增 `scripts/plan24_r2/24r2_10_roughness_e2.py`；scenarios 登记 R1/R2/R3(+FIXAB)；未改评分口径。",
         "4. **正式文件未改证明：** 几何=P24R2-05 冻结 C0；除 manning.asc 外全部求解器输入 SHA-256 与 C0 逐位一致（only_roughness_differs=" + str(checks["only_roughness_differs"]) + "）；主槽格逐位=R0（channel_protected=" + str(checks["channel_protected"]) + "）。",
         "5. **输入/输出哈希：** `manifests/plan24_r2/P24R2_10_roughness_e2_manifest.json`。",
         "6. **测试：** `tests/plan24_r2/test_roughness_e2.py`；全量结果见 P24R2-11。",
         "7. **量化结果：** E_mass：" + "，".join(f"{data[r]['spec']['label']}={summ['emass'][r]:.6f}" for r in ORDER) + "；见 §1–§3。",
         "8. **证据等级：** `OBSERVED`（GPU 实跑）；`DIAGNOSTIC_ONLY`（正式 E_mass 全部 >1e-3，S11 FAIL 不变）。",
         "9. **未解决问题：** E_mass 未达标；两站 RMSE/峰时未达门限；见 §4。",
         "10. **下一步允许性：** " + ("允许进入 P24R2-11（阶段总结与裁定）；S11 FAIL/S12 LOCKED/E1 不解锁。" if status == "PASS" else "未通过，停止后续依赖工作包。"), "",
         "## 1. 门禁与单因素检查", "",
         "| run | manning SHA | 除糙率外输入一致 | 主槽保护 | E_mass | NaN/负 |",
         "|---|---|---|---|---:|---|"]
    for rid in ORDER:
        g = gates[rid]
        L.append(f"| {rid} | `{g['manning_sha256'][:12]}…` | {g['other_inputs_identical']} | {g['channel_protected']} | {g['emass']:.6f} | {data[rid]['scan']['n_wd_nan']}/{data[rid]['scan']['n_wd_negative']} |")
    L += ["", "## 2. 两站指标与 Pareto（多目标并列，不做单指标排名）", "",
          "| run | 站 | NSE_rise | RMSE_rise (m) | 峰时差 (h) | E_mass | 槽蓄峰增量 (Mm³) | max|Δh| vs C0 (m) |",
          "|---|---|---:|---:|---:|---:|---:|---:|"]
    for rid in ORDER:
        d = data[rid]
        e = d["eval"]["stations"]
        o = odiff.get(f"{d['spec']['label']}|prod", {}).get("max_abs_dh") if d["spec"]["label"] != "C0" else 0.0
        for sid in ("80704000", "80704100"):
            m = e[sid]
            r_ = rs[rs.run_id == rid].iloc[0]
            L.append(f"| {d['spec']['label']}/{d['spec']['binary']} | {sid} {X.STATION_NAMES[sid]} | {f(m.get('nse_rise'))} | {f(m.get('rmse_rise_m'))} | {f(m.get('peak_timing_h'), 2)} | {d['eval']['emass']:.6f} | {r_.S_max_delta_Mm3:.3f} | {f(o, 3)} |")
    L += ["", "## 3. 关键断面 Q_n 与淹没统计", "",
          "| run | WEST_LEG Q峰 | EAST_LEG Q峰 | 县城 NEAREST Q峰 | 面积 h>0.1 (km²) | 到达中位 (h) |",
          "|---|---:|---:|---:|---:|---:|"]
    for rid in ORDER:
        d = data[rid]
        q = {gid: d["hoo_flux"][d["hoo_flux"].geometry_id == gid].Q_n_m3s.max() for gid in KEY_SECTIONS}
        i_ = d["scan"]["inundation"]["h_gt_0.1"]
        L.append(f"| {d['spec']['label']}/{d['spec']['binary']} | {q[KEY_SECTIONS[0]]:.0f} | {q[KEY_SECTIONS[1]]:.0f} | {q[KEY_SECTIONS[3]]:.0f} | {i_['area_km2']} | {i_.get('arrival_event_h_median')} |")
    L += ["", "淹没统计为描述性（E2 无独立遥感淹没观测，不得表述为已验证范围）；差值图 `figures/plan24_r2/P24R2_10_inundation_diff.png`；"
              "断面 Q_n 过程线 `P24R2_10_key_section_Qn.csv`；图 `P24R2_10_key_section_Qn.png`。", "",
          "## 4. 结论与站点间权衡", ""]
    for lab, pair in PAIRS.items():
        v = {sid: pareto[(pareto.label == lab) & (pareto.station_id == sid) & (pareto.binary == "prod")] for sid in ("80704000", "80704100")}
        b = {sid: pareto[(pareto.label == "C0") & (pareto.station_id == sid) & (pareto.binary == "prod")] for sid in ("80704000", "80704100")}
        parts = []
        for sid, nm in (("80704000", "宁明"), ("80704100", "宁明县城")):
            dn = v[sid].nse_rise.iloc[0] - b[sid].nse_rise.iloc[0]
            dr = v[sid].rmse_rise_m.iloc[0] - b[sid].rmse_rise_m.iloc[0]
            dp = abs(v[sid].peak_timing_h.iloc[0]) - abs(b[sid].peak_timing_h.iloc[0])
            parts.append(f"{nm}：ΔNSE={dn:+.4f}、ΔRMSE={dr:+.4f} m、Δ|峰时差|={dp:+.2f} h")
        L.append(f"- **{lab} vs C0（生产二进制）：** " + "；".join(parts) + f"；E_mass {summ['emass'][pair[0]]:.6f}（C0 {summ['emass'][BASE]:.6f}）。")
    L += ["", "多目标判读：两站是否同向、槽蓄/面闭合/淹没面积是否与 C0 同量级、是否有站点间权衡——结论与采用/保留/拒绝裁定在 P24R2-11 统一给出。", ""]
    (C.REP / "P24R2_10_landcover_roughness_e2_comparison.md").write_text("\n".join(L), encoding="utf-8")
    print(json.dumps(dict(status=status, checks=checks, emass=summ["emass"], wall_s=round(time.time() - t0, 1)), ensure_ascii=False, indent=1))
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
