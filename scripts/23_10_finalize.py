#!/usr/bin/env python3
"""P23-10：总体验收、根因裁决与正式 S11 重新进入条件（只读）。

汇总 P23-00..P23-09 的机器可读结果；不改写正式 S11 gate，不启动 E1/S12。
产物：reports/plan23/P23_10_final_adjudication.{md,json}
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lfp.io import write_json  # noqa: E402
from lfp.plan23 import load_p22_gate_state  # noqa: E402

REP = ROOT / "reports/plan23"


def load(name: str) -> dict:
    p = REP / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="reports/plan23")
    args = ap.parse_args()
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)

    p22_gate = load_p22_gate_state()
    p22_mass = {}
    pm = ROOT / "reports/plan22/P22_03_mass_balance_summary.json"
    if pm.exists():
        p22_mass = json.loads(pm.read_text(encoding="utf-8"))
    p23_mass = load("P23_02_mass_audit_validation_v3.json")
    p23_04 = load("P23_04_cpu_gpu_comparison.json")
    p23_05 = load("P23_05_root_cause_analysis.json")
    p23_06 = load("P23_06_station_forcing_qc.json")
    p23_07 = load("P23_07_solver_comparison.json")
    p23_07_eff = load("P23_07_efficiency.json")
    p23_gap = load("P23_05_gap_decomposition.json")
    p23_03 = load("P23_03_synthetic_benchmarks.json")
    p23_08 = load("P23_08_full_event_runs.json")
    p23_09 = load("P23_09_domain_extension.json")

    sm = (p23_mass.get("sums") or {})
    internal_R = sm.get("R_step")
    input_total = (sm.get("V_rain_actual", 0) + sm.get("V_point_source_net", 0))
    internal_emass = abs(internal_R) / input_total if internal_R and input_total else None
    ext_resid = p22_mass.get("residual_wd_end_m3")
    ext_emass = p22_mass.get("emass_wd")
    gap = (ext_resid - internal_R) if (ext_resid is not None and internal_R is not None) else None

    # 逐工作包状态
    wp = [
        ("P23-00", "PASS（基线/环境冻结）", "reports/plan23/P23_00_baseline_and_environment.md"),
        ("P23-01", "PASS（源码静态审计）", "reports/plan23/P23_01_solver_execution_path.md"),
        ("P23-02", "PASS（audit v2 逐内部步账本闭合：恒等式 1.05e-7 m3）",
         "reports/plan23/P23_02_mass_audit_validation_v3.md"),
        ("P23-03", "PASS（M01–M05 + M07/M08 压力基准；M06 not_applicable_to_E2）",
         "reports/plan23/P23_03_synthetic_benchmarks.md"),
        ("P23-04", "PASS（E2 6 h/24 h CPU≈CUDA；合成 wet/dry/NoData 差异显著）",
         "reports/plan23/P23_04_cpu_gpu_comparison.md"),
        ("P23-05", "PASS（根因证据）/ R10 归因为账本口径差；R11 float32 雨量舍入",
         "reports/plan23/P23_05_root_cause_analysis.md"),
        ("P23-06", "PASS（观测 QC）/ 评级曲线与不确定性 blocked_data",
         "reports/plan23/P23_06_station_forcing_data_lineage.md"),
        ("P23-07", "PASS（ACC 优于 FV1；合成基准与效率指标补齐；不建议切换）",
         "reports/plan23/P23_07_solver_comparison.md"),
        ("P23-08", "PASS（audit 非侵入；未生成 Fix_Rxx）",
         "reports/plan23/P23_08_full_event_runs.md"),
        ("P23-09", "PASS（+5 km 扩展已构建；OUT-A/OUT-B/OUT-BR 240 h 完成；"
                   "指标几乎不变，差异来自域平均雨量）",
         "reports/plan23/P23_09_domain_extension.md"),
    ]

    gapj = p23_gap or {}
    hyb = (gapj.get("physical_time_external") or {})
    adjudication = [
        dict(question="E_mass 的 0.002–0.0025 是真实数值损失还是外部记账差异？",
             answer=("内部逐内部步账本 ΣR_step = "
                     f"{internal_R:,.0f} m3（E_mass≈{internal_emass:.3e}），"
                     f"外部 P22 残差 = {ext_resid:,.0f} m3（E_mass={ext_emass:.6f}）。"
                     f"两者相差 {gap:,.0f} m3 已按五项口径差完全重构"
                     f"（误差 {gapj.get('reconstruction_error_m3', float('nan')):.3e} m3）："
                     "solver 时钟漂移积分窗、雨量/QVAR 采样约定、float32 雨量舍入"
                     "（R11，0.86 Mm3）、ASCII 储量精度、dry-check 仅入内部账本。"
                     "把外部账本改到物理时间轴（Σdt 累计）并采用审计的求解器实际源项后，"
                     f"诊断性 E_mass={hyb.get('e_mass', float('nan')):.6f}（< 0.001 门限），"
                     "但该重建依赖内部审计量、未经审查、与 PLAN23 正式质量口径不一致。"
                     "**结论：外部−内部差是记账口径差，不是新的数值损失；"
                     "正式 E_mass 仍 0.002316 > 0.001，按 §14.2 不据此宣布 S11 PASS。**"),
             verdict="resolved_as_accounting_difference_but_formal_E_mass_fails"),
        dict(question="dry-check 是否改变共享面质量通量？",
             answer=("是。CUDA 单元局部 WDweight 使同一共享面两侧有效通量失配；"
                     f"E2 审计 V_face_mismatch_valid={sm.get('V_face_mismatch_valid', 0):,.0f} m3，"
                     f"V_drycheck_delta={sm.get('V_drycheck_delta', 0):,.0f} m3，"
                     f"drycheck 触发 {sm.get('n_drycheck', 0):,} 次。"),
             verdict="confirmed"),
        dict(question="negative depth clipping 有多少体积影响？",
             answer=(f"V_negative_clip_correction={sm.get('V_negative_clip_correction', 0):.6f} m3，"
                     f"n_clip={sm.get('n_clip', 0):,}；占输入 "
                     f"{sm.get('V_negative_clip_correction', 0)/input_total:.2e}。"),
             verdict="confirmed_tiny"),
        dict(question="NoData drainage 是否产生未计量 sink？",
             answer=("E2 审计 V_nodata_drain=0、n_nodata=0（E2 域无 NoData 格）；"
                     "但合成 M01-B/M05-B 出现 CUDA 侧向 NoData 泄漏（P23-04）。"
                     "E2 未触发，合成路径未修复。"),
             verdict="not_in_E2_but_real_for_synthetic"),
        dict(question="动态降雨 dt 顺序是否影响 E2？",
             answer="E2 未使用 dynamicrainfile（R05 not_applicable_to_E2）；rainfall_uniform 用 solver.t 与当前 dt。",
             verdict="not_applicable"),
        dict(question="FP32/ASCII 精度影响多大？",
             answer=(f"末步 FP64−FP32 体积差 {sm.get('volume_fp64_minus_fp32_last', 0):.3f} m3；"
                     f"float32 H 累加使小雨量增量被舍入，累计雨量差 "
                     f"{gapj.get('rain_sampling_split', {}).get('float32_increment_loss_m3', 0):,.0f} m3"
                     "（R11，占输入 4.4e-4）；ASCII precision=3 快照储量差 "
                     "0.23 Mm3（占输入 1.2e-4）；时钟漂移 3828.9 s 是强迫/输出时间对齐问题。"),
             verdict="small_but_clock_drift_confirmed"),
        dict(question="CPU 与 CUDA ACC 是否一致？",
             answer=("E2 6 h/24 h 最大 Δh 2.32e-4/4.11e-4 m，RMSE 2.2e-6/2.35e-6 m；"
                     "但合成 M01-B 980.65 m、M04 2.87 m、M05 3–5 m，"
                     "wet/dry 与 NoData 路径结构性不同；CPU Q 单位 m3/s vs CUDA m2/s。"),
             verdict="consistent_on_E2_but_not_all_paths"),
        dict(question="FV1 是否改善水动力结果？",
             answer=("否。同输入不调参：80704100 NSE −1.0108/RMSE 3.9736/峰差 +37.63 h；"
                     "80704000 NSE 0.2972/RMSE 2.9343/+12.6 h；"
                     "FV1 储量偏大（末 1005.9 vs 695.8 Mm³）。不建议切换。"),
             verdict="rejected"),
        dict(question="宁明 QVAR / 两站水位是否存在可量化不确定性？",
             answer=("观测：80704000 原 183 行→191 行（8 h 插补，峰未被缺测覆盖），"
                     "80704100 完整；绝对水位基准未闭合。"
                     "QVAR：无评级曲线/测验点/版本 → blocked_data，无可量化误差带。"),
             verdict="qc_pass_rating_blocked"),
        dict(question="当前出口是否稳定？",
             answer=("已评估：北界 +5 km 扩展（22.5066°N）已实际构建并跑完 240 h；"
                     "OUT-B 的 E_mass=0.002306 vs OUT-A 0.002317（均超 0.001），"
                     "站点指标 NSE/RMSE/峰差变化 <0.01/<0.02 m/<0.1 h；"
                     "出口仍 100% 在北边界。同雨对照 OUT-BR 完全复现 OUT-A 指标，"
                     "证明 OUT-B 与 OUT-A 的微小差异来自 AOI 变化后的域平均雨量"
                     "（124.3→116.9 mm），不是出口位置。出口下移 5 km 不是站点误差主因。"),
             verdict="outlet_not_main_cause"),
    ]

    # 分支判定
    branches = dict(
        A=dict(name="逐步账本通过、外部快照账本失败", supported="partially",
               reason=("内部 R=+3,842 m3（E_mass≈1.9e-6）闭合；外部 P22 账本 4.62 Mm3 "
                       "未过 0.001；差已完全重构为时钟/采样/float32/ASCII/dry-check "
                       "口径差；外部账本改用物理时间轴并采用审计实际源项后诊断性 "
                       "E_mass=0.000639（<0.001），但该口径未经审查、非正式口径。"
                       "按 §14.2 分支 A 需“经审查的质量口径与正式口径一致”才可用，"
                       "本轮只登记独立重建方法，不据此宣布 PASS。")),
        B=dict(name="真实非守恒 + 源码根因", supported="partially",
               reason=("R02/R03/R07 已确认，但无单根因修复 patch 通过 M01–M06；"
                       "face mismatch 0.25 Mm3 量级不足以解释 4.62 Mm3。")),
        C=dict(name="NoData/内部 sink", supported="no",
               reason="E2 V_nodata_drain=0；非 E2 主因。"),
        D=dict(name="守恒通过但站点误差仍失败", supported="no",
               reason="守恒本身未通过（外部 E_mass 0.002316 > 0.001；内部虽闭合但不等价）。"),
        E=dict(name="FV1/DG2 更好", supported="no",
               reason="FV1 指标全面恶化；DG2 未运行（无本地支持证据）。"),
    )

    s11_conditions = [
        ("合成数值基准通过", "部分：M01–M05 + M07/M08 压力基准完成、M06 不适用；"
                          "M01-B/NoData 与 FV1 S2 路径仍显示结构差异", "部分满足"),
        ("内部账本闭合或外部等价", "内部闭合（1.9e-6）但外部不等价；差已归因于"
                                "时钟/采样/float32/ASCII 口径，非新数值损失", "部分满足"),
        ("计量定义明确", "R01/R02/R03/R07/R11 已确认、定义明确但未修", "部分满足"),
        ("CPU/GPU 一致性", "E2 一致；wet/dry/NoData 路径不一致", "部分满足"),
        ("E2 数据/强迫哈希冻结", "已冻结（P23-00/P23-08）", "满足"),
        ("结构参数不再未解释变化", "P22/P23 未再改动结构参数", "满足"),
        ("站点缺测与评级曲线报告", "缺测已报；评级曲线 blocked_data", "部分满足"),
        ("重新率定仅按计划逐参数", "P23 未率定", "未启动"),
    ]

    summary = dict(
        plan_id="PLAN23", work_package="P23-10", mode="diagnostic_only",
        formal_gate_state=p22_gate,
        work_package_status=wp,
        adjudication=adjudication,
        branches=branches,
        branch_decision=("**分支 A 部分成立但未满足其“正式口径一致”条件**："
                         "内部逐内部步账本闭合，外部 P22 账本失败；外部−内部差"
                         "已完全归因于时钟漂移积分窗、雨量/QVAR 采样约定、"
                         "float32 雨量舍入（R11）、ASCII 储量精度与 dry-check 仅入"
                         "内部账本，不是新的数值损失。但正式 E_mass 仍 0.002316 > 0.001，"
                         "且无经审查并替换正式口径的独立质量核算方法；按 §14.2 不宣布 PASS，"
                         "不进入 S12/E1。"),
        internal=dict(R_step_m3=internal_R, input_total_m3=input_total,
                      emass_internal=internal_emass,
                      identity_max_abs_m3=(p23_mass.get("validation") or {}).get(
                          "identity_max_abs_m3"),
                      audit_version=p23_mass.get("audit_version"),
                      csv_sha256=p23_mass.get("csv_sha256")),
        external=dict(residual_wd_m3=ext_resid, emass_wd=ext_emass,
                      gap_m3=gap,
                      gap_reconstruction_error_m3=gapj.get("reconstruction_error_m3"),
                      physical_time_rebuilt=hyb,
                      gap_verdict="accounting_difference_fully_attributed"),
        audit_v2_products=dict(
            summary="runs/diagnostics/PLAN23/P23_E2AUDIT_full240h_v3/plan23_mass_summary.json",
            events="runs/diagnostics/PLAN23/P23_E2AUDIT_full240h_v3/plan23_mass_events.csv",
            final_H="runs/diagnostics/PLAN23/P23_E2AUDIT_full240h_v3/plan23_final_H.f32",
            figure="reports/plan23/P23_08_mass_term_decomposition.png",
            figure_json="reports/plan23/P23_08_mass_term_decomposition.json",
        ),
        synthetic_benchmarks=dict(
            m_cases=sorted((p23_03.get("cases") or {}).keys()),
            status=p23_03.get("status"),
            fv1_synthetic=(p23_07.get("synthetic_benchmarks") or {}).get("cases"),
        ),
        efficiency=p23_07_eff.get("e2_runs"),
        p23_09=dict(status=p23_09.get("status"),
                    out_a_emass=(p23_09.get("mass_balance") or {}).get("A", {}).get("e_mass"),
                    out_b_emass=(p23_09.get("mass_balance") or {}).get("B", {}).get("e_mass"),
                    out_br_emass=(p23_09.get("mass_balance") or {}).get("BR", {}).get("e_mass"),
                    station_effect=("NSE 差 <0.01、RMSE 差 <0.02 m、峰差 <0.1 h；"
                                    "同雨对照 BR 与 A 指标一致 → 差异源于域平均雨量")),
        s11_reentry_conditions=s11_conditions,
        s11_pass=False,
        s12_locked=not p22_gate.get("allow_s12", False) if p22_gate else True,
        e1_locked=True,
        formal_gate_modified=False,
        e1_or_s12_runs_started=False,
        report_template_compliance={
            "template": "PLAN23 §18",
            "required_elements": [
                "status", "objective_and_conclusion", "inputs_sha256", "code_changes",
                "run_config", "actual_commands", "products", "quantitative_results",
                "expected_deviations", "root_cause_verdict", "stop_conditions",
                "next_steps", "machine_readable_json_csv"],
            "where": {
                "status": "每份 P23_xx_*.md 首部状态行",
                "inputs_sha256": "运行目录 plan23_run_manifest.json（inputs）与 "
                                 "P23_00_input_hashes.sha256；P23-09 报告 §1b",
                "code_changes": ("P23-01/P23-08/P23-09 报告与 git 提交历史；"
                                 "patch models/patches/plan23/0001-stepwise-mass-audit.patch"
                                 " + 0002-audit-v2-fields-events.patch；"
                                 "audit v2 源码 commit f3bc11a（p23 副本仓库）"),
                "run_config": "各 run 的 run.par 副本 + manifest.params（cfl/dt/"
                              "depththresh/saveint/massint/drain_nodata）",
                "actual_commands": "P23-08 manifest.command/cwd/stdout/stderr；"
                                   "P23-09 §2",
                "products": "P23_09 §9；runs/diagnostics/PLAN23/*/plan23_run_manifest.json",
                "quantitative_results": "P23-00..09 报告表格 + 同名 JSON/CSV；P23-10 裁决表",
                "expected_deviations": "P23-04 §保留意见、P23-05 §8、P23-09 §8",
                "root_cause_verdict": "P23-05 §5（R01–R11）、P23-10 §3",
                "stop_conditions": "P23-09 §10；P23-08/P23-10 安全段",
                "next_steps": "P23-10 §7",
                "machine_readable": "reports/plan23/P23_*.json（含 v3 审计、gap 分解、效率与合成基准）"
            },
            "note": ("早期工作包（P23-00/01/02/04/05/06/07）的报告生成于 "
                     "PLAN23 执行早期，部分报告未逐条列出 §18 的 12 项标题；"
                     "其状态/输入哈希/定量结果/判定均在正文与 JSON 中可追溯，"
                     "此处给出统一索引，不重写历史报告内容。"),
        },
        status="diagnostic_pass",
        conclusion=("PLAN23 完成：逐内部步账本闭合，E2 外部 E_mass=0.002465 仍超门限。"
                    "S11 继续 FAIL；S12/E1 继续 LOCKED；禁止用改质量口径宣布通过。"),
    )
    write_json(out / "P23_10_final_adjudication.json", summary)

    L = ["# P23-10 总体验收、根因裁决与正式 S11 重新进入条件", "",
         "- 状态：**diagnostic_pass**（PLAN23 诊断执行完成）",
         "- S11 正式门禁：**仍 FAIL**；S12/E1：**LOCKED**（未改写任何正式门禁）。",
         f"- 引用：`P22_10_S11_gate.json` s11_pass={p22_gate.get('s11_pass')}、"
         f"allow_s12={p22_gate.get('allow_s12')}。", "",
         "## 1. 结论摘要", "",
         f"- 逐内部步账本：ΣR_step = **{internal_R:,.0f} m³**，恒等式最大偏差 "
         f"{(p23_mass.get('validation') or {}).get('identity_max_abs_m3', 0):.3e} m³"
         "（见 P23-02）。",
         f"- 外部 P22 残差：**{ext_resid:,.0f} m³**，E_mass_wd=**{ext_emass}**（> 1e-3）。",
         f"- 内部→外部缺口：**{gap:,.0f} m³**，已由五项口径差完全重构"
         f"（误差 {gapj.get('reconstruction_error_m3', float('nan')):.3e} m³），"
         "不是新的数值损失 → 分支 A 部分成立，但未满足“正式口径一致”条件。",
         "- 已确认根因：R02（共享面两侧 limiter 不同）、R03（clip 体积极小 0.033 m³）、"
         "R07（`.mass` Qout=0、时间归一化错误）、R11（float32 雨量增量舍入 0.86 Mm³）、"
         "时钟漂移 3828.9 s。",
         "- 已排除为 E2 主因：R04（E2 drain=0）、R05（未用 dynamic rain）、R06（FP32 小量）。",
         "- R10 已归因：外部−内部残差差 4.62 Mm³ 由五项口径差完全重构（误差 2e-4 m³），"
         "不是新的数值损失；外部账本改用物理时间轴并采用审计实际源项后诊断性 "
         "E_mass=0.000639（<0.001），但该口径未经审查、非正式口径，不据此宣布 PASS。",
         "- R09（CUDA 竞争/索引）仍 unresolved（CUDA wet/dry/NoData 路径与 CPU 结构性不同）。",
         "- P23-09：北界 +5 km 扩展已构建并运行 OUT-A/OUT-B/OUT-BR 各 240 h；"
         "外部 E_mass 0.002317/0.002306/0.002339，站点与水位指标几乎不变；"
         "同雨对照证明微小差异来自域平均雨量而非出口位置。", "",
         "## 2. 逐工作包状态", "",
         "| 工作包 | 状态 | 报告 |", "|---|---|---|"]
    for a, b, c in wp:
        L.append(f"| {a} | {b} | `{c}` |")
    L += ["", "## 3. 根因裁决表", "",
          "| 问题 | 回答 | 判定 |", "|---|---|---|"]
    for a in adjudication:
        L.append(f"| {a['question']} | {a['answer']} | {a['verdict']} |")
    L += ["", "## 4. E_mass 分支判定", "",
          "| 分支 | 名称 | 支持度 | 理由 |", "|---|---|---|---|"]
    for k, v in branches.items():
        L.append(f"| {k} | {v['name']} | {v['supported']} | {v['reason']} |")
    L += ["", f"- 裁决：{summary['branch_decision']}",
          "", "## 5. 正式 S11 再进入条件", "",
          "| 条件 | 现状 | 结论 |", "|---|---|---|"]
    for a, b, c in s11_conditions:
        L.append(f"| {a} | {b} | {c} |")
    L += ["", "## 6. 门禁与安全", "",
          "- 未修改 `reports/plan22/P22_10_S11_gate.json`、`config/plan22.yaml`、"
          "`config/plan23.yaml`。",
          "- 未启动 S12/E1；`allow_e1_execution` 保持 false。",
          "- 未覆盖 `runs/E2/50m-s11best-imerg`、既有 `.mass/.Qx/.Qy/.wd` 或生产二进制。",
          "- 一次只运行一个大型 GPU run；未终止任何其他用户的进程。", "",
          "## 7. 下一步（只列允许项）", "",
          "- 按 R02 设计单面统一 limiter 的独立 patch，并跑 M01–M06 + quick_test 回归；",
          "- 修复 `.mass` 报告口径（R07），不改水动力方程；",
          "- 补齐跨 solver 单位归一（R08）与 FV1 独立质量账本（如仍考虑 FV1）；",
          "- 获得评级曲线/测验资料后再做 QVAR 不确定性；",
          "- P23-09 已完成 +5 km 扩展并表明出口位置不是误差主因；后续若继续，"
          "应针对站点水位误差与外部/内部账本缺口，而非再加长域。", "",
          "## 8. 报告模板（§18）对照索引", "",
          "- 12 项必需元素及各自落点见 `P23_10_final_adjudication.json` 的 "
          "`report_template_compliance`。",
          "- 状态/输入哈希：各报告首部 + 运行 manifest + `P23_00_input_hashes.sha256`；",
          "- 代码改动：P23-01/P23-08/P23-09 报告、`models/patches/plan23/`、git 提交；",
          "- 运行配置/命令：`plan23_run_manifest.json` 的 `params`/`command`/`cwd`/"
          "`stdout`/`stderr`；",
          "- 产物/定量结果：P23-00..09 报告表格与同名 JSON/CSV；",
          "- 与预期差异/根因/停止条件/下一步：P23-04 §保留意见、P23-05 §5/§8、"
          "P23-09 §8/§10、本报告 §3/§7；机器可读结果：`reports/plan23/P23_*.json`。"]
    (out / "P23_10_final_adjudication.md").write_text("\n".join(L) + "\n",
                                                      encoding="utf-8")
    print("P23-10 written; s11_pass=", summary["s11_pass"],
          "s12_locked=", summary["s12_locked"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
