"""WP06 回归测试：二维等效糙率微基准（只读产物，不跑求解器）。

覆盖：44 条对照结构、预注册判据布尔与 PASS 计数、均匀不劣化、t50 快照量化纠正、
SER 失败与稳态标记、方向模型误差、manifest 与细-粗参考输出一致。
"""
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

RES = C.REP / "WP06_ROUGHNESS_BENCHMARK_RESULTS.csv"
EV = C.REP / "WP06_CRITERIA_EVALUATION.csv"
ANG = C.REP / "WP06_ANGLE_DIRECTIONAL_MODEL.csv"
MAN = C.MAN / "P24R2_WP06_roughness_benchmark.json"
REF = C.REP / "WP06_FINE_COARSE_REFERENCE"


def _need(*paths: Path):
    for p in paths:
        if not p.exists():
            pytest.skip(f"缺少 {p}")


def test_results_shape_and_scenarios():
    _need(RES)
    d = pd.read_csv(RES)
    assert len(d) == 44
    assert d.scenario.nunique() == 19
    assert set(d.scenario) >= {"UNI_LOW", "UNI_HIGH", "PAR", "SER", "ROT90", "MOSAIC", "OFFSET",
                               "PARTIAL_WET_Qlow", "PARTIAL_WET_Qmid", "PARTIAL_WET_Qhigh",
                               "SLOPE_S001", "SLOPE_S005", "ANGLE_A00", "ANGLE_A90"}
    assert set(d.variant) == {"harmonic", "rms", "arithmetic", "n_stage"}
    # 基本非负
    assert (d.Q_rel_err >= 0).all() and (d.h_rmse_m >= 0).all()
    # 均匀场景无劣化（P5）
    u = d[d.scenario.str.startswith("UNI_")]
    assert u.Q_rel_err.max() <= 0.01


def test_criteria_evaluation_counts():
    _need(EV)
    e = pd.read_csv(EV)
    assert len(e) == 44
    cols = ["P1_Q_rel_err_le5pct", "P2_h_rmse_le0p05m", "P3_mass_imbalance_le1e3",
            "P4_t50_le10pct_and_peak_le10pct"]
    assert set(cols) <= set(e.columns)
    assert int(e.PASS.sum()) == 25
    assert int(e.loc[e.variant == "harmonic", "PASS"].sum()) == 12
    nopass = sorted(e.loc[~e.groupby("scenario").PASS.transform("any"), "scenario"].unique())
    assert nopass == ["ANGLE_A00", "ANGLE_A15", "ANGLE_A30", "ANGLE_A45", "PARTIAL_WET_Qlow", "SER"]
    assert int(e.groupby("scenario").PASS.any().sum()) == 13
    # 三条 P3 失败 = SER+ANGLE_A00+SER...Qlow 通过 Q_imbalance 列
    assert set(e.loc[~e.P3_mass_imbalance_le1e3, "scenario"]) == {"SER", "ANGLE_A00", "PARTIAL_WET_Qlow"}


def test_t50_quantization_corrected():
    """300 s 快照的 t50 会是 300 s 的整数倍档 → 原值 12 条超限均为恰好 1 档；
    线性插值后 PASS 21→25。"""
    _need(RES)
    d = pd.read_csv(RES)
    assert "t50_snap_rel_err" in d.columns and "t50_rel_err" in d.columns
    bad_snap = d[d.t50_snap_rel_err > 0.10]
    diff = (bad_snap.t50_coarse_snap_s - bad_snap.t50_fine_snap_s).abs()
    assert len(bad_snap) == 12
    assert np.allclose(diff, 300.0, atol=5.0)          # 恰一档
    assert (d.t50_rel_err <= 0.10).sum() > (d.t50_snap_rel_err <= 0.10).sum()
    # UNI_LOW：快照值 20% 假超限 → 插值 3.1% 通过
    u = d[(d.scenario == "UNI_LOW")].iloc[0]
    assert abs(u.t50_snap_rel_err - 0.20) < 0.01
    assert u.t50_rel_err < 0.10


def test_ser_failure_and_steadiness():
    _need(RES)
    d = pd.read_csv(RES).set_index(["scenario", "variant"])
    assert d.loc[("SER", "harmonic"), "Q_rel_err"] > 0.5
    assert d.loc[("SER", "rms"), "Q_rel_err"] > 0.2          # 最佳静态公式仍 >5%
    assert d.loc[("SER", "rms"), "Q_rel_err"] < d.loc[("SER", "harmonic"), "Q_rel_err"]
    for v in ("harmonic", "rms", "arithmetic"):
        assert not bool(d.loc[("SER", v), "steady_coarse"])
    # 只有 SER 与 ANGLE_A00（=SER）非稳态
    assert int((~d.steady_coarse).sum()) == 5
    # PAR: harmonic 最优
    par = d.loc["PAR"]
    assert par.loc["harmonic", "h_rmse_m"] == par.h_rmse_m.min()
    assert par.loc["harmonic", "h_rmse_m"] < 0.01


def test_angle_directional_model():
    _need(ANG)
    a = pd.read_csv(ANG)
    assert len(a) == 7 and list(a.theta_deg) == [0, 15, 30, 45, 60, 75, 90]
    err_dir = (a.n_eff_inferred - a.n_x).abs() / a.n_eff_inferred
    err_h = (a.n_eff_inferred - a.n_eff_harmonic).abs() / a.n_eff_inferred
    assert err_dir.max() <= 0.10                      # 方向模型 ≤6.9%
    assert err_h.max() > 0.20                          # harmonic 差 26%
    assert err_dir.max() < err_h.max() / 3
    # 45° 对称：n_x == n_y
    r = a[a.theta_deg == 45].iloc[0]
    assert abs(r.n_x - r.n_y) < 1e-12


def test_manifest_and_reference_files():
    _need(MAN, REF / "WP06_fine_coarse_summary.csv", REF / "WP06_case_registry.csv")
    m = json.loads(MAN.read_text())
    assert m["wp"] == "WP06"
    assert m["n_runs"] == 63
    assert m["domain"]["nx_fine"] == 120 and m["domain"]["dx_fine"] == 10.0
    assert m["domain"]["dx_coarse"] == 50.0
    assert m["verdict"]["status"] == "GATE_NOT_PASSED"
    assert m["verdict"]["n_pass"] == 25 and m["verdict"]["n_rows"] == 44
    assert len(m["verdict"]["scenarios_no_pass"]) == 6
    assert len(m["results"]) == 44
    reg = pd.read_csv(REF / "WP06_case_registry.csv")
    assert len(reg) == 63 and (reg.returncode == 0).all()
    s = pd.read_csv(REF / "WP06_fine_coarse_summary.csv")
    assert len(s) == 44
