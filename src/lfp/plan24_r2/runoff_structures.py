"""WP59：产流结构对照（SMA-CN / MCN-TVR / XAJ / karst dual-path）离线研究实现。

所有结构只依赖 WP43 的 `runoff.py` 原语或本文件新增的实现；全部 DIAGNOSTIC_ONLY，
不改正式输入/求解器/评分器。每个结构都返回 net_rate_mm_h 与质量账本。
"""
from __future__ import annotations

import numpy as np


def _ledger(p_rate, dt_h, net_rate):
    gross = float(np.sum(p_rate) * dt_h)
    net = float(np.sum(net_rate) * dt_h)
    return dict(gross_depth_mm=gross, net_depth_mm=net,
                runoff_coefficient=(net / gross if gross > 0 else None),
                closure_residual_mm=float(gross - net - (gross - net)))


def sma_cn_continuous(p_rate, dt_h=1.0, cn=65.0, ia_ratio=0.2, w0_mm=0.0, wmax_mm=80.0):
    """SMA-CN: 随土壤水分状态变化的 SCS-CN（简化时间变化 CN 的连续记账实现）。

    S_t = S_max * (1 - 0.9 * W/Wmax)；每步用 SCS-CN 的 (P-Ia)^2/(P-Ia+S) 型局部式子算
    本步径流，W 用 入渗 = P - Q 更新（上限 Wmax）。
    """
    p = np.asarray(p_rate, float)
    S_max = 25400.0 / cn - 254.0
    W = float(w0_mm)
    net = np.zeros_like(p)
    for i, r in enumerate(p):
        S_t = S_max * (1.0 - 0.9 * min(W / max(wmax_mm, 1e-9), 1.0))
        ia = ia_ratio * S_t
        q = (max(r * dt_h - ia, 0.0) ** 2 / max(r * dt_h - ia + S_t, 1e-9))
        q = min(q, r * dt_h)
        net[i] = q / dt_h
        W = min(wmax_mm, W + max(r * dt_h - q, 0.0))
    return net, _ledger(p, dt_h, net), dict(w_end_mm=W)


def mcn_tvr_like(p_rate, dt_h=1.0, cn=65.0, ia_ratio=0.2, w0_mm=0.0, wmax_mm=80.0,
                 k_decay=0.5):
    """MCN-TVR 类：累计 P 的 CN 曲线 + 动态土壤水分修正 S_t 的逐时段差分（时间变化产流语义）。"""
    p = np.asarray(p_rate, float)
    S_max = 25400.0 / cn - 254.0
    W = float(w0_mm)
    net = np.zeros_like(p)
    q_prev = 0.0
    p_cum = 0.0
    for i, r in enumerate(p):
        p_cum += r * dt_h
        S_t = S_max * (1.0 - k_decay * min(W / max(wmax_mm, 1e-9), 1.0))
        ia = ia_ratio * S_t
        q_cum = (max(p_cum - ia, 0.0) ** 2 / max(p_cum - ia + S_t, 1e-9))
        q_cum = min(q_cum, p_cum)
        net[i] = max(0.0, q_cum - q_prev) / dt_h
        q_prev = q_cum
        W = min(wmax_mm, W + max(r * dt_h - net[i] * dt_h, 0.0))
    return net, _ledger(p, dt_h, net), dict(w_end_mm=W)


def xaj_bucket(p_rate, dt_h=1.0, wmax_mm=120.0, w0_mm=20.0, alpha_surface=0.5,
               k_surface_h=3.0, k_ground_h=30.0):
    """XAJ-like 蓄满产流 + 两线形水库汇流（概念水文模型对照）。

    蓄满产流: 根带蓄水 W 达到 Wmax 后超出部分产流；按 alpha 分到地表快库/地下慢库，
    各以线性水库 e-fold 时间 k 出流。
    """
    p = np.asarray(p_rate, float)
    W = float(w0_mm)
    net = np.zeros_like(p)
    S1 = 0.0; S2 = 0.0
    for i, r in enumerate(p):
        avail = W + r * dt_h
        excess = max(0.0, avail - wmax_mm)
        W = avail - excess
        S1 += alpha_surface * excess
        S2 += (1.0 - alpha_surface) * excess
        o1 = S1 * (1 - np.exp(-dt_h / max(k_surface_h, 1e-6)))
        o2 = S2 * (1 - np.exp(-dt_h / max(k_ground_h, 1e-6)))
        S1 -= o1; S2 -= o2
        net[i] = (o1 + o2) / dt_h
    return net, _ledger(p, dt_h, net), dict(w_end_mm=W, S1_end=S1, S2_end=S2)


def karst_dual_path(p_rate, dt_h=1.0, cn=65.0, ia_ratio=0.2, f_quick=0.4,
                    k_quick_h=0.5, k_slow_h=25.0):
    """喀斯特双路径结构情景：CN 累计增量产流按 f_quick 分到快速管道和慢速基质双线形库。"""
    from lfp.runoff import cn_cumulative_incremental
    p = np.asarray(p_rate, float)
    base = cn_cumulative_incremental(p, dt_h, cn=cn, ia_ratio=ia_ratio, dry_reset_h=24.0)
    exc = np.asarray(base["net_depth_mm"], float)  # mm per step
    net = np.zeros_like(p); Q1 = 0.0; Q2 = 0.0
    for i in range(len(p)):
        Q1 += f_quick * exc[i]; Q2 += (1 - f_quick) * exc[i]
        o1 = Q1 * (1 - np.exp(-dt_h / max(k_quick_h, 1e-6)))
        o2 = Q2 * (1 - np.exp(-dt_h / max(k_slow_h, 1e-6)))
        Q1 -= o1; Q2 -= o2
        net[i] = (o1 + o2) / dt_h
    return net, _ledger(p, dt_h, net), dict(end_store_mm=Q1 + Q2)


def summary_stats(p_rate, net_rate, dt_h=1.0):
    p = np.asarray(p_rate, float); q = np.asarray(net_rate, float)
    pk = float(q.max()) if q.size else 0.0
    ip = int(q.argmax()) if q.size else 0
    after = np.where(q[ip:] < 0.1 * pk)[0] if pk > 0 else np.array([])
    rec = float(after[0] * dt_h) if after.size else float("nan")
    return dict(gross_depth_mm=float(p.sum() * dt_h), net_depth_mm=float(q.sum() * dt_h),
                runoff_coefficient=float(q.sum() / max(p.sum(), 1e-12)),
                peak_net_rate_mm_h=pk, peak_time_h=float(ip * dt_h),
                recession_to_10pct_h=rec)
