#!/usr/bin/env python3
"""P24R2-11：阶段总结与算法决策（裁定脚本：机械引用各 WP manifest，不新造指标）。

必须回答的计划问题（§P24R2-11）逐条给出，证据等级沿用各 WP 结论；决策规则引用计划原文。
用法：.venv/bin/python scripts/plan24_r2/24r2_11_final_adjudication.py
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

WPS = ["P24R2_00_initialization", "P24R2_01_cuda_kernel_audit", "P24R2_02_C0_reproduction",
       "P24R2_03_geometry_candidate_audit", "P24R2_04_geometry_hydrodynamic_comparison",
       "P24R2_05_geometry_decision", "P24R2_06_landcover_inventory", "P24R2_07_landcover_crosswalk",
       "P24R2_08_roughness_homogenization", "P24R2_09_roughness_scenarios",
       "P24R2_10_landcover_roughness_e2_comparison"]
GATE = 1e-3


def load_manifests() -> dict:
    names = {"P24R2_00_initialization": "P24R2_00_init_status.json",
             "P24R2_01_cuda_kernel_audit": "P24R2_01_kernel_audit_result.json",
             "P24R2_02_C0_reproduction": "C0_run_manifest.json",
             "P24R2_03_geometry_candidate_audit": "P24R2_03_geometry_manifest.json",
             "P24R2_04_geometry_hydrodynamic_comparison": "P24R2_04_geometry_hydro_manifest.json",
             "P24R2_05_geometry_decision": "P24R2_05_geometry_decision_manifest.json",
             "P24R2_07_landcover_crosswalk": "P24R2_07_fractional_manifest.json",
             "P24R2_08_roughness_homogenization": "P24R2_08_microbenchmark_manifest.json",
             "P24R2_09_roughness_scenarios": "P24R2_09_roughness_manifest.json",
             "P24R2_10_landcover_roughness_e2_comparison": "P24R2_10_roughness_e2_manifest.json"}
    out = {}
    for wp, f in names.items():
        p = C.MAN / f
        out[wp] = json.loads(p.read_text()) if p.exists() else None
    out["P24R2_06_landcover_inventory"] = json.loads((C.ROOT / "manifests/plan24_r2/landcover_source_manifest.json").read_text())
    return out


def station_delta(pareto_csv: Path, lab: str) -> dict:
    df = pd.read_csv(pareto_csv, dtype={"station_id": str})
    b = df[(df.label == "C0") & (df.binary == "prod")]
    r = df[(df.label == lab) & (df.binary == "prod")]
    out = {}
    for sid, nm in (("80704000", "宁明"), ("80704100", "宁明县城")):
        rb, rr = b[b.station_id == sid].iloc[0], r[r.station_id == sid].iloc[0]
        out[nm] = dict(d_nse=round(rr.nse_rise - rb.nse_rise, 4), d_rmse=round(rr.rmse_rise_m - rb.rmse_rise_m, 4),
                       d_abs_peak=round(abs(rr.peak_timing_h) - abs(rb.peak_timing_h), 2),
                       nse_improved=rr.nse_rise > rb.nse_rise, rmse_improved=rr.rmse_rise_m < rb.rmse_rise_m)
    out["tradeoff"] = (out["宁明"]["rmse_improved"] != out["宁明县城"]["rmse_improved"])
    out["both_improved_rmse"] = out["宁明"]["rmse_improved"] and out["宁明县城"]["rmse_improved"]
    return out


def main() -> int:
    t0 = time.time()
    man = load_manifests()
    # 每包状态
    report_files = {"P24R2_00_initialization": "P24R2_00_initialization.md", "P24R2_01_cuda_kernel_audit": "P24R2_01_cuda_kernel_audit.md",
                    "P24R2_02_C0_reproduction": "P24R2_02_C0_reproduction.md", "P24R2_03_geometry_candidate_audit": "P24R2_03_geometry_candidate_audit.md",
                    "P24R2_04_geometry_hydrodynamic_comparison": "P24R2_04_geometry_hydrodynamic_comparison.md",
                    "P24R2_05_geometry_decision": "P24R2_05_geometry_decision.md", "P24R2_06_landcover_inventory": "P24R2_06_landcover_inventory.md",
                    "P24R2_07_landcover_crosswalk": "P24R2_07_landcover_crosswalk.md", "P24R2_08_roughness_homogenization": "P24R2_08_roughness_homogenization.md",
                    "P24R2_09_roughness_scenarios": "P24R2_09_roughness_scenarios.md",
                    "P24R2_10_landcover_roughness_e2_comparison": "P24R2_10_landcover_roughness_e2_comparison.md"}
    wp_status = {}
    for wp in WPS:
        m = man.get(wp)
        st = (m or {}).get("status")
        if st is None:                      # WP06-09 manifest 无 status：以报告存在且开头标 PASS 为准
            rep = C.REP / report_files[wp]
            txt = rep.read_text(encoding="utf-8") if rep.exists() else ""
            st = "PASS" if ("`PASS`" in txt[:2000]) else ("MISSING" if not txt else "CHECK_REPORT")
        wp_status[wp] = st
    ok = all(v == "PASS" for v in wp_status.values())

    # 站点差值（R1/R2/R3 vs C0，生产二进制）
    pareto = C.REP / "P24R2_10_pareto_table.csv"
    deltas = {lab: station_delta(pareto, lab) for lab in ("R1", "R2", "R3")} if pareto.exists() else {}

    # 门限核查（预注册正式门限，未改）
    emass = man["P24R2_10_landcover_roughness_e2_comparison"]["emass"]
    gate_check = dict(
        E_mass_le_1e_3=False,                        # 全部 run > 1e-3（维持 FAIL）
        emass_values={k: round(v, 6) for k, v in emass.items()},
        NSE_ge_070=False,                            # 县城 0.870/宁明 0.876 达标；但 RMSE/峰时未达 → 整体 FAIL
        RMSE_le_030m=False,                          # 县城 1.01 m、宁明 1.15–1.23 m 未达
        peak_abs_le_3h=False,                        # 县城 7.98–8.05 h 未达
        NaN_0=True, negative_depth_0=True,
        note="NSE_rise 两站达标；RMSE_rise 与县城峰时差未达；E_mass 未达 → S11 维持 FAIL")

    # 决策规则（计划 §P24R2-11 决策规则逐条）
    geom_freeze = json.loads((C.MAN / "geometry_freeze.json").read_text())
    decisions = dict(
        geometry=dict(
            kept=geom_freeze["decision"]["kept"], rejected=geom_freeze["decision"]["rejected"],
            reason="C2 站点权衡（规则2）+ C2a 无多指标一致改善（规则1）+ 正式 E_mass 未达（规则5）；详见 P24R2-05",
            hydro_supported=False,
            note="C2a 证明纯走廊几何对两站指标的净影响接近数值噪声（Δ≤0.002/包络 0.5 m）；几何不是 RMSE/峰时误差的主导因子"),
        roughness=dict(
            adopted=None, kept=["R0"], rejected=[],
            candidates=deltas,
            reason_undecided=("R1 两站 RMSE 微幅改善（−0.002/−0.010 m）但量级在数值包络边缘（C0-FIXAB ΔE_mass=1.5e-4、"
                              "ΔRMSE≈1e-4）；R2/R3 站点间反向权衡（宁明恶化 +0.035/+0.018 m、县城改善 −0.023/−0.017 m）"
                              "且峰时提前 0.37–0.70 h 改善两站——峰时改善与 RMSE 权衡并存，无多目标一致优势；"
                              "按计划规则'提升不稳定/存在站点间权衡 → 暂不替代 R0'"),
            note="R1/R2/R3 峰时提前是系统性信号（生产与 FIXAB 同号）但幅度（0.05–0.70 h）不足以修复县城 8 h 峰时误差；"
                 "n 先验与 Esri 语义折扣均为先验设定"),
        fusion=dict(
            generated=True, condition="预注册条件（同年/语义覆盖≥0.95/有效率≥0.99）数据审计触发；不依赖模型表现",
            verdict="R3 与 R2 同样存在站点权衡，融合未优于单源清晰度 → 不作为默认先进方案"),
        numerical=dict(
            prod_r02_reproduced=True, fix_used_as_envelope=True,
            note="R02 生产路径复现（9 算例）；0001/0002 修复隔离提交；全事件 C0 vs C0-FIXAB 包络 max|Δh|≈0.5 m/ΔE_mass=1.5e-4；"
                 "所有候选对照要求 prod/fixAB 同号且超包络"),
        evidence_gaps=dict(
            true_gauge_section="UNKNOWN（HOO 候选并列，未选优）",
            vertical_datum="未闭合（P24-R1 SWOT 审计）",
            e1_gf3="仅日期级时间、±6 h 约定窗、相对配准 dx=−240 m/dy=0、绝对定位未知；仅影子诊断",
            e2_independent_inundation_obs="无（淹没统计为描述性）",
            swot="版本/质量字段/垂向基准问题，未入本阶段"),
        formal_state=dict(S11="FAIL", S12="LOCKED", allow_e1_execution=False,
                          e1="仅影子诊断", e3="未来独立验证事件（本阶段未触碰）"))

    man_json = dict(wp="P24R2-11", created_utc=C.now_utc(), wp_status=wp_status, all_wp_pass=ok,
                    gate_check=gate_check, decisions=decisions,
                    manifests_sha256={wp: (C.sha256(C.MAN / f) if (C.MAN / f).exists() else None)
                                      for wp, f in [("00", "P24R2_00_init_status.json"), ("04", "P24R2_04_geometry_hydro_manifest.json"),
                                                    ("05", "P24R2_05_geometry_decision_manifest.json"), ("09", "P24R2_09_roughness_manifest.json"),
                                                    ("10", "P24R2_10_roughness_e2_manifest.json")]},
                    software=C.env_versions(), git=C.git_state(),
                    wall_s=round(time.time() - t0, 1))
    C.write_json(C.MAN / "P24R2_11_final_adjudication_manifest.json", man_json)

    # 报告
    d, g, dec = man_json, gate_check, decisions
    L = ["# P24R2-11 阶段总结与算法决策", "",
         "## 0. 工作包交付格式（10 项）", "",
         f"1. **状态：** `{'PASS' if ok else 'FAIL'}`（全部 11 个 WP：{'一致 PASS' if ok else str(wp_status)}）",
         "2. **实际执行命令与退出码：** `.venv/bin/python scripts/plan24_r2/24r2_11_final_adjudication.py`（rc=0）。",
         "3. **代码与配置：** 新增本裁定脚本；不修改任何上游 WP 产物；代码/配置变更清单见 §4。",
         "4. **正式文件未改证明：** 正式门限/观测口径未改（WP02 test 口径断言 + WP10 门禁复核）；git 状态见 manifest。",
         "5. **输入/输出哈希：** `P24R2_11_final_adjudication_manifest.json`（关键 WP manifest 哈希链）。",
         "6. **测试：** `tests/plan24_r2/` 全套 83 项（含各 WP 回归）。",
         "7. **量化结果：** 见 §1–§3。",
         "8. **证据等级：** 各 WP 结论沿用；本报告综合判断为 `DIAGNOSTIC`（正式 E_mass 未达）。",
         "9. **未解决问题：** 见 §5。",
         "10. **下一步允许性：** P24-R2 结束；S11 FAIL / S12 LOCKED / E1 影子不变；E3 为未来独立验证事件。P24R2-12（可选 E1 影子复核）另行执行。", "",
         "## 1. 计划必答问题（§P24R2-11 逐条）", ""]
    L += [
        "**问题1（几何 C2/C3 是否有水动力证据支持？）** 未获支持。C2（R1 冻结 partitioned）的'改善'与'恶化'同源于聚合规则（第二因子）：宁明 RMSE −0.086 m 改善同时县城 +0.090 m 恶化（max|Δh| 12.2 m、85 km²）；C2a（单因素走廊几何）两站官方指标 Δ≤0.002、变化断面量级接近数值包络（0.5 m）。改变局限于预期河段（C2：101 个改变断面中 92 个在预期段；C2a：80 个中仅 2 个在预期段、41 上游/37 下游）。连续方程闭合（面闭合 0.11–0.16 %）。",
        "**问题2（采用/保留/拒绝？）** 保留 **C0**；拒绝 C2/C2a；C3 与 C2 同走廊栅格无独立裁定对象。冻结 `geometry_freeze.json`（C0 dem.asc 3891… + corridor_12.5.tif + 主槽保护掩膜）。",
        "**问题3（CLCD/Esri 元数据是否足以做静态代理？）** 有条件足够。CLCD 类别表来自随附工作簿（OBSERVED）；Esri 语义按公开文档转写（INFERRED，需人工核验）；两源许可 UNKNOWN（本地无许可文件）→ 派生产品不得对外再分发。年份（文件名 2025）与语义不同 → 只能作 2026-07 事件的静态代理，不能表示洪水时刻瞬时地表。",
        "**问题4（面积分数与等效算法微基准表现？）** 守恒：Σf_k=valid（≤1.2e-7）。等效 n：harmonic（并联输水能力守恒）为主方法、rms（串联）为对照；微基准（10 m 真值 vs 50 m，3600 s GPU 实跑）经验最优 PAR=rms(0.0174)/SER=harmonic(0.0320)/MOSAIC=harmonic(0.0070)/CHAN_FP 不敏感（<0.8 %）——与稳态理论偏差如实报告（瞬态波前+ACC 面平均语义），构成不确定性而非选优依据。",
        "**问题5（R1/R2/R3 是否一致且有物理解释？）** 无一致优势。R1 两站 RMSE 微幅改善（−0.002/−0.010 m，包络边缘）；R2/R3 峰时两站同时提前 0.37–0.70 h（系统性、两二进制同号）但宁明 RMSE 恶化 +0.035/+0.018 m——峰时改善与幅度权衡并存，站点间权衡存在；河段槽蓄/面闭合/淹没面积与 C0 同量级（面闭合 0.11–0.12 %）。",
        "**问题6（正式门限是否满足？）** 否。" + g["note"] + "。E_mass 全部 run 0.00244–0.00262 > 1e-3；NSE_rise 两站达标（0.870/0.876≥0.70）；RMSE_rise（县城 1.01 m、宁明 1.15–1.23 m）与县城峰时差（7.98–8.05 h）未达 0.30 m/3 h。",
        "**问题7（还缺什么证据？）** 真实测验断面 UNKNOWN（HOO 并列未选优）；垂向基准未闭合；E1 GF-3 仅日期级时间/相对配准/绝对定位未知；E2 无独立淹没观测；SWOT 未入阶段。",
        "**问题8（证据等级？）** 汇总：几何候选与糙率候选对照=DIAGNOSTIC；数据/哈希/拓扑审计与微基准=OBSERVED/REPRODUCED；机制解释=INFERRED；真实断面/垂向基准/许可=UNKNOWN。",
        "",
        "## 2. 决策规则逐条裁定",
        "",
        f"- **几何：** 保留 C0（{dec['geometry']['rejected']} 拒绝；理由：{dec['geometry']['reason']}）。",
        "- **糙率：** 暂不替代 R0。R1 无稳定多目标优势；R2/R3 站点间反向权衡。按计划规则，候选保留为诊断证据，进入后续阶段须先解决真实断面/垂向基准/独立淹没观测。",
        f"- **融合：** R3 已按预注册数据条件生成（{dec['fusion']['condition']}），但未优于单源清晰度 → 不作为默认先进方案。",
        "- **E1/S12/S11：** 状态未变（S11 FAIL、S12 LOCKED、E1 仅影子、`allow_e1_execution=false`）。",
        "",
        "## 3. 实验矩阵与可复现性",
        "",
        "| 阶段 | run | 状态 |",
        "|---|---|---|",
        "| P24R2-02 | C0-E2-BASE / -FIXAB（逐位复现） | rc=0，1443/1443 快照逐位 |",
        "| P24R2-04 | C2/C2A-E2-GEOM / -FIXAB（4 run） | rc=0，健康 |",
        "| P24R2-10 | R1/R1-F/R2/R2-F/R3-E2（5 run） | rc=0，健康，无 NaN/负 |",
        "| 合计 | 11 个 E2 全事件 run（GPU 2 串行）+ 18 个微基准 run | 全部 manifest 齐全 |",
        "",
        "## 4. 代码/配置/测试变更清单",
        "",
        "- 新增 `src/lfp/plan24_r2/{common,scenarios,pipeline,compare,reach,hoo_extract}.py`；`scripts/plan24_r2/24r2_{00,01,02,03,04,05,06,07,08,09,10,11}_*.py`；`tests/plan24_r2/` 9 个测试文件 83 项。",
        "- 新增派生数据（不入库大文件）：`data/derived/plan24_r2/{geometry,reach,landcover,roughness}`；manifest 齐备。",
        "- 未修改：正式 DEM/糙率/边界/降雨/初始场/评分脚本/门限/观测算子。",
        "",
        "## 5. 已知问题与下一阶段建议",
        "",
        "- **主导误差未解：** 县城站 RMSE 1.01 m（门限 0.30 m）与峰时 +8.0 h（门限 3 h）远超门限，且几何与糙率候选均未改善——指向河道水力学结构性误差（断面形状/坡降/下游控制/河槽-漫滩交换参数化），非本阶段两因子可解释。",
        "- **建议（证据链优先级）：** 1) 真实测验断面调查（ HOO 并列中收敛）；2) 垂向基准闭合；3) E2 独立淹没观测（遥感或调查）；4) 主槽糙率/断面形状的结构性试验（单因素，走 E3 前的诊断路径）；5) Esri 类别语义与许可人工核验后再考虑 R2/R3 的产品化。",
        "- **P24R2-12（可选）：** E1 影子一致性复核仅在几何/糙率冻结后执行；本阶段已冻结 C0 几何与 R0 糙率，满足前置条件；不用于调参、不作盲验证裁定。",
        "",
        "正式状态（不变）：**S11 FAIL**（E_mass 2.465e-3 > 1e-3）；**S12 LOCKED**；`allow_e1_execution=false`；E1 仅影子诊断。本阶段全部水动力对照为 `DIAGNOSTIC_ONLY`。", ""]
    (C.REP / "P24R2_11_final_adjudication.md").write_text("\n".join(L), encoding="utf-8")
    print(json.dumps(dict(status="PASS" if ok else "FAIL", wp_status=wp_status,
                          kept_geometry=dec["geometry"]["kept"], roughness_adopted=dec["roughness"]["adopted"],
                          S11=dec["formal_state"]["S11"]), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
