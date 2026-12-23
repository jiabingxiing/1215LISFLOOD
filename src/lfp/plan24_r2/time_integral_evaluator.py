"""TIME_INTEGRAL_DIAGNOSTIC_V1：亚小时 knot 的版本化时间积分诊断 evaluator。

不修改 scripts/12_evaluate.py (E2_OFFICIAL_EVALUATOR_V0)。只在其旁边增加一个新口径列：
  rain_true_m3 = trapezoid(rate_mm_h, time_h) * area_m2 * 1e-3
  emass_rate_integral = |dV - (Qin + rain_true_m3 - Qout)| / (Qin + rain_true_m3)
"""
from __future__ import annotations

import numpy as np

EVALUATOR_VERSION = "TIME_INTEGRAL_DIAGNOSTIC_V1"


def rain_volume_rate_integral(time_h, rate_mm_h, area_m2: float, t_end_h: float) -> float:
    """对 (time_h, rate_mm_h) knot 序列在 [0, t_end_h] 做梯形积分（两端 clamp 为端点值）。"""
    t = np.asarray(time_h, dtype=float)
    r = np.asarray(rate_mm_h, dtype=float)
    keep = t <= float(t_end_h) + 1e-9
    t = t[keep]; r = r[keep]
    if t.size == 0:
        return 0.0
    if t[0] > 0.0:
        t = np.concatenate([[0.0], t]); r = np.concatenate([[r[0]], r])
    if t[-1] < float(t_end_h):
        t = np.concatenate([t, [float(t_end_h)]]); r = np.concatenate([r, [r[-1]]])
    return float(np.trapezoid(r, t) * area_m2 * 1e-3)


def emass_rate_integral(dv_m3: float, qin_m3: float, rain_true_m3: float, qout_m3: float) -> float:
    den = qin_m3 + rain_true_m3
    return float(abs(dv_m3 - (den - qout_m3)) / max(den, 1.0))
