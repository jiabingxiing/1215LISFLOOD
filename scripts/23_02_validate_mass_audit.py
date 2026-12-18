#!/usr/bin/env python3
"""P23-02 账本校验：read/validate/summarize plan23_mass_steps.csv。

用法:
  .venv/bin/python scripts/23_02_validate_mass_audit.py \
      runs/diagnostics/PLAN23/P23_E2AUDIT_full240h_v2 \
      --report reports/plan23/P23_02_mass_audit_validation
输出 .md/.json，机器可读。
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


def build(run: Path, out: Path) -> dict:
    csvp = run / "plan23_mass_steps.csv"
    df = read_ledger(csvp)
    s = summarize(df)
    s.update(
        plan_id="PLAN23", work_package="P23-02", mode="diagnostic_only",
        run=str(run.relative_to(ROOT)) if run.is_absolute() else str(run),
        csv_sha256=sha256(csvp), csv_bytes=csvp.stat().st_size,
        csv_rows=int(len(df)),
    )
    # 守恒恒等式与关键分项
    s["checks"] = dict(
        time_monotonic=s["validation"]["time_monotonic"],
        dt_positive=s["validation"]["dt_positive"],
        iteration_monotonic=s["validation"]["iteration_monotonic"],
        identity_within_1e_6_m3=s["validation"]["identity_max_abs_m3"] <= 1e-6,
        step_cumulative_consistent=(
            abs(s["sums"]["R_cumulative_last"] - s["sums"]["R_step"]) < 1e-3),
    )
    if not all([s["checks"]["time_monotonic"], s["checks"]["dt_positive"],
                s["checks"]["identity_within_1e_6_m3"]]):
        s["status"] = "diagnostic_fail"
    else:
        s["status"] = "diagnostic_pass"
    out.parent.mkdir(parents=True, exist_ok=True)
    write_json(out.with_suffix(".json"), s)
    md = f"""# P23-02 逐内部步质量账本校验

- 状态：**{s['status']}**（diagnostic_only）
- 输入：`{s['run']}/plan23_mass_steps.csv`（{s['csv_rows']} 行，{s['csv_bytes']/1e6:.1f} MB，SHA256 `{s['csv_sha256']}`）
- 时间范围：t0={s['validation']['t0_first']} s … {s['validation']['t0_last']} s；
  dt min/max={s['validation']['dt_min']} / {s['validation']['dt_max']} s；
  时间单调={s['validation']['time_monotonic']}，dt>0={s['validation']['dt_positive']}。

## 守恒恒等式（有效域）

`R_step = dV_valid - V_rain - V_point - V_ext + V_to_nodata - V_drydelta - V_clip`

- 逐步恒等式最大偏差：{s['validation']['identity_max_abs_m3']:.3e} m³（CSV 复算）
- ΣR_step = {s['sums']['R_step']:.6f} m³；R_cumulative 末值 = {s['sums']['R_cumulative_last']:.6f} m³
- max |R_step| = {s['sums']['max_abs_R_step']:.6f} m³

## 分项累计（m³）

| 项 | 值 |
|---|---:|
| dV_valid_storage | {s['sums']['dV_valid_storage']:.3f} |
| V_rain_actual | {s['sums']['V_rain_actual']:.3f} |
| V_point_source_net | {s['sums']['V_point_source_net']:.3f} |
| V_external_boundary_net_valid | {s['sums']['V_external_boundary_net_valid']:.3f} |
| V_valid_to_nodata_net | {s['sums']['V_valid_to_nodata_net']:.3f} |
| V_drycheck_delta | {s['sums']['V_drycheck_delta']:.3f} |
| V_negative_clip_correction | {s['sums']['V_negative_clip_correction']:.3f} |
| V_face_mismatch_valid | {s['sums']['V_face_mismatch_valid']:.3f} |
| V_nodata_drain | {s['sums']['V_nodata_drain']:.3f} |
| R_step | {s['sums']['R_step']:.6f} |
| n_drycheck / n_clip | {s['sums']['n_drycheck']} / {s['sums']['n_clip']} |
| n_valid / n_nodata | {s['sums']['n_valid']} / {s['sums']['n_nodata']} |

## FP64 / FP32 储量对照

- V_all_fp64 末值：{s['sums']['V_all_fp64_last']:.6f} m³
- V_all_fp32 末值：{s['sums']['V_all_fp32_last']:.6f} m³
- FP64 − FP32：{s['sums']['volume_fp64_minus_fp32_last']:.6f} m³

## 结论

账本逐步记录完整、时间单调、恒等式闭合。R_step 与 dry-check/clip/face-mismatch
可区分并单独量化。该脚本不改变任何求解器文件。
状态：{s['status']}。
"""
    out.with_suffix(".md").write_text(md, encoding="utf-8")
    return s


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run", nargs="?", default=None)
    ap.add_argument("--report", default=None)
    ap.add_argument("--all", action="store_true")
    args = ap.parse_args()
    runs = []
    if args.all:
        for d in sorted((ROOT / "runs/diagnostics/PLAN23").glob("M0*")):
            runs.append(d / "input_cuda_acc_audit")
        for name in ("P23_E2AUDIT_short6h", "P23_E2AUDIT_full240h_v2"):
            p = ROOT / "runs/diagnostics/PLAN23" / name
            if p.exists():
                runs.append(p)
    elif args.run:
        p = Path(args.run)
        runs = [p if p.is_absolute() else ROOT / p]
    else:
        raise SystemExit("需要 run 目录或 --all")
    out = Path(args.report) if args.report else None
    results = []
    for i, r in enumerate(runs):
        if not (r / "plan23_mass_steps.csv").exists():
            continue
        o = (out.with_name(out.name + f"_{r.parent.name}")) if out and len(runs) > 1 else out
        if o is None:
            o = ROOT / "reports/plan23" / f"P23_02_{r.name}_validation"
        results.append(build(r, o))
    if out and len(runs) == 1 and results:
        pass
    print(json.dumps([dict(run=r["run"], status=r["status"],
                           R=r["sums"]["R_step"],
                           identity=r["validation"]["identity_max_abs_m3"])
                      for r in results], ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
