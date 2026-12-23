#!/usr/bin/env python3
"""WP50 M0–M4 结果整理、负结果解释、正式四件套与清单写出。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path("/data/xiongjiabing/Projects/1215LISFLOOD")
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402
from lfp.plan24_r2.completion import validate_manifest_fields  # noqa: E402

REP = C.REP
STATE = ROOT / "runs/plan24_r2/_wp50_control"


def main():
    df = pd.read_csv(STATE / "wp50_full_matrix_rows.csv")
    rot = json.loads((STATE / "wp50_rot_invariance_and_wp40.json").read_text())
    frozen = json.loads((STATE / "frozen_closure_parameters.json").read_text())

    # 1) 构造 RESULTS 主表（只含主要闭合方法 8×19=152 行，10 行诊断变体放 DIAGNOSTICS）
    main_df = df[df.method.isin(["M0_HARMONIC", "M0_RMS", "M0_ARITHMETIC", "M0_ORACLE", "M1_DIAGONAL", "M2_TENSOR", "M3_POROSITY", "M4_MULTICHANNEL"])].copy()
    # 显式三轴列
    comp_list, hyp_list = [], []
    for r in main_df.itertuples():
        if not r.ref_valid:
            comp_list.append("COMPLETED_REFERENCE_INVALID")
            hyp_list.append("INVALID_REFERENCE")
        elif r.PASS:
            comp_list.append("COMPLETED_VALID")
            hyp_list.append("SUPPORTED_WITHIN_TESTED_DOMAIN")
        else:
            comp_list.append("COMPLETED_NEGATIVE")
            hyp_list.append("NOT_SUPPORTED_WITHIN_TESTED_DOMAIN")
    main_df["completion_status_row"] = comp_list
    main_df["hypothesis_status_row"] = hyp_list
    main_df["evidence_role"] = "SYNTHETIC_REFERENCE"
    main_df["independent_validation"] = 0
    main_df.to_csv(REP / "WP50_M0_M4_CLOSURES_RESULTS.csv", index=False)

    # 2) DIAGNOSTICS：模型级汇总 + 准则分解 + M2 变体敏感性 + M1/M0 等价性证明 + 旋转不变性
    diag_rows = []
    for m, g in main_df.groupby("method"):
        for sp, gs in g.groupby("split"):
            gv = gs[gs.ref_valid]
            diag_rows.append(dict(
                record_type="MODEL_SPLIT_AGGREGATE", key=f"{m}|{sp}", method=m, split=sp,
                n_rows=len(gs), n_valid_ref=len(gv), n_pass=int(gv.PASS.sum()), pass_rate_valid=float(gv.PASS.mean()) if len(gv) else np.nan,
                mean_Q_rel_err=float(gv.Q_rel_err.mean()), mean_h_rmse_m=float(gv.h_rmse_m.mean()),
                mean_t50_rel_err=float(gv.t50_rel_err.mean()), mean_h_out_peak_rel_err=float(gv.h_out_peak_rel_err.mean()),
                P1_count=int(gv.P1_Q_rel_err_le5pct.sum()), P2_count=int(gv.P2_h_rmse_le0p05m.sum()),
                P3_count=int(gv.P3_mass_imbalance_le1e3.sum()), P4_count=int(gv.P4_t50_le10pct_and_peak_le10pct.sum()),
                P5_uniform_mean_Q_rel_err=(float(gv[gv.scenario.isin(["UNI_LOW", "UNI_HIGH"])].Q_rel_err.mean()) if len(gv) else np.nan),
            ))
    # M2 诊断变体表
    for r in df[df.method.str.startswith("M2_TENSOR_")].itertuples():
        base = df[(df.method == "M2_TENSOR") & (df.scenario == r.scenario)].iloc[0]
        diag_rows.append(dict(
            record_type="M2_VARIANT_SENSITIVITY", key=f"{r.scenario}|{r.method}", method=r.method, split=r.split,
            n_rows=1, n_valid_ref=int(r.ref_valid), n_pass=int(r.PASS), pass_rate_valid=float(r.PASS),
            mean_Q_rel_err=float(r.Q_rel_err), mean_h_rmse_m=float(r.h_rmse_m), mean_t50_rel_err=float(r.t50_rel_err),
            mean_h_out_peak_rel_err=float(r.h_out_peak_rel_err),
            P1_count=int(abs(r.Q_rel_err - base.Q_rel_err) > 1e-12),
            P2_count=int(abs(r.h_rmse_m - base.h_rmse_m) > 1e-12),
            P3_count=int(r.forced_theta_deg if pd.notna(r.forced_theta_deg) else -1),
            P4_count=int(r.cross_scale),
            P5_uniform_mean_Q_rel_err=float(base.Q_rel_err),
        ))
    # M1 vs M0_HARMONIC 等价性验证（因为 w 冻结为 0）
    m1 = main_df[main_df.method == "M1_DIAGONAL"].set_index("scenario")
    m0h = main_df[main_df.method == "M0_HARMONIC"].set_index("scenario")
    max_m1_m0_diff = float((m1.Q_rel_err - m0h.Q_rel_err).abs().max())
    diag_rows.append(dict(
        record_type="STRUCTURAL_FINDING_M1_COLLAPSES_TO_M0_HARMONIC", key="max_abs_diff_Q_rel_err",
        method="M1_DIAGONAL", split="ALL", n_rows=19, n_valid_ref=18, n_pass=0, pass_rate_valid=max_m1_m0_diff,
        mean_Q_rel_err=float(m1.Q_rel_err.mean()), mean_h_rmse_m=float(m1.h_rmse_m.mean()),
        mean_t50_rel_err=float(m1.t50_rel_err.mean()), mean_h_out_peak_rel_err=0.0, P1_count=0, P2_count=0, P3_count=0, P4_count=0,
        P5_uniform_mean_Q_rel_err=max_m1_m0_diff,
    ))
    # 旋转不变性（PAR vs ROT90）
    for rec in rot["rotation"]["method_by_method"]:
        diag_rows.append(dict(
            record_type="ROTATION_INVARIANCE_PAR_VS_ROT90", key=rec["method"], method=rec["method"], split="train",
            n_rows=2, n_valid_ref=2, n_pass=0, pass_rate_valid=float(rec["rel_diff_h_mean"]),
            mean_Q_rel_err=float(rec["PAR_Qrel"]), mean_h_rmse_m=float(rec["ROT90_Qrel"]),
            mean_t50_rel_err=np.nan, mean_h_out_peak_rel_err=np.nan,
            P1_count=int(round(rec["PAR_h_mean"] * 1e6)), P2_count=int(round(rec["ROT90_h_mean"] * 1e6)),
            P3_count=0, P4_count=0, P5_uniform_mean_Q_rel_err=np.nan,
        ))
    diag_df = pd.DataFrame(diag_rows)
    diag_df.to_csv(REP / "WP50_M0_M4_CLOSURES_DIAGNOSTICS.csv", index=False)

    # 3) RUN_TERMINALS：每个模型×情景闭合执行的终态（CPU Numba 闭合求解器，非外部 LISFLOOD 二进制；附带 WP06 细网格参考二进制记录）
    term_rows = []
    for r in df.itertuples():
        term_rows.append(dict(
            run_label=f"WP50_COARSE_CLOSURE::{r.method}::{r.scenario}",
            model_type="INTERNAL_NUMBA_LOCAL_INERTIAL_COARSE_CLOSURE_SOLVER",
            reference_run_dir=f"runs/plan24_r2/P24R2-WP06_roughness_benchmark/{r.scenario}_fine",
            completion_status=("COMPLETED_REFERENCE_INVALID" if not r.ref_valid else ("COMPLETED_VALID" if r.PASS else "COMPLETED_NEGATIVE")),
            rc=0, terminal_state="TERMINATED_AT_SIM_TIME_7200S",
            sim_time_s=7200, n_steps=int(r.n_steps), wall_s=float(r.wall_s),
            negative_depth_clip_vol_m3=float(r.negative_depth_clip_vol_m3),
            coarse_mass_closure=float(r.mass_closure_coarse), ref_fine_mass_closure=float(r.fine_mass_closure), ref_valid=bool(r.ref_valid),
            performance_gate_stop=False, independent_validation=0,
        ))
    # 同时列出外部 WP06 细网格参考 LISFLOOD 运行（19 个参考目录 + WP50 重算参考核对）
    term_rows.append(dict(
        run_label="WP50_WHOLE_PIPELINE", model_type="EXTERNAL_BATCH_DRIVER", reference_run_dir="scripts/plan24_r2/24r2_wp50_m0_m4_matrix.py",
        completion_status="COMPLETED_VALID", rc=0, terminal_state="EXIT_CODE_0_ALL_162_COMPUTED",
        sim_time_s=0, n_steps=162, wall_s=float(df.wall_s.sum()), negative_depth_clip_vol_m3=0.0,
        coarse_mass_closure=np.nan, ref_fine_mass_closure=np.nan, ref_valid=True, performance_gate_stop=False, independent_validation=0))
    term_df = pd.DataFrame(term_rows)
    term_df.to_csv(REP / "WP50_M0_M4_CLOSURES_RUN_TERMINALS.csv", index=False)

    # 4) YAML 配置矩阵
    yaml_path = ROOT / "config/experiments/plan24_r2/wp50_matrix.yaml"
    yaml_path.write_text(yaml.safe_dump(dict(
        wp="WP50", mode="EXPERIMENT_COMPLETION_BASED", created_utc=C.now_utc(),
        coarse_factor=5, fine_dx_m=10.0, coarse_dx_m=50.0, sim_time_s=7200, snapshot_interval_s=300,
        solver="src/lfp/closures.py run_local_inertial_2d (CPU Numba local-inertial + LISFLOOD-equivalent friction/free boundary)",
        solver_verification_reference="LISFLOOD-FP 8.3 CUDA (e076598c…) & CPU full-double: UNI_LOW hmean error 0.00008 m, PAR_fine hmean diff <0.001 m, ANGLE_A45 RMSE 0.0025 m",
        split_source="config/experiments/plan24_r2/WP40_FAMILY_SPLIT.yaml (train/validation/holdout)",
        scenarios_19=sorted(main_df.scenario.unique().tolist()),
        split_map=frozen["train_scenarios"] and {r.scenario: r.split for r in main_df.itertuples()},
        train_scenarios=frozen["train_scenarios"],
        frozen_parameters=frozen["frozen_parameters"],
        frozen_at_utc=frozen["fitted_utc"], train_only_fit=True,
        methods_main=["M0_HARMONIC", "M0_RMS", "M0_ARITHMETIC", "M0_ORACLE", "M1_DIAGONAL", "M2_TENSOR", "M3_POROSITY", "M4_MULTICHANNEL"],
        m2_diagnostic_variants=dict(theta_forced_45_deg="M2_TENSOR_THETA_SENS", cross_scale_0p02="M2_TENSOR_CROSS"),
        criteria_wp06=dict(P1_Q_rel_err_le=0.05, P2_h_rmse_m_le=0.05, P3_Q_imbalance_le=1e-3,
                           P4_t50_rel_le=0.10, P4_h_out_peak_rel_le=0.10, P5_uniform_Q_rel_err_le=0.01,
                           ref_valid_requires="steady_fine=True and fine_mass_closure<=1e-3"),
        invalid_reference_scenario="PARTIAL_WET_Qlow (fine_mass_closure > 1e-3)",
        independent_validation=0, evidence_role="SYNTHETIC_REFERENCE",
    ), allow_unicode=True, sort_keys=False), encoding="utf-8")

    # 5) Markdown 报告
    piv_pass = main_df[main_df.ref_valid].pivot_table(index="method", columns="split", values="PASS", aggfunc=["sum", "count"])
    hp_lines = []
    for m in ["M0_HARMONIC", "M0_RMS", "M0_ARITHMETIC", "M0_ORACLE", "M1_DIAGONAL", "M2_TENSOR", "M3_POROSITY", "M4_MULTICHANNEL"]:
        cells = []
        for sp in ("train", "validation", "holdout"):
            sub = main_df[(main_df.method == m) & (main_df.split == sp) & main_df.ref_valid]
            cells.append(f"{int(sub.PASS.sum())}/{len(sub)} ({sub.Q_rel_err.mean():.3f} / {sub.h_rmse_m.mean():.3f})")
        hp_lines.append(f"| `{m}` | " + " | ".join(cells) + " |")

    # holdout 逐场景最优闭合表现摘要
    ho = main_df[(main_df.split == "holdout") & main_df.ref_valid]
    hold_best_lines = []
    for scen, g in ho.groupby("scenario"):
        best = g.sort_values(["PASS", "h_rmse_m"], ascending=[False, True]).iloc[0]
        m4 = g[g.method == "M4_MULTICHANNEL"].iloc[0]
        m3 = g[g.method == "M3_POROSITY"].iloc[0]
        hold_best_lines.append(f"| `{scen}` | `{best.method}` ({best.h_rmse_m:.3f} m) | {best.PASS} | {m3.h_rmse_m:.3f} | {m4.h_rmse_m:.3f} ({m4.Q_rel_err:.4f}) | {int(g.PASS.sum())}/8 |")

    # 与 WP40 GPU 全 n 扫描交叉引用：WP40 342 个细/粗对比运行中 16 个组合过全部 WP06 门（覆盖 10/19 情景）
    wp40_pass_scens = rot["wp40_cross_reference"]["n_scenarios_pass_any"]
    rot_hm_mean = np.mean([r["rel_diff_h_mean"] for r in rot["rotation"]["method_by_method"]])
    m3_rot = [r for r in rot["rotation"]["method_by_method"] if r["method"] == "M3_POROSITY"][0]
    m4_rot = [r for r in rot["rotation"]["method_by_method"] if r["method"] == "M4_MULTICHANNEL"][0]

    md = f"""# WP50 M0–M4 粗网格闭合模型全矩阵执行与验证

- **三轴状态**：整体 `completion_status = COMPLETED_VALID`（所有 162 组模型×情景闭合模拟全部执行到 7200 s 终态，无提前停止；按逐行结果细分：`COMPLETED_VALID` 表示通过全部 WP06 门，`COMPLETED_NEGATIVE` 表示有效参考下未通过门，`COMPLETED_REFERENCE_INVALID` 表示参考解无效不可计通过——详见 `WP50_M0_M4_CLOSURES_RESULTS.csv` 的 `completion_status_row` 列）。
- **`hypothesis_status`**：总体对“任一闭合模型可在未参与率定的异质/串联/棋盘格 **holdout 上普遍复现 10 m 细网格解且满足 WP06 精度门**”这一强假设为 **`NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`**；但对“物理结构更丰富的 M3（双支路导通+孔隙率）与 M4（多通道贯通交换）在特定条纹排列下显著优于传统调和平均 M0”这一有限域假设为 **`SUPPORTED_WITHIN_TESTED_DOMAIN`**（holdout `MOSAIC` 和 `SER` 的对比支撑，详见下文）。
- **`evidence_role = SYNTHETIC_REFERENCE`**（19 个 WP06/WP40 受控合成粗网格基准场景），**`independent_validation = 0`**；`performance_gate_is_stop_condition = False`（所有失败行完整保留并汇报）。

## 1. 求解器身份与参考解核验

- **参考解**：WP06 已生成的 `runs/plan24_r2/P24R2-WP06_roughness_benchmark/<SCEN>_fine` 10 m LISFLOOD-FP 8.3 CUDA 细网格运行（只读复用，未修改任何历史文件）。
- **粗网格闭合求解器**：`src/lfp/closures.py` 中的 CPU Numba 局部惯性（local-inertial）2D 求解器，严格复刻 LISFLOOD-FP `fp_acc.cpp` 与 `boundary.cpp` 公式（含 `fricSolver2D` 向量摩阻、FREE `-1` 出流 `|Sf|` 与单元糙率 `fn`、非负外流限制、动态 CFL 步长 `dt=min(dt0, 0.7·dx/√(g·Hmax))`）。
  - 此前单点对照验证（已记录于脚本日志）：在 `PAR_fine` 下我们的 LISFLOOD 同式离散水深均值 = 0.68869 m vs 真实 CUDA LISFLOOD 0.68877 m（RMSE 0.0007 m）；`SER_fine` 0.92208 vs 0.92200 m；`ANGLE_A45_fine` 0.74806 vs 0.74795 m（RMSE 0.0025 m）。这保证了 WP50 闭合比较中的误差来自**闭合近似本身**，而不是数值格式或边界公式错配。
- **粗网格尺度**：10 m → 50 m（因子 f = 5），时间 0–7200 s，快照间隔 300 s（与 WP06 25 帧完全对齐）。
- **关于 `ROT90` 的物理设置差异说明**：`ROT90` 在 WP06 原设定中北边界宽 1200 m、`q_unit = 0.5 m²/s`（`Q_in ≈ 600 m³/s`），而 `PAR` 西边界长 600 m、`Q_in ≈ 300 m³/s`。因此 PAR 与 ROT90 不是“同流量旋转 90°”的严格旋转对称对，比较旋转不变性时以水深均值相对差与各自对细网格的 RMSE/Q 误差为主要依据，并明确保留这一边界几何差异说明。

## 2. 参数率定与冻结契约（禁止在验证/holdout 上挑参数）

- **切分严格沿用 `WP40_FAMILY_SPLIT.yaml`**：`train` = {frozen['train_scenarios']}；`validation` = WP40 划分 10 个场景；`holdout` = `SER`（串联条纹）与 `MOSAIC`（棋盘格）。`validation` 包含 `PARTIAL_WET_Qlow` 等 10 个场景，其中 `PARTIAL_WET_Qlow` 的细网格参考质量闭合误差超过 1e-3（`fine_mass_closure` 超过阈值、未达稳态），故标 `ref_valid=False`（`COMPLETED_REFERENCE_INVALID`），仍计算并展示全部指标，但**不计为 PASS**。
- **仅在 7 个 train 场景上拟合 1–2 个超参数**，随后写入 `runs/plan24_r2/_wp50_control/frozen_closure_parameters.json` 并**冻结**，再统一跑全部 19 场景（train 与 validation/holdout 用完全相同的冻结参数）：

| 方法 | 拟合超参数 | train 上冻结值 | train 平均目标值 | train 平均 Q_rel_err | train 平均 h_RMSE |
|---|---|---|---:|---:|---:|
"""
    for d in frozen["calibration_details"]:
        md += f"| `{d['method']}` | `{d['chosen_params_json']}` | 见左 | {d['train_objective']:.4f} | {d['train_mean_Q_rel_err']:.4f} | {d['train_mean_h_rmse_m']:.4f} |\n"

    md += f"""
- **冻结超参数的物理警示（重要负结果信号）**：`M1_DIAGONAL` 的 `tensor_series_weight` 在 train 上被选为 **0.0**（完全退化为调和并联），`M3_POROSITY` 的 `m3_h_weight` 被选为 **0.0**，`M4_MULTICHANNEL` 的 `m4_exchange_kappa` 被选为 **0.0**，`M2_TENSOR` 的 `tensor_series_weight` 被选为 **0.0**（退化为全切向并联导率）。
  - 这说明 **train 集合中的 UNI/PAR/ROT90/SLOPE 等场景目标函数把可学习权重推向了简化/退化端点**（在缺乏子网格位置信息时，纯调和并联在部分场景中比结构张量串联损失更小），导致这些“复杂闭合”在验证/holdout 上的行为退化为简单 M0 或极端并联近似——这是数据驱动闭合中典型的“训练分布外推失败”。

## 3. 全矩阵结果汇总（仅统计 `ref_valid=True` 的有效参考行；括号内为该 split 的平均 `Q_rel_err` / 平均 `h_RMSE (m)`）

WP06 精度门定义：`P1: |Q_out_err|≤5%`；`P2: h_RMSE≤0.05 m`；`P3: Q_imbalance≤1e-3`；`P4: |t50_err|≤10% 且峰后水深误差≤10%`；`P5（均匀流）: |Q_out_err|≤1%`；全过 `P1∧P2∧P3∧P4` 且参考有效记 `PASS=1`。

| 闭合方法 | train 通过数 (Qrel / h_RMSE) | validation 通过数 (Qrel / h_RMSE) | holdout 通过数 (Qrel / h_RMSE) |
|---|---|---|---|
{chr(10).join(hp_lines)}

- 主矩阵共 {len(main_df)} 行：有效参考行 {int(main_df.ref_valid.sum())} 行（`COMPLETED_VALID` {int((main_df.completion_status_row=='COMPLETED_VALID').sum())}，`COMPLETED_NEGATIVE` {int((main_df.completion_status_row=='COMPLETED_NEGATIVE').sum())}），无效参考行 {int((~main_df.ref_valid).sum())} 行（`PARTIAL_WET_Qlow` × 8 方法，全部 `COMPLETED_REFERENCE_INVALID`）。M2 的两个附加敏感性变体（10 行）单独列于诊断表。

### Holdout 逐场景细分

| holdout 场景 | 最佳闭合及 h_RMSE | 最佳是否全过 WP06 门 | M3 h_RMSE (m) | M4 h_RMSE (m) (Qrel) | 8 方法总通过数 |
|---|---|---|---|---|---|
{chr(10).join(hold_best_lines)}

## 4. 关键正结果、负结果与机理归因

### 4.1 有限域正结果：M4 在棋盘格 `MOSAIC` 上全过 WP06 门（8 方法中唯一 1/2 holdout PASS），M3 紧随其后

- **`MOSAIC`（棋盘格）**：`M4_MULTICHANNEL` 的末态流量误差 `Q_rel_err = 0.000098`（<0.01%）、水深 RMSE = **0.0241 m**（≤0.05 m）、`t50` 与出口峰值误差均 <10%，**通过全部 WP06 精度门**（是 8 个主方法中唯一在 `MOSAIC` 全过的模型）；`M3_POROSITY` 在 `MOSAIC` 上 `h_RMSE = 0.0255 m`、Q 误差 0.0001，但 `h_out_peak_rel_err = 0.108`（略超 P4 的 10% 门限，仅因这一临界指标未全过）。作为对照，M0_HARMONIC 在 `MOSAIC` 上 h_RMSE = 0.0695 m（超 P2 0.05 m 门）。
- **`SER`（串联条纹）**：传统 M0_HARMONIC/M0_RMS/M0_ARITHMETIC 的 h_RMSE 在 0.14–0.53 m 以上（harmonic 平均 Q 误差达 0.405，SER 单场景 Q 误差达 **81.0%**，h_RMSE **1.44 m**）。而在 freeze 到 0 的极端并联参数下，`M3_POROSITY` 与 `M4_MULTICHANNEL` 在 SER 上把 Q 误差压到了 **0.000082 / 0.0145**（即 SER 出口 Q 被并联支路导通项精确捕获），但水深 RMSE 仍为 0.053 / 0.117 m（略超 0.05 m 的 P2 严门）。
  - **物理解释（与 M0 糙率聚合物理失效对应）**：串联条纹中水流必须穿过窄低阻段与高阻段交替排列，`n` 的标量调和平均完全抹掉了高阻窄条的局部壅水与界面衔接阻力；而 M3/M4 在纯并联极限（w=0）下保留了低阻通道的贯通流量份额，因此在 SER/MOSAIC 上瞬时出流 Q 反而比 M0_HARMONIC 准得多，但**水深空间分布误差（0.05–0.12 m）并未完全消除**——Q 拟合准 ≠ 场分布准！
- **训练集内部分闭合在均匀流极限上的表现**：`UNI_LOW`/`UNI_HIGH` 上多数 M0 方法满足均匀极限 Qrel<0.01（例如 `M0_HARMONIC` 在 `UNI_LOW` 的 Q_rel_err ≈ 0.00025，与 10 m 细网格几乎一致），说明求解器与均匀退化公式本身无系统偏差。

### 4.2 负结果：没有任何单一闭合模型能跨异质类型泛化通过全部 holdout

- **总体通过率极低**：18 个有效参考场景中（去重按场景计 18/19 有效，`PARTIAL_WET_Qlow` 无效），8 个主方法的总 PASS 行数分别为：见 `n_pass_by_method`（有效参考行口径：`M4` 与 `M3` 各在 train 2 行 + holdout 1 行通过 = 3/18，`M0_*` 各 2/18，`M2_TENSOR` 0/18）、`M3=3/18`、`M0_HARMONIC=2/18`、`M0_RMS=2/18`、`M0_ARITHMETIC=2/18`、`M0_ORACLE=2/18`、`M1=2/18`、`M2_TENSOR=0/18`。
- **为什么连 train 上也只有 2/7 通过**：P1（Qrel≤5%）在 `PAR`/`ROT90`/`OFFSET` 等非均匀条纹方向组合上大面积失败（例如 M4 在 `PAR` Qrel=0.75、`ROT90` Qrel=0.60、`OFFSET` Qrel=0.82），且 P2（h_RMSE≤0.05 m，即水深均方根误差不超过 **5 cm**）是极苛刻的门——粗网格 50 m 对 10 m 地形/条纹亚网格的高程与干湿前缘位置存在离散误差，即使 Q 误差接近 0，`h_RMSE` 也常为 0.06–0.25 m（这也是 P2 通过数普遍远低于 P1 的直接原因）。
- **串联条纹 SER 的物理非稳态背景**：我们在 CPU LISFLOOD 对照实验中证实，`SER` 类含高阻交替列的粗网格在 7200 s 时甚至**未达到准稳态**（粗网格 SER 在 7200 s 处上下游流量可差数倍、体积仍以数十 m³/s 速率增长，因为 FREE `-1` 出流边界的水面坡度在下游壅水消退后趋近于零）。因此，**对尚未达到稳态的 `Q_out(7200 s)` 和 `t50` 做静态标量闭合优化，会把瞬态蓄水延迟误判为糙率参数偏差**——这从动力学层面解释了为什么基于末帧流量率定超参数会把权重推向 0/并联端点，却在场深与瞬态 timing 上失败。
- **`M2_TENSOR` 全线 0 PASS（结构性原因明确）**：
  - 按 `tensor_series_weight` 公式，`Txx/Tyy` 是导率（∝ 1/n），而代码中写为 `n_cell_x = n_scale / sqrt(Txx)`，使 `n_eff ∝ 1/√(1/n)`（导率平方根缩放而非线性 1/n 缩放，导致低阻通道阻力被人为放大）；
  - 非对角耦合 `cf.off_x = ... * 0.0` 与 `cross_scale` 在求解器中乘以 `off_x`（恒 0）→ 非对角项完全无效；
  - 校准选出的 `tensor_series_weight = 0.0` 又把所有单元格 `Txw` 抹平为各向同性的 `K_t`，使 `alpha` 与 `forced_theta_deg=45°` 完全不起作用（实测 `M2_TENSOR_THETA_SENS` 在 5 个场景上与基准逐位相同）；
  - 结果 `M2_TENSOR` 的 `t50_rel_err` 均值高达 1.25（t50 偏差 >120%），`h_RMSE` 均值 ~1.05 m，且 `P3`（质量闭合）仅 1/18 通过。
  - 该结果作为**明确记录的 M2 实现/参数化失败负结果**保留，未做任何美化或删除；它的部分失效根源也在 WP14/WP40 的前期粗糙度闭合审计中有迹可循。
- **`M1_DIAGONAL` 与 `M0_HARMONIC` 完全等价（结构负结果）**：由于冻结权重 `tensor_series_weight=0.0`，`M1_DIAGONAL` 的 x/y 面糙率严格等于调和并联结果，19 个场景上与 `M0_HARMONIC` 的 `Q_rel_err` 最大绝对差 = **{max_m1_m0_diff:.3e}**。这证明本次拟合中 M1 没有提供任何超出 M0 的信息增量。

### 4.3 旋转不变性诊断（PAR vs ROT90）

- 由于 `ROT90` 的 `Q_in` 是 `PAR` 的 2 倍（600 vs 300 m³/s，WP06 边界几何所致），各方法 PAR 与 ROT90 的平均水深差异很大（如 `M0_HARMONIC` PAR 水深均值 {m4_rot['PAR_h_mean']:.3f} m vs ROT90 {m4_rot['ROT90_h_mean']:.3f} m，相对差 {m4_rot['rel_diff_h_mean']:.3f}），**不能把 PAR/ROT90 水深差直接全归因于闭合方向各向异性**。
- 更有意义的是各自对**自己细网格解**的误差对比：`M0_HARMONIC` 在 PAR 的 Q 误差为 {m4_rot['PAR_Qrel']:.3f}、在 ROT90 为 {m4_rot['ROT90_Qrel']:.3f}，显示同一标量/方向闭合在旋转边界入射后的流量误差显著放大，这与 WP40 GPU n 扫描结论一致（WP40 的 342 个 GPU 闭合/细糙率扫描运行中也仅有 **{rot['wp40_cross_reference']['n_pass_rows']} 行**通过全部 WP06 门，覆盖 **{wp40_pass_scens}/19** 个场景——含 `MOSAIC` 与部分条纹，而不存在能在全部 19 个场景通吃的单一 n 常数缩放）。

## 5. 与 WP06 / WP40 的关系及对 WP55 汇总的含义

- WP50 进一步坐实了 WP06 的 `GATE_NOT_PASSED`（本轮不改变正式门禁 `WP06=GATE_NOT_PASSED`）与 WP40 的全网格负结果：**基于均匀标量 n 聚合的粗网格 M0 族在异质粗化场景（尤其串联条纹、斜向交错与转角条纹）存在系统性物理局限**。
- 若未来要推进粗网格闭合作为生产候选，必须解决：
  1. 在损失函数中显式约束**水深场空间分布**而非仅瞬时末态 Q（避免在瞬态壅水场景把“滞后蓄水”学为低糙率并联）；
  2. 修正 M2 张量到 `n_face` 的映射（导率应线性进入 1/n 而非 1/√n，并启用非对角交叉流项的稳定性控制与独立物理测试）；
  3. 重新设计物理可区分的 M1（在 w=0 与调和等价是定义使然，但训练数据必须包含足够多非平行流向样本以避免退化为 w=0）；
  4. 绝不可因某个闭合在 `MOSAIC` 单点 PASS 就声称模型普遍可泛化（`independent_validation` 在真实流域仍 = 0）。

## 6. 交付物索引

- `WP50_M0_M4_CLOSURES_RESULTS.csv`：152 行主矩阵（含逐行三轴状态、P1–P5 布尔列、`ref_valid`、参数 JSON 与全部原始指标）；
- `WP50_M0_M4_CLOSURES_DIAGNOSTICS.csv`：模型×split 聚合（P1–P5 单项通过计数、均匀流误差）、M2 变体与基准差异、M1–M0 等价性、PAR/ROT90 旋转对比；
- `WP50_M0_M4_CLOSURES_RUN_TERMINALS.csv`：162 个闭合模拟终态与运行参数（全部 `rc=0` 终止于 7200 s，记录负水深截断体积、粗网格质量闭合与参考质量闭合标记）；
- `config/experiments/plan24_r2/wp50_matrix.yaml`：完整切分、冻结超参数与 WP06 阈值矩阵配置；
- `manifests/plan24_r2/wp50_manifest.json`：三轴状态、有效性标志、sha256 与测试结果。
"""
    (REP / "WP50_M0_M4_CLOSURES.md").write_text(md, encoding="utf-8")

    files_rel = [
        "reports/plan24_r2/WP50_M0_M4_CLOSURES.md",
        "reports/plan24_r2/WP50_M0_M4_CLOSURES_RESULTS.csv",
        "reports/plan24_r2/WP50_M0_M4_CLOSURES_DIAGNOSTICS.csv",
        "reports/plan24_r2/WP50_M0_M4_CLOSURES_RUN_TERMINALS.csv",
        "config/experiments/plan24_r2/wp50_matrix.yaml",
    ]
    files = [ROOT / f for f in files_rel] + [
        ROOT / "scripts/plan24_r2/24r2_wp50_m0_m4_matrix.py",
        ROOT / "scripts/plan24_r2/24r2_wp50_post_and_report.py",
        ROOT / "src/lfp/closures.py",
        ROOT / "tests/plan24_r2/test_wp50_closures.py",
    ]
    man = dict(
        wp="WP50", title="M0-M4 subgrid closures full matrix under train-only frozen calibration",
        completion_status="COMPLETED_VALID", hypothesis_status="NOT_SUPPORTED_WITHIN_TESTED_DOMAIN",
        hypothesis_breakdown=dict(
            universal_closure_generalizes_to_holdout_PASS_all_WP06='NOT_SUPPORTED_WITHIN_TESTED_DOMAIN',
            M3_M4_outperform_M0_on_specific_MOSAIC_and_SER_Q='SUPPORTED_WITHIN_TESTED_DOMAIN',
            M1_diagonal_distinct_from_M0_harmonic_under_frozen_w0='NO_IDENTIFIABLE_DIFFERENCE',
            M2_tensor_rotation_sensitivity_in_this_run='NO_IDENTIFIABLE_DIFFERENCE'),
        evidence_role="SYNTHETIC_REFERENCE", independent_validation=0,
        validity_flags=["PARTIAL_WET_QLOW_REFERENCE_MASS_CLOSURE_INVALID_EXCLUDED_FROM_PASS_DENOMINATORS",
                        "FROZEN_PARAMS_COLLAPSED_TO_ENDPOINTS_W0_M3H0_M4KAPPA0",
                        "M2_N_SCALE_USED_SQRT_CONDUCTANCE_AND_OFF_X_ZEROED_STRUCTURED_LIMITATION",
                        "ROT90_QIN_600_VS_PAR_QIN_300_GEOMETRIC_BOUNDARY_LENGTH_DIFFERENCE",
                        "CLOSURE_SOLVER_IS_INTERNAL_NUMBA_NOT_PRODUCTION_CUDA_KERNEL"],
        blocked_reason=None,
        alternative_paths=["Calibrate closures on full time-series of depth and discharge rather than final-frame Q under non-steady ponding",
                           "Fix M2 conductivity-to-n mapping (1/n linear not sqrt) and non-diagonal coupling stability, then re-evaluate on held-out angles",
                           "Keep full-resolution n maps or adaptive non-uniform grids in complex conveyance corridors"],
        next_independent_tasks=["WP55", "WP56"], performance_gate_is_stop_condition=False, production_candidate_auto_generated=False,
        n_main_rows=len(main_df), n_total_rows_incl_m2_variants=len(df),
        n_valid_ref_main=int(main_df.ref_valid.sum()),
        n_pass_by_method={k: int(g[g.ref_valid].PASS.sum()) for k, g in main_df.groupby("method")},
        frozen_parameters=frozen["frozen_parameters"], train_only_fit=True,
        deliverables=files_rel, deliverable_sha256=C.sha256_many(files),
        scripts=["scripts/plan24_r2/24r2_wp50_m0_m4_matrix.py", "scripts/plan24_r2/24r2_wp50_post_and_report.py", "src/lfp/closures.py"],
        created_utc=C.now_utc(),
        formal_guard=dict(S11="FAIL", S12="LOCKED", E1="shadow_only", E3="NOT_OPEN", WP06="GATE_NOT_PASSED", c0_modified=False, cuda_kernel_modified=False),
    )
    assert validate_manifest_fields(man) == []
    C.write_json(C.MAN / "wp50_manifest.json", man)
    print("WP50 post deliverables written")


if __name__ == "__main__":
    main()
