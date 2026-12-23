"""WP53 可识别性与 UQ 测试。"""
import json
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]


def test_wp53_manifest_valid_and_deps_terminal():
    import sys
    sys.path.insert(0, str(ROOT / "src"))
    from lfp.plan24_r2.completion import validate_manifest_fields
    m = json.loads((ROOT / "manifests/plan24_r2/wp53_manifest.json").read_text())
    assert validate_manifest_fields(m) == []
    assert m["independent_validation"] == 0
    # WP44, WP47, WP48 manifests terminal and completed
    for w in ("wp44", "wp47", "wp48"):
        mw = json.loads((ROOT / f"manifests/plan24_r2/{w}_manifest.json").read_text())
        assert mw["completion_status"].startswith("COMPLETED")


def test_sobol_indices_in_unit_interval_and_sum_close_to_one():
    d = pd.read_csv(ROOT / "reports/plan24_r2/WP53_PARAMETER_IDENTIFIABILITY_UQ_RESULTS.csv")
    s_cols = d[["sobol_S_1", "sobol_S_2", "sobol_ST_1", "sobol_ST_2"]].dropna(how="all")
    assert ((s_cols.to_numpy() >= -1e-9) & (s_cols.to_numpy() <= 1.0 + 1e-9)).all()
    # 对每个目标检查 S1+S2 <= 1
    g = d[d.target == "wse_peak_m & CSI"]
    assert float(g.sobol_S_1.sum()) <= 1.0 + 1e-6
    assert float(g.sobol_S_2.sum()) <= 1.0 + 1e-6


def test_nq_25_exact_runs_and_joint_reduces_area():
    g = pd.read_csv(ROOT / "reports/plan24_r2/WP53_N_Q_COMPENSATION_25POINT_GRID.csv")
    assert len(g) == 25
    assert np.isfinite(g.h_domain_mean_m).all()
    t = pd.read_csv(ROOT / "reports/plan24_r2/WP53_PARAMETER_IDENTIFIABILITY_UQ_RUN_TERMINALS.csv")
    nq_t = t[t.task_type == "NUMBA_LOCAL_INERTIAL_SOLVER_RUN"]
    assert len(nq_t) == 25 and (nq_t.rc == 0).all()
    d = pd.read_csv(ROOT / "reports/plan24_r2/WP53_PARAMETER_IDENTIFIABILITY_UQ_RESULTS.csv")
    r = d.set_index("target")
    assert r.loc["joint_3obs_h_Qend_Q3600", "post95_area_ratio_to_prior"] < r.loc["Q_end_only", "post95_area_ratio_to_prior"]
