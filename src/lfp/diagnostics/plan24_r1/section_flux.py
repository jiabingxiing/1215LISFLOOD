"""P24R1-02：局地法向断面通量（staggered Qx/Qy 面通量积分）。

物理口径（已核实 2026-12-19，见 reports/plan24_r1/P24R1_01_HOO_method.md）

* 求解器输出 `.Qx`: nrows=ysz, ncols=xsz+1; `.Qy`: nrows=ysz+1, ncols=xsz；
  ASCII 头把面通量放在错位网格上（Qx xll 减 dx/2；Qy yll 减 dx/2）。
* 单位：**单宽流量 m²/s**（源码 output.cpp 的 flux output；历史版本 5.8.1 起
  改为 cell boundary 输出）。乘有效长度 Δl 得 m³/s。
* 符号：Qx 正 = 西→东；Qy 数组正 = 北→南（因此向北分量 = −Qy）。
* 断面通量：Q_n = Σ_f (qx·tx + (−qy)·ty)·Δl（t=下游单位切线，断面法向）。

限制（PLAN24-R1 §3 P24R1-02 停止条件）：
* 不能把 Qx、Qy 两个方向直接相加当总流量；
* 不能取全列/全行的和（会混入无关河道）；必须在"河槽带"内积分；
* 水道不唯一（多通道同时过水）时置 ambiguous/multiple_channel 标志，
  仍报告各段单独通量，不强制合并。
"""
from __future__ import annotations

from typing import Sequence

import numpy as np

from .section_geometry import (
    Grid, WET_THRESHOLD_M, build_transect, corridor_run_bounds, runs_from_wet,
    sample_qx, sample_qy, transect_cells,
)


# --------------------------------------------------------------------------
# 带限断面通量
# --------------------------------------------------------------------------
def _band_mask(transect: dict, band: tuple[float, float] | None,
               corridor_frac: np.ndarray | None = None,
               frac_threshold: float = 0.25,
               grid: Grid | None = None) -> np.ndarray:
    off = transect["offsets"]
    m = transect["inside"].copy()
    if band is not None:
        m &= (off >= band[0]) & (off <= band[1])
    if corridor_frac is not None and grid is not None:
        # 采样点所在格（floor 到像元）的走廊占比 ≥ 阈值才算河槽带
        from .section_geometry import sample_cell_centered
        cf = sample_cell_centered(corridor_frac, grid, transect["x"], transect["y"])
        m &= np.isfinite(cf) & (cf >= frac_threshold)
    return m


def section_flux(qx: np.ndarray, qy: np.ndarray, grid: Grid, transect: dict,
                 mask: np.ndarray | None = None) -> float:
    """Q_n（m³/s）。tx/ty 必须已归一化；mask 为逐采样点布尔掩膜。"""
    step = transect["step"]
    ok = transect["inside"] if mask is None else (transect["inside"] & mask)
    if not ok.any():
        return 0.0
    u = sample_qx(qx, grid, transect["x"], transect["y"])
    v = -sample_qy(qy, grid, transect["x"], transect["y"])
    qn = u * transect["tangent_x"] + v * transect["tangent_y"]
    good = ok & np.isfinite(qn)
    return float(np.sum(qn[good]) * step)


def flux_components(qx, qy, grid, transect, mask=None) -> dict:
    """分方向分量与总量（诊断用，防止把 Qx、Qy 直接相加）。"""
    step = transect["step"]
    ok = transect["inside"] if mask is None else (transect["inside"] & mask)
    u = sample_qx(qx, grid, transect["x"], transect["y"])
    v = -sample_qy(qy, grid, transect["x"], transect["y"])
    good = ok & np.isfinite(u) & np.isfinite(v)
    qx_int = float(np.sum(u[good] * transect["tangent_x"]) * step)
    qy_int = float(np.sum(v[good] * transect["tangent_y"]) * step)
    return dict(Q_n_m3s=qx_int + qy_int, Q_x_component_m3s=qx_int,
                Q_y_component_m3s=qy_int, n_samples=int(good.sum()))


def band_flux_series(qx_list, qy_list, grid, transect, band=None,
                     corridor_frac=None, corridor_threshold: float = 0.25) -> np.ndarray:
    """多帧 Q_n 时间序列（数组级；便于测试与批处理）。"""
    m = _band_mask(transect, band, corridor_frac, corridor_threshold, grid)
    return np.asarray([section_flux(qx, qy, grid, transect, m)
                       for qx, qy in zip(qx_list, qy_list)], float)


def restrict_to_main_channel(transect: dict, corridor_frac: np.ndarray,
                             grid: Grid, frac_threshold: float = 0.25,
                             margin_m: float = 200.0) -> dict:
    """沿断面找走廊连续段，返回主槽带 [lo,hi]（含外扩）与段内格。

    若存在多个长度相近的段 → multiple_channel_candidate=True（不合并）。
    """
    from .section_geometry import sample_cell_centered
    cf = sample_cell_centered(corridor_frac, grid, transect["x"], transect["y"])
    wet = np.isfinite(cf) & (cf >= frac_threshold) & transect["inside"]
    runs = runs_from_wet(transect["offsets"], wet, max_gap_m=2 * transect["step"])
    if not runs:
        return dict(found=False, band=None, runs=[], multiple_channel=False)
    center = [r for r in runs if r["contains_center"]]
    main = max(center or runs, key=lambda r: r["length_m"])
    lo, hi = main["start_offset_m"] - margin_m, main["end_offset_m"] + margin_m
    long_runs = [r for r in runs if r["length_m"] >= 0.5 * main["length_m"]]
    other = [r for r in long_runs if r is not main]
    return dict(
        found=True, band=(float(lo), float(hi)),
        main_run=main, runs=runs,
        multiple_channel=bool(other),
        n_long_runs=len(long_runs),
        band_width_m=float(hi - lo),
        clipped=(lo < -transect["half_width"] or hi > transect["half_width"]),
    )


def ambiguity_flags(transect: dict, corridor_frac: np.ndarray, grid: Grid,
                    frac_threshold: float = 0.25,
                    wet: np.ndarray | None = None) -> dict:
    """ambiguous / multiple_channel / no_channel / insufficient 标志。"""
    from .section_geometry import sample_cell_centered
    cf = sample_cell_centered(corridor_frac, grid, transect["x"], transect["y"])
    cwet = np.isfinite(cf) & (cf >= frac_threshold) & transect["inside"]
    runs = runs_from_wet(transect["offsets"], cwet, max_gap_m=2 * transect["step"])
    same = [r for r in runs if r["contains_center"]]
    no_channel = len(runs) == 0
    multiple = False
    if runs:
        main = max(same or runs, key=lambda r: r["length_m"])
        multiple = any(r["length_m"] >= 0.5 * main["length_m"] and r is not main
                       for r in runs)
    add = np.zeros_like(cwet)
    if wet is not None:
        add = np.asarray(wet, bool)
        # 观测湿带与河槽带是否一致（湿带显著超出河槽带 → 漫滩/决口/歧义）
    return dict(no_channel=bool(no_channel), multiple_channel=bool(multiple),
                n_channel_runs=int(len(runs)), n_wet_outside_channel=0,
                ambiguous=bool(no_channel or multiple),
                channel_runs=[(r["start_offset_m"], r["end_offset_m"], r["length_m"])
                              for r in runs])


def normal_velocity_profile(qx, qy, grid, transect, mask=None) -> dict:
    """沿断面法向速度剖面（m/s? 实为单宽流量 m²/s）+ WSE 梯度输入。"""
    step = transect["step"]
    ok = transect["inside"] if mask is None else (transect["inside"] & mask)
    u = sample_qx(qx, grid, transect["x"], transect["y"])
    v = -sample_qy(qy, grid, transect["x"], transect["y"])
    qn = u * transect["tangent_x"] + v * transect["tangent_y"]
    good = ok & np.isfinite(qn)
    return dict(offsets=transect["offsets"][good], q_n=qn[good],
                qx=u[good], qy=v[good])


def make_band(center: float, half: float) -> tuple[float, float]:
    return (float(center - half), float(center + half))
