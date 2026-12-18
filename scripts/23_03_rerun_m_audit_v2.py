#!/usr/bin/env python3
"""PLAN23 P23-03：用 audit v2 构建重跑 M01–M05 合成基准（不覆盖旧目录）。

旧目录 `M*/input_cuda_acc_audit/` 保持原样（audit v1 CSV）；本脚本把同一
输入复制到新目录 `M*/input_cuda_acc_audit_v3/`，用 audit v2 二进制重跑，
生成含 §6.3/§6.4 全字段的逐内部步账本、事件记录、host 复算用 final_H 与
汇总产品。只读旧输入，不触碰基线或正式门禁。

用法：
  .venv/bin/python scripts/23_03_rerun_m_audit_v2.py [--cases M01-A,M04-B] [--gpu 2]
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from lfp.io import sha256, write_json  # noqa: E402

AUDIT_BIN = ROOT / "models/build-plan23-cuda-acc-audit/lisflood"
OUT = ROOT / "runs/diagnostics/PLAN23"
INPUT_FILES = ("dem.dem", "start.wd", "run.par", "model.bci", "model.bdy",
               "rain.rain", "stage.stage")


def rerun(case: str, gpu: int, cell_steps: int) -> dict:
    # M04-D 定义为「原始 Q vs dry-check 后有效 Q」的对照：与 M04-B 输入完全相同。
    src = (OUT / "M04-B" / "input_cuda_acc_audit"
           if case == "M04-D" else OUT / case / "input_cuda_acc_audit")
    dst = OUT / case / "input_cuda_acc_audit_v3"
    if dst.exists():
        raise FileExistsError(f"拒绝覆盖已有 v3 目录: {dst}")
    if not (src / "plan23_mass_steps.csv").exists():
        return dict(case=case, status="missing_source")
    dst.mkdir(parents=True)
    inputs = {}
    for name in INPUT_FILES:
        p = src / name
        if p.exists():
            shutil.copy2(p, dst / name)
            inputs[name] = dict(sha256=sha256(dst / name), bytes=p.stat().st_size)
    env = dict(os.environ)
    env["CUDA_VISIBLE_DEVICES"] = str(gpu)
    env["PLAN23_AUDIT_DIR"] = "."
    if cell_steps:
        env["PLAN23_AUDIT_CELL_STEPS"] = str(cell_steps)
    env["PLAN23_AUDIT_NODATA_EVENTS"] = "1" if case.startswith("M05") else "0"
    t0 = time.time()
    with open(dst / "stdout.log", "w") as fo, open(dst / "stderr.log", "w") as fe:
        p = subprocess.run([str(AUDIT_BIN), "run.par"], cwd=dst, env=env,
                           stdout=fo, stderr=fe, timeout=3600)
    wall = time.time() - t0
    (dst / "exitcode.txt").write_text(f"{p.returncode}\n")
    rec = dict(case=case, solver="cuda_acc_audit_v3", status="ok",
               inputs_from=("M04-B" if case == "M04-D" else case),
               exit_code=p.returncode, wall_s=round(wall, 2),
               run_dir=str(dst.relative_to(ROOT)), inputs=inputs,
               audit_csv_sha256=sha256(dst / "plan23_mass_steps.csv"),
               audit_csv_rows=sum(1 for _ in open(dst / "plan23_mass_steps.csv")))
    # 生成 §6.8 产品（summary/terms/events）
    subprocess.run([sys.executable, str(ROOT / "scripts/23_02_mass_products.py"),
                    str(dst)], check=True, capture_output=True, text=True)
    write_json(dst / "rerun_manifest.json", rec)
    return rec


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default=None,
                    help="逗号分隔；默认全部 M01-A..M05-B")
    ap.add_argument("--gpu", type=int, default=2)
    ap.add_argument("--cell-steps", type=int, default=4)
    args = ap.parse_args()
    cases = (args.cases.split(",") if args.cases else
             ["M01-A", "M01-B", "M01-C", "M02-A", "M02-B", "M02-C",
              "M03-A", "M03-B", "M03-C", "M03-D",
              "M04-A", "M04-B", "M04-C", "M04-D", "M05-A", "M05-B"])
    recs = []
    for case in cases:
        rec = rerun(case, args.gpu, args.cell_steps)
        recs.append(rec)
        print(json.dumps({case: {k: rec.get(k) for k in
                                 ("status", "exit_code", "wall_s", "audit_csv_rows")}},
                         ensure_ascii=False), flush=True)
    write_json(OUT / "M_audit_v3_rerun_results.json", dict(runs=recs))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
