import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import forcing_ops as FO  # noqa: E402


def test_all_version_specs_produce_valid_nonnegative_rate():
    for tag in FO.VERSION_SPECS:
        v, led, meta = FO.net_rate_for_tag(tag)
        assert len(v) in (240, 241, 480), (tag, len(v))
        assert np.all(np.isfinite(v)) and np.all(v >= -1e-12), tag


def test_era5_window_alignment_uses_local_midnight_index_0():
    g_er = FO.gross_series(source="era5")
    z = np.load(FO.ROOT / "data/raw/era5/E2/E2_hourly.npz")
    assert np.allclose(g_er, z["p_mean"][:240])
    assert np.isclose(g_er.sum(), float(z["p_mean"][:240].sum()))


def test_consistent_member_q_preserves_anchor_and_no_nakan_double_count():
    T, info = FO.member_q_consistent("F4_GA_CLAY")
    assert len(T) == 240 and np.all(np.isfinite(T))
    assert np.isclose(info["t48_anchor"], T[48])
    assert info["t48_anchor"] > 0


def test_replace_upstream_bdy_keeps_zuojiang_identical(tmp_path):
    from lfp.metrics import read_bdy
    src = FO.C0 / "model.bdy"
    dst = tmp_path / "model.bdy"
    T = np.full(240, 1000.0)
    FO.replace_upstream_bdy(src, T, dst)
    b = read_bdy(dst)
    b0 = read_bdy(src)
    assert np.allclose(b["upstream"][:, 0] * 50.0, 1000.0)
    assert np.allclose(b["zuojiang"], b0["zuojiang"])
