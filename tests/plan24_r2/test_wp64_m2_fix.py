"""WP64 M2 实现修复测试。"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"


def test_wp64_analytic_tests_all_ok():
    df = pd.read_csv(REP / "WP64_TENSOR_ANALYTIC_TESTS.csv")
    assert len(df) >= 10
    assert df["ok"].astype(str).str.lower().eq("true").all()


def test_wp64_defect_diagnosis_present():
    df = pd.read_csv(REP / "WP64_M2_DEFECT_DIAGNOSIS.csv")
    assert set(df["defect_id"]) >= {"D1", "D2"}
    assert df["evidence"].str.len().gt(10).all()


def test_wp64_m2_fixed_isotropic():
    from lfp.plan24_r2.m2_fixed import tensor_from_fine, n_face_from_tensor
    n = np.full((50, 50), 0.05)
    Txx, Tyy, Txy, a = tensor_from_fine(n, 5)
    nx_, ny_ = n_face_from_tensor(Txx, Tyy, Txy)
    assert np.allclose(nx_, 0.05)


def test_wp64_fixed_validation_ran():
    df = pd.read_csv(REP / "WP64_M2_FIXED_VALIDATION.csv")
    assert len(df) == 8
    assert df["Q_rel_err"].notna().all()
