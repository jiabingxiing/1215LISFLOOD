"""WP35 tests (read-only): rebuilt WP12 member forcing consistency."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
RUNS = ROOT / "runs/plan24_r2"


def test_manifest_and_stale_marking():
    m = json.loads((MAN / "wp35_manifest.json").read_text())
    assert m["status"] == "PASS_DIAGNOSTIC_REBUILD"
    assert m["branch_status"]["old_members"] == "STALE_FOR_REVISED_RAIN_FORCING"
    assert "3/20" in m["branch_status"]["anchor_violations"]
    assert m["branch_status"]["independent_validation"] == "NONE"
    for p in m["deliverables"]:
        assert (ROOT / p).exists(), p
    st = json.loads((MAN / "wp35_stale_marking.json").read_text())
    assert st["n"] == 20 and len(st["members"]) == 20
    assert all(x["marked"] == "STALE_FOR_REVISED_RAIN_FORCING" for x in st["members"])
    # no marking file was written into historical WP12 directories
    assert all(x["marking_sidecar_written"] is False for x in st["members"])


def test_dependency_ledger_rain_and_binary():
    d = pd.read_csv(REP / "WP35_MEMBER_DEPENDENCY_LEDGER.csv", encoding="utf-8-sig").set_index("member")
    assert len(d) == 20
    # all 19 executable old members' model net_rain was C0; identity B_alpha1.0 has no
    # solver inputs / net_rain.rain in the old WP12 directory (identity-only), so it is NA.
    ex = d.loc[d.index != "B_alpha1.0", "old_rain_is_c0"]
    assert len(ex) == 19 and bool(ex.all())
    assert pd.isna(d.loc["B_alpha1.0", "old_rain_sha256"])
    # 16/20 old Q layers use corrected IMERG or ERA5, 4 non-corrected structures still distinct
    assert d.loc["A_CN65_k9", "q_rain_source"] == "IMERG_corrected"
    assert d.loc["A_ERA5_CN65_k9", "q_rain_source"] == "ERA5"
    assert d.loc["B_alpha0.7", "q_loss_model"] != "SCS-CN"
    # old and new binaries are the same production GPU binary for rebuilt runs
    assert d.loc["A_CN60_k5", "new_binary_sha256"].startswith("e076598c")
    # new 2D rain is not the old C0 hash for rebuilt members
    c0 = "6e20d61d1a6f04b1615e2786b615745a71aa070a5f3465634094fafd665f9341"
    assert d.loc["A_CN60_k5", "new_rain_sha256"] != c0
    assert d.loc["A_CN60_k5", "new_status"] == "RUN_COMPLETE"
    assert d.loc["B_alpha1.0", "new_status"] == "IDENTITY_REUSE_WP34_R1"


def test_anchor_violations_are_structural_and_kept():
    d = pd.read_csv(REP / "WP35_MEMBER_DEPENDENCY_LEDGER.csv", encoding="utf-8-sig").set_index("member")
    bad = d[~d["anchor_ok"].astype(bool)]
    assert set(bad.index) == {"P_WIDTH_X1P5", "C1_IMERG_CN65_PEAK20_WIDTH150", "C3_IMERG_CN75_EARLY4"}
    assert abs(bad.loc["P_WIDTH_X1P5", "t48"] - 211.6938) < 1e-3
    assert abs(bad.loc["C1_IMERG_CN65_PEAK20_WIDTH150", "t48"] - 212.8325) < 1e-3
    assert abs(bad.loc["C3_IMERG_CN75_EARLY4", "t48"] - 206.0190) < 1e-3
    # violations are not silently corrected
    imp = pd.read_csv(REP / "WP35_BOUNDARY_AND_RAIN_VOLUME_LEDGER.csv", encoding="utf-8-sig").set_index("member")
    assert abs(imp.loc["P_WIDTH_X1P5", "t48_upstream_m3s"] - 211.6938) < 1e-3
    assert imp.loc["P_WIDTH_X1P5", "anchor_ok"] == False  # noqa: E712


def test_missing_80703400_role_and_rain_ledger():
    miss = pd.read_csv(REP / "WP35_MISSING_STATION_ROLES.csv", encoding="utf-8-sig").set_index("item")
    row = miss.loc["80703400_discharge_role_record"]
    assert row["status"] == "MISSING_NOT_AVAILABLE"
    assert "E2_hydro_long.csv" in row["what_exists"]
    assert "e2_80703400_z" in row["ledger_has"]

    led = pd.read_csv(REP / "WP35_BOUNDARY_AND_RAIN_VOLUME_LEDGER.csv", encoding="utf-8-sig").set_index("member")
    # rain sums: 240-row sums for corrected IMERG CN65; old C0 241-row sum was 124.2992
    assert abs(led.loc["A_CN65_k9", "rain_net_240_sum_mm"] - 35.4633) < 1e-3
    assert abs(led.loc["A_CN60_k5", "rain_net_240_sum_mm"] - 27.3481) < 1e-3
    assert abs(led.loc["A_CN75_k5", "rain_net_240_sum_mm"] - 54.1663) < 1e-3
    assert abs(led.loc["A_CN65_k9", "rain_pre48_mm"]) < 1e-9
    # rebuilt runs all pass completeness scan recorded in manifest
    m = json.loads((MAN / "wp35_manifest.json").read_text())
    assert m["extra"]["n_new_240h"] == 19
    assert m["extra"]["failed"] == []
    assert (RUNS / "P24R2-WP35-A_CN60_k5" / "eval.json").exists()
