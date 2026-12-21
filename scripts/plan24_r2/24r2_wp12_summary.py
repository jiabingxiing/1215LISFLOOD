#!/usr/bin/env python3
"""WP12 汇总：从 WP12_MEMBER_METRICS.json + WP12_MEMBER_BUILD.csv 生成汇总 CSV。

产出：
- reports/plan24_r2/WP12_MEMBER_SUMMARY.csv
- reports/plan24_r2/WP12_TRANSIT_SENSITIVITY.csv
- reports/plan24_r2/WP12_SINGLE_FACTOR_COMPARISON.csv
- reports/plan24_r2/WP12_BOUNDARY_LEDGER.csv
- reports/plan24_r2/WP12_ENSEMBLE_SPREAD.csv
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

REP = C.REP
MET = REP / "WP12_MEMBER_METRICS.json"
BUILD = REP / "WP12_MEMBER_BUILD.csv"


def family(m: str) -> str:
    if m.startswith("A_"):
        return "A_event_rainfall_runoff"
    if m.startswith("B_"):
        return "B_regionalisation"
    if m.startswith("P_"):
        return "single_factor"
    return "combination"


def main() -> int:
    mm = json.loads(MET.read_text())
    bd = pd.read_csv(BUILD).set_index("member")
    rows = []
    for m in mm:
        name = m["member"]
        st = m["stage"]; tr = m["transit"]; rc = m["reach"]; bl = m["boundary_ledger"]
        p = bl.get("params", {})
        r4 = st.get("80704000", {}); r10 = st.get("80704100", {})
        b = bd.loc[name] if name in bd.index else {}
        rows.append(dict(
            member=name, family=family(name),
            structure=bl.get("structure"), rain=p.get("rain"), cn=p.get("cn"),
            k_h=p.get("k_h"), alpha=p.get("alpha"),
            upstream_at_48h=float(bl.get("upstream_at_48h_m3s", np.nan)),
            q_member_peak_m3s=bl.get("q_member_peak_m3s"),
            q_member_peak_t_h=bl.get("q_member_peak_t_h"),
            q_member_volume_Mm3=(bl.get("q_member_volume_0_240_m3") or np.nan) / 1e6,
            total_peak_m3s=bl.get("total_peak_m3s"), total_peak_t_h=bl.get("total_peak_t_h"),
            eval_emass=m["eval_emass"], eval_emass_pass=m["eval_emass_pass"],
            s80704000_peak_m=r4.get("peak_m"), s80704000_peak_t_h=r4.get("peak_t_h"),
            s80704000_nse=r4.get("nse_rise"), s80704000_rmse_m=r4.get("rmse_rise_m"),
            s80704000_peak_timing_h=r4.get("peak_timing_h"),
            s80704100_peak_m=r10.get("peak_m"), s80704100_peak_t_h=r10.get("peak_t_h"),
            s80704100_nse=r10.get("nse_rise"), s80704100_rmse_m=r10.get("rmse_rise_m"),
            s80704100_peak_timing_h=r10.get("peak_timing_h"),
            peak_lag_h=tr.get("peak_lag_h"), rise50_lag_h=tr.get("rise50_lag_h"),
            reach_S_max_delta_Mm3=rc.get("S_max_delta_Mm3"),
            reach_transect_in_Mm3=rc.get("transect_in_cum_Mm3"),
            reach_transect_out_Mm3=rc.get("transect_out_cum_Mm3"),
            rain_cum_Mm3=rc.get("rain_cum_Mm3"),
            qpeak_lag_h=rc.get("qpeak_lag_h"),
            peak_build=float(b.get("peak", np.nan)) if len(b) else np.nan,
            peak_t_build=float(b.get("peak_t", np.nan)) if len(b) else np.nan,
            vol_build=float(b.get("vol", np.nan)) if len(b) else np.nan,
        ))
    df = pd.DataFrame(rows)
    df.to_csv(REP / "WP12_MEMBER_SUMMARY.csv", index=False, encoding="utf-8-sig")

    # --- transit
    tr = df[["member", "family", "peak_lag_h", "rise50_lag_h",
             "s80704000_peak_t_h", "s80704100_peak_t_h",
             "s80704000_peak_m", "s80704100_peak_m", "qpeak_lag_h"]].copy()
    tr["obs_peak_lag_h"] = 144.0 - 137.0
    tr["obs_t50_lag_h"] = 119.0 - 113.0
    tr.to_csv(REP / "WP12_TRANSIT_SENSITIVITY.csv", index=False, encoding="utf-8-sig")

    # --- single-factor vs baseline A_CN65_k9
    base = df[df.member == "A_CN65_k9"].iloc[0]
    sf = df[df.family.isin(["single_factor", "combination"])].copy()
    for col in ["total_peak_m3s", "total_peak_t_h", "s80704100_peak_m", "s80704100_nse",
                "peak_lag_h", "reach_S_max_delta_Mm3"]:
        sf[f"d_{col}"] = sf[col] - base[col]
    sf["d_peak_pct"] = (sf["total_peak_m3s"] / base["total_peak_m3s"] - 1) * 100
    sf.to_csv(REP / "WP12_SINGLE_FACTOR_COMPARISON.csv", index=False, encoding="utf-8-sig")

    # --- boundary ledger (flatten)
    led = []
    for m in mm:
        bl = m["boundary_ledger"]
        led.append({k: bl.get(k) for k in [
            "member", "structure", "upstream_volume_m3", "zuojiang_volume_m3",
            "rain_volume_m3", "east_boundary_volume_m3", "east_rainfall_added",
            "pre_event_upstream_m3s", "upstream_at_48h_m3s", "q_member_peak_m3s",
            "q_member_peak_t_h", "q_member_volume_0_240_m3", "total_peak_m3s",
            "total_peak_t_h", "no_double_count_rule", "bdy_upstream_block_sha256"]})
    pd.DataFrame(led).to_csv(REP / "WP12_BOUNDARY_LEDGER.csv", index=False, encoding="utf-8-sig")

    # --- ensemble spread (structural members only, 12)
    sm = df[df.family.isin(["A_event_rainfall_runoff", "B_regionalisation"])].copy()
    cols = ["total_peak_m3s", "total_peak_t_h", "s80704100_peak_m", "s80704100_nse",
            "peak_lag_h", "reach_S_max_delta_Mm3", "eval_emass"]
    sp = sm[cols].agg(["min", "median", "max", "std"]).T.reset_index().rename(columns={"index": "quantity"})
    sp["range"] = sp["max"] - sp["min"]
    sp.to_csv(REP / "WP12_ENSEMBLE_SPREAD.csv", index=False, encoding="utf-8-sig")
    print("members", len(df), "set", df.family.value_counts().to_dict())
    print("spread peak:", sp.loc[sp.quantity == "total_peak_m3s"].to_dict("records"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
