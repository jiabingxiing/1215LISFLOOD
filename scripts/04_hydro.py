#!/usr/bin/env python3
"""S4：两份 xlsx 解析为窄长表、质检、输出 CSV。"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from lfp.hydro import load_e1, load_e2, qc_station, qc_summary
from lfp.io import write_json

ROOT = Path(__file__).resolve().parents[1]
E2_XLSX = "/data/xiongjiabing/Datasets/洪涝相关数据/广西河道水情_20260703-20260710.xlsx"
E1_XLSX = "/data/xiongjiabing/Datasets/洪涝相关数据/2026年紫檀期间_广西站点逐小时河道水情.xlsx"
MINGJIANG = {"80703300", "80703400", "80703500", "80704000", "80704100", "80704400", "80702800", "807F6505"}
# 左江三站（下游回水/边界核对，非明江干流）
ZUOJIANG = {"80702400", "80702200", "80702600"}
WHITELIST = MINGJIANG | ZUOJIANG


def process(df, tag):
    df = df[df["station_id"].isin(WHITELIST)].copy()
    qc = []
    frames = []
    for sid, g in df.groupby("station_id", sort=True):
        gq = qc_station(g)
        frames.append(gq)
        s = qc_summary(gq)
        s.update({"station_id": sid, "event": tag, "name": g["name"].iloc[0]})
        qc.append(s)
    return pd.concat(frames, ignore_index=True), pd.DataFrame(qc)


def main() -> int:
    out = ROOT / "data/processed/hydro"
    out.mkdir(parents=True, exist_ok=True)
    e2 = load_e2(E2_XLSX)
    e1 = load_e1(E1_XLSX)
    a, qa = process(e2, "E2")
    b, qb = process(e1, "E1")
    a.to_csv(out / "E2_hydro_long.csv", index=False)
    b.to_csv(out / "E1_hydro_long.csv", index=False)
    qc = pd.concat([qa, qb], ignore_index=True)
    qc.to_csv(out / "qc_summary.csv", index=False)
    print(qc.to_string())
    write_json(out / "manifest.json", {
        "script": "scripts/04_hydro.py",
        "inputs": [E2_XLSX, E1_XLSX],
        "params": {"max_gap_h": 2, "jump_threshold_m_per_h": 3},
        "stations": sorted(WHITELIST),
        "mingjiang_stations": sorted(MINGJIANG),
        "zuojiang_stations": sorted(ZUOJIANG),
        "station_metadata": {
            "note": "ST_STBPRP_B DRNA（流域面积 km²）/DSTRVM（至河口 km）",
            "DRNA": {"80704000": 4281.0, "80702400": 26823.0,
                     "80702600": 30942.0, "80702200": 12465.0},
            "DSTRVM": {"80704000": 90.0, "80702400": 140.0,
                       "80702600": 60.0, "80702200": 0.0},
            "FLPQ": "ST_RVFCCH_B 中 FLPQ（平滩流量）全库 258 站均为空，"
                    "故 PLAN §7.4 的平滩流量只能用 Z–Q 拐点推断（见 S3 报告 §8.2）",
        },
    })
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
