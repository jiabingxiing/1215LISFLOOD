#!/usr/bin/env python3
"""运行 LISFLOOD-FP 算例（GPU，CUDA_VISIBLE_DEVICES 指定），写 manifest。

用法: python scripts/11_run.py runs/E2/50m-base [--gpu 2] [--minutes 60]
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "models/lisflood-fp-8.3/build/lisflood"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--gpu", type=int, default=2)
    ap.add_argument("--minutes", type=float, default=0, help="0=不限制")
    ap.add_argument("--log", default="run.log")
    args = ap.parse_args()
    d = (ROOT / args.run).resolve()
    if (d / "res.mass").exists():
        print("已有 res.mass，拒绝覆盖:", d)
        return 2
    env = dict(os.environ)
    env["CUDA_VISIBLE_DEVICES"] = str(args.gpu)
    t0 = time.time()
    cmd = [str(BIN), "-v", "run.par"]
    timeout = args.minutes * 60 if args.minutes > 0 else None
    with open(d / args.log, "w") as f:
        p = subprocess.run(cmd, cwd=d, env=env, stdout=f, stderr=subprocess.STDOUT,
                           timeout=timeout)
    wall = time.time() - t0
    man = {"binary": str(BIN), "gpu": args.gpu, "wall_s": wall,
           "returncode": p.returncode, "started": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "argv": cmd}
    mf = d / "run_manifest.json"
    mf.write_text(json.dumps(man, indent=2))
    print(f"done rc={p.returncode} wall={wall:.0f}s -> {d}")
    return p.returncode


if __name__ == "__main__":
    raise SystemExit(main())
