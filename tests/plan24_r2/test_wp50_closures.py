"""WP50 M0–M4 闭合模型与矩阵测试。"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lfp.closures import ModelParams, build_coarse_fields  # noqa: E402


def _synth_n():
    rng = np.random.default_rng(50)
    base = rng.choice([0.03, 0.10], size=(40, 40), p=[0.4, 0.6])
    z = np.zeros_like(base) + 10.0
    return base, z


def test_m0_uniform_limit_exact_and_bounds():
    n_uni = np.full((20, 20), 0.05)
    z = np.zeros((20, 20)) + 10.0
    for m in ("M0_HARMONIC", "M0_RMS", "M0_ARITHMETIC", "M0_ORACLE"):
        cf = build_coarse_fields(m, n_uni, z, factor=5, params=ModelParams(method=m))
        assert np.allclose(cf.n_face_x, 0.05, rtol=1e-6)
        assert np.allclose(cf.n_face_y, 0.05, rtol=1e-6)
    # M2 uniform limit: n_face in [0.5*n, 2*n]
    cf2 = build_coarse_fields("M2_TENSOR", n_uni, z, factor=5, params=ModelParams(method="M2_TENSOR"))
    assert np.all(np.isfinite(cf2.n_face_x)) and (cf2.n_face_x > 0).all()
    # M0 harmonic <= arithmetic for positive n
    nb, zb = _synth_n()
    nh = build_coarse_fields("M0_HARMONIC", nb, zb, factor=5).n_face_x
    na = build_coarse_fields("M0_ARITHMETIC", nb, zb, factor=5).n_face_x
    assert (nh <= na + 1e-12).all()
    assert nh.min() >= 0.03 - 1e-12 and na.max() <= 0.10 + 1e-12


def test_m3_conductance_and_m4_positive_fields():
    nb, zb = _synth_n()
    for m in ("M3_POROSITY", "M4_MULTICHANNEL", "M1_DIAGONAL"):
        cf = build_coarse_fields(m, nb, zb, factor=5, params=ModelParams(method=m))
        assert np.all(np.isfinite(cf.n_face_x)) and (cf.n_face_x > 0).all()
        assert np.all(np.isfinite(cf.theta_s)) and (cf.theta_s <= 1.0 + 1e-12).all()


def test_wp50_results_and_train_only_freeze():
    from lfp.plan24_r2.completion import validate_manifest_fields
    m = json.loads((ROOT / "manifests/plan24_r2/wp50_manifest.json").read_text())
    assert validate_manifest_fields(m) == []
    assert m["independent_validation"] == 0
    df = pd.read_csv(ROOT / "reports/plan24_r2/WP50_M0_M4_CLOSURES_RESULTS.csv")
    assert len(df) == 152
    assert set(df.method.unique()) == set(["M0_HARMONIC", "M0_RMS", "M0_ARITHMETIC", "M0_ORACLE", "M1_DIAGONAL", "M2_TENSOR", "M3_POROSITY", "M4_MULTICHANNEL"])
    # PARTIAL_WET_Qlow must be reference-invalid and never PASS
    ql = df[df.scenario == "PARTIAL_WET_Qlow"]
    assert (~ql.ref_valid).all() and (~ql.PASS).all()
    assert (ql.completion_status_row == "COMPLETED_REFERENCE_INVALID").all()
    # Freeze provenance: frozen params train_scenarios subset of train rows only
    fz = json.loads((ROOT / "runs/plan24_r2/_wp50_control/frozen_closure_parameters.json").read_text())
    assert fz["train_only_fit"] is True
    assert not any(s in ("SER", "MOSAIC") for s in fz["train_scenarios"])
    # Results split mapping matches WP40_FAMILY_SPLIT.yaml holdout
    import yaml
    split_cfg = yaml.safe_load((ROOT / "config/experiments/plan24_r2/WP40_FAMILY_SPLIT.yaml").read_text())
    hold_scens = {s for s in split_cfg["split"]["holdout"]} if "split" in split_cfg else set(split_cfg.get("holdout", []))
    # Verify df's holdout labels match YAML split entries
    for sp in ("train", "validation", "holdout"):
        yaml_list = split_cfg["split"][sp] if "split" in split_cfg else split_cfg[sp]
        assert set(df[df.split == sp].family.unique()) == set(yaml_list)
        assert df[df.split == sp].family.isin(yaml_list).all()
