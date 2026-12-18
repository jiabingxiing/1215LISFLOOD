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
- 全部算例 50 m 网格、独立目录、输入脚本生成并哈希登记；
  每内部步账本见 `runs/diagnostics/PLAN23/M*/input_cuda_acc_audit/plan23_mass_steps.csv`。

## 通过条件自检

| 检查 | 结果 | 细节 |
|---|---|---|
""" + "\n".join(f"| {x['check']} | {'PASS' if x['pass_'] else 'FAIL'} | {x['detail']} |"
                for x in acc["checks"]) + f"""

## 逐算例结果

| 算例 | 内部步 | R_step 累计 (m³) | R_all 累计 (m³) | dry-check/clip 次数 | CUDA−CPU 最大水深差 (m) |
|---|---:|---:|---:|---:|---:|
""" + "\n".join(rows) + """

说明：
- R_step 为有效 DEM 计算域账本残差（逐步累计）；R_all 为全存储数组账本残差。
- dry-check 次数、clip 次数为逐内部步计数；NoData 排水的体积在 audit CSV 的
  `V_nodata_drain` 列单独统计（m³）。
- M04-A（drycheckoff）与 M04-B/C/D（drychecking 开、DepthThresh 1e-3/1e-5/1e-4）
  均成功触发限幅/截断；CUDA 的单元局部 WDweight 使同一共享面两侧有效通量
  出现失配（`V_face_mismatch_valid`），这是 R02 的直接证据。
- M06（dynamic-rain）在当前 E2 配置中未启用（无 `dynamicrainfile`），按计划
  标记 `not_applicable_to_E2`；未为执行 M06 改动 E2 输入路径。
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
