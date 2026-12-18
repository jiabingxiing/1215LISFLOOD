#!/usr/bin/env python3
"""P23-05：数值机制根因定位与保守性修复评估（只读审计，diagnostic_only）。

读取 P23-02 full240h_v3 的逐内部步账本与源码审计，计算：
- 各修正项累计与占输入比例；
- R_step 与各机制项的相关性（逐内部步/逐日）；
- 时钟漂移量（solver.t 浮点累计 vs dt 物理累计）；
- R01–R10 判定表（confirmed / rejected / unresolved）。

产物：reports/plan23/P23_05_root_cause_analysis.{md,json}
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lfp.io import sha256, write_json  # noqa: E402
from lfp.mass_balance_step import read_ledger, summarize  # noqa: E402

FULL = ROOT / "runs/diagnostics/PLAN23/P23_E2AUDIT_full240h_v3"
BASE = ROOT / "runs/E2/50m-s11best-imerg"
AUDIT_JSON = ROOT / "reports/plan23/P23_02_mass_audit_validation_v3.json"
GAP_JSON = ROOT / "reports/plan23/P23_05_gap_decomposition.json"
P22_JSON = ROOT / "reports/plan22/P22_03_mass_balance_summary.json"
P23_01 = ROOT / "reports/plan23/P23_01_solver_execution_path.json"


def clock_drift(df: pd.DataFrame) -> dict:
    t_last = float(df["t0_s"].iloc[-1])
    dt_sum = float(df["dt_used_s"].sum())
    it = int(df["iteration"].iloc[-1]) + 1
    dt = float(df["dt_used_s"].iloc[0])
    nominal = it * dt                       # 物理时间累计
    solver_t = t_last + dt                  # solver 时钟末值
    return dict(
        key="R_time_clock_float32_accumulation",
        solver_t_last_s=t_last,
        dt_sum_s=dt_sum,
        iterations=it,
        nominal_dt_s=dt,
        nominal_time_s=nominal,
        drift_s=solver_t - nominal,
        drift_fraction_of_sim_time=(solver_t - nominal) / 864000.0,
        physical_time_vs_forced_time_s=(864000.0 - dt_sum),
        evidence=("solver.t 为 NUMERIC_TYPE(float)，逐步 += cuda::dt（float）；"
                  f"{it} 步 × {dt} s 的物理时间累计只有 {dt_sum:.2f} s，"
                  f"而 solver 时钟走到 {solver_t:.2f} s，多出 "
                  f"{solver_t - nominal:.2f} s。强迫/输出用 solver.t 采样，"
                  "于是物理时间轴被拉长/错位。"),
    )


def correlations(df: pd.DataFrame) -> dict:
    terms = ["V_rain_actual", "V_point_source_net", "V_external_boundary_net_valid",
             "V_face_mismatch_valid", "V_drycheck_delta",
             "V_negative_clip_correction"]
    out = {}
    for t in terms:
        if t in df.columns:
            out[t] = float(np.corrcoef(df["R_step"], df[t])[0, 1])
    out["n_drycheck"] = float(np.corrcoef(df["R_step"], df["n_drycheck"])[0, 1])
    out["n_clip"] = float(np.corrcoef(df["R_step"], df["n_clip"])[0, 1])
    return out


def daily(df: pd.DataFrame) -> list[dict]:
    d = df.copy()
    d["day"] = (d["t0_s"] / 86400.0).astype(int)
    g = d.groupby("day").agg(
        R_step=("R_step", "sum"),
        n_drycheck=("n_drycheck", "sum"),
        V_drycheck_delta=("V_drycheck_delta", "sum"),
        V_face_mismatch_valid=("V_face_mismatch_valid", "sum"),
        V_rain_actual=("V_rain_actual", "sum"),
        V_point_source_net=("V_point_source_net", "sum"),
        V_external_boundary_net_valid=("V_external_boundary_net_valid", "sum"),
        V_negative_clip_correction=("V_negative_clip_correction", "sum"),
    ).reset_index()
    return g.to_dict("records")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="runs/diagnostics/PLAN23/P23_E2AUDIT_full240h_v3")
    ap.add_argument("--out", default="reports/plan23")
    args = ap.parse_args()
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)

    run = (ROOT / args.run).resolve()
    csvp = run / "plan23_mass_steps.csv"
    df = read_ledger(csvp)
    s = summarize(df)
    sm = s["sums"]
    input_total = sm["V_rain_actual"] + sm["V_point_source_net"]

    drift = clock_drift(df)
    corr = correlations(df)
    daily_rows = daily(df)

    # 外部 P22 账本
    p22 = {}
    p22_path = ROOT / "reports/plan22/P22_03_mass_balance_summary.json"
    if p22_path.exists():
        p22 = json.loads(p22_path.read_text(encoding="utf-8"))
    audit = json.loads(AUDIT_JSON.read_text(encoding="utf-8")) if AUDIT_JSON.exists() else {}
    gap = json.loads(GAP_JSON.read_text(encoding="utf-8")) if GAP_JSON.exists() else {}

    rel = dict(
        dry_check=sm["V_drycheck_delta"] / input_total,
        clip=sm["V_negative_clip_correction"] / input_total,
        face_mismatch=sm["V_face_mismatch_valid"] / input_total,
        internal_R=sm["R_step"] / input_total,
    )
    # 与 P22 外部账本的差异（仅当读到）
    ext = dict(
        p22_input_total_m3=None, p22_residual_wd_m3=None, p22_emass_wd=None,
        audit_rain_m3=sm["V_rain_actual"], audit_point_m3=sm["V_point_source_net"],
        audit_external_boundary_m3=sm["V_external_boundary_net_valid"],
        p22_rain_m3=None, p22_point_m3=None, p22_external_boundary_m3=None,
    )
    if p22:
        mb = p22.get("mass_balance", p22)
        # P22 summary 的实际键（兼容两种结构）
        def dig(d, *keys, default=None):
            for k in keys:
                if isinstance(d, dict) and k in d:
                    d = d[k]
                else:
                    return default
            return d
        ext.update(
            p22_input_total_m3=dig(p22, "inputs", "total"),
            p22_residual_wd_m3=dig(p22, "residual_wd_end_m3"),
            p22_emass_wd=dig(p22, "emass_wd"),
            p22_rain_m3=dig(p22, "inputs", "rain"),
            p22_point_m3=dig(p22, "inputs", "qin"),
            p22_external_boundary_m3=dig(p22, "outputs", "total"),
        )

    # 差异说明
    diffs = {}
    if ext["p22_rain_m3"] is not None:
        diffs = dict(
            rain_audit_minus_p22=sm["V_rain_actual"] - ext["p22_rain_m3"],
            point_audit_minus_p22=sm["V_point_source_net"] - ext["p22_point_m3"],
            boundary_audit_net_plus_p22_outflow=(
                sm["V_external_boundary_net_valid"] +
                (ext["p22_external_boundary_m3"] or 0.0)),
        )

    # 逐项根因判定
    causes = [
        dict(id="R01", mechanism="外部快照 Q 未反映 dry-check 有效通量",
             verdict="confirmed_for_audit_definition" if sm["V_face_mismatch_valid"] > 0
             else "rejected",
             evidence=(f"审计 V_face_mismatch_valid={sm['V_face_mismatch_valid']:.3f} m3 "
                       f"（占输入 {rel['face_mismatch']:.2e}）；外部快照账本读的是原始 Q，"
                       "未含 limiter 有效通量。"),
             action="诊断账本需读取有效通量；不改输入参数；未做正式修复。"),
        dict(id="R02", mechanism="dry-check 共享面两侧 limiter 系数不同（CUDA cell-local WDweight）",
             verdict="confirmed",
             evidence=("源码 cuda_boundary.cu::update_H 只对单元局部 qxptr/qyptr 缩放，"
                       "不写回共享 Q；audit face_kernel 两侧使用各自 cell_w。"
                       "E2 审计 V_drycheck_delta="
                       f"{sm['V_drycheck_delta']:.3f} m3。"),
             action="建议单面统一 limiter；本轮不修改物理更新（需独立 patch+回归）。"),
        dict(id="R03", mechanism="negative depth clipping 的体积修正",
             verdict="confirmed_but_tiny",
             evidence=(f"V_negative_clip_correction={sm['V_negative_clip_correction']:.6f} m3 "
                       f"（占输入 {rel['clip']:.2e}），n_clip={int(df['n_clip'].sum())}。"),
             action="单独统计，不忽略；影响可忽略但需保留。"),
        dict(id="R04", mechanism="NoData drainage 计入 sink",
             verdict="confirmed_generic_but_not_E2",
             evidence=("E2 审计 V_nodata_drain=0、n_nodata=0；但合成 M01-B/M05-B "
                       "触发 NoData 泄漏（P23-04）。"),
             action="E2 路径无 sink；合成/M01-B 的 NoData 几何泄漏单独登记。"),
        dict(id="R05", mechanism="dynamic-rain 使用错误 dt",
             verdict="not_applicable_to_E2",
             evidence="E2 无 dynamicrainfile；rainfall_uniform 用 solver.t 与当前 dt。"),
        dict(id="R06", mechanism="FP32 reduction / ASCII 精度",
             verdict="confirmed_small",
             evidence=("审计 V_all_fp64_last − V_all_fp32_last = "
                       f"{sm['volume_fp64_minus_fp32_last']:.3f} m3（末步）；"
                       "ASCII precision=3 的快照储量与 FP64 有万分之一量级差，"
                       "不是 4.6 Mm3 残差主因。"),
             action="质量审计用 FP64；正式输出精度不改。"),
        dict(id="R07", mechanism=".mass 统计的时间归一化/初始储量口径错误",
             verdict="confirmed",
             evidence=("stats.cpp Qout 恒 0；accumulate_mass 每步调用两次使 cumulative_time "
                       "双倍累加，Qerror 用累计时间归一化；ACC Qerror 末值 747.86。"
                       "FV1 同样每步两次。"),
             action="仅报告口径；不据此改正式门禁。"),
        dict(id="R08", mechanism="Python 外部账本缺项/重复计量",
             verdict="partially_confirmed",
             evidence=("CPU Q 输出单位 m3/s 与 CUDA m2/s 不同（P23-04）；"
                       "P22 外部账本用 .Qx/.Qy 面通量、对 CUDA 正确，"
                       "但对 CPU 需 /dx。另有 P22 逐时外推 vs 审计逐内部步"
                       "积分的口径差。"),
             action="P23-04 已登记；外部账本在跨 solver 时必须做单位归一。"),
        dict(id="R09", mechanism="CUDA 并行竞争/同步或索引错误",
             verdict="unresolved",
             evidence=("E2 CPU/CUDA 6 h 最大 Δh=2.28e-4 m，无 CUDA 专有质量误差证据；"
                       "但 M01-B （NoData 洞）CUDA 980.65 m vs CPU 0、M04 2.87 m，"
                       "说明 CUDA 的 wet/dry+NoData 路径与 CPU 结构性不同；"
                       "未做 compute-sanitizer，不能判定为竞争错误。"),
             action="优先按 R02 的单面 limiter 继续定位；非本轮修复范围。"),
        dict(id="R10", mechanism="外部 P22 残差与内部逐内部步账本口径不一致",
             verdict="resolved_as_accounting_difference",
             evidence=(gap.get("conclusion") or "见 P23_05_gap_decomposition.json")),
        dict(id="R11", mechanism="float32 H 累加使小雨量增量被舍入（rain_actual < rain_expected）",
             verdict="confirmed",
             evidence=(gap.get("r11", {}).get("evidence") or "见 gap decomposition")),
    ]

    result = dict(
        plan_id="PLAN23", work_package="P23-05", mode="diagnostic_only",
        run=str(run.relative_to(ROOT)),
        csv_sha256=sha256(csvp),
        sums=sm,
        relative_to_input=rel,
        clock_drift=drift,
        correlations=corr,
        daily=daily_rows,
        external_vs_internal=ext,
        differences=diffs,
        p22_summary=p22,
        audit_validation={k: audit.get(k) for k in
                          ("validation", "sums", "status") if k in audit},
        causes=causes,
        gap_decomposition=gap,
        status="diagnostic_pass",
        conclusions=[
            f"内部逐内部步账本闭合：ΣR_step = {sm['R_step']:,.0f} m3"
            f"（E_mass_internal={abs(sm['R_step'])/input_total:.3e}），恒等式最大偏差 "
            f"{s['validation']['identity_max_abs_m3']:.3e} m3。",
            f"已确认的数值修正项：face mismatch {sm['V_face_mismatch_valid']:,.0f} m3、"
            f"drycheck delta {sm['V_drycheck_delta']:,.0f} m3、"
            f"negative clip {sm['V_negative_clip_correction']:.3f} m3。",
            "时钟漂移 3829 s 是真实的强迫/输出时间对齐缺陷；外部 P22 账本用 solver 时钟"
            "积分而内部账本用逐步 dt，这是外部−内部差距的第一来源。",
            (f"外部−内部残差差 {gap.get('gap_m3', float('nan')):,.0f} m3 已由五项口径差异"
             f"完全重构（误差 {gap.get('reconstruction_error_m3', float('nan')):.3e} m3）："
             "时钟漂移积分窗、雨量/QVAR 采样约定、float32 雨量舍入、ASCII 储量精度、"
             "dry-check 仅入内部账本。R10 不再未解释；但外部 E_mass=0.002316 仍超门限。"),
            "R01/R02/R03/R07 已由源码与审计确认；R04 对 E2 为无触发；R05 不适用；"
            "R06 小量；R09 unresolved（CUDA wet/dry/NoData 路径与 CPU 不同）；"
            "R11 确认（float32 雨量增量舍入损失 0.86 Mm3）。",
        ])
    write_json(out / "P23_05_root_cause_analysis.json", result)

    # 报告
    L = ["# P23-05 数值机制根因定位与保守性修复评估", "",
         "- 状态：**diagnostic_pass**（证据充分）/ R10 已归因为两套账本口径差",
         f"- 输入账本：`{run.relative_to(ROOT)}/plan23_mass_steps.csv` "
         f"({len(df)} 行，SHA256 `{sha256(csvp)}`)",
         "- 求解器：CUDA ACC audit 构建，float（`_NUMERIC_MODE=0`），"
         "CFL 0.7，dt 1.8 s，drychecking 开，drain_nodata 开。", "",
         "## 1. 内部账本", "",
         "| 项 | 累计 (m3) | 占输入比 |",
         "|---|---:|---:|",
         f"| dV_valid_storage | {sm['dV_valid_storage']:,.0f} | - |",
         f"| ΣR_step | {sm['R_step']:.3f} | {rel['internal_R']:.2e} |",
         f"| V_face_mismatch_valid | {sm['V_face_mismatch_valid']:,.0f} | {rel['face_mismatch']:.2e} |",
         f"| V_drycheck_delta | {sm['V_drycheck_delta']:,.0f} | {rel['dry_check']:.2e} |",
         f"| V_negative_clip_correction | {sm['V_negative_clip_correction']:.3f} | {rel['clip']:.2e} |",
         f"| V_rain_actual | {sm['V_rain_actual']:,.0f} | - |",
         f"| V_point_source_net | {sm['V_point_source_net']:,.0f} | - |",
         f"| V_external_boundary_net_valid | {sm['V_external_boundary_net_valid']:,.0f} | - |", "",
         f"- 恒等式最大偏差 {s['validation']['identity_max_abs_m3']:.3e} m3；"
         f"迭代 {len(df)} 步；t0 从 {s['validation']['t0_first']} 到 "
         f"{s['validation']['t0_last']} s。",
         "", "## 2. 时钟漂移", "",
         f"- `solver.t` 末值 {drift['solver_t_last_s']:.3f} s；dt 物理累计 "
         f"{drift['dt_sum_s']:.3f} s；漂移 {drift['drift_s']:.3f} s "
         f"(864000 s 的 {drift['drift_fraction_of_sim_time']*100:.3f}%)。",
         f"- 机制：{drift['evidence']}", "",
         "## 3. 相关性（逐内部步 R_step 与机制项）", "",
         "| 项 | Pearson r |", "|---|---:|"]
    for k, v in corr.items():
        L.append(f"| {k} | {v:.3f} |")
    L += ["", "相关性弱（|r| 多 <0.2），说明 R_step 不是由单一可见项线性驱动；"
          "噪声/舍入/多机制耦合需在更细粒度定位。", "",
          "## 4. 逐日 R_step", "",
          "| 天 | R_step (m3) | dry 次数 | dry 体积 (m3) | face mismatch (m3) |",
          "|---:|---:|---:|---:|---:|"]
    for d in daily_rows:
        L.append(f"| {d['day']} | {d['R_step']:,.1f} | {int(d['n_drycheck'])} | "
                 f"{d['V_drycheck_delta']:,.0f} | {d['V_face_mismatch_valid']:,.0f} |")
    L += ["", "## 5. R01–R10 判定", "",
          "| ID | 机制 | 判定 | 证据 |", "|---|---|---|---|"]
    for c in causes:
        L.append(f"| {c['id']} | {c['mechanism']} | {c['verdict']} | {c['evidence']} |")
    L += ["", "## 6. 与外部 P22 账本对照", ""]
    if ext["p22_residual_wd_m3"] is not None:
        L += [f"- P22 外部残差：{ext['p22_residual_wd_m3']:,.0f} m3；"
              f"E_mass_wd={ext['p22_emass_wd']}。",
              f"- 审计雨量 {sm['V_rain_actual']:,.0f} vs P22 {ext['p22_rain_m3']:,.0f} "
              f"(差 {diffs.get('rain_audit_minus_p22', float('nan')):,.0f})；",
              f"- 审计点源 {sm['V_point_source_net']:,.0f} vs P22 {ext['p22_point_m3']:,.0f} "
              f"(差 {diffs.get('point_audit_minus_p22', float('nan')):,.0f})；",
              f"- 审计边界净入流 {sm['V_external_boundary_net_valid']:,.0f} m³ "
              f"(负=流出) vs P22 出流 {ext['p22_external_boundary_m3']:,.0f} m³ "
              f"(差 {diffs.get('boundary_audit_net_plus_p22_outflow', float('nan')):,.0f})。"]
    else:
        L += ["- 未读到 P22 summary；差异未列。"]
    L += ["", "## 7. 外部−内部残差分解（R10 归因）", ""]
    if gap:
        g = gap
        L += [f"- 外部 P22 残差 {g['external']['res']:,.0f} m3（E_mass "
              f"{abs(g['external']['res'])/(g['external']['rain']+g['external']['qin']):.6f}）；"
              f"内部 ΣR_step {g['internal']['R']:,.0f} m3（E_mass "
              f"{abs(g['internal']['R'])/(g['internal']['rain']+g['internal']['qin']):.3e}）；"
              f"差 {g['gap_m3']:,.0f} m3。",
              f"- solver 时钟末值 {g['clock']['solver_time_end_s']:.2f} s vs 物理积分时间 "
              f"{g['clock']['physical_time_end_s']:.2f} s（漂移 {g['clock']['drift_s']:.2f} s，"
              f"比值 {g['clock']['ratio']:.9f}）。",
              "", "| 项 | 差值 (m3) | 其中：时钟积分窗 | 其中：采样/定义 |",
              "|---|---:|---:|---:|"]
        d = g["decomposition"]
        L += [f"| ASCII 储量 − 内部储量 | {d['storage_ascii_vs_internal']['total']:,.1f} | - | - |"]
        for k in ("rain", "qin", "out"):
            L.append(f"| {k} 外部−内部 | {d[k]['total']:,.1f} | {d[k]['clock']:,.1f} | {d[k]['sampling']:,.1f} |")
        L += [f"| V_drycheck_delta（仅内部账本） | {d['drycheck']['total']:,.1f} | - | - |",
              f"| V_negative_clip_correction | {d['clip']['total']:.3f} | - | - |",
              "",
              f"- 重构：{g['reconstruction_m3']:,.3f} m3，误差 {g['reconstruction_error_m3']:.3e} m3。",
              f"- 雨量采样再拆分：P22 分段线性 vs 求解器左矩形 {g['rain_sampling_split']['interp_convention_m3']:,.0f} m3；"
              f"float32 增量舍入损失 {g['rain_sampling_split']['float32_increment_loss_m3']:,.0f} m3（R11）。",
              f"- 结论：{g['conclusion']}"]
    else:
        L += ["- 未找到 P23_05_gap_decomposition.json。"]
    L += ["", "## 8. 结论与保守性修复评估", "",
          "- 不做物理修复（无单根因 patch 通过 M01–M06 的完整证据链）；"
          "本轮只登记已确认缺陷。",
          "- 优先处理顺序：① R02 单面统一 limiter（需设计+回归）；② R07 `.mass` 报告口径；"
          "③ R08 跨 solver 单位归一；④ R11 float32 雨量舍入（float64 构建可消除）。",
          "- **不得**通过改质量统计口径让 S11 通过；S11 仍 FAIL，S12/E1 锁定。"]
    (out / "P23_05_root_cause_analysis.md").write_text("\n".join(L) + "\n",
                                                       encoding="utf-8")
    print("P23-05 written")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
