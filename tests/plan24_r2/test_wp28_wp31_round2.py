"""WP28–WP31 (P4–P7) 复核测试（只读）。"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"


def test_wp28_wp12_rain_provenance_consistency():
    s = json.loads((MAN / "wp28_wp12_rain_consistency_summary.json").read_text())
    assert s["n_members"] == 20 and s["n_model_net_rain_old"] == 20
    p = pd.read_csv(REP / "WP28_WP12_RAIN_PROVENANCE_AUDIT.csv")
    assert len(p) == 20
    assert (p["model_net_rain_semantics"] == "OLD_C0_UNCORRECTED").all()
    assert (p["q_member_rain_source"] == "IMERG_corrected").sum() == 16
    rc = pd.read_csv(REP / "WP28_WP12_RUNOFF_COEFFICIENT.csv")
    assert rc["runoff_coefficient"].between(0.9, 1.0).all()
    ov = pd.read_csv(REP / "WP28_WP12_B_REGIONALIZATION_OVERLAP.csv").set_index("check")["value"].to_dict()
    assert float(ov["east_boundary_volume_max"]) == 0.0 and float(ov["east_rainfall_added_max"]) == 0.0
    assert int(float(ov["n_upstream_at_48h_equals_206"])) == 17


def test_wp29_sar_time_window_and_metrics():
    tw = pd.read_csv(REP / "WP29_SAR_TIME_WINDOW_GUIGANG.csv")
    assert set(tw.t_h) == {228.0, 234.0, 240.0}
    r = tw[tw.t_h == 234.0].iloc[0]
    assert abs(r.CSI - 0.0746) < 0.01 and r.TP == 747
    ms = pd.read_csv(REP / "WP29_SAR_METRIC_SUITE_GUIGANG.csv")
    assert {"CSI", "IoU", "POD", "FAR", "Precision", "F1", "bd_sim2obs_mean_km", "FSS_n5"} <= set(ms.columns)
    th = pd.read_csv(REP / "WP29_SAR_THRESHOLD_SENSITIVITY_GUIGANG.csv")
    assert len(th) == 5 and th.CSI.max() < 0.2
    s = json.loads((MAN / "wp29_sar_operator_v2_summary.json").read_text())
    assert abs(s["t_image_from_start_h"] - 234.706) < 0.01
    assert s["correct_nearest_snapshots_h"] == [234.0, 240.0]


def test_wp30_wp14_family_split_summary():
    f = pd.read_csv(REP / "WP30_WP14_PATTERN_FAMILY_SUMMARY.csv").set_index("family")
    assert int(f.loc["train", "n_pass"]) == 14 and int(f.loc["train", "n_rows"]) == 15
    assert int(f.loc["holdout", "n_pass"]) == 1 and int(f.loc["holdout", "n_rows"]) == 8
    assert abs(f.loc["holdout", "pass_rate"] - 0.125) < 1e-6


def test_wp31_layer_structure_design_only():
    t = pd.read_csv(REP / "WP31_PARAMETER_LAYER_TABLE.csv")
    assert len(t) == 7 and "event_forcing" in set(t.layer_id)
    f = pd.read_csv(REP / "WP31_REGION_FOCUS_ACTIONS.csv")
    e3 = f[f.region == "E3_blind"].iloc[0]
    assert e3.allowed_evidence == "NOT_OPEN"
    assert "DESIGN_ONLY" in (REP / "WP31_REGIONAL_PARAMETERIZATION_VALIDATION_FRAMEWORK.md").read_text()
