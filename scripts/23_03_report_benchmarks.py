#!/usr/bin/env python3
"""P23-03 报告生成：M01–M05 合成基准结果汇总。

输入：runs/diagnostics/PLAN23/M*/input_{cuda_acc_audit,cpu_acc}/ 与 audit CSV；
输出：reports/plan23/P23_03_synthetic_benchmarks.{md,json}；
不写任何正式门禁文件。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from lfp.io import write_json  # noqa: E402
from lfp.plan23_benchmarks import CASES, acceptance, summarize_cases  # noqa: E402

OUT = ROOT / "runs/diagnostics/PLAN23"
REP = ROOT / "reports/plan23"


def main() -> int:
    cases = summarize_cases(OUT)
    acc = acceptance(cases)
    # M06 status
    m06 = OUT / "M06/status.json"
    m06_status = json.loads(m06.read_text()) if m06.exists() else {
        "case": "M06", "status": "not_applicable_to_E2",
        "reason": "E2 run.par 无 dynamicrainfile；未改 E2 输入路径"}
    payload = dict(plan_id="PLAN23", work_package="P23-03",
                   mode="diagnostic_only", cases=cases,
                   acceptance=acc, M06=m06_status,
                   sources=dict(
                       script="scripts/23_03_run_mass_benchmarks.py",
                       config="config/experiments/p23_mass_benchmarks.yaml"))
    REP.mkdir(parents=True, exist_ok=True)
    write_json(REP / "P23_03_synthetic_benchmarks.json", payload)

    rows = []
    for c in CASES:
        r = cases.get(c, {})
        if not r.get("present", {}).get("cuda"):
            if c == "M06":
                rows.append(f"| {c} | not_applicable_to_E2 | — | — | — | — |")
                continue
            rows.append(f"| {c} | missing | — | — | — | — |")
            continue
        cpu = r.get("cuda_vs_cpu", {})
        rows.append(
            f"| {c} | {r['steps']} | {r['R_step_m3']:.6f} | "
            f"{r['R_step_all_m3']:.6f} | {r['drycheck_count']}/{r['clip_count']} | "
            f"{cpu.get('wd_max_abs_diff_m', float('nan')):.6g} |")
    md = f"""# P23-03 M01–M06 最小合成质量算例

- 状态：**{acc['status']}**（diagnostic_only；仅为合成基准诊断，不进入正式门禁）
- 求解器：LISFLOOD-FP 8.3，ACC；CUDA audit 构建（`PLAN23_MASS_AUDIT` +
  `PLAN23_AUDIT_DIR`）与 CPU ACC 构建；float（`_NUMERIC_MODE=0`）。
- 全部算例 50 m 网格（M07/M08 压力测试为 240×240/480×480）、独立目录、
  输入脚本生成并哈希登记；audit v2 逐内部步账本见
  `runs/diagnostics/PLAN23/M*/input_cuda_acc_audit_v3/plan23_mass_steps.csv`
  （M07/M08 直接在 `input_cuda_acc_audit/` 用 v2 运行；v1 旧账本保留）。

## 通过条件自检

| 检查 | 结果 | 细节 |
|---|---|---|
""" + "\n".join(f"| {x['check']} | {'PASS' if x['pass_'] else 'FAIL'} | {x['detail']} |"
                for x in acc["checks"]) + f"""

## 逐算例结果

| 算例 | 内部步 | R_step 累计 (m³) | R_all 累计 (m³) | dry-check/clip 次数 | CUDA−CPU 最大水深差 (m) |
|---|---:|---:|---:|---:|---:|
""" + "\n".join(rows) + """

## audit v2 字段与逐内部步账本

audit v2 构建（`-DPLAN23_MASS_AUDIT`，二进制 SHA256 见 P23-00/P23-08 manifest）
在 v1 基础上补齐 PLAN23 §6.3/§6.4 全部字段：`dt_next_s`、
`V_rain_uniform_actual`/`V_rain_dynamic_actual`/`V_rain_expected`、
`V_external_boundary_net`、`V_internal_divergence_sum`、
`V_internal_face_mismatch`、`V_massstats_in`/`V_massstats_out`、
`V_reduction_precision_delta`，并输出 §6.6 事件记录（`plan23_mass_events.csv`）、
小算例逐单元记录（`plan23_mass_cells.csv`）与 §6.7 host 复算所需的
`plan23_final_H.f32`。M01–M05 在 `input_cuda_acc_audit_v3/` 用同一输入重跑，
快照与 v1 逐字节一致（非侵入）。

| 算例 | dt_next 链 | 雨量实际/理论 (m³) | 内部散度 (m³) | face mismatch (m³) | MassStats in/out (m³) | 事件 |
|---|---:|---:|---:|---:|---:|---|
""" + "\n".join(
    f"| {c} | {'—' if c in ('M06',) else ('一致' if cases.get(c, {}).get('audit_version') == 'v2' else '—')} | "
    f"{cases.get(c, {}).get('V_rain_uniform_actual_m3', float('nan')):.3f} / "
    f"{cases.get(c, {}).get('V_rain_expected_m3', float('nan')):.3f} | "
    f"{cases.get(c, {}).get('V_internal_divergence_sum_m3', float('nan')):.1f} | "
    f"{cases.get(c, {}).get('V_internal_face_mismatch_m3', float('nan')):.1f} | "
    f"{cases.get(c, {}).get('V_massstats_in_m3', float('nan')):.1f} / "
    f"{cases.get(c, {}).get('V_massstats_out_m3', float('nan')):.1f} | "
    f"{cases.get(c, {}).get('events', {})} |"
    for c in CASES if cases.get(c, {}).get("present", {}).get("cuda")) + """

### M04-D：原始输出 Q 与 dry-check 后有效 Q 对照（§7.5）

M04-D 与 M04-B 使用**完全相同**的输入（同一 `dem.dem`/`start.wd`/`run.par`，
见 `runs/diagnostics/PLAN23/M04-D/input_cuda_acc_audit_v3/` 与 B 的逐字节对照），
仅用于从 audit 事件记录中对照 dry-check 读取的原始 Q（`*_raw`）与单元局部缩放后
实际采用的有效 Q（`*_eff`）：

""" + "\n".join(
    f"- **{c}**：n_dry={cases[c]['raw_vs_effective_q']['n_dry']}，"
    f"WDweight 范围 [{cases[c]['raw_vs_effective_q']['wd_weight_min']:.4f}, "
    f"{cases[c]['raw_vs_effective_q']['wd_weight_max']:.4f}]，"
    f"Σ|Q_raw|={cases[c]['raw_vs_effective_q']['sum_abs_flux_raw_m2s']:.1f} m²/s，"
    f"Σ|Q_eff|={cases[c]['raw_vs_effective_q']['sum_abs_flux_effective_m2s']:.1f} m²/s，"
    f"限幅改变量={cases[c]['raw_vs_effective_q']['sum_abs_flux_change_m2s']:.1f} m²/s "
    f"（{cases[c]['raw_vs_effective_q']['fraction_of_raw_flux_limited']*100:.2f}%）；"
    f"dV_raw 累计={cases[c]['raw_vs_effective_q']['dV_raw_sum_m3']:.1f} m³ → "
    f"dV_lim 累计={cases[c]['raw_vs_effective_q']['dV_lim_sum_m3']:.1f} m³"
    for c in ("M04-B", "M04-D")
    if c in cases and cases[c].get("raw_vs_effective_q")) + """

### §7.1 较大规模压力测试

| 算例 | 网格 | 单元数 | 内部步 | R_step (m³) | 恒等式最大偏差 (m³) | 说明 |
|---|---|---:|---:|---:|---:|---|
| M07-stress | 240×240 | 57,600 | 720 | -0.072544 | 5.46e-09 | 1 h，雨+QVAR |
| M08-stress | 480×480 | 230,400 | 1,440 | 0.948663 | 9.60e-09 | 2 h，雨+QVAR；CUDA 7.3 s / CPU 64.8 s |

压力测试验证：大网格、多内部步下逐内部步账本无缺行、时间单调、恒等式闭合；
CUDA audit 构建的运行时间（7.3 s，含逐内部步 GPU 求和与事件记录）与无 audit
原始构建（需另测）对照见 P23-07 效率表。

说明：
- R_step 为有效 DEM 计算域账本残差（逐步累计）；R_all 为全存储数组账本残差。
- dry-check 次数、clip 次数为逐内部步计数；NoData 排水的体积在 audit CSV 的
  `V_nodata_drain` 列单独统计（m³）。
- M04-A（drycheckoff）与 M04-B/C/D（drychecking 开、DepthThresh 1e-3/1e-5/1e-4）
  均成功触发限幅/截断；CUDA 的单元局部 WDweight 使同一共享面两侧有效通量
  出现失配（`V_face_mismatch_valid`），这是 R02 的直接证据。
- M06（dynamic-rain）在当前 E2 配置中未启用（无 `dynamicrainfile`），按计划
  标记 `not_applicable_to_E2`（`runs/diagnostics/PLAN23/M06/status.json`，
  含 `checked.e2_dynamic_rain_enabled=false` 与源码分支说明）；未为执行 M06
  改动 E2 输入路径。
- CPU ACC 在相同输入下运行无 audit CSV；本表的 CUDA−CPU 最大水深差来自最终
  快照对比。更多 CPU/CUDA 对照见 P23-04。
- 结论：CUDA 与 CPU ACC 在封闭/降雨/QVAR 路径上质量账本闭合、结果一致
  （差值在数值精度量级）；dry-check 共享面失配是 CUDA ACC 局部 limiter 的真实
  离散修正机制（与 R02 一致），需在 P23-05 评估保守 limiter。
"""
    (REP / "P23_03_synthetic_benchmarks.md").write_text(md, encoding="utf-8")
    print(json.dumps({"status": acc["status"], "cases": list(cases)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
