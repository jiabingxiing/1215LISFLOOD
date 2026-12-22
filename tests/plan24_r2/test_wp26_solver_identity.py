"""WP26 / P2 求解器身份与 B0/B1 CPU 配对测试（只读）。"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
RUNS = ROOT / "runs/plan24_r2"


def test_path_a_blocked_solver_identity():
    s = json.loads((MAN / "wp26_solver_identity_status.json").read_text())
    assert s["path_a"]["status"] == "BLOCKED_SOLVER_IDENTITY"
    assert s["path_a"]["no_cross_binary_b1"] is True
    ev = pd.read_csv(REP / "WP26_SOLVER_IDENTITY_EVIDENCE.csv").set_index("item")["value"].to_dict()
    assert str(ev["b0_exe_sha256_now"]).startswith("65130608")
    assert str(ev["wine_available"]).lower() == "false"
    assert str(ev["b0_exe_filetype"]).find("PE32+") >= 0


def test_staging_only_yujiang_differs():
    m = json.loads((MAN / "wp26_staging_manifest.json").read_text())
    runs = m["runs"]
    b0 = runs["P24R2-WP26-B0_CPU_CONTROL"]["files"]
    b1 = runs["P24R2-WP26-B1_CPU"]["files"]
    assert all(b0[k] == b1[k] for k in b0 if k != "yujiang.bdy")
    assert b0["yujiang.bdy"] != b1["yujiang.bdy"]
    assert m["gate_pass"] is True


def test_b0_b1_cpu_runs_and_comparison():
    for d in ("P24R2-WP26-B0_CPU_CONTROL", "P24R2-WP26-B1_CPU"):
        rm = json.loads((RUNS / d / "run_manifest.json").read_text())
        assert rm["returncode"] == 0 and rm["wall_s"] > 0
    df = pd.read_csv(REP / "WP26_B0_CPU_CONTROL_METRICS.csv").set_index("run")
    assert df.loc["B0_CPU_CONTROL", "e_mass"] < 1e-4
    assert df.loc["B1_CPU", "v_end"] < df.loc["B0_CPU_CONTROL", "v_end"]
    c = pd.read_csv(REP / "WP26_B0_CPU_CONTROL_VS_HISTORICAL_B0.csv").set_index("quantity")["delta"].to_dict()
    assert abs(float(c["v_end"])) < 1e4
    assert abs(float(c["wse_peak_m"])) < 0.01
