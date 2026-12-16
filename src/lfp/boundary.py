#!/usr/bin/env python3
"""S8：边界条件与初始条件（由 `upa` 拓扑判定，不靠猜测）。

域内水系（S3 的 upa 场 + MERIT D8 下游追踪共同确定）：

    明江：**东边界流入**（upa 1270）→ 在妙 1880 → 那堪 3091 → 宁明 4280
          → 县城 6088 → 向北汇入左江
    左江：**西边界流入**（upa 13091，龙州站距边界 0.1 km）
          → 向北与明江汇合 → **北边界流出**（upa 27545）

四边角色（`config/boundary.yaml`）：

| 边 | 通道格 | upa 最大 | 角色 |
|---|---|---|---|
| 西 | rows 1124–1131 | 13,091 km² | 左江入流（龙州 80702200） |
| 东 | rows 3474–3518 | 1,270 km² | 明江入流（无实测站） |
| 北 | 3 段（cols 3840–4031） | 27,545 km² | 左江干流出流 `FREE -1` |
| 南 | — | 859 km² | 闭合（分水岭） |

**关键修正（相对旧版 09_case.py）**：旧版把上游注入口放在「那堪站附近」，
但那堪在明江上游入流点（东边界）下游 44 km —— 等于丢掉那堪以上
1270 km² 的产流区。真正的明江上游在东边界。

**明江上游无实测站**：东边界 upa 1270 km² 处没有流量站，只能用在妙
（upa 1880）按面积比外推 `Q_east = Q_在妙 × (1270/1880)^α`，α ∈ {1.0, 0.7}
两档作不确定性带。这是**外推不是观测**，必须在报告中如实标注。
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


def load_cfg(root: Path) -> dict:
    return yaml.safe_load(open(root / "config/boundary.yaml", encoding="utf-8"))


def edge_groups(mask_line: np.ndarray, min_len: int = 3):
    """一条边上连续为真的索引段 [(a,b), ...]。"""
    idx = np.where(mask_line)[0]
    if len(idx) == 0:
        return []
    out, cur = [], [idx[0]]
    for i in idx[1:]:
        if i - cur[-1] > 2:
            out.append((int(cur[0]), int(cur[-1])))
            cur = [i]
        else:
            cur.append(i)
    out.append((int(cur[0]), int(cur[-1])))
    return [g for g in out if g[1] - g[0] + 1 >= min_len]


def east_inflow_q(q_at_cha, upa_station: float, upa_target: float,
                  alpha: float = 1.0) -> np.ndarray:
    """明江上游（东边界）流量外推：Q_east = Q_st × (upa_east/upa_st)^α。

    这是**外推不是观测**：upa 1270 km² 的东边界没有实测站。
    α=1.0 为线性（保守上界），α=0.7 为流量-面积经验指数。
    """
    ratio = float(upa_target) / float(upa_station)
    return np.asarray(q_at_cha, dtype=float) * ratio ** float(alpha)


def initial_depth_from_design(depth: np.ndarray, ch: np.ndarray,
                              frac: float = 0.5, h_min: float = 0.5):
    """非干格初场：河槽按 S3 设计断面深度的 frac 起算，漫滩干。

    PLAN §12.4 禁止干网格直接起算：旧项目 realtime 失败原因之一。
    """
    h = np.zeros(depth.shape, dtype=np.float32)
    on = ch & np.isfinite(depth) & (depth > 0)
    if on.any():
        h[on] = np.maximum(np.minimum(depth[on], 12.0) * frac, h_min)
    stats = dict(
        n_wet=int(on.sum()), n_dry=int((~on).sum()),
        h_min=float(h[on].min()) if on.any() else 0.0,
        h_median=float(np.median(h[on])) if on.any() else 0.0,
        h_max=float(h[on].max()) if on.any() else 0.0,
        frac=frac, method="S3 设计断面深度 × frac（非干格起算）")
    return h, stats


def initial_depth_flat_wse(bed: np.ndarray, corridor: np.ndarray,
                           wse_ref: np.ndarray, max_depth: float = 12.0):
    """平水面初场：给每个走廊格 h = max(0, WSE_ref − bed)，漫滩干。

    为什么不能用 `h = frac × burn`（S9 旧口径）：
    `burn = dem0 − bed` 在横断面上从槽心到岸边递减，直接乘 frac 会让
    **槽心水深大、岸边水深小**，于是水面高程 `bed + h` 在槽心最低、岸边最高
    ——横断面水面**倒置**。第一步 dt=5 s 内水从岸边向槽心塌落，产生
    38 m 涌高与 8.5×10⁶ m³ 虚假体积（smoke 实测），E_mass 直接超限。
    正确做法：先在参考断面上定一个水平水面高程 `WSE_ref`，再 `h = WSE_ref − bed`。

    wse_ref: 与 bed 同形的参考水面高程场（例如「最近中心线格 bed + frac·D」）。
    """
    h = np.clip(wse_ref - bed, 0.0, max_depth)
    h = np.where(corridor, h, 0.0).astype(np.float32)
    wet = h > 0.05
    stats = dict(
        n_wet=int(wet.sum()), n_dry=int((~wet).sum()),
        h_min=float(h[wet].min()) if wet.any() else 0.0,
        h_median=float(np.median(h[wet])) if wet.any() else 0.0,
        h_max=float(h[wet].max()) if wet.any() else 0.0,
        method="平水面初场：h = max(0, WSE_ref − bed)（走廊内），漫滩干")
    return h, stats


def steady_state_reached(series: np.ndarray, hours_per_step: float,
                         tol_m_per_day: float = 0.01) -> tuple[bool, dict]:
    """判定预热是否达到稳态：末段水位的日漂移 < tol。

    series: 逐时段（等间隔）的水位或水深，例如站点 stagefile 输出。
    """
    s = np.asarray(series, dtype=float)
    s = s[np.isfinite(s)]
    if len(s) < 3:
        return False, dict(reason="样本不足", n=int(len(s)))
    # 用最后 25% 的线性趋势折算日漂移
    k = max(3, len(s) // 4)
    tail = s[-k:]
    slope_per_step = np.polyfit(np.arange(k), tail, 1)[0]
    steps_per_day = 24.0 / max(hours_per_step, 1e-9)
    drift = abs(float(slope_per_step) * steps_per_day)
    return drift < tol_m_per_day, dict(drift_m_per_day=round(drift, 4), n=int(len(s)),
                                       tol_m_per_day=tol_m_per_day)
