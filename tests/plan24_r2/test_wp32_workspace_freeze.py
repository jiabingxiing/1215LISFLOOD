"""WP32 workspace-protection tests (read-only)."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
SNAP = ROOT / "runs/plan24_r2/P24R2-WP32-WORKSPACE-SNAPSHOT"


def test_wp32_snapshot_and_hashes_complete():
    s = json.loads((MAN / "wp32_workspace_snapshot.json").read_text())
    assert s["kind"] == "WORKSPACE_SNAPSHOT" and s["no_destructive_actions"] is True
    assert s["n_files"] > 120
    csv = pd.read_csv(REP / "WP32_WORKTREE_FILE_HASHES.csv")
    assert len(csv) == s["n_files"]
    assert csv["sha256"].notna().all()
    # snapshot copied, not moving anything
    assert SNAP.exists() and any(SNAP.rglob("*"))
    assert (SNAP / "reports/plan24_r2/STATUS.md").exists()
    # every listed file still exists at its live path
    assert all((ROOT / p).exists() for p in csv.path)


def test_wp32_gate_invariant():
    g = json.loads((REP / "WP32_GATE_INVARIANT.json").read_text())
    assert g["c0_equal_WP25_WP31_invariant"] is True
    assert g["c0_base_equals_historical"] is True
    assert g["gates"]["S11"] == "FAIL" and g["gates"]["S12"] == "LOCKED"
    assert g["gates"]["E3"] == "NOT_OPEN" and g["gates"]["E1"] == "shadow_only"
    assert g["c0_net_rain_sha_unchanged"] == "6e20d61d1a6f04b1615e2786b615745a71aa070a5f3465634094fafd665f9341"
    assert g["c0_eval_emass"] == 0.002465


def test_wp32_run_index_and_tests_recorded():
    idx = pd.read_csv(REP / "WP32_RUN_INDEX.csv")
    assert len(idx) >= 60
    ids = set(idx.run_id)
    assert "P24R2-WP17R-E2-RAIN-SEM-DIAG" in ids
    assert "P24R2-WP26-B0_CPU_CONTROL" in ids and "P24R2-WP26-B1_CPU" in ids
    assert sum(ids.__contains__(f"P24R2-WP12-{m}") for m in
               ["A_CN60_k5", "A_CN60_k9"]) == 2
    m = json.loads((MAN / "wp32_manifest.json").read_text())
    assert m["status"] == "PASS"
    assert m["tests"]["returncode"] == 0
    assert "174 passed" in " ".join(m["tests"]["tail"])
