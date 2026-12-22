"""WP39 tests (read-only): local 1D-2D/SGC benchmark reuse."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"


def test_manifest_and_no_gpu():
    m = json.loads((MAN / "wp39_manifest.json").read_text())
    assert m["status"] == "PASS_LOCAL_DIAGNOSTIC_REUSE"
    b = m["branch_status"]
    assert b["new_model_runs"] == "NONE_REUSED_WP13_84_CPU"
    assert b["gpu_cuda"] == "NOT_MODIFIED_NOT_USED"
    assert b["field_sections"].startswith("0/109")
    assert b["exchange_mass_closure"] == "NOT_PROVEN_NO_CONN_Q_OUTPUT"
    for p in m["deliverables"]:
        assert (ROOT / p).exists(), p


def test_exchange_ledger_and_uncertainty():
    l = pd.read_csv(REP / "WP39_EXCHANGE_MASS_LEDGER.csv", encoding="utf-8-sig")
    assert len(l) == 84
    assert (l.rc == 0).all()
    assert l.drive.eq("CPU").all()
    b = l[l.arch == "B"]
    c = l[l.arch == "C"]
    # no independent connection-face flux output for B and C
    assert b.conn_faces_peak.isna().all()
    assert c.conn_faces_peak.isna().all()
    # SGC has tightest relative mass error in the prototype suite
    assert b.verr_rel.median() < l[l.arch == "A"].verr_rel.median()
    assert b.verr_rel.median() < l[l.arch == "C"].verr_rel.median()
    u = pd.read_csv(REP / "WP39_ARCHITECTURE_UNCERTAINTY.csv", encoding="utf-8-sig")
    assert set(u.arch) == {"A", "B", "C", "D"}
    assert len(u) == 20


def test_stage_curves_band_and_no_field_survey():
    s = pd.read_csv(REP / "WP39_STAGE_AREA_CONVEYANCE_CURVES.csv", encoding="utf-8-sig")
    assert s.prototype.nunique() == 5
    assert set(s.variant) == {"central", "narrow_shallow", "wide_deep", "n_low", "n_high"}
    assert len(s) == 5 * 4 * 5
    # wide deeper > central > narrow shallow in conveyance
    g = s[(s.h_frac == 1.0)].pivot(index="prototype", columns="variant", values="K_bank_slope_m3s")
    assert (g["wide_deep"] >= g["central"]).all()
    assert (g["central"] >= g["narrow_shallow"]).all()
    assert (g["wide_deep"] > g["narrow_shallow"]).all()
    txt = (REP / "WP39_LOCAL_1D2D_CHANNEL_BENCHMARK.md").read_text(encoding="utf-8")
    assert "NOT_FIELD_SURVEYED" in txt
    assert "未证明" in txt
