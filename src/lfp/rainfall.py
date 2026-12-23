"""PLAN24-R2 WP43：原始降雨时间序列契约、质量检查与时空重采样工具。

约定：
- 输入半小时产品字段单位为 mm/hr（率）；区间深度 (mm) = rate × (Δt_seconds / 3600)。
- 1 h 平均雨率 = (R1 + R2)/2；1 h 深度 = 0.5*R1 + 0.5*R2（数值相同但量纲不同）。
"""
from __future__ import annotations

import datetime as dt
import numpy as np


def integrate_rate(rate_mm_h: np.ndarray, dt_s: float | np.ndarray) -> np.ndarray:
    rate = np.asarray(rate_mm_h, dtype=float)
    dt_h = np.asarray(dt_s, dtype=float) / 3600.0
    return rate * dt_h


def aggregate_halfhour_to_hourly(rate_hh: np.ndarray, mode: str = "mean") -> np.ndarray:
    """(N_hh, ...) → (N_hh/2, ...)：mean=(R1+R2)/2 得到 mm/h 平均率；sum 仅返回率求和（错误对照）。"""
    a = np.asarray(rate_hh, dtype=float)
    if a.shape[0] % 2 != 0:
        raise ValueError("half-hour series length must be even")
    b = a.reshape(a.shape[0] // 2, 2, *a.shape[1:])
    if mode == "mean":
        return b.mean(axis=1)
    if mode == "sum_wrong_2x":
        return b.sum(axis=1)
    raise ValueError(mode)


def audit_time_grid(starts: list[dt.datetime], window_start: dt.datetime,
                    window_end: dt.datetime, expected_step_s: int = 1800) -> dict:
    """检查缺片、重复片、乱序与时间缺口；返回结构化问题清单（不自动静默修复）。"""
    n_in = len(starts)
    in_win = sorted(s for s in starts if window_start <= s < window_end)
    dups = sorted({s for s in in_win if in_win.count(s) > 1})
    uniq = sorted(set(in_win))
    is_sorted_input = list(starts) == sorted(starts)
    expected = []
    t = window_start
    while t < window_end:
        expected.append(t)
        t += dt.timedelta(seconds=expected_step_s)
    exp_set = set(expected)
    missing = sorted(exp_set - set(uniq))
    unexpected = sorted(set(uniq) - exp_set)
    spacings = [int((b - a).total_seconds()) for a, b in zip(uniq, uniq[1:])]
    gaps = [dict(prev=uniq[i].isoformat(), next=uniq[i + 1].isoformat(), gap_s=spacings[i])
            for i in range(len(spacings)) if spacings[i] != expected_step_s]
    # 缺片若不补齐直接 reshape 为小时，会造成后续时段整体错位：
    n_naive_hours = len(uniq) // 2
    n_true_hours = len(expected) // 2
    return dict(
        n_input=n_in, n_in_window=len(in_win), n_unique=len(uniq),
        is_sorted_input=is_sorted_input, n_duplicates=len(dups),
        duplicates=[d.isoformat() for d in dups[:20]],
        n_expected=len(expected), n_missing=len(missing),
        missing_first5=[m.isoformat() for m in missing[:5]],
        n_unexpected=len(unexpected), n_gaps=len(gaps), gaps_first10=gaps[:10],
        naive_reshape_hours=n_naive_hours, true_hours=n_true_hours,
        naive_reshape_would_shift_time=bool(missing or dups or not is_sorted_input),
        all_clean=bool(not missing and not dups and not unexpected and is_sorted_input and not gaps),
    )


def reindex_halfhour_to_grid(starts: list[dt.datetime], fields: np.ndarray,
                            window_start: dt.datetime, window_end: dt.datetime,
                            missing_policy: str = "zero_with_flag") -> tuple[np.ndarray, dict]:
    """按绝对时间对齐到规则半小时网格（避免缺片导致后续 reshape 错位）。

    missing_policy: 'zero_with_flag'（置 0 并显式记录 fill_mask，仅诊断用）或
                    'linear_time_interp'（相邻有效片时间插值）或 'raise'。
    """
    fields = np.asarray(fields, dtype=float)
    # 去重：保留最后一条并记录
    by_t = {}
    dup_count = 0
    for s, arr in zip(starts, fields):
        if s in by_t:
            dup_count += 1
        by_t[s] = arr
    n_slots = int((window_end - window_start).total_seconds() // 1800)
    grid_t = [window_start + dt.timedelta(seconds=1800 * k) for k in range(n_slots)]
    out = np.zeros((n_slots, *fields.shape[1:]), dtype=float)
    present = np.zeros(n_slots, dtype=bool)
    for k, t in enumerate(grid_t):
        if t in by_t:
            out[k] = by_t[t]
            present[k] = True
    n_missing = int((~present).sum())
    if n_missing and missing_policy == "raise":
        raise ValueError(f"{n_missing} missing half-hour slots")
    if n_missing and missing_policy == "linear_time_interp":
        valid_idx = np.where(present)[0]
        for c in range(out.reshape(n_slots, -1).shape[1]):
            col = out.reshape(n_slots, -1)[:, c]
            if len(valid_idx):
                col[:] = np.interp(np.arange(n_slots), valid_idx, col[valid_idx])
    return out, dict(n_slots=n_slots, n_present=int(present.sum()), n_missing_filled=n_missing,
                     n_duplicates_dropped=dup_count, missing_policy=missing_policy,
                     fill_mask_frac_missing=float(1.0 - present.mean()))


def basin_volume_m3(field_mm_depth: np.ndarray, cell_area_m2: np.ndarray | float,
                    weights: np.ndarray | None = None) -> dict:
    """像元深度(mm) → 流域体积(m³)。同时给出未加权平均换算与面积权重平均换算。"""
    d = np.asarray(field_mm_depth, dtype=float)
    area = np.broadcast_to(np.asarray(cell_area_m2, dtype=float), d.shape[-2:])
    # area has shape (ny, nx); for 3D (nt, ny, nx) broadcast along axis 0
    # 统一按 (time, y, x) 或 (y, x)
    if d.ndim == 2:
        total = float(np.sum(d * area) * 1e-3)
        unweighted = float(d.mean() * area.mean() * 1e-3 * d.size / area.size * area.size / d.size)
        # 未加权像元平均深度 × 总面积
        unweighted = float(d.mean() * area.sum() * 1e-3)
        w_mean_depth = float((d * area).sum() / area.sum())
        if weights is not None:
            w = np.asarray(weights, dtype=float)
            w = w / w.sum()
            w_depth = float((d * w).sum())
        else:
            w_depth = None
        return dict(depth_area_weighted_mm=w_mean_depth, depth_unweighted_mm=float(d.mean()),
                    depth_coslat_weights_mm=w_depth,
                    volume_sum_cell_area_m3=total, volume_from_unweighted_mean_m3=unweighted,
                    volume_diff_m3=unweighted - total)
    else:
        total_series = np.sum(d * area[None], axis=(1, 2)) * 1e-3
        unw_series = d.mean(axis=(1, 2)) * area.sum() * 1e-3
        return dict(volume_sum_cell_area_series_m3=total_series,
                    volume_from_unweighted_mean_series_m3=unw_series,
                    cumulative_volume_m3=float(total_series.sum()),
                    cumulative_unweighted_m3=float(unw_series.sum()),
                    cumulative_volume_rel_diff=float((unw_series.sum() - total_series.sum()) / max(total_series.sum(), 1e-9)))


def temporal_resampling_diagnostics(rate_hh_mm_h: np.ndarray) -> dict:
    """比较半小时率 → 小时均值率重采样的峰值削弱、雨峰扩散与零雨时段污染。"""
    r = np.asarray(rate_hh_mm_h, dtype=float)
    # 支持 (t,) 或 (t, y, x)：取序列本身或面平均
    s = r if r.ndim == 1 else r.reshape(r.shape[0], -1).mean(axis=1)
    hr = s.reshape(-1, 2).mean(axis=1)
    depth_hh = s * 0.5
    # 峰值削弱：半小时峰值深度 vs 小时槽深度
    pk_hh = float(depth_hh.max())
    pk_hr_depth = float(hr.max())  # 1 h 槽深度 = mean rate × 1 h = (d1+d2) mm
    # 零雨污染：半小时为 0 但所在小时有雨 → 小时均值 > 0
    pair_zero = (s.reshape(-1, 2) == 0).any(axis=1)
    zero_hh_contaminated = int((pair_zero & (hr > 0)).sum())
    n_zero_hh_hours = int(pair_zero.sum())
    # 非零雨时段展宽：非零小时槽数 × 1 h 与原始非零半小时数 × 0.5 h 比较
    wet_span_hh_h = float((s > 0).sum() * 0.5)
    wet_span_hr_h = float((hr > 0).sum() * 1.0)
    return dict(
        peak_halfhour_depth_mm=pk_hh, peak_hourly_slot_depth_mm=pk_hr_depth,
        peak_attenuation_frac=(1.0 - pk_hr_depth / pk_hh if pk_hh > 0 else 0.0),
        wet_duration_halfhour_basis_h=wet_span_hh_h, wet_duration_hourly_basis_h=wet_span_hr_h,
        duration_broadening_h=wet_span_hr_h - wet_span_hh_h,
        zero_halfhours_in_wet_hours=zero_hh_contaminated, n_halfhours_with_one_zero_slice=n_zero_hh_hours,
        zero_rain_contamination_rate_h=(zero_hh_contaminated / n_zero_hh_hours if n_zero_hh_hours else 0.0),
    )
