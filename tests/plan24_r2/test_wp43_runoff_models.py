import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp import runoff as R  # noqa: E402


def test_cn_incremental_event_total_and_ia_once():
    # 前 2 h 各 20 mm/h（共 40 mm），随后 6 h 各 10 mm/h；CN=65 S=136.77, Ia=27.35
    p = np.array([20.0, 20.0] + [10.0] * 6)
    out = R.cn_cumulative_incremental(p, 1.0, cn=65.0)
    assert np.isclose(out["net_depth_mm"].sum(), R.scs_cumulative_runoff([p.sum()], 65.0)[0], atol=1e-9)
    # 初损未满足前净雨必须为 0
    assert out["net_depth_mm"][0] == 0.0
    assert out["ledger"]["closure_residual_mm"] < 1e-9


def test_cn_reset_rule_does_not_double_count_without_dry_spell():
    p = np.r_[np.full(10, 5.0), np.full(10, 0.0), np.full(10, 5.0)]
    no_reset = R.cn_cumulative_incremental(p, 1.0, 65.0, dry_reset_h=None)
    dry_reset = R.cn_cumulative_incremental(p, 1.0, 65.0, dry_reset_h=6.0)
    assert no_reset["n_events"] == 1
    assert dry_reset["n_events"] == 2
    # 第二次事件重新扣 Ia → 重置后总净雨 <= 单次大事件（对单场大事件 Ia 摊薄更少）
    assert dry_reset["net_depth_mm"].sum() <= no_reset["net_depth_mm"].sum() + 1e-9


def test_cn_event_total_routed_mass_and_tail():
    p = np.zeros(48)
    p[10:14] = [10.0, 20.0, 15.0, 5.0]  # 50 mm 事件
    out = R.cn_event_total_routed(p, 1.0, cn=80.0, nash_k_h=4.0)
    q_ev = float(R.scs_cumulative_runoff([50.0], 80.0)[0])
    assert np.isclose(out["ledger"]["net_full_depth_mm"], q_ev, atol=1e-6)
    assert 0.0 <= out["ledger"]["in_window_closure_ratio"] <= 1.0
    assert np.all(out["net_rate_mm_h"] >= 0)


def test_green_ampt_mass_balance_and_parameter_monotonicity():
    p = np.full(24, 5.0)
    o1 = R.green_ampt_series(p, 1.0, R.SoilPrior("low_k", 0.5, 150.0, 0.2, 2.0))
    o2 = R.green_ampt_series(p, 1.0, R.SoilPrior("high_k", 20.0, 50.0, 0.25, 2.0))
    assert abs(o1["ledger"]["unaccounted_residual_mm"]) < 1e-6
    assert abs(o2["ledger"]["unaccounted_residual_mm"]) < 1e-6
    assert o1["net_depth_mm"].sum() > o2["net_depth_mm"].sum()
    assert np.all(o1["net_depth_mm"] <= p * 1.0)


def test_half_hour_rate_to_hour_conversion_and_no_loss():
    # R1=2, R2=6 mm/hr 各半小时 → 4 mm 深度，小时平均率 4 mm/h
    r_half = np.array([2.0, 6.0])
    depth = float(np.sum(r_half * 0.5))
    assert depth == 4.0
    r_hour = np.array([depth / 1.0])
    assert np.isclose(r_hour[0], (2.0 + 6.0) / 2.0)
    nl = R.no_loss_control(r_hour, 1.0)
    assert np.isclose(nl["ledger"]["net_depth_mm"], 4.0)


def test_rain_writer_constant_mode_preserves_integral(tmp_path):
    r = np.array([0.0, 2.0, 6.0, 0.0])
    info = R.write_lisflood_rain(tmp_path / "a.rain", r, 0.5, mode="knot_left_constant")
    txt = (tmp_path / "a.rain").read_text().splitlines()
    arr = np.array([[float(x) for x in l.split()] for l in txt[2:]])
    # trapz 积分 [0, sim_h]
    t, v = arr[:, 1], arr[:, 0]
    keep = t <= info["sim_h"] + 1e-9
    integ = np.trapezoid(v[keep], t[keep])
    # eps=1e-4 h 每段造成微小缺口 (n*eps)，应 < 0.01%
    expected = float(np.sum(r * 0.5))
    assert abs(integ - expected) / expected < 5e-4
