"""WP37 tests (read-only): Guigang S1 exact-time validation."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"


def test_manifest_exact_time_and_no_selection():
    m = json.loads((MAN / "wp37_manifest.json").read_text())
    assert m["status"] == "PASS_DIAGNOSTIC_ONLY"
    b = m["branch_status"]
    assert b["exact_time"] == "2024-09-12T18:42:22+08:00"
    assert abs(b["t_image_h"] - 234.706) < 1e-3
    assert b["snapshot_235"] == "NOT_AVAILABLE"
    assert b["best_time_or_threshold_selection"] == "NONE"
    assert b["independent_validation"] == "NONE"
    for p in m["deliverables"]:
        assert (ROOT / p).exists(), p


def test_time_window_metrics():
    d = pd.read_csv(REP / "WP37_S1_TIME_WINDOW_METRICS.csv", encoding="utf-8-sig")
    assert len(d) == 5
    assert d.frame.tolist() == ["snapshot_228_legacy", "snapshot_234", "snapshot_240",
                                "state_bracket_234_240", "snapshot_235_requested"]
    # official obs water area 11.29 km2 = 1129 cells; threshold table uses n_obs_cells 668 at -19 dB
    assert (d.area_obs_km2.round(2) == 11.29).all()
    t234 = d[d.frame == "snapshot_234"].iloc[0]
    assert abs(t234.CSI - 0.0746) < 0.002
    t235 = d[d.frame == "snapshot_235_requested"].iloc[0]
    # 235 h is NOT a real snapshot and has no CSI (not substituted)
    assert bool(t235.real_snapshot) is False and pd.isna(t235.CSI)
    assert "NOT_AVAILABLE" in str(t235.note)
    bracket = d[d.frame == "state_bracket_234_240"].iloc[0]
    assert abs(bracket.t_h - 234.706) < 1e-3 and bool(bracket.real_snapshot) is False
    assert (d.real_snapshot == True).sum() == 3  # 228, 234, 240 only


def test_threshold_sensitivity_is_interval_not_picked():
    t = pd.read_csv(REP / "WP37_S1_THRESHOLD_SENSITIVITY.csv", encoding="utf-8-sig")
    assert len(t) >= 3
    # never picks the max-CSI threshold as the reported answer
    txt = (REP / "WP37_GUIGANG_S1_EXACT_TIME_VALIDATION.md").read_text(encoding="utf-8")
    assert "0.0746" in txt and "234.706" in txt
    assert "不得" in txt or "不允许" in txt
    assert "change_compare_unavailable" in txt
    assert "34,279" in txt or "34279" in txt or "67.1" in txt


def test_no_235_snapshot_fabrication():
    txt = (REP / "WP37_GUIGANG_S1_EXACT_TIME_VALIDATION.md").read_text(encoding="utf-8")
    assert "NOT_AVAILABLE" in txt or "无快照" in txt
    for bad in ("t=235 快照", "采用 235 h 快照"):
        assert bad not in txt
