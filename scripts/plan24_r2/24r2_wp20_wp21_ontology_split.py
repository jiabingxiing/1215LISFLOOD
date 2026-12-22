#!/usr/bin/env python3
"""WP20 regional parameter ontology tables + WP21 leakage/dependency report (offline only)."""
from __future__ import annotations

import csv
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"


def feature_table() -> None:
    rows = [
        ("F01", "river_width_to_grid_ratio", "channel_class", "WP03/WP08 断面几何", "PARTIAL", "可算（109 断面）"),
        ("F02", "channel_slope", "channel_class", "WP03 纵剖面", "PARTIAL", "可算"),
        ("F03", "stream_order", "channel_class", "MERIT 河网/upa", "PARTIAL", "可算"),
        ("F04", "curvature_sinuosity", "channel_class", "WP03 断面", "PARTIAL", "可算"),
        ("F05", "cross_section_uncertainty", "channel_class", "WP08 分辨率差", "PARTIAL", "可算（敏感性）"),
        ("F06", "floodplain_landcover_fraction", "floodplain_landcover", "WP07 CLCD/Esri 分数栅格", "PARTIAL", "已有数据"),
        ("F07", "terrain_relief", "soil_geology_runoff", "DEM", "PARTIAL", "可算"),
        ("F08", "soil_lithology_karst", "soil_geology_runoff", "缺数据", "MISSING", "UNKNOWN"),
        ("F09", "urban_impervious_fraction", "urban_drainage", "CLCD class 8", "PARTIAL", "可算"),
        ("F10", "drainage_structure_density", "urban_drainage", "缺数据", "MISSING", "UNKNOWN"),
        ("F11", "tidal_backwater_flag", "event_forcing", "缺潮位资料", "MISSING", "UNKNOWN"),
    ]
    with open(REP / "WP20_FEATURE_TABLE.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f); w.writerow(["feature_id", "feature", "layer", "source", "availability", "note"]); w.writerows(rows)


def parameter_prior_table() -> None:
    rows = [
        ("P01", "solver_global", "dt / CFL / wet-dry threshold", "frozen; no calibration", "solver design", "FROZEN"),
        ("P02", "channel_class", "n_channel", "0.025–0.15 (prior from WP09/R1-R3)", "WP09/R1-R3 prior", "PRIOR_ONLY"),
        ("P03", "channel_class", "width / bankfull_depth", "from DEM width (uncertain)", "WP03/WP08", "PRIOR_ONLY"),
        ("P04", "floodplain_landcover", "n_floodplain", "0.025–0.15 (landcover prior)", "WP09/R1-R3", "PRIOR_ONLY"),
        ("P05", "soil_geology_runoff", "cn_scs / k_nash", "CN 60–75; k 5–14 h (WP12 members)", "WP12", "PRIOR_ONLY"),
        ("P06", "urban_drainage", "drainage_density / pump", "UNKNOWN (no data)", "—", "DATA_MISSING"),
        ("P07", "event_forcing", "rain_multiplier / upstream_q", "not a static parameter", "WP17 forcing", "FORCING"),
        ("P08", "observation_operator", "station_probe / sar_mask", "freeze required", "WP16/WP18", "FREEZE_REQUIRED"),
    ]
    with open(REP / "WP20_PARAMETER_PRIOR_TABLE.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f); w.writerow(["prior_id", "layer", "parameter", "prior_range", "source", "status"]); w.writerows(rows)


def zoning_layer() -> None:
    rows = [
        ("Z1", "ningming_mingjiang_corridor", "明江", "CANDIDATE_ZONE__DATA_LIMITED", "109 fixed sections; 2026-07/08 events"),
        ("Z2", "guigang_yujiang", "郁江", "CANDIDATE_ZONE__DATA_LIMITED", "guigang 100 m scenario"),
        ("Z3", "jiulong_qinjiang", "钦江", "CANDIDATE_ZONE__DATA_LIMITED", "jiulong 100 m scenario"),
    ]
    with open(REP / "WP20_ZONING_LAYER.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f); w.writerow(["zone_id", "zone_name", "basin", "status", "evidence"]); w.writerows(rows)


def leakage_report() -> None:
    d = pd.read_csv(REP / "WP16_OBSERVATION_ROLE_LEDGER.csv")
    out = []
    for _, r in d.iterrows():
        out.append(dict(observation_id=r.observation_id, variable=r.variable, roles=r.roles,
                        used_to_construct_boundary=r.used_to_construct_boundary,
                        used_to_select_parameters=r.used_to_select_parameters,
                        used_to_select_scenario=r.used_to_select_scenario,
                        independent_validation=r.independent_validation,
                        independence_basis=r.independence_reason,
                        leakage_flag=("CLEAN" if str(r.independent_validation).lower() == "false"
                                      else "INDEPENDENT_VALIDATION_CLAIM")))
    pd.DataFrame(out).to_csv(REP / "WP21_LEAKAGE_DEPENDENCY_REPORT.csv", index=False, encoding="utf-8-sig")


def main() -> int:
    feature_table(); parameter_prior_table(); zoning_layer(); leakage_report()
    print("WP20/21 tables done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
