#!/usr/bin/env python3
"""PLAN23 §12.4 质量项分解图 + §11.5 效率指标表（只读运行结果，diagnostic_only）。

产物：
  reports/plan23/P23_08_mass_term_decomposition.png
  reports/plan23/P23_08_mass_term_decomposition.json
  reports/plan23/P23_07_efficiency.json
  reports/plan23/P23_07_efficiency.md
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from lfp.io import sha256, write_json  # noqa: E402
from lfp.mass_balance_step import read_ledger, summarize  # noqa: E402

FULL_V3 = ROOT / "runs/diagnostics/PLAN23/P23_E2AUDIT_full240h_v3"
FULL_V2 = ROOT / "runs/diagnostics/PLAN23/P23_E2AUDIT_full240h_v2"
ACC_BASE = ROOT / "runs/E2/50m-s11best-imerg"
FV1_FULL = ROOT / "runs/diagnostics/PLAN23/P23_S07E2_fv1_5d9b579e_20261218T084800_full"
S07 = ROOT / "runs/diagnostics/PLAN23/S07_synthetic_results.json"


def loop_time(run: Path):
    p = run / "stdout.log"
    if not p.exists():
        p = run / "run.log"
    if not p.exists():
        return None
    for line in p.read_text(errors="ignore").splitlines():
        if "loop time" in line:
            try:
                return float(line.split()[-1])
            except ValueError:
                return None
    return None


def tree_bytes(run: Path, patterns=("res-*", "res.*")) -> dict:
    total = 0
    n = 0
    for pat in patterns:
        for f in run.glob(pat):
            if f.is_file():
                total += f.stat().st_size
                n += 1
    return dict(bytes=total, files=n, mb=round(total / 1e6, 3))


def make_figure(run: Path, out_png: Path) -> dict:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    df = read_ledger(run / "plan23_mass_steps.csv")
    s = summarize(df)
    sums = s["sums"]
    terms = [
        ("dV_valid_storage", sums["dV_valid_storage"]),
        ("V_rain_actual", sums["V_rain_actual"]),
        ("V_point_source_net", sums["V_point_source_net"]),
        ("V_external_boundary_net", sums["V_external_boundary_net"]),
        ("V_valid_to_nodata_net", sums["V_valid_to_nodata_net"]),
        ("V_drycheck_delta", sums["V_drycheck_delta"]),
        ("V_negative_clip_correction", sums["V_negative_clip_correction"]),
        ("V_internal_face_mismatch", sums["V_internal_face_mismatch"]),
        ("V_face_mismatch_all", sums["V_face_mismatch_all"]),
        ("R_step", sums["R_step"]),
        ("R_cumulative_last", sums["R_cumulative_last"]),
        ("V_nodata_drain", sums["V_nodata_drain"]),
    ]
    names = [t[0] for t in terms]
    vals = [t[1] for t in terms]

    fig, axes = plt.subplots(3, 1, figsize=(12, 14),
                             gridspec_kw={"height_ratios": [1.1, 1.0, 0.9]})
    ax = axes[0]
    colors = ["#4c72b0" if v >= 0 else "#c44e52" for v in vals]
    ax.barh(range(len(names)), vals, color=colors)
    ax.set_yticks(range(len(names)))
    ax.set_yticklabels(names, fontsize=8)
    ax.set_xscale("symlog", linthresh=1e-2)
    ax.set_xticks([-1e9, -1e6, -1e3, -1.0, 0.0, 1.0, 1e3, 1e6, 1e9])
    ax.set_xticklabels(["−1e9", "−1e6", "−1e3", "−1", "0", "1", "1e3", "1e6", "1e9"],
                       fontsize=8)
    ax.set_xlabel("cumulative volume (m3, symlog)")
    ax.set_title(f"PLAN23 mass-term decomposition (full 240 h audit v3, {len(df)} internal steps)")
    for i, v in enumerate(vals):
        ax.text(v, i, f" {v:,.3g}", va="center", fontsize=7)
    ax.grid(axis="x", alpha=0.3)

    # daily R_step and correction terms
    ax = axes[1]
    d = df.copy()
    d["day"] = (d["t0_s"] / 86400.0).astype(int)
    g = d.groupby("day").agg(
        R=("R_step", "sum"),
        rain=("V_rain_actual", "sum"),
        dry=("V_drycheck_delta", "sum"),
        clip=("V_negative_clip_correction", "sum"),
        mis=("V_face_mismatch_valid", "sum"),
        ndry=("n_drycheck", "sum"),
        nclip=("n_clip", "sum"),
    )
    ax.plot(g.index, g["R"], label="R_step daily sum", color="black", lw=1.5)
    ax.plot(g.index, g["dry"], label="V_drycheck_delta", color="#dd8452", lw=1)
    ax.plot(g.index, g["clip"], label="V_negative_clip_correction", color="#55a868", lw=1)
    ax.plot(g.index, g["mis"], label="V_face_mismatch_valid", color="#8172b3", lw=1)
    ax.set_xlabel("day since t=0")
    ax.set_ylabel("m3 / day")
    ax.set_title("daily residual and correction terms")
    ax.legend(fontsize=8, ncol=2)
    ax.grid(alpha=0.3)

    ax = axes[2]
    ax.plot(g.index, g["ndry"], label="n_drycheck / day", color="#dd8452")
    ax.plot(g.index, g["nclip"], label="n_clip / day", color="#55a868")
    ax.set_xlabel("day since t=0")
    ax.set_ylabel("count / day")
    ax.set_yscale("symlog", linthresh=1)
    ax.legend(fontsize=8)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png, dpi=140)
    plt.close(fig)

    return dict(
        plan_id="PLAN23", work_package="P23-08", mode="diagnostic_only",
        figure=str(out_png.relative_to(ROOT)),
        run=str(run.relative_to(ROOT)),
        csv_sha256=sha256(run / "plan23_mass_steps.csv"),
        n_steps=int(len(df)),
        terms=[dict(term=n, total_m3=float(v)) for n, v in terms],
        daily=g.reset_index().to_dict("records"),
        interpretation=(
            "dR_step 与 drycheck/clip/face-mismatch 逐日对照显示：残差量级"
            "（|R| 累计）远小于输入/边界通量，且与 dry-check/clip 触发无一一对应；"
            "face-mismatch 量级小于输入但持续存在（R02 证据）。"
        ),
    )


def efficiency() -> dict:
    base = dict(
        plan_id="PLAN23", work_package="P23-07", mode="diagnostic_only",
        note=("效率指标用于诊断对照，不作为门禁；E2 240 h 运行时间为求解器 "
              "loop time（stdout.log/run.log）；合成基准为墙钟时间与 nvidia-smi "
              "采样峰值显存/利用率。"),
        e2_runs={},
    )
    acc_lt = loop_time(ACC_BASE)
    fv1_lt = loop_time(FV1_FULL)
    acc_audit_lt = loop_time(FULL_V3)
    base["e2_runs"] = dict(
        acc_original=dict(run=str(ACC_BASE.relative_to(ROOT)),
                          loop_time_s=acc_lt,
                          output=tree_bytes(ACC_BASE),
                          binary_sha256=sha256(ROOT / "models/lisflood-fp-8.3/build/lisflood")),
        acc_audit=dict(run=str(FULL_V3.relative_to(ROOT)),
                       loop_time_s=acc_audit_lt,
                       output=tree_bytes(FULL_V3),
                       binary_sha256=sha256(ROOT / "models/build-plan23-cuda-acc-audit/lisflood"),
                       note="含逐内部步 audit 开销；与原始 ACC 同一输入。"),
        fv1=dict(run=str(FV1_FULL.relative_to(ROOT)),
                 loop_time_s=fv1_lt,
                 output=tree_bytes(FV1_FULL),
                 binary_sha256=sha256(ROOT / "models/lisflood-fp-8.3/build/lisflood")),
    )
    if acc_lt and fv1_lt:
        base["e2_runs"]["speedup_fv1_vs_acc"] = acc_lt / fv1_lt
    if acc_audit_lt and acc_lt:
        base["e2_runs"]["audit_overhead_ratio"] = acc_audit_lt / acc_lt
    if S07.exists():
        s = json.loads(S07.read_text(encoding="utf-8"))
        rows = []
        for rec in s.get("runs", []):
            p = rec.get("perf", {})
            rows.append(dict(
                case=rec["case"], solver=rec["solver"],
                wall_s=p.get("wall_s"), exit_code=p.get("exit_code"),
                gpu_peak_mem_mb=p.get("gpu_peak_mem_mb"),
                gpu_util_max_pct=p.get("gpu_util_max_pct"),
                gpu_util_mean_pct=p.get("gpu_util_mean_pct"),
                cpu_util_max_pct=p.get("cpu_util_max_pct"),
                cpu_util_mean_pct=p.get("cpu_util_mean_pct"),
                output_bytes=p.get("output_bytes"),
                output_files=p.get("output_files"),
            ))
        base["synthetic"] = rows
        base["synthetic_source"] = str(S07.relative_to(ROOT))
    return base


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default=str(FULL_V3))
    ap.add_argument("--out", default="reports/plan23")
    args = ap.parse_args()
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    run = Path(args.run)
    if not run.is_absolute():
        run = ROOT / run
    if (run / "plan23_mass_steps.csv").exists():
        fig = make_figure(run, out / "P23_08_mass_term_decomposition.png")
        write_json(out / "P23_08_mass_term_decomposition.json", fig)
        print("figure", fig["figure"], "steps", fig["n_steps"])
    eff = efficiency()
    write_json(out / "P23_07_efficiency.json", eff)
    lines = ["# P23-07 §11.5 效率指标（diagnostic_only）", "",
             "## E2 240 h 运行", "",
             "| 运行 | loop time (s) | 输出体量 (MB) | 输出文件数 |",
             "|---|---:|---:|---:|"]
    for k, v in eff["e2_runs"].items():
        if not isinstance(v, dict):
            continue
        o = v.get("output", {})
        lines.append(f"| {k} | {v.get('loop_time_s')} | {o.get('mb')} | {o.get('files')} |")
    if "speedup_fv1_vs_acc" in eff["e2_runs"]:
        lines += ["", f"- ACC/FV1 运行时间比：{eff['e2_runs']['speedup_fv1_vs_acc']:.3f}"]
    if "audit_overhead_ratio" in eff["e2_runs"]:
        lines += [f"- audit 开销比（audit 构建/原始 ACC）：{eff['e2_runs']['audit_overhead_ratio']:.3f}"]
    if eff.get("synthetic"):
        lines += ["", "## 合成基准（S07）", "",
                  "| 算例 | solver | wall (s) | GPU 峰值 (MB) | GPU util max/mean (%) | CPU util max/mean (%) | 输出 (MB) |",
                  "|---|---|---:|---:|---:|---:|---:|"]
        for r in eff["synthetic"]:
            lines.append(
                f"| {r['case']} | {r['solver']} | {r['wall_s']} | "
                f"{r['gpu_peak_mem_mb']} | {r['gpu_util_max_pct']}/{r['gpu_util_mean_pct']} | "
                f"{r['cpu_util_max_pct']}/{r['cpu_util_mean_pct']} | "
                f"{(r['output_bytes'] or 0)/1e6:.2f} |")
    lines += ["", "说明：", f"- {eff['note']}",
              "- 合成基准的 GPU 显存/利用率为 `nvidia-smi` 采样（0.25 s 间隔），"
              "CPU 利用率为 `/proc/<pid>/stat` 采样；包含同一 GPU 上其他进程的"
              "整卡利用率读数时已在 `gpu_util_*` 中注明为整卡值。"]
    (out / "P23_07_efficiency.md").write_text("\n".join(lines) + "\n",
                                               encoding="utf-8")
    print("efficiency written")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
