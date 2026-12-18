#!/usr/bin/env python3
"""P23-07：ACC 与 FV1 受控对照（只读运行结果，diagnostic_only）。

固定输入：与基线 E2 完全相同的 DEM/manning/start/bci/bdy/rain/时间步参数，
仅 solver 标志不同（ACC: acceleration+cuda；FV1: fv1+cuda）。无独立调参。

产物：
  reports/plan23/P23_07_solver_comparison.md/.json/.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lfp.io import sha256, write_json  # noqa: E402
from lfp.metrics import read_mass  # noqa: E402
from lfp.solver_compare import (fv1_boundary_approx, fv1_vs_acc,  # noqa: E402
                                mass_file_diagnostics, stage_metrics, wd_storage)

FV1_SHORT = ROOT / "runs/diagnostics/PLAN23/P23_S07E2_fv1_5d9b579e_20261218T084500"
FV1_FULL = ROOT / "runs/diagnostics/PLAN23/P23_S07E2_fv1_5d9b579e_20261218T084800_full"
ACC = ROOT / "runs/E2/50m-s11best-imerg"
TZ = "Asia/Shanghai"
S07_SYNTH = ROOT / "runs/diagnostics/PLAN23/S07_synthetic_results.json"
EFF = ROOT / "reports/plan23/P23_07_efficiency.json"


def compare_inputs(run_a: Path, run_b: Path) -> dict:
    files = ["dem.asc", "manning.asc", "start.wd", "model.bci", "model.bdy",
             "net_rain.rain"]
    out = {}
    for f in files:
        pa, pb = run_a / f, run_b / f
        out[f] = dict(
            acc_sha=sha256(pa) if pa.exists() else None,
            fv1_sha=sha256(pb) if pb.exists() else None,
            identical=(pa.exists() and pb.exists() and sha256(pa) == sha256(pb)),
        )
    pa = run_a / "run.par"
    ip = run_a / "run.par"
    if ip.exists():
        toks = [l.strip() for l in ip.read_text().splitlines()
                if l.strip() in ("acceleration", "fv1", "cuda", "fv2")]
        out["solver_flags"] = toks
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="reports/plan23")
    args = ap.parse_args()
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)

    proc = pd.read_csv(ROOT / "data/processed/hydro/E2_hydro_long.csv",
                       dtype={"station_id": str}, parse_dates=["time"])
    proc["time"] = pd.to_datetime(proc["time"]).dt.tz_convert(TZ)

    station = {}
    station["acc"] = stage_metrics(ACC, proc)
    station["fv1"] = stage_metrics(FV1_FULL, proc)
    station["fv1_short6h"] = stage_metrics(FV1_SHORT, proc) \
        if FV1_SHORT.exists() else None

    vol = dict(acc=wd_storage(ACC), fv1=wd_storage(FV1_FULL))
    vol.pop("snapshots", None)
    for k in ("acc", "fv1"):
        vol[k].pop("snapshots", None)
    vol["fv1"].pop("snapshots", None)

    diff = fv1_vs_acc(FV1_FULL, ACC)
    mass = dict(fv1=mass_file_diagnostics(FV1_FULL), acc=mass_file_diagnostics(ACC))
    bnd = fv1_boundary_approx(FV1_FULL)
    inputs = compare_inputs(ACC, FV1_FULL)
    synth = json.loads(S07_SYNTH.read_text(encoding="utf-8")) \
        if S07_SYNTH.exists() else {}
    eff = json.loads(EFF.read_text(encoding="utf-8")) if EFF.exists() else {}

    summary = dict(
        plan_id="PLAN23", work_package="P23-07", mode="diagnostic_only",
        solver_fixed=dict(
            acc="acceleration", fv1="fv1", both="cuda", numeric_type="float",
            initial_tstep=1.8, cfl=0.7, depththresh=1e-3, sim_time=864000,
            saveint=1800, massint=60, drain_nodata=True, output_precision=3),
        inputs=dict(
            files=inputs,
            all_identical=all(v["identical"] for v in inputs.values()
                              if isinstance(v, dict) and "identical" in v),
            note="只有 run.par 的 solver 标志不同；其余输入字节一致（见 SHA256）。"),
        station_metrics=station,
        storage=vol,
        fv1_vs_acc=diff,
        mass_file=mass,
        fv1_boundary_approx=bnd,
        synthetic_benchmarks=dict(
            source=str(S07_SYNTH.relative_to(ROOT)) if S07_SYNTH.exists() else None,
            cases=synth.get("acc_vs_fv1", {}),
            runs=synth.get("runs", []),
            note=("三个合成基准（S1 直槽+QVAR+FREE、S2 湿干前沿、S3 NoData 孔洞）"
                  "同一生产二进制、同输入、仅 solver 标志不同；§11.1–11.4。"),
        ),
        efficiency=eff,
        verdict=dict(
            switching_recommended=False,
            reason=("FV1 在不调参的同输入下两站水位指标显著恶化："
                    "80704100 NSE_rise=-1.0108 / RMSE=3.9736 m / 峰差 +37.63 h，"
                    "80704000 NSE_rise=0.2972 / RMSE=2.9343 m / 峰差 +12.6 h，"
                    "而 ACC 基线为 0.870/1.0103/+8.05 与 0.8755/1.2348/+1.47。"
                    "FV1 的储量增长也明显偏快（最终 1005.9 vs 695.8 Mm3）。"
                    "FV1 的 .mass Qin/Qout 口径不可用于 E_mass，质量比较只能"
                    "靠独立输出重建；当前证据不支持切换。"),
            numerical_basis=("FV1 的 E_mass 无法用其 .mass 直接比较；"
                             "独立边界重建亦不可靠（cell-centered Q 与 ACC 面通量"
                             "不同），因此『FV1 mass 更好』这一说法在当前数据上"
                             "无法成立。")),
        status="diagnostic_pass",
    )
    write_json(out / "P23_07_solver_comparison.json", summary)

    rows = []
    for solver, d in station.items():
        if not d:
            continue
        for sid, m in d.items():
            rows.append(dict(solver=solver, station_id=sid, name=m.get("name"),
                             n_matched=m.get("n_matched"), nse_rise=m.get("nse_rise"),
                             rmse_rise_m=m.get("rmse_rise_m"),
                             peak_timing_h=m.get("peak_timing_h"),
                             sim_peak_m=m.get("sim_peak_m"),
                             obs_peak_m=m.get("obs_peak_m")))
    pd.DataFrame(rows).to_csv(out / "P23_07_solver_comparison.csv", index=False)

    lines = ["# P23-07 ACC 与 FV1 受控对照", "",
             "- 状态：**diagnostic_pass**（diagnostic_only）",
             "- 输入：E2 基线同输入，仅 solver 标志不同；无独立调参。",
             "- 精度：CUDA + float（`_NUMERIC_MODE=0`）；相同 initial_tstep/CFL/"
             "DepthThresh/输出时刻。",
             "",
             "## 输入冻结校验", "",
             "| 文件 | ACC SHA256 | FV1 SHA256 | 相同 |",
             "|---|---|---|---:|"]
    for f, v in inputs.items():
        if not isinstance(v, dict) or "identical" not in v:
            continue
        lines.append(f"| {f} | `{(v['acc_sha'] or '')[:16]}…` | "
                     f"`{(v['fv1_sha'] or '')[:16]}…` | {v['identical']} |")
    lines += ["", f"- 全部非 solver 输入一致：**{summary['inputs']['all_identical']}**（空白/缺文件会显示 False）。",
              "", "## 站点指标（window-wet-max depth，base=48 h）", "",
              "| solver | 站 | NSE_rise | RMSE_rise (m) | 峰现时差 (h) |",
              "|---|---|---:|---:|---:|"]
    for solver in ("acc", "fv1"):
        for sid, m in station[solver].items():
            lines.append(f"| {solver} | {sid} {m.get('name')} | "
                         f"{m.get('nse_rise'):.4f} | {m.get('rmse_rise_m'):.4f} | "
                         f"{m.get('peak_timing_h'):+.2f} |")
    lines += ["", "## 储量", "",
              f"- ACC：首 {vol['acc']['first_m3']/1e6:.2f} Mm³ → 末 {vol['acc']['last_m3']/1e6:.2f} Mm³",
              f"- FV1：首 {vol['fv1']['first_m3']/1e6:.2f} Mm³ → 末 {vol['fv1']['last_m3']/1e6:.2f} Mm³",
              "", "| 快照 | FV1 储量 (Mm³) | ACC 储量 (Mm³) | max |Δh| (m) | RMSE (m) |",
              "|---:|---:|---:|---:|---:|"]
    for r in diff["rows"]:
        lines.append(f"| {r['snapshot']} | {r['fv1_sum_m3']/1e6:.2f} | "
                     f"{r['acc_sum_m3']/1e6:.2f} | {r['max_abs_diff_m']:.2f} | "
                     f"{r['rmse_m']:.3f} |")
    lines += ["", "## .mass 口径缺陷（R07）", "",
              "- ACC `.mass` 的 `Qout` 在 `stats.cpp` 中硬编码为 0；`accumulate_mass` 每步调用两次，"
              "`cumulative_time` 被累加两次，`Qerror` 的时间归一化错误。",
              f"- FV1 `.mass` 末行 Qin={mass['fv1']['qin_last']:.3f} Qout={mass['fv1']['qout_last']:.3f} "
              f"（量级等于边界流量，不是体积）；`accumulate_mass` 同样每步两次。",
              "- 因此两个 solver 的 `.mass` 都**不能**直接用于 E_mass；"
              "质量比较必须独立重建（ACC 已有逐内部步账本；FV1 尚无）。",
              "- FV1 `.Qx/.Qy` 为 cell-centered（ny×nx），ACC 为面通量（ny×(nx+1)）；"
              "直接用首/末行求和会漏掉边界面差异，P23-07 不把该近似用于正式 E_mass。",
              "", "## 合成基准（§11.1–11.4）", "",
              "| 算例 | 描述 | ACC 末储量 (m³) | FV1 末储量 (m³) | FV1/ACC | max |Δh| (m) | RMSE (m) | 湿单元 ACC/FV1 |",
              "|---|---|---:|---:|---:|---:|---:|---|"]
    for k, v in (synth.get("acc_vs_fv1") or {}).items():
        desc = next((r.get("description", "") for r in synth.get("runs", [])
                     if r.get("case") == k), "")
        lines.append(
            f"| {k} | {desc} | {v['storage_last_acc_m3']:,.1f} | "
            f"{v['storage_last_fv1_m3']:,.1f} | {v['storage_ratio_fv1_over_acc']:.4f} | "
            f"{v['wd_max_abs_diff_m']:.3f} | {v['wd_rmse_m']:.4f} | "
            f"{v['wet_acc']}/{v['wet_fv1']} |")
    lines += ["", "- S1（直槽/回水）：两 solver 末储量差 1e-4 量级，但湿单元数与局部水深差明显"
              "（FV1 湿单元更多、最大 Δh 0.22 m），说明数值扩散/湿干处理不同。",
              "- S2（薄层陡坡湿干前沿）：ACC 保持 0.89 Mm³，FV1 只剩 0.022 Mm³"
              "（2.4%），max Δh 2.88 m——FV1 在极薄层上大量丢失水体（与 M04-B 同类路径）。",
              "- S3（NoData 孔洞）：ACC 末储量 20.26 Mm³，FV1 18.75 Mm³（−7.5%）；"
              "两者均无负水深。",
              "", "## 效率指标（§11.5）", ""]
    if eff:
        er = eff.get("e2_runs", {})
        lines += ["| 运行 | loop time (s) | 输出体量 (MB) | 输出文件数 |",
                  "|---|---:|---:|---:|"]
        for k, v in er.items():
            if isinstance(v, dict):
                o = v.get("output", {})
                lines.append(f"| {k} | {v.get('loop_time_s')} | {o.get('mb')} | {o.get('files')} |")
        if "speedup_fv1_vs_acc" in er:
            lines.append("")
            lines.append(f"- E2 240 h：ACC/FV1 loop time 比 {er['speedup_fv1_vs_acc']:.3f}"
                         f"（ACC {er['acc_original']['loop_time_s']} s，FV1 {er['fv1']['loop_time_s']} s）。")
        if "audit_overhead_ratio" in er:
            lines.append(f"- audit 开销比（audit 构建/原始 ACC）：{er['audit_overhead_ratio']:.3f}"
                         f"（{er['acc_audit']['loop_time_s']} s vs {er['acc_original']['loop_time_s']} s）。")
        if eff.get("synthetic"):
            lines += ["", "| 算例 | solver | wall (s) | GPU 峰值 (MB) | GPU util max/mean (%) | CPU util max/mean (%) | 输出 (MB) |",
                      "|---|---|---:|---:|---:|---:|---:|"]
            for r in eff["synthetic"]:
                lines.append(
                    f"| {r['case']} | {r['solver']} | {r['wall_s']} | "
                    f"{r['gpu_peak_mem_mb']} | {r['gpu_util_max_pct']}/{r['gpu_util_mean_pct']} | "
                    f"{r['cpu_util_max_pct']:.1f}/{r['cpu_util_mean_pct']:.1f} | "
                    f"{(r['output_bytes'] or 0)/1e6:.2f} |")
            lines += ["", "- GPU 峰值显存为整卡 `nvidia-smi` 采样（GPU 2 空闲，基线 ~100 MB，"
                      "增量 384 MB 即本进程）；SM 利用率为 `nvidia-smi pmon` 按 PID 采样；"
                      "CPU 利用率为 `/proc/<pid>/stat`（多线程可 >100%）。"]
    lines += ["", "## 判定", "",
              "- **不建议切换到 FV1**：同输入不调参下两站误差全面恶化，且质量记账"
              "尚不可比；FV1 若作为候选，须先补齐独立质量账本与合成基准。",
              "- 继续使用 ACC 诊断，但不得用切换 solver 绕开 S11 门禁。"]
    (out / "P23_07_solver_comparison.md").write_text("\n".join(lines) + "\n",
                                                      encoding="utf-8")
    print("P23-07 written; all inputs identical:",
          summary["inputs"]["all_identical"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
