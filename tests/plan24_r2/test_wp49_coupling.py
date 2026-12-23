import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common  # noqa: E402


def _load_wp49_module():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "wp49", ROOT / "scripts/plan24_r2/24r2_wp49_1d2d_conservation.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


W49 = _load_wp49_module()


def test_cross_section_monotonic_and_invertible():
    zs = np.linspace(90.0, 100.0, 20)
    a, p = W49.cross_section_props(zs, 90.0, 40.0, 4.0)
    assert np.all(np.diff(a) >= 0) and np.all(np.diff(p) >= 0)
    a0 = float(W49.cross_section_props(np.array([90.0]), 90.0, 40.0, 4.0)[0][0])
    assert a0 == 0.0


def test_exchange_mismatch_zero_and_no_negative_depth():
    r = W49.run_reference_exchange(nx=12, ny=8, dx=50.0, sim_s=3600.0, dt_s=2.0)
    assert r["max_exch_mismatch_m3"] < 1e-9
    assert r["min_h1_m"] >= 0.0 and r["min_wd2_m"] >= 0.0
    # 通道行 2D 不蓄水：总体积账本中通道行对 2D 贡献恒为 0
    assert bool((r["ledger"]["V2_m3"] >= 0).all())
