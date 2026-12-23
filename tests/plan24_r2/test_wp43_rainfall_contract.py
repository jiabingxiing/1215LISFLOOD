import datetime as dt
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp import rainfall as RF  # noqa: E402


def _times(n=48):
    t0 = dt.datetime(2026, 7, 3, 0, 0)
    return [t0 + dt.timedelta(minutes=30 * i) for i in range(n)], t0, t0 + dt.timedelta(hours=24)


def test_48_halfhours_integrate_to_24h_depth_and_hourly_mean():
    starts, t0, t1 = _times(48)
    rates = np.full(48, 10.0)  # 10 mm/hr × 0.5 h × 48 = 240 mm/day
    assert np.isclose(RF.integrate_rate(rates, 1800).sum(), 240.0)
    hr = RF.aggregate_halfhour_to_hourly(rates, "mean")
    assert len(hr) == 24 and np.allclose(hr, 10.0)
    wrong = RF.aggregate_halfhour_to_hourly(rates, "sum_wrong_2x")
    assert np.allclose(wrong, 20.0)  # 复现 2x 错误


def test_missing_duplicate_unordered_and_gap_detected():
    starts, t0, t1 = _times(48)
    # 删 2 片（idx 5），重复 1 片（idx 10），并打乱顺序
    bad = [s for i, s in enumerate(starts) if i != 5] + [starts[10]]
    bad = bad[::-1]
    a = RF.audit_time_grid(bad, t0, t1)
    assert not a["all_clean"] and not a["is_sorted_input"]
    assert a["n_missing"] == 1 and a["n_duplicates"] == 1
    assert a["naive_reshape_would_shift_time"]
    # reindex 后恢复 48 槽位且不发生后续错位
    vals = np.array([float(i) for i in range(len(bad))])
    grid, info = RF.reindex_halfhour_to_grid(bad, vals, t0, t1, "zero_with_flag")
    assert len(grid) == 48 and info["n_missing_filled"] == 1 and info["n_duplicates_dropped"] == 1


def test_basin_volume_area_weighting_matters():
    # 纬度不同导致像元面积不同；高值集中在高纬度（面积小）
    depth = np.array([[10.0, 10.0], [1.0, 1.0]])
    area = np.array([[50.0, 50.0], [100.0, 100.0]])
    out = RF.basin_volume_m3(depth, area)
    # sum(d*A) = 10*50*2 + 1*100*2 = 1200 mm*m²；unweighted mean=5.5 * total area 300 = 1650
    assert np.isclose(out["volume_sum_cell_area_m3"] * 1e3, 1200.0)
    assert out["volume_from_unweighted_mean_m3"] > out["volume_sum_cell_area_m3"]


def test_temporal_resampling_peak_attenuation_and_zero_contamination():
    # 半小时序列：一片 20 mm/h 一片 0 → 半小时峰值深度 10 mm；小时槽深度 10 mm，rate 10 mm/h；
    # 但若 20 mm/h 两片之一为 0，小时率 10 mm/h 污染了零雨半小时。
    s = np.zeros(48)
    s[0] = 40.0  # 20 mm in 30 min; 相邻半小时为 0 → 小时槽深度 20 mm（峰值深度不变！）
    # 但瞬时率峰值从 40 mm/h 削弱到 20 mm/h；用连续两槽不平滑看扩散
    s2 = np.zeros(48)
    s2[1] = 40.0  # 00:30-01:00 下 20 mm；归入 00:00-01:00 小时槽 → 峰值跨小时扩散
    s2[2] = 20.0
    d = RF.temporal_resampling_diagnostics(s2)
    assert d["zero_halfhours_in_wet_hours"] >= 1
    assert d["duration_broadening_h"] > 0
