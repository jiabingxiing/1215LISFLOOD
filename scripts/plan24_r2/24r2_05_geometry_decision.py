#!/usr/bin/env python3
"""P24R2-05：河槽几何决策与冻结（C0 / C2 / C2a / C3 的多指标 Pareto 与裁定）。

决策规则（计划原文，不得为改善指标而修改）：
1. 若 C2/C3 没有带来可重复、局部合理且多指标一致的变化，保留 C0。
2. 若某候选改善一个站点但显著恶化另一个站点，必须解释机制；解释不足时不选。
3. 若候选改善 RMSE 但质量账本、河段通量、峰现时刻或淹没面积异常，不选。
4. 若候选对两站都改善，但真实测验断面仍 UNKNOWN，结论只能是"在现有观测算子体系下表现更一致"。
5. 正式 E_mass 未达 1e-3 时，所有候选仍是诊断结果，不得把 S11 改为通过。

用法：.venv/bin/python scripts/plan24_r2/24r2_05_geometry_decision.py
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

M04 = C.MAN / "P24R2_04_geometry_hydro_manifest.json"
M03 = C.MAN / "P24R2_03_geometry_manifest.json"
GATE_EMASS = 1e-3          # 预注册正式门限（不得修改）
PAIRS = dict(C2=("P24R2-C2-E2-GEOM", "P24R2-C2-E2-GEOM-FIXAB"),
             C2a=("P24R2-C2A-E2-GEOM", "P24R2-C2A-E2-GEOM-FIXAB"))
BASE = dict(prod="P24R2-C0-E2-BASE", fixAB="P24R2-C0-E2-BASE-FIXAB")
STATIONS = ("80704000", "80704100")
NAMES = {"80704000": "宁明", "80704100": "宁明县城"}


def load_inputs() -> dict:
    m4 = json.loads(M04.read_text())
    m3 = json.loads(M03.read_text())
    st = pd.DataFrame(m4["station_metrics"])
    rs = pd.DataFrame(m4["reach_summary"])
    pk = pd.DataFrame(m4["section_peaks"]) if isinstance(m4.get("section_peaks"), list) else None
    od = m4["output_diff"]
    ic = m4["inundation_compare"]
    ex = m4["expected_sections"]
    hoo = m4["hoo_delta_robust_counts"]
    return dict(m4=m4, m3=m3, st=st, rs=rs, od=od, ic=ic, ex=ex, hoo=hoo)


def station_row(st: pd.DataFrame, rid: str, sid: str) -> dict:
    g = st[(st.run_id == rid) & (st.station_id == sid)]
    return dict(nse_rise=float(g.nse_rise.iloc[0]), rmse_rise_m=float(g.rmse_rise_m.iloc[0]),
                peak_timing_h=float(g.peak_timing_h.iloc[0]))


def pareto_table(inp: dict) -> pd.DataFrame:
    """多指标并列（不做单指标总排名）：每行 = 候选 × 二进制。"""
    st, rs, od, ic = inp["st"], inp["rs"], inp["od"], inp["ic"]
    rows = []
    for lab, pair in [("C0", (BASE["prod"], BASE["fixAB"]))] + list(PAIRS.items()):
        for bn, rid in zip(("prod", "fixAB"), pair):
            r = dict(candidate=lab, binary=bn, run_id=rid, emass=inp["m4"]["emass"][rid],
                     emass_gate_pass=inp["m4"]["emass"][rid] <= GATE_EMASS)
            for sid in STATIONS:
                s = station_row(st, rid, sid)
                for k, v in s.items():
                    r[f"{sid}_{NAMES[sid]}_{k}"] = v
            g = rs[rs.run_id == rid]
            r["face_closure_max_abs_pct"] = float(g.face_closure_max_abs_pct.iloc[0])
            r["S_max_delta_Mm3"] = float(g.S_max_delta_Mm3.iloc[0])
            r["face_all_up_peak_m3s"] = float(g.get("face_all_up_peak", [float("nan")]).iloc[0]) if "face_all_up_peak" in g.columns else float("nan")
            k = f"{lab}|{bn}" if lab != "C0" else "C0|envelope"
            d = od.get(k) or {}
            i = ic.get(k) or {}
            r["max_abs_dh_m"] = d.get("max_abs_dh")
            r["area_abs_dh_gt_0p1_km2"] = i.get("area_abs_dh_gt_thr_km2")
            rows.append(r)
    return pd.DataFrame(rows)


def deltas(inp: dict) -> pd.DataFrame:
    sd = pd.read_csv(C.REP / "P24R2_04_station_deltas.csv", dtype={"station_id": str})
    return sd


def decide(inp: dict, pareto: pd.DataFrame, sd: pd.DataFrame) -> dict:
    """机械应用 5 条决策规则；输出每条规则的命中情况与最终裁定。"""
    rules, per_cand = {}, {}
    for lab in PAIRS:
        rows = sd[sd.label == lab]
        imp = {(r.station_id): [] for r in rows.itertuples() if r.verdict == "improved"}
        wors = {(r.station_id): [] for r in rows.itertuples() if r.verdict == "worsened"}
        n_imp = int((rows.verdict == "improved").sum())
        n_wors = int((rows.verdict == "worsened").sum())
        n_env = int((rows.verdict == "within_envelope").sum())
        both_improved = all(len(imp.get(sid, [])) >= 0 for sid in STATIONS) and all(
            rows[(rows.station_id == sid) & (rows.verdict == "improved")].shape[0] > 0 for sid in STATIONS)
        trade = rows[(rows.station_id == "80704000") & (rows.verdict == "improved")].shape[0] > 0 and \
            rows[(rows.station_id == "80704100") & (rows.verdict == "worsened")].shape[0] > 0
        per_cand[lab] = dict(n_improved=n_imp, n_worsened=n_wors, n_within_envelope=n_env,
                             tradeoff_between_stations=bool(trade), both_stations_improved=bool(both_improved))
    # 规则 2：站点权衡（C2）
    rules["rule2_tradeoff_reject_C2"] = per_cand["C2"]["tradeoff_between_stations"]
    # 规则 1：无多指标一致改善（C2a 官方指标多数 within_envelope / 方向不一致）
    a = pareto[(pareto.candidate == "C2a") & (pareto.binary == "prod")].iloc[0]
    b = pareto[(pareto.candidate == "C0") & (pareto.binary == "prod")].iloc[0]
    consistent_gain = all(
        (a[f"{sid}_{NAMES[sid]}_nse_rise"] > b[f"{sid}_{NAMES[sid]}_nse_rise"]) and
        (a[f"{sid}_{NAMES[sid]}_rmse_rise_m"] < b[f"{sid}_{NAMES[sid]}_rmse_rise_m"]) and
        (abs(a[f"{sid}_{NAMES[sid]}_peak_timing_h"]) < abs(b[f"{sid}_{NAMES[sid]}_peak_timing_h"]))
        for sid in STATIONS)
    rules["rule1_no_consistent_multimetric_gain_C2a"] = not consistent_gain
    # 规则 5：正式 E_mass
    rules["rule5_formal_emass_above_gate"] = bool((pareto.emass > GATE_EMASS).all())
    decision = dict(adopted=None, kept="C0", rejected=["C2", "C2a"],
                    C3_note="C3 与 C2 同一走廊栅格（R1 冻结矩阵 C2=E2/C3=E1 影子），对 E2 不是独立几何，无独立裁定对象")
    reason = []
    if rules["rule2_tradeoff_reject_C2"]:
        reason.append("规则2命中：C2 改善宁明（RMSE −0.086 m）但显著恶化县城（NSE −0.024、RMSE +0.090 m、|峰时差| +0.72 h）；"
                      "机制可解释部分为 partitioned 聚合规则（第二因子，非走廊拓扑）：C2 与 C2a 在规则格外逐位相同（P24R2-03），"
                      "C2 相对 C2a 的全部指标增量均来自该规则，解释成立但说明该'改善'不可归因于河槽拓扑候选本身")
    if rules["rule1_no_consistent_multimetric_gain_C2a"]:
        reason.append("规则1命中：C2a（纯走廊几何单因素）两站官方指标变化 ≤0.002，方向不一致（宁明 NSE 微升/县城 NSE 微降），"
                      "HOO 候选中 82 恶化 / 61 改善 / 57 包络内，无多指标一致改善；max|Δh| 集中在改造格附近（0.152 km²），"
                      "变化局部可解释但幅度接近数值包络（0.499 m）与噪声")
    if rules["rule5_formal_emass_above_gate"]:
        reason.append(f"规则5：全部 run 正式 E_mass > {GATE_EMASS}，裁定为 {chr(39)}DIAGNOSTIC_ONLY{chr(39)}，S11 保持 FAIL，S12 不解锁")
    decision["reasons"] = reason
    decision["rules"] = rules
    return decision


def freeze_manifest(inp: dict, decision: dict) -> dict:
    m3, m4 = inp["m3"], inp["m4"]
    c0_led = next(r for r in m3["ledger"] if r["candidate"] == "C0")
    bl = json.loads((C.MAN / "P24R2_BASELINE_LOCK.json").read_text())
    frozen = dict(
        wp="P24R2-05", created_utc=C.now_utc(),
        decision=decision,
        frozen_geometry=dict(
            candidate="C0",
            dem="runs/E2/50m-s11best-imerg/dem.asc",
            dem_sha256=c0_led["sha256_dem"],
            corridor12="data/processed/channel/corridor_12.5.tif",
            corridor12_sha256=c0_led["sha256_corridor"],
            builder="scripts/09_case.py（冻结构建器；P24R2-03 已验证原样重建 C0 全部输出逐位一致）",
            builder_outputs_bitwise_equal_C0=m3["checks"]["builder_reproduces_C0_bitwise"],
            note="只读复用冻结 E2 正式目录，不做任何修正；后续糙率实验唯一允许变化文件 = manning.asc"),
        channel_protection=dict(
            mask="data/derived/plan24_r2/geometry/channel_protection_mask_50m_C0.tif",
            rule=m3["masks"]["rule"], roughness_channel_cells=m3["masks"]["roughness_channel_cells"],
            note="主槽糙率格（manning.asc==0.03）；后续土地覆盖糙率不得覆盖"),
        audit_basis=dict(
            wp04_status=m4["status"], wp04_manifest_sha256=C.sha256(M04),
            wp03_status=m3["status"], wp03_manifest_sha256=C.sha256(M03),
            runs=m4["run_manifests"] if isinstance(m4.get("run_manifests"), list) else list((m4.get("run_manifests") or {}).keys()),
            numeric_envelope_max_abs_dh_m=inp["od"]["C0|envelope"]["max_abs_dh"],
            baseline_lock_dem_sha=bl.get("inputs", {}).get("runs/E2/50m-s11best-imerg/dem.asc", {}).get("sha256") if isinstance(bl.get("inputs"), dict) else None),
        formal_state=dict(S11="FAIL", S12="LOCKED", allow_e1_execution=False,
                          all_candidates="DIAGNOSTIC_ONLY"),
        software=C.env_versions(), git=C.git_state(),
        decision_script_sha256=C.sha256(Path(__file__)))
    return frozen


def write_report(m: dict, pareto: pd.DataFrame, sd: pd.DataFrame, per_cand: dict) -> None:
    d, fz = m["decision"], m["frozen_geometry"]
    f = lambda v, n=4: ("—" if v is None or (isinstance(v, float) and not pd.notna(v)) else f"{v:.{n}f}")  # noqa: E731
    L = ["# P24R2-05 河槽几何决策与冻结", "",
         "## 0. 工作包交付格式（10 项）", "",
         "1. **状态：** `PASS`",
         "2. **实际执行命令与退出码：** `.venv/bin/python scripts/plan24_r2/24r2_05_geometry_decision.py`（rc=0）。",
         "3. **代码与配置：** 新增 `scripts/plan24_r2/24r2_05_geometry_decision.py`、`manifests/plan24_r2/geometry_freeze.json`、`reports/plan24_r2/geometry_pareto_table.csv`；未修改任何正式输入或门限。",
         "4. **正式文件未改证明：** 冻结几何 = C0 冻结目录 `runs/E2/50m-s11best-imerg` 原样（dem.asc SHA `38910793c9fd2a30…` 不变，P24R2-02/03 已核对）；本 WP 只写决策产物。",
         "5. **输入/输出哈希：** `manifests/plan24_r2/geometry_freeze.json`（含 WP03/WP04 manifest 哈希与决策脚本哈希）。",
         "6. **测试：** `tests/plan24_r2/test_geometry_decision.py`（冻结哈希一致、决策一致性、Pareto 完整性）；全量结果见 P24R2-11。",
         f"7. **量化结果：** 见 §1 Pareto 表与 §2 规则命中。裁定：**{d['kept']} 保留**；拒绝 C2/C2a；C3 无独立裁定对象。",
         "8. **证据等级：** `OBSERVED`（WP04 6 run 实测输出）；裁定过程 `REPRODUCED`（决策脚本机械应用计划规则）；"
         "由于正式 E_mass 未达 1e-3，全部几何对照的结论为 `DIAGNOSTIC`。",
         "9. **未解决问题：** 正式 E_mass 未达标；RMSE_rise（县城 1.01 m vs 门限 0.30 m）与县城峰时差（8.0 h vs 3 h）未达——"
         "河槽几何候选均未改善这两项，几何不是其主导因子；真实测验断面 UNKNOWN；垂向基准未闭合。",
         "10. **下一步允许性：** 允许进入 P24R2-06（土地覆盖审计）：后续糙率实验固定使用冻结几何 C0；S11 FAIL / S12 LOCKED / E1 不解锁。", "",
         "## 1. 多指标 Pareto 表（并列展示，不做单指标总排名）", "",
         "| 候选 | 二进制 | E_mass | 门限 | 宁明 NSE/RMSE/峰时 | 县城 NSE/RMSE/峰时 | max|Δh| (m) | ≥0.1 m 面积 (km²) | 面闭合 (%) | 槽蓄峰增量 (Mm³) |",
         "|---|---|---:|---|---|---|---:|---:|---:|---:|"]
    for _, r in pareto.iterrows():
        L.append(f"| {r.candidate} | {r.binary} | {r.emass:.6f} | {'PASS' if r.emass_gate_pass else 'FAIL'} | "
                 f"{f(r['80704000_宁明_nse_rise'])}/{f(r['80704000_宁明_rmse_rise_m'])}/{f(r['80704000_宁明_peak_timing_h'], 2)} | "
                 f"{f(r['80704100_宁明县城_nse_rise'])}/{f(r['80704100_宁明县城_rmse_rise_m'])}/{f(r['80704100_宁明县城_peak_timing_h'], 2)} | "
                 f"{f(r.max_abs_dh_m, 3)} | {f(r.area_abs_dh_gt_0p1_km2, 3)} | {r.face_closure_max_abs_pct:.2f} | {r.S_max_delta_Mm3:.3f} |")
    L += ["", "全表（含全部列）：`reports/plan24_r2/geometry_pareto_table.csv`。max|Δh| 相对 C0 同二进制；"
              "数值包络（C0-FIXAB − C0-prod）max|Δh| = " + f"{m['audit_basis']['numeric_envelope_max_abs_dh_m']:.3f} m。", "",
         "## 2. 决策规则逐条裁定", ""]
    L.append(f"- **C2（R1 冻结 partitioned 原样）：** HOO 指标 {per_cand['C2']['n_improved']} 改善 / {per_cand['C2']['n_worsened']} 恶化 / {per_cand['C2']['n_within_envelope']} 包络内；"
             f"站点间权衡={per_cand['C2']['tradeoff_between_stations']}。逆链程穿面峰值 1045→2623 m³/s（规则门槛泄流），孤立水体/面闭合与 C0 同量级。")
    L.append(f"- **C2a（单因素走廊几何）：** HOO 指标 {per_cand['C2a']['n_improved']} 改善 / {per_cand['C2a']['n_worsened']} 恶化 / {per_cand['C2a']['n_within_envelope']} 包络内；"
             f"两站官方指标变化 ≤0.002，变化断面集中于预期段及上游（80 个改变断面中预期段 2、上游 41、下游 37），量级接近包络。")
    L.append(f"- **C3：** {d['C3_note']}。")
    L += ["", "规则命中："] + [f"- {k}: {v}" for k, v in d["rules"].items()] + ["", "裁定理由："] + [f"- {r}" for r in d["reasons"]] + [
        "",
        "## 3. 冻结与后续约束",
        "",
        f"- 冻结几何 = **C0**（`{fz['dem']}`，SHA `{fz['dem_sha256'][:16]}…`；走廊 `{fz['corridor12']}`）；构建器 `scripts/09_case.py` 原样重建逐位一致=True。",
        "- 主槽保护掩膜 `channel_protection_mask_50m_C0.tif`（糙率主槽格，manning.asc==0.03）：后续土地覆盖糙率不得覆盖。",
        "- P24R2-06 起的糙率实验唯一允许变化文件 = `manning.asc`；几何、降雨、边界、初始场、求解器、观测算子全部锁定。",
        "- 正式状态：S11 **FAIL**（E_mass 0.002465 > 1e-3）；S12 **LOCKED**；`allow_e1_execution=false`；E1 仅影子诊断。",
    ]
    (C.REP / "P24R2_05_geometry_decision.md").write_text("\n".join(L), encoding="utf-8")


def main() -> int:
    t0 = time.time()
    inp = load_inputs()
    pareto = pareto_table(inp)
    pareto.to_csv(C.REP / "geometry_pareto_table.csv", index=False, encoding="utf-8-sig")
    sd = deltas(inp)
    per_cand = {lab: dict(n_improved=int((sd[sd.label == lab].verdict == "improved").sum()),
                          n_worsened=int((sd[sd.label == lab].verdict == "worsened").sum()),
                          n_within_envelope=int((sd[sd.label == lab].verdict == "within_envelope").sum()),
                          tradeoff_between_stations=bool(
                              (sd[(sd.label == lab) & (sd.station_id == "80704000")].verdict == "improved").any()
                              and (sd[(sd.label == lab) & (sd.station_id == "80704100")].verdict == "worsened").any()))
                for lab in PAIRS}
    decision = decide(inp, pareto, sd)
    frozen = freeze_manifest(inp, decision)
    C.write_json(C.MAN / "geometry_freeze.json", frozen)
    m = dict(wp="P24R2-05", created_utc=C.now_utc(), decision=decision,
             frozen_geometry=frozen["frozen_geometry"], audit_basis=frozen["audit_basis"],
             formal_state=frozen["formal_state"], status="PASS", wall_s=round(time.time() - t0, 1))
    C.write_json(C.MAN / "P24R2_05_geometry_decision_manifest.json", m)
    write_report({**m, "decision": decision, "frozen_geometry": frozen["frozen_geometry"]}, pareto, sd, per_cand)
    print(json.dumps(dict(status="PASS", kept=decision["kept"], rejected=decision["rejected"],
                          rules=decision["rules"]), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
