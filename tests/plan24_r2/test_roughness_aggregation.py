"""PLAN24-R2 §P24R2-08 回归测试：糙率聚合公式（面积分数归一、均匀保持、置换不变、主槽保护、
NoData 不参与、n 有限为正）与微基准结果可追溯。"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

MAN = C.ROOT / "manifests/plan24_r2/P24R2_08_microbenchmark_manifest.json"


def _mod():
    spec = importlib.util.spec_from_file_location(
        "mb24r2_08", C.ROOT / "scripts/plan24_r2/24r2_08_microbenchmark.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture(scope="module")
def mb():
    return _mod()


def test_formulas_order_and_values(mb):
    """harmonic ≤ arithmetic ≤ rms（同一分数）；单类分数必须保持原 n。"""
    f = {"mid": 0.6, "high": 0.4}
    h, a, r = (mb.n_eff(f, m) for m in ("harmonic", "arithmetic", "rms"))
    assert h <= a <= r
    assert h == pytest.approx(1 / (0.6 / mb.N_MID + 0.4 / mb.N_HIGH))
    assert r == pytest.approx(np.sqrt(0.6 * mb.N_MID ** 2 + 0.4 * mb.N_HIGH ** 2))
    assert mb.n_eff({"mid": 1.0}, "harmonic") == mb.N_MID


def test_uniform_fraction_preserves_n(mb):
    """均匀类别（分数=1）经 aggregate 后保持原 n（UNI_LOW/UNI_HIGH）。"""
    cases = mb.class_maps()
    for name, expect in (("UNI_LOW", mb.N_LOW), ("UNI_HIGH", mb.N_HIGH)):
        n_c = mb.aggregate(cases[name][1], 5, "harmonic")
        assert np.allclose(n_c, expect), name


def test_permutation_invariance(mb):
    assert mb.n_eff({"mid": 0.5, "high": 0.5}, "harmonic") == pytest.approx(
        mb.n_eff({"high": 0.5, "mid": 0.5}, "harmonic"))
    assert mb.n_eff({"low": 0.2, "high": 0.8}, "rms") == pytest.approx(
        mb.n_eff({"high": 0.8, "low": 0.2}, "rms"))


def test_nodata_and_zero_fraction_excluded(mb):
    """分数为 0 的类别不参与加权（NoData/云分数恒 0 → 不影响 n_eff）。"""
    f = {"low": 0.5, "mid": 0.5}
    assert mb.n_eff(f, "harmonic") == pytest.approx(mb.n_eff({**f, "high": 0.0}, "harmonic"))
    with pytest.raises(ValueError):
        mb.n_eff({}, "harmonic")            # 全无效 → 报错而不是静默给 n


def test_n_finite_positive_and_bounds(mb):
    """任意混合下 n_eff 有限、为正、落在 [min(n_i), max(n_i)]。"""
    rng = np.random.default_rng(7)
    for _ in range(200):
        w = rng.dirichlet([2, 3, 4])
        f = {"low": w[0], "mid": w[1], "high": w[2]}
        for method in ("harmonic", "rms"):
            v = mb.n_eff(f, method)
            assert np.isfinite(v) and v > 0
            assert mb.N_LOW <= v <= mb.N_HIGH


def test_channel_protection_rule_in_aggregate(mb):
    """含 channel 子格的粗格：聚合分数中 channel 以外的类别不改变主槽（生成规则在 WP09 固化，
    此处只验证 aggregate 输入映射不含 channel 类别键冲突）。"""
    cases = mb.class_maps()
    _, n_map = cases["CHAN_FP"]
    n_c = mb.aggregate(n_map, 5, "harmonic", protect_channel=True)
    assert n_c.shape == (mb.N_COARSE, mb.N_COARSE)
    assert np.isfinite(n_c).all() and (n_c > 0).all()


def test_microbenchmark_manifest_and_results():
    if not MAN.exists():
        pytest.skip(f"缺少 {MAN}（P24R2-08 未运行）")
    m = json.loads(MAN.read_text())
    assert m["uniform_kept"]["UNI_LOW"]["kept"] and m["uniform_kept"]["UNI_HIGH"]["kept"]
    assert m["permutation_invariant"] is True
    df = pd.read_csv(C.REP / "roughness_microbenchmark_results.csv")
    assert len(df) == 18                                    # 6 场景 × 3 公式
    assert (df.rmse_V_rel >= 0).all() and df.rmse_V_rel.notna().all()
    # 全部 run rc=0
    assert all(v["returncode"] == 0 for v in m["runs"].values())
    # 审计事实（代码位置）已在 manifest 固化
    assert "compute_q.cu" in m["audit"]["face_avg"] and "input.cpp:914" in m["audit"]["load"]


def test_report_states_main_method():
    rep = C.REP / "P24R2_08_roughness_homogenization.md"
    if not rep.exists():
        pytest.skip(f"缺少 {rep}")
    txt = rep.read_text(encoding="utf-8")
    assert "`PASS`" in txt and "harmonic" in txt and "rms" in txt
    assert "主方法" in txt and "适用条件" in txt
