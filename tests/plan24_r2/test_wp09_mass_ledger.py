"""WP09 回归测试：时间轴契约、外部/内部账本与 gap 分解（只读产物）。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

CON = C.REP / "WP09_TIME_AXIS_CONTRACT.json"
INT = C.REP / "WP09_INTERNAL_LEDGER.csv"
EXT = C.REP / "WP09_EXTERNAL_LEDGER.csv"
BND = C.REP / "WP09_BOUNDARY_LEDGER.csv"
GAP = C.REP / "WP09_GAP_DECOMPOSITION.csv"
MAN = C.MAN / "P24R2_WP09_mass_ledger.json"


def _need(*paths: Path):
    for p in paths:
        if not p.exists():
            pytest.skip(f"缺少 {p}")


def test_time_axis_contract():
    _need(CON)
    c = json.loads(CON.read_text())
    assert c["wp"] == "WP09"
    can = c["canonical"]
    assert can["sim_zero_epoch_s"] == 1782835200.0
    assert can["sim_zero_utc"] == "2026-06-30T16:00:00Z"
    assert can["spinup_h"] == 48
    assert can["event_window_sim_s"] == [172800.0, 864000.0]
    ids = [s["id"] for s in c["sources"]]
    assert any("model.bdy" in x for x in ids) and any("net_rain" in x for x in ids)
    chk = c["time_axis_checks"]
    assert chk["snapshot_n"] == 481
    assert chk["res_mass_time_last_equals_snapshot"] is True
    assert chk["boundary_n"] == 240 and chk["rain_n"] == 241
    assert c["clock_defect"]["drift_fraction"] > 0.004 and c["clock_defect"]["drift_fraction"] < 0.005


def test_external_ledger_emass_unchanged():
    _need(EXT)
    e = pd.read_csv(EXT)
    assert len(e) == 11
    d = e.set_index("item")["value"]
    assert abs(d["E_mass"] - 0.002465) < 1e-9
    assert abs(d["residual_m3"] + 4915552.8) < 1.0
    assert abs(d["dV_storage_m3"] - (d["v_end_storage_m3"] - d["v0_storage_m3"])) < 1.0
    # 门限未改 & pass=False
    assert abs(d["E_mass_threshold"] - 0.001) < 1e-12
    assert not bool(e["emass_pass"].iloc[0])
    # 自算复现一致
    assert e["abs_diff"].max() < 1.0
    assert abs(float(e.loc[e["item"] == "E_mass", "recomputed"].iloc[0]) - 0.002464972901202897) < 1e-12


def test_internal_ledger_and_identity():
    _need(INT)
    i = pd.read_csv(INT).set_index("term")
    assert len(i) >= 14
    assert abs(float(i.loc["R_step_sum", "total_m3"]) - 3842.46314158) < 1e-6
    # 恒等式：dV = rain + point + ext − to_nodata + dry + clip + R
    s = i["total_m3"]
    lhs = s["dV_valid_storage"] - s["V_rain_uniform_actual"] - s["V_point_source_net"] - s["V_external_boundary_net"] \
        + s["V_valid_to_nodata_net"] - s["V_drycheck_delta"] - s["V_negative_clip_correction"]
    assert abs(lhs - s["R_step_sum"]) < 1e-3
    assert abs(s["V_internal_face_mismatch"] - 249705.069) < 1.0
    assert abs(s["V_drycheck_delta"] - 289026.434) < 0.01


def test_gap_decomposition_closes_and_clock_share():
    _need(GAP)
    g = pd.read_csv(GAP)
    assert set(g.component) == {"internal_R_step", "clock_drift_0.443pct", "sampling_convention",
                                "dv_ascii_vs_internal", "drycheck_plus_clip"}
    assert abs(g.value_m3.sum() + 4915552.8) < 1.0     # 重构外部 residual
    clk = abs(float(g.loc[g.component == "clock_drift_0.443pct", "value_m3"].iloc[0]))
    assert abs(clk - 2162422.4) < 100.0
    assert 0.43 < clk / 0.002465 / 1.9941609896e9 < 0.45   # 占 E_mass 44%


def test_boundary_ledger_sums_to_qin():
    _need(BND)
    b = pd.read_csv(BND)
    q = b[b.name.isin(["upstream", "zuojiang"])].volume_m3.sum()
    assert abs(q - 1498090651.1) < 5000.0
    rain = float(b.loc[b.name == "net_rain", "volume_m3"].iloc[0])
    assert abs(rain - 496070338.5) < 100
    assert abs(q + rain - 1994160989.6) < 5000
    assert (b.loc[b.name == "east_closed", "volume_m3"] == 0).all()


def test_manifest():
    _need(MAN)
    m = json.loads(MAN.read_text())
    assert m["wp"] == "WP09"
    assert m["external"]["emass"] == 0.002465 and m["external"]["emass_pass"] is False
    assert abs(m["clock_drift"]["emass_contribution"] - 0.001084) < 1e-5
    assert abs(m["gap_reconstruction_error_m3"]) < 1e-6
