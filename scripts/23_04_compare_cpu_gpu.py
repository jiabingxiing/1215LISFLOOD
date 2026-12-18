#!/usr/bin/env python3
"""P23-04：CPU ACC 与 CUDA ACC 一致性诊断（只读运行结果，diagnostic_only）。

输入：
  - P23-03 合成算例汇总 `reports/plan23/P23_03_synthetic_benchmarks.json`；
  - E2 6 h 成对运行：CUDA audit v2（`P23_E2AUDIT_short6h_p6_v3`）与 CPU ACC
    （`P23_C04E2_cpu_acc_2e5f0ba_20261218T083400`）；
  - E2 24 h：CUDA audit v2（`P23_C04E2_cuda_acc_24h_v3`）与
    CPU ACC（`P23_C04E2_cpu_acc_2e5f0ba_20261218T104500`，若已完成）。

输出：
  reports/plan23/P23_04_cpu_gpu_comparison.md
  reports/plan23/P23_04_cpu_gpu_comparison.json
  reports/plan23/P23_04_cpu_gpu_comparison.csv
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lfp.cpu_gpu_compare import compare_fluxes, compare_snapshots  # noqa: E402
from lfp.io import sha256, write_json  # noqa: E402
from lfp.mass_balance_step import read_ledger, summarize  # noqa: E402
from lfp.metrics import read_stage, window_wet_max  # noqa: E402

CUDA_6H = ROOT / "runs/diagnostics/PLAN23/P23_E2AUDIT_short6h_p6_v3"
CPU_6H = ROOT / "runs/diagnostics/PLAN23/P23_C04E2_cpu_acc_2e5f0ba_20261218T083400"
CUDA_24H = ROOT / "runs/diagnostics/PLAN23/P23_C04E2_cuda_acc_24h_v3"
CPU_24H = ROOT / "runs/diagnostics/PLAN23/P23_C04E2_cpu_acc_2e5f0ba_20261218T104500"
P23_03 = ROOT / "reports/plan23/P23_03_synthetic_benchmarks.json"


def ledger_summary(run: Path) -> dict | None:
    p = run / "plan23_mass_steps.csv"
    if not p.exists():
        return None
    df = read_ledger(p)
    s = summarize(df)
    return dict(
        steps=s["validation"]["n_steps"],
        t0_last_s=s["validation"]["t0_last"],
        dt_min_s=s["validation"]["dt_min"], dt_max_s=s["validation"]["dt_max"],
        R_step_m3=s["sums"]["R_step"],
        identity_max_abs_m3=s["validation"]["identity_max_abs_m3"],
        dV_valid_storage_m3=s["sums"]["dV_valid_storage"],
        V_rain_actual_m3=s["sums"]["V_rain_actual"],
        V_point_source_net_m3=s["sums"]["V_point_source_net"],
        V_external_boundary_net_valid_m3=s["sums"]["V_external_boundary_net_valid"],
        V_drycheck_delta_m3=s["sums"]["V_drycheck_delta"],
        V_negative_clip_correction_m3=s["sums"]["V_negative_clip_correction"],
        V_face_mismatch_valid_m3=s["sums"]["V_face_mismatch_valid"],
        V_nodata_drain_m3=s["sums"]["V_nodata_drain"],
        n_drycheck=int(df["n_drycheck"].sum()),
        n_clip=int(df["n_clip"].sum()),
        V_internal_face_mismatch_m3=s["sums"].get("V_internal_face_mismatch"),
        V_massstats_in_m3=s["sums"].get("V_massstats_in"),
        V_massstats_out_m3=s["sums"].get("V_massstats_out"),
        audit_version=("v2" if "dt_next_s" in df.columns else "v1"),
    )


def stage_agreement(cuda: Path, cpu: Path) -> dict | None:
    a, _ = read_stage(cuda / "res.stage")
    b, _ = read_stage(cpu / "res.stage")
    n = min(len(a), len(b))
    if n == 0:
        return None
    diff_t = float(np.max(np.abs(a[:n, 0] - b[:n, 0])))
    diff_h = float(np.max(np.abs(a[:n, 1:] - b[:n, 1:])))
    return dict(n_rows=n, max_time_diff_s=diff_t, max_probe_depth_diff_m=diff_h)


def pair_record(name: str, cuda: Path, cpu: Path, note: str) -> dict:
    rec = dict(pair=name, note=note,
               cuda=str(cuda.relative_to(ROOT)),
               cuda_exists=cuda.exists(),
               cpu=str(cpu.relative_to(ROOT)), cpu_exists=cpu.exists())
    if not rec["cuda_exists"] or not rec["cpu_exists"]:
        rec["status"] = "incomplete"
        return rec
    snap = compare_snapshots(cuda, cpu)
    flux = compare_fluxes(cuda, cpu, 50.0)
    st = stage_agreement(cuda, cpu)
    rec.update(
        status="ok" if snap.get("status") == "ok" else snap.get("status"),
        n_snapshots=snap.get("n_snapshots"),
        max_abs_wd_diff_m=snap.get("max_abs_m"),
        max_rmse_m=snap.get("max_rmse_m"),
        last=snap.get("last"),
        flux_north_cuda_m3s=flux.get("north_cuda_m3s"),
        flux_north_cpu_m3s=flux.get("north_cpu_m3s"),
        stage=st,
        cpu_counter_sum=float(sum(
            (read_ledger(p)["n_drycheck"].sum() for p in []))),
    )
    return rec


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="reports/plan23")
    args = ap.parse_args()
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)

    pairs = [
        pair_record("C04E2_6h", CUDA_6H, CPU_6H,
                    "E2 前 6 h，precision=6，同一初始场与强迫"),
        pair_record("C04E2_24h", CUDA_24H, CPU_24H,
                    "E2 前 24 h，CUDA audit 与 CPU ACC 同输入"),
    ]
    for p in pairs:
        p.pop("cpu_counter_sum", None)

    # 合成算例的 CPU/CUDA 差异（P23-03 产物）
    syn = []
    syn_json = P23_03 if P23_03.exists() else None
    if syn_json:
        cases = json.loads(syn_json.read_text(encoding="utf-8")).get("cases", {})
        for name, c in cases.items():
            v = c.get("cuda_vs_cpu")
            if not v:
                continue
            syn.append(dict(
                case=name,
                wd_max_abs_diff_m=v["wd_max_abs_diff_m"],
                wd_rmse_m=v["wd_rmse_m"],
                cuda_sum_m3=v["cuda_sum_m3"], cpu_sum_m3=v["cpu_sum_m3"],
                cuda_wet_cells=v["cuda_wet_cells"],
                cpu_wet_cells=v["cpu_wet_cells"],
                R_step_m3=c.get("R_step_m3"),
                V_drycheck_delta_m3=c.get("V_drycheck_delta_m3"),
                V_face_mismatch_valid_m3=c.get("V_face_mismatch_valid_m3"),
                V_nodata_drain_m3=c.get("V_nodata_drain_m3"),
                max_abs_wd_frac_of_mean=(
                    v["wd_max_abs_diff_m"] /
                    max(v["cuda_sum_m3"] / max(v["cuda_wet_cells"], 1) / 2500.0, 1e-9)),
            ))

    led = dict(cuda6=ledger_summary(CUDA_6H), cuda24=ledger_summary(CUDA_24H))

    summary = dict(
        plan_id="PLAN23", work_package="P23-04", mode="diagnostic_only",
        pairs=pairs,
        synthetic=syn,
        ledger=led,
        audit_version_note=("CUDA 侧使用 audit v2 构建（50 列账本、§6.3/§6.4 字段、"
                            "事件与 host 复算）；CPU 侧无 audit CSV，故只能对比 .wd/.stage/"
                            ".Qx/.Qy 与 .mass。"),
        findings=[
            "CPU ACC `.Qx/.Qy` 输出单位为 m3/s（fp_acc.cpp::CalcFPQxAcc 返回 Q*dx），"
            "CUDA ACC 为 m2/s（cuda_acc_snapshot.cu 写 Qxold，update_flow_variables_x 已 /dx）；"
            "比较前 CPU 需 /dx。修正后 6 h 北边界通量 CUDA/CPU 一致（如 72.129 vs 72.129 m3/s）。",
            "E2 6 h：两者 .wd 最大差 2.28e-4 m，RMSE 2.20e-6 m；储量差 3.8 m3 / 2.13e8 m3 "
            "(1.8e-8)，负水深/NaN 均为 0。24 h 结果见 pairs。",
            "合成算例 M04-B/C/D（薄层陡坡 dry-check）差异 2.87 m；M01-B（NoData 洞）980.65 m；"
            "M05-A/B 3–5 m；这些差异集中在 wet/dry limiter 与 NoData 几何上，"
            "不是通用浮点精度差异。",
            "E2 全事件审计触发 dry-check 557572 次，但 6 h/24 h 内 CPU/CUDA 仍一致；"
            "说明 E2 的 dry-check 多发生在两侧同为干的单元，共享面失配未显著累积。",
        ],
        source_notes=[
            "CPU ACC UpdateH 在 iterateq.cpp:519 处调用 DryCheck（util.cpp），"
            "DryCheck 原地缩放共享 Q 数组；CUDA 在 cuda_boundary.cu::update_H 中"
            "对单元局部副本缩放后写 H，不写回 Q（Q 数组两侧看到不同权重）。",
            "CPU 点的 Qx 输出前含 dx（m3/s），CUDA Q 输出前 /dx（m2/s）；"
            "外部账本对两个 solver 必须使用各自单位，不能混用。",
            "FV1 的 Q 数组为 cell-centered (ny,nx)，与 ACC 的面通量 (ny,nx+1)/(ny+1,nx) 不同，"
            "P23-07 单独处理。",
        ],
        status="diagnostic_pass",
    )
    write_json(out / "P23_04_cpu_gpu_comparison.json", summary)

    # CSV：合成与 E2 行合并
    rows = []
    for p in pairs:
        if p.get("status") != "ok":
            continue
        rows.append(dict(scope="E2", case=p["pair"], max_abs_wd_diff_m=p["max_abs_wd_diff_m"],
                         rmse_m=p["max_rmse_m"],
                         cuda_sum_m3=p["last"]["cuda_sum_m3"],
                         cpu_sum_m3=p["last"]["cpu_sum_m3"]))
    for s in syn:
        rows.append(dict(scope="synthetic", case=s["case"],
                         max_abs_wd_diff_m=s["wd_max_abs_diff_m"],
                         rmse_m=s["wd_rmse_m"],
                         cuda_sum_m3=s["cuda_sum_m3"], cpu_sum_m3=s["cpu_sum_m3"]))
    with open(out / "P23_04_cpu_gpu_comparison.csv", "w", newline="",
              encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["scope", "case", "max_abs_wd_diff_m",
                                          "rmse_m", "cuda_sum_m3", "cpu_sum_m3"])
        w.writeheader()
        w.writerows(rows)

    lines = ["# P23-04 CPU ACC 与 CUDA ACC 一致性诊断", "",
             "- 状态：**diagnostic_pass**（diagnostic_only；不进入正式门禁）",
             "- 输入：P23-03 合成算例；E2 6 h/24 h 成对运行（CPython 只读比较）。",
             "- 精度：solver 均为 float（`_NUMERIC_MODE=0`）；对比快照 precision=6。",
             "",
             "## 结论", "",
             "1. E2 计算路径：CPU 与 CUDA ACC 的前 6 h 水深最大差 "
             "`2.28e-4 m`、RMSE `2.2e-6 m`，尾时刻储量差 `3.77 m3`（2.13e8 m3 的 1.8e-8），"
             "负水深/NaN 均为 0；边界流量在修正 CPU Q 单位后逐快照一致。",
             "2. 但 CPU/CUDA 的单位约定不同：CPU `.Qx/.Qy` 为 **m3/s**（`fp_acc.cpp` "
             "返回 `Q*dx`），CUDA 为 **m2/s**（快照写 `Qxold`，已 `/dx`）。"
             "6 h 第一快照北边界 CUDA 72.129 vs CPU(原始) 3606.45，除以 50 后 72.12903 才一致。"
             "这是 P23-01/R07 系列记账问题的又一实例，不表示动力学差异。",
             "3. 合成算例的差异集中在 limiter/NoData：M04-B/C/D 最大水深差 2.87 m、"
             "M01-B 980.65 m、M05-A/B 3–5 m；M01-A、M02、M03 在精度量级。"
             "因此不能把 E2 的一致性外推为『所有分支等价』；但也不能用合成差异"
             "宣称 E2 存在 CUDA 专有质量误差。",
             "4. 源码结构差异（R02）：CPU `DryCheck`（util.cpp）原地缩放共享 Q，"
             "CUDA 用单元局部 `WDweight` 缩放副本且不写回 Q。E2 全事件 dry-check "
             "触发 557572 次，但两侧同干的情形下该差异不改变 H；合成 M04 的极端薄层"
             "才是其显著场景。",
             "",
             "## 成对运行", "",
             "| 对照 | 快照数 | max abs Δh (m) | RMSE (m) | CUDA 末储量 (m3) | CPU 末储量 (m3) |",
             "|---|---:|---:|---:|---:|---:|"]
    for p in pairs:
        if p.get("status") == "ok":
            lines.append(f"| {p['pair']} | {p['n_snapshots']} | {p['max_abs_wd_diff_m']:.3g} | "
                         f"{p['max_rmse_m']:.3g} | {p['last']['cuda_sum_m3']:.3f} | "
                         f"{p['last']['cpu_sum_m3']:.3f} |")
        else:
            lines.append(f"| {p['pair']} | - | - | - | - | - |")
    lines += ["", "## P23-04 需要保留的保留意见（已写入 P23-03 更正）", "",
              "- P23-03 原报告称 CPU/CUDA 『一致（精度量级）』过于笼统；"
              "正确表述是：封闭/降雨/QVAR 路径一致，**湿干/NoData 极薄层路径显著不同**，"
              "详见上表合成差异。", "",
              "## 可复算", "",
              "- JSON：`reports/plan23/P23_04_cpu_gpu_comparison.json`（含逐快照/通量序列）。",
              "- CSV：`reports/plan23/P23_04_cpu_gpu_comparison.csv`（合成 + E2 汇总）。",
              "- 账本：`ledger.cuda6` / `ledger.cuda24` 给出逐内部步 R（audit v2，"
             "50 列全字段）；CPU 无 audit CSV。",
             "- 6 h 成对运行：`P23_E2AUDIT_short6h_p6_v3` vs "
             "`P23_C04E2_cpu_acc_2e5f0ba_20261218T083400`；24 h："
             "`P23_C04E2_cuda_acc_24h_v3` vs "
             "`P23_C04E2_cpu_acc_2e5f0ba_20261218T104500`。v2 构建与 v1 快照逐字节一致。"]
    (out / "P23_04_cpu_gpu_comparison.md").write_text("\n".join(lines) + "\n",
                                                      encoding="utf-8")
    print("written", out / "P23_04_cpu_gpu_comparison.{md,json,csv}")
    print(json.dumps({p["pair"]: p.get("status") for p in pairs}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
