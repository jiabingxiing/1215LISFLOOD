"""WP17-R E2 降雨语义修正独立诊断测试（只读，不跑模型）。"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
BASE = ROOT / "runs/plan24_r2/P24R2-C0-E2-BASE"
DIAG = ROOT / "runs/plan24_r2/P24R2-WP17R-E2-RAIN-SEM-DIAG"
CFG = ROOT / "config/experiments/plan24_r2/e2_rain_semantics_diagnostic.yaml"


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def test_01_diff_summary_numbers():
    df = pd.read_csv(REP / "WP17R_RAIN_DIFF_SUMMARY.csv")
    r = df[df.scope == "C0_6x9_0_240"].iloc[0]
    assert abs(r.old_mm - 233.9031) < 0.01
    assert abs(r.new_mm - 116.9516) < 0.01
    assert abs(r.old_net_scs_mm - 124.2654) < 0.01
    assert abs(r.new_net_scs_mm - 35.4634) < 0.01
    assert abs(r.new_mm / r.old_mm - 0.5) < 1e-6
    d = pd.read_csv(REP / "WP17R_DEFINITION_CHECK.csv").set_index("quantity")
    assert abs(float(d.loc["net_scs_241row_file_sum", "old_value"]) - 124.2992) < 0.001
    assert abs(float(d.loc["net_scs_241row_file_sum", "new_value"]) - 35.4763) < 0.001


def test_02_diff_grid_uniform_half():
    z = np.load(ROOT / "data/processed/plan24_r2/rain_semantics/wp17r_rain_diff_grid.npz")
    assert z["old_total_mm_grid"].shape == (6, 9)
    assert np.allclose(z["new_total_mm_grid"], z["old_total_mm_grid"] / 2.0, rtol=0, atol=1e-4)
    cell = pd.read_csv(REP / "WP17R_RAIN_DIFF_BY_CELL.csv")
    assert len(cell) == 54 and (cell.ratio_new_over_old.round(4) == 0.5).all()
    hr = pd.read_csv(REP / "WP17R_RAIN_DIFF_BY_HOUR.csv")
    assert len(hr) == 240


def test_03_staging_single_factor_gate():
    st = json.loads((DIAG / "staging_manifest.json").read_text())
    assert st["passed"] is True and st["all_other_inputs_identical"] is True
    for f in ["dem.asc", "manning.asc", "start.wd", "model.bci", "model.bdy", "run.par", "stage.stage"]:
        assert _sha(BASE / f) == _sha(DIAG / f), f
    assert _sha(BASE / "net_rain.rain") != _sha(DIAG / "net_rain.rain")


def test_04_run_health_and_eval_changed_only_via_rain():
    h = json.loads((DIAG / "health.json").read_text())
    assert h["pass"] is True and h["returncode"] == 0 and h["n_snapshots_logged"] == 481
    sc = json.loads((DIAG / "scan.json").read_text())["scan"]
    assert sc["n_wd_nan"] == 0 and sc["n_wd_negative"] == 0
    ev0 = json.loads((BASE / "eval_official.json").read_text())
    ev = json.loads((DIAG / "eval.json").read_text())
    assert ev["inflow"]["boundary_m3"] == ev0["inflow"]["boundary_m3"]
    assert abs(ev["inflow"]["rain_m3"] - 141583696.0) < 1.0
    assert ev["inflow"]["rain_m3"] < ev0["inflow"]["rain_m3"] / 3
    assert ev["emass"] < ev0["emass"] and ev["emass_pass"] is False
    assert json.loads((DIAG / "eval_official.meta.json").read_text())["equals_fast_eval"] is True


def test_05_c0_untouched_and_guard():
    # 历史 C0 E2 基线未改（hash 与 WP16 gate invariant 的 C0 输入同）
    assert _sha(BASE / "net_rain.rain") == "6e20d61d1a6f04b1615e2786b615745a71aa070a5f3465634094fafd665f9341"
    assert json.loads((BASE / "eval_official.json").read_text())["emass"] == 0.002465
    y = CFG.read_text()
    assert "EXECUTED_DIAGNOSTIC" in y and "diagnostic_only: true" in y
    m = json.loads((ROOT / "manifests/plan24_r2/wp17r_manifest.json").read_text())
    assert m["status"] == "EXECUTED_DIAGNOSTIC" and m["diagnostic_only"] is True
    assert m["formal_guard"]["S11"].startswith("FAIL")
