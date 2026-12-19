#!/usr/bin/env python3
"""P24R1-12：统一结果评价（诊断对比汇总）。

把三类诊断结果放在同一份可复核表格里（不选最优、不把 NoData 当 dry、不混用调参与
独立验证）：

1. HOO 水位过程（全部 40 个候选并列）：anomaly RMSE、NSE、Bias、KGE 分量、
   rise start、25/50/75% 上涨时间、argmax 峰时差、plateau、peak/rise 幅度、退水、
   候选间离散度；
2. 河道输水：local-normal section flux、Q 峰时差与幅值、横断面 WSE 梯度/离散、
   水量质量账本；
3. GF-3 范围：CSI/POD/FAR/F1/IoU、面积比、4 个水深阈值、时间窗与分类阈值敏感性、
   共同有效区；边界偏差未实现可靠方法 → 明确标注未做。

输入全部只读；输出只写 reports/plan24_r1 与 data/processed/plan24_r1。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lfp.diagnostics.plan24_r1.manifest import (  # noqa: E402
    OUT_DATA, OUT_DERIVED, OUT_REPORTS, OUT_RUNS, md_table, sha256_file,
    write_manifest,
)

REP = OUT_REPORTS
E2 = ROOT / "runs/E2/50m-s11best-imerg"
SHADOW = OUT_RUNS / "E1_SHADOW_BASELINE/base"


def _read_csv(p: Path, **kw) -> pd.DataFrame:
    return pd.read_csv(p, encoding="utf-8-sig", **kw)


def main() -> int:
    (REP / "manifests").mkdir(parents=True, exist_ok=True)

    # ---------- 1. HOO 水位过程 ----------
    hoo = _read_csv(OUT_DATA / "hoo_candidate_metrics.csv")
    spread = _read_csv(OUT_DATA / "hoo_candidate_spread.csv")
    phase = _read_csv(OUT_DATA / "hoo_candidate_phase_metrics.csv")
    # 每站每 HOO 类别的并列统计（不是选最优）
    hoo_summary = (hoo.groupby(["station_id", "hoo_class"])
                   .agg(n_candidates=("candidate_id", "nunique"),
                        nse_min=("nse_rise", "min"), nse_median=("nse_rise", "median"),
                        nse_max=("nse_rise", "max"),
                        rmse_min=("rmse_m", "min"), rmse_median=("rmse_m", "median"),
                        rmse_max=("rmse_m", "max"),
                        bias_min=("bias_m", "min"), bias_max=("bias_m", "max"),
                        kge_min=("kge", "min"), kge_max=("kge", "max"),
                        peak_min=("peak_timing_h", "min"),
                        peak_max=("peak_timing_h", "max"))
                   .reset_index())
    hoo_summary_path = OUT_DATA / "P24R1_12_hoo_process_summary.csv"
    hoo_summary.to_csv(hoo_summary_path, index=False, encoding="utf-8-sig")

    # ---------- 2. 河道输水 ----------
    flux_sum = _read_csv(OUT_DATA / "hoo_section_flux_summary.csv")
    flux = pd.read_parquet(OUT_DATA / "hoo_section_flux.parquet")
    # 沿程 Q(s,t) 的峰值与衰减（全部几何）
    flux_path_summary = (flux.groupby(["station_id", "geometry_id"])
                         .agg(n_frames=("snapshot", "nunique"),
                              q_peak=("Q_n_m3s", "max"),
                              q_min=("Q_n_m3s", "min"),
                              q_base=("Q_n_m3s", "first"))
                         .reset_index())
    flux_path_summary_path = OUT_DATA / "P24R1_12_flux_path_summary.csv"
    flux_path_summary.to_csv(flux_path_summary_path, index=False, encoding="utf-8-sig")

    # 横断面 WSE 梯度/离散：从 hoo_station_timeseries.parquet 的 wse 统计量
    ts = pd.read_parquet(OUT_DATA / "hoo_station_timeseries.parquet")
    grad = (ts.groupby(["station_id", "geometry_id", "hoo_class"])
            .agg(wse_median_mean=("wse_median", "mean"),
                 wse_mean_mean=("wse_mean", "mean"),
                 wse_wmean_mean=("wse_wmean", "mean"),
                 wse_min_min=("wse_min", "min"),
                 wse_max_max=("wse_max", "max"),
                 n_valid_min=("n_valid", "min"),
                 n_valid_median=("n_valid", "median"),
                 frac_wet_median=("frac_wet", "median"))
            .reset_index())
    grad["wse_cross_section_range_mean"] = (
        grad["wse_max_max"] - grad["wse_min_min"])
    grad_path = OUT_DATA / "P24R1_12_wse_cross_section_summary.csv"
    grad.to_csv(grad_path, index=False, encoding="utf-8-sig")

    # ---------- 3. 水量质量账本 ----------
    e2_eval = json.loads((E2 / "eval.json").read_text(encoding="utf-8"))
    e1_eval = (json.loads((SHADOW / "eval.json").read_text(encoding="utf-8"))
               if (SHADOW / "eval.json").exists() else None)
    e1_man = (json.loads((REP / "P24R1_06_E1_shadow_run_manifest.json")
                         .read_text(encoding="utf-8"))
              if (REP / "P24R1_06_E1_shadow_run_manifest.json").exists() else None)
    e1_full = (json.loads((REP / "P24R1_06_E1_full_baseline_manifest.json")
                          .read_text(encoding="utf-8"))
               if (REP / "P24R1_06_E1_full_baseline_manifest.json").exists() else None)
    e1_full_spin = (json.loads((REP / "P24R1_06_E1_full_spinbase_manifest.json")
                               .read_text(encoding="utf-8"))
                    if (REP / "P24R1_06_E1_full_spinbase_manifest.json").exists() else None)
    mass_rows = [dict(
        run="E2/50m-s11best-imerg (baseline)", v0=e2_eval["volume"]["v0"],
        v_end=e2_eval["volume"]["v_end"], dv=e2_eval["volume"]["dv"],
        boundary_in=e2_eval["inflow"]["boundary_m3"],
        rain=e2_eval["inflow"]["rain_m3"],
        outflow=e2_eval["outflow"]["total_m3"],
        emass_evaluator=e2_eval["emass"],
        emass_pass=e2_eval["emass_pass"],
        note="evaluator 口径：|dV-(Qin+rain-Qout)|/(Qin+rain)")]
    if e1_eval is not None and e1_man is not None:
        mass_rows.append(dict(
            run="E1_SHADOW_BASELINE/base (diagnostic)", v0=e1_man["volume"]["v0"],
            v_end=e1_man["volume"]["v_end"], dv=e1_man["volume"]["dv"],
            boundary_in=e1_man["inflow"]["boundary_m3"],
            rain=e1_man["inflow"]["rain_m3"],
            outflow=e1_man["outflow_corrected_sign"]["total_m3"],
            emass_evaluator=e1_man["emass_formal_evaluator"],
            emass_pass=False,
            note=("evaluator 1.1009 因东边界出口符号 -trapz 错误；"
                  f"修正出口符号后 {e1_man['emass_diagnostic_corrected_sign']}，"
                  "仍超 1e-3；两者均未通过")))
    if e1_full is not None:
        mass_rows.append(dict(
            run="E1_SHADOW_FULL_BASE/base (diagnostic; PLAN §P24R1-06 第 5 条完整 baseline)",
            v0=e1_full["volume"]["v0"], v_end=e1_full["volume"]["v_end"],
            dv=e1_full["volume"]["dv"],
            boundary_in=e1_full["inflow"]["boundary_m3"],
            rain=e1_full["inflow"]["rain_m3"],
            outflow=e1_full["outflow"]["total_m3"],
            emass_evaluator=None,
            emass_pass=False,
            note=("evaluator 的东边界符号不适用；按东/南 +trapz 重算 "
                  f"E_mass={e1_full['emass_corrected_sign']}，"
                  + ("通过 1e-3" if e1_full["emass_corrected_sign"] <= 1e-3 else "未通过 1e-3"))))
    if e1_full_spin is not None:
        mass_rows.append(dict(
            run="E1_SHADOW_FULL_SPINBASE/base (diagnostic; 完整地形/参数 + 144h 预热)",
            v0=e1_full_spin["volume"]["v0"], v_end=e1_full_spin["volume"]["v_end"],
            dv=e1_full_spin["volume"]["dv"],
            boundary_in=e1_full_spin["inflow"]["boundary_m3"],
            rain=e1_full_spin["inflow"]["rain_m3"],
            outflow=e1_full_spin["outflow"]["total_m3"],
            emass_evaluator=None, emass_pass=False,
            note=("按东/南 +trapz 重算 E_mass="
                  f"{e1_full_spin['emass_corrected_sign']}，"
                  + ("通过 1e-3" if e1_full_spin["emass_corrected_sign"] <= 1e-3
                     else "未通过 1e-3"))))
    mass_df = pd.DataFrame(mass_rows)
    mass_path = OUT_DATA / "P24R1_12_mass_ledger.csv"
    mass_df.to_csv(mass_path, index=False, encoding="utf-8-sig")

    # ---------- 4. GF-3 范围 ----------
    gf3_met = _read_csv(REP / "P24R1_06_E1_time_window_metrics.csv")
    gf3_sum = _read_csv(REP / "P24R1_06_E1_time_window_summary.csv")
    # 共同有效区、阈值、时间窗分布
    gf3_metrics_sel = gf3_sum[(gf3_sum["aggregation"] == "majority") &
                              (gf3_sum["observed"] == "0824_water") &
                              (gf3_sum["simulated"] == "water")][
        ["gf3_class_threshold", "depth_threshold_m", "n_time",
         "csi_min", "csi_median", "csi_max", "pod_median", "far_median",
         "f1_median", "iou_median", "area_ratio_median"]]
    gf3_metrics_path = OUT_DATA / "P24R1_12_gf3_time_window_summary.csv"
    gf3_metrics_sel.to_csv(gf3_metrics_path, index=False, encoding="utf-8-sig")
    # 分类阈值单独（固定 8/24 08:00，0.05 m）
    gf3_cls = gf3_met[(gf3_met["aggregation"] == "majority") &
                      (gf3_met["observed"] == "0824_water") &
                      (gf3_met["simulated"] == "water") &
                      (gf3_met["candidate_local"] == "2026-08-24 08:00") &
                      (gf3_met["depth_threshold_m"] == 0.05)][
        ["gf3_class_threshold", "csi", "pod", "far", "f1", "iou",
         "sim_area_km2", "obs_area_km2", "area_ratio"]]
    gf3_cls_path = OUT_DATA / "P24R1_12_gf3_classification_sensitivity.csv"
    gf3_cls.to_csv(gf3_cls_path, index=False, encoding="utf-8-sig")
    # 水深阈值单独（固定 8/24 08:00，primary）
    gf3_dt = gf3_met[(gf3_met["aggregation"] == "majority") &
                     (gf3_met["observed"] == "0824_water") &
                     (gf3_met["simulated"] == "water") &
                     (gf3_met["candidate_local"] == "2026-08-24 08:00") &
                     (gf3_met["gf3_class_threshold"] == "primary")][
        ["depth_threshold_m", "csi", "pod", "far", "f1", "iou",
         "sim_area_km2", "obs_area_km2", "area_ratio"]]
    gf3_dt_path = OUT_DATA / "P24R1_12_gf3_depth_threshold_sensitivity.csv"
    gf3_dt.to_csv(gf3_dt_path, index=False, encoding="utf-8-sig")

    # ---------- 报告 ----------
    L = ["# P24R1-12 统一结果评价（诊断对比）", ""]
    L.append("> 全部为诊断/shadow 结果；不改变 S11/S12；不按 RMSE 选站/选断面/选拓扑；"
             "GF-3 不按 CSI 选时刻/阈值。")
    L.append("\n## 1. HOO 水位过程（全部候选并列）\n")
    L.append("**口径**：ΔZ 异常（相对事件前基态），HOO-A 为基准复现；B/C/D 为诊断候选，"
             "证据等级不因指标变化。\n")
    L.append(md_table(hoo_summary.to_dict("records")))
    L.append("\n每类内候选离散度（完整）：\n")
    L.append(md_table(spread.to_dict("records")))
    L.append("\n**峰时口径**：argmax 峰时差（正式旧口径，未改变）；plateau center/centroid "
             "仅作辅助。`80704000` 在 E1 是上游 QVAR 边界，不独立；`80704100` 在 E1 只有"
             "官方峰值；`80703500` 不在 E1 域内。")
    L.append("\n## 2. 河道输水\n")
    L.append("局部法向断面通量 Q_n（Qx/Qy 为单宽 m²/s，按共享面有效长度积分）：\n")
    L.append(md_table(flux_sum[["geometry_id", "station_id", "t_h", "Q_peak_m3s",
                                "Q_base_m3s", "Q_rise_m3s", "q_peak_timing_h",
                                "q_provenance"]].to_dict("records")))
    L.append("\n横断面 WSE 离散（全部候选，湿主槽格统计）：\n")
    L.append(md_table(grad[["station_id", "geometry_id", "hoo_class",
                            "wse_median_mean", "wse_cross_section_range_mean",
                            "n_valid_median", "frac_wet_median"]].head(12)
                      .to_dict("records")))
    L.append("\n完整表见 `data/processed/plan24_r1/P24R1_12_flux_path_summary.csv`、"
             "`P24R1_12_wse_cross_section_summary.csv`。")
    L.append("\n## 3. 水量质量账本\n")
    L.append(md_table(mass_df.to_dict("records")))
    L.append("\nE2 的 emass 0.002465 未通过 1e-3；E1 shadow 的 evaluator 值 1.1009 因东边界"
             "出口符号口径错误，修正出口符号后仍 0.0013 > 1e-3。**两者都不是 PASS**。")
    if e1_full is not None:
        L.append(f"E1 完整 baseline（冻结 E2 参数 + 旧 builder 原始地形/糙率/初场）修正出口"
                 f"符号后 E_mass={e1_full['emass_corrected_sign']:.6f}（"
                 + ("通过 1e-3" if e1_full["emass_corrected_sign"] <= 1e-3 else "未通过 1e-3")
                 + "）；仍为 SHADOW_DIAGNOSTIC，不改 S11/S12。")
    if e1_full_spin is not None:
        L.append(f"E1 完整 baseline + 144h 预热（E1_SHADOW_FULL_SPINBASE）修正出口符号后 "
                 f"E_mass={e1_full_spin['emass_corrected_sign']:.6f}；"
                 "与 E1_SHADOW_FULL_BASE 只差初场。")
    L.append("\n## 4. GF-3 范围（E1_SHADOW_DIAGNOSTIC）\n")
    L.append("共同有效区与时间窗：13 个候选时刻（8/24 08:00 本地 ±6 h，1 h 步长，仅为"
             "约定不确定性窗口，不是观测精度）；水深阈值 0.05/0.10/0.15/0.30 m；"
             "GF-3 阈值 conservative/primary/permissive；50 m majority 聚合。\n")
    L.append("### 4.1 时间窗分布（8/24 水体，depth=0.05 m）\n")
    L.append(md_table(gf3_metrics_sel[gf3_metrics_sel["depth_threshold_m"] == 0.05]
                      .to_dict("records")))
    L.append("\n### 4.2 分类阈值（8/24 08:00，depth=0.05 m）\n")
    L.append(md_table(gf3_cls.to_dict("records")))
    L.append("\n### 4.3 水深阈值（8/24 08:00，primary）\n")
    L.append(md_table(gf3_dt.to_dict("records")))
    L.append("\n**限制**：GF-3 只有日期（date_only），精确过境时刻不可恢复；不选 CSI 最高"
             "时刻；观测为 SAR，城市/植被/阴影不确定性单独成层、不并入主掩膜；"
             "**边界偏差未实现可靠方法 → 未计算**（明确标注）。")
    L.append("\n## 5. 交叉限制\n")
    L.append("- E1 shadow baseline 由当前 builder 重建（走廊最小床面 + 99 值糙率 + 144 h "
             "预热），与原 `runs/E1/50m-base-imerg`（旧 builder）不同 → GF-3 指标是"
             "当前参数/地形下的诊断，不是原算例复现；")
    L.append("- C2/C3 拓扑候选已通过几何门禁（ROI/全图 non-adjacent shortcut=0、中心线无丢失、"
             "D8 真实汇流 76/83 与基线一致、collision 601 格显式），但本轮**未运行** "
             "topology-candidate 模型（保留为可选 C2/C3，需单独冻结/审批）；因此无 "
             "topology-candidate 的水动力/水位/GF-3 结果；")
    L.append("- HOO 的 Q 与 Z 不独立（无评级曲线）；Q 只作诊断；")
    L.append("- 所有 E1 结果均为 `SHADOW_DIAGNOSTIC`，不改变 S11/S12。")
    out_md = REP / "P24R1_12_diagnostic_comparison.md"
    out_md.write_text("\n".join(L) + "\n", encoding="utf-8")

    write_manifest(
        "scripts/plan24_r1/24r1_12_unified_diagnostic_comparison.py",
        [OUT_DATA / "hoo_candidate_metrics.csv",
         OUT_DATA / "hoo_candidate_spread.csv",
         OUT_DATA / "hoo_section_flux_summary.csv",
         OUT_DATA / "hoo_station_timeseries.parquet",
         OUT_DATA / "hoo_section_flux.parquet",
         E2 / "eval.json",
         REP / "P24R1_06_E1_time_window_metrics.csv",
         REP / "P24R1_06_E1_time_window_summary.csv",
         REP / "P24R1_06_E1_shadow_run_manifest.json",
         REP / "P24R1_06_E1_full_baseline_manifest.json",
         REP / "P24R1_06_E1_full_spinbase_manifest.json",
         SHADOW / "eval.json"],
        [out_md, hoo_summary_path, flux_path_summary_path, grad_path,
         mass_path, gf3_metrics_path, gf3_cls_path, gf3_dt_path],
        REP / "manifests/P24R1_12_comparison_manifest.json",
        extra=dict(selection_of_best_csi_time=False,
                   all_candidates_reported=True,
                   no_rmse_selection=True,
                   boundary_distance_computed=False,
                   boundary_distance_note="未实现可靠边界偏差方法，明确标注未计算",
                   no_data_treated_as_dry=False,
                   common_valid_only=True,
                   gf3_time_precision="date_only",
                   e1_shadow_note="当前 builder 重建，非原 E1 逐位复现；独立完整 baseline "
                                  "= E1_SHADOW_FULL_BASE（旧地形+冻结参数）",
                   topology_candidate_runs=False))
    print("wrote", out_md)
    print(hoo_summary.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
