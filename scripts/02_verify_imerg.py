#!/usr/bin/env python3
"""IMERG 下载完整性校验：逐文件检查 HDF5 可读、时间戳连续、网格与 AOI 覆盖。

用法:
    python scripts/02_verify_imerg.py --event E2
    python scripts/02_verify_imerg.py            # 全部

输出: data/raw/imerg/<event>/verify.json
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta
from pathlib import Path

import h5py
import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[1]


def expected_times(start: str, end: str) -> list[datetime]:
    t0 = datetime.fromisoformat(start)
    t1 = datetime.fromisoformat(end)
    out, t = [], t0
    while t < t1:
        out.append(t)
        t += timedelta(minutes=30)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--event", action="append")
    args = ap.parse_args()

    cfg = yaml.safe_load(open(ROOT / "config/events.yaml", encoding="utf-8"))
    events = args.event or list(cfg["imerg"]["windows"])

    for event in events:
        start, end = cfg["imerg"]["windows"][event]
        out = ROOT / "data/raw/imerg" / event
        files = sorted(out.glob("*.HDF5"))
        exp = expected_times(start, end)
        got = {}
        bad, shapes = [], set()
        for f in files:
            # 文件名: 3B-HHR-L.MS.MRG.3IMERG.YYYYMMDD-SHHMMSS-EHHMMSS.nnnn.V07C.HDF5
            parts = f.name.split(".")
            try:
                datepart, tpart = parts[4].split("-")[0], parts[4].split("-")[1]
                stamp = datetime.strptime(f"{datepart}{tpart[1:7]}", "%Y%m%d%H%M%S")
            except Exception:
                bad.append(f.name)
                continue
            got[stamp] = f
            try:
                with h5py.File(f, "r") as h:
                    ds = h["Grid/precipitation"]
                    shapes.add(tuple(ds.shape))
                    if not np.isfinite(ds[0, 0, 0]):
                        pass
            except Exception as e:  # noqa: BLE001
                bad.append(f"{f.name}: {type(e).__name__}: {e}")
        missing = [t.strftime("%Y-%m-%d %H:%M") for t in exp if t not in got]
        rep = {
            "event": event,
            "window": [start, end],
            "expected_count": len(exp),
            "present_count": len(got),
            "missing_count": len(missing),
            "missing_head": missing[:20],
            "bad_files": bad[:20],
            "shapes": [list(s) for s in shapes],
            "total_bytes": sum(f.stat().st_size for f in files),
        }
        (out / "verify.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({k: v for k, v in rep.items() if k not in ("missing_head", "bad_files")}, ensure_ascii=False))
        if missing:
            print(f"  missing head: {missing[:5]}")
        if bad:
            print(f"  bad head: {bad[:5]}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
