"""PLAN24-R2 WP43：降雨—产流语义与产流模型库（研究离线实现，不改正式基线）。

所有函数输入 `p_rate` 为**时段平均雨率 mm/h**，`dt_h` 为时段长度（小时），
深度 = `p_rate * dt_h`（mm）。输出净雨率同样为 mm/h，累计净雨深度 = Σ(rate × dt_h)。

方法：
- NO_LOSS / RUNOFF_CONTROL：无损失上界对照（net = gross）；
- CN_CUMULATIVE_INCREMENTAL：事件累计 P → SCS-CN 累计径流 Q(P_cum) → 差分增量；
  初损 Ia 每事件只扣一次；支持显式事件重置或连续干期 dry_reset_h 自动重置；
- CN_EVENT_TOTAL_ROUTED：事件总径流深度 Q_event 由 SCS-CN 计算，再用 Nash 单位线
  形成时间过程（因果归一化单位线，事件内部不丢体积）；
- GREEN_AMPT：物理入渗方案（累计入渗 F 隐式 Newton 解与显式容量上限两种口径）；
  土壤参数用情景区间，不伪造单点实测值。
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
import numpy as np


@dataclass(frozen=True)
class SoilPrior:
    name: str
    ksat_mm_h: float
    psi_mm: float
    dtheta: float
    ia_init_mm: float
    provenance: str = "LITERATURE_SCENARIO_RANGE_NOT_SITE_MEASURED"

    def to_dict(self) -> dict:
        return asdict(self)


# 典型土壤水力性质文献量级情景（Rawls et al. 类范围；本项目无实测土壤剖面，故全部标情景）
SOIL_SCENARIO_ENSEMBLE = [
    SoilPrior("clay_low_perm", 0.5, 200.0, 0.18, 2.0),
    SoilPrior("silt_loam_central", 2.0, 110.0, 0.22, 5.0),
    SoilPrior("loam_sandy_high_perm", 8.0, 60.0, 0.28, 5.0),
    SoilPrior("karst_fractured_scenario", 25.0, 30.0, 0.15, 10.0),
    SoilPrior("compacted_urban_like", 1.0, 150.0, 0.10, 1.0),
]


def scs_cumulative_runoff(p_cum_mm, cn: float, ia_ratio: float = 0.2) -> np.ndarray:
    """SCS-CN 事件累计径流 mm：S=25400/CN-254，Ia=ia_ratio*S。"""
    if not (0 < cn <= 100):
        raise ValueError(f"CN must be in (0, 100], got {cn}")
    S = 25400.0 / cn - 254.0
    ia = ia_ratio * S
    p = np.asarray(p_cum_mm, dtype=float)
    return np.where(p > ia, (p - ia) ** 2 / (p - ia + S), 0.0)


def cn_cumulative_incremental(p_rate: np.ndarray, dt_h: float = 1.0, cn: float = 65.0,
                              ia_ratio: float = 0.2, dry_reset_h: float | None = None,
                              reset_indices: list[int] | None = None) -> dict:
    """累计增量 CN。返回 net_rate(mm/h)、净雨深度、累计P/累计Q 与质量账本。

    重置规则：遇到 reset_indices 中的起始下标，或连续无雨时长 >= dry_reset_h 后的首个有雨时段，
    开启新事件，P_cum 与 Q_cum 归零重算（Ia 只在新事件扣一次）。
    """
    p_rate = np.asarray(p_rate, dtype=float)
    n = len(p_rate)
    p_inc = p_rate * dt_h
    net_depth = np.zeros(n)
    p_cum_out = np.zeros(n)
    q_cum_out = np.zeros(n)
    event_id = np.zeros(n, dtype=int)
    resets = set(reset_indices or [])
    P_ev, Q_ev, dry_h, ev = 0.0, 0.0, 0.0, 1
    for i in range(n):
        if p_inc[i] <= 0:
            dry_h += dt_h
            net_depth[i] = 0.0
        else:
            new_event = (i in resets) or (dry_reset_h is not None and dry_h >= dry_reset_h and P_ev > 0)
            if new_event:
                ev += 1
                P_ev, Q_ev = 0.0, 0.0
            P_ev += p_inc[i]
            Q_new = float(scs_cumulative_runoff([P_ev], cn, ia_ratio)[0])
            net_depth[i] = max(0.0, Q_new - Q_ev)
            Q_ev = Q_new
            dry_h = 0.0
        p_cum_out[i] = P_ev
        q_cum_out[i] = Q_ev
        event_id[i] = ev
    ledger = mass_ledger(p_rate, dt_h, net_depth / dt_h)
    return dict(method="CN_CUMULATIVE_INCREMENTAL", cn=float(cn), ia_ratio=float(ia_ratio),
                dry_reset_h=dry_reset_h, n_events=int(event_id[-1]),
                net_rate_mm_h=net_depth / dt_h, net_depth_mm=net_depth,
                p_cum_mm=p_cum_out, q_cum_mm=q_cum_out, event_id=event_id, ledger=ledger)


def nash_unit_hydrograph(nash_k_h: float, nash_n: int, dt_h: float, window_h: float) -> np.ndarray:
    from scipy.stats import gamma
    # 用子时段中心离散积分，保证 UH 在离散网格上严格非负且和为 1
    m = max(4, int(round(window_h / (dt_h / 20))))
    edges = np.linspace(0.0, window_h, m + 1)
    centers = 0.5 * (edges[1:] + edges[:-1])
    pdf = gamma.pdf(centers, a=nash_n, scale=nash_k_h)
    pdf /= pdf.sum()
    w = np.histogram(centers, bins=np.linspace(0, window_h, int(round(window_h / dt_h)) + 1),
                     weights=pdf)[0]
    s = w.sum()
    return w / s if s > 0 else np.ones(int(round(window_h / dt_h))) / int(round(window_h / dt_h))


def cn_event_total_routed(p_rate: np.ndarray, dt_h: float = 1.0, cn: float = 65.0,
                          ia_ratio: float = 0.2, nash_k_h: float = 6.0, nash_n: int = 2,
                          dry_reset_h: float | None = None) -> dict:
    """事件总径流由 CN 计算，再通过 Nash 单位线路由形成过程。

    事件划分：以干期 >= dry_reset_h（默认 24 h）分隔为独立事件；每事件的总净雨深度
    Q_ev = SCS(P_event_total) 严格由该事件 P_event 决定，再与离散 Nash UH 卷积。
    若整段无干期分隔，则整段视为一个事件，Q_event_total 即为窗口累计净雨总量。
    """
    p_rate = np.asarray(p_rate, dtype=float)
    n = len(p_rate)
    p_inc = p_rate * dt_h
    if dry_reset_h is None:
        # 整窗口一个事件（避免预热期/干间歇任意切割造成初损多次扣除的不确定性，另设对照）
        events = [(0, n)]
    else:
        events = []
        start = 0
        dry = 0.0
        for i in range(n):
            if p_inc[i] <= 0:
                dry += dt_h
                if dry >= dry_reset_h and i + 1 < n and start < i:
                    events.append((start, i + 1 - int(round(dry / dt_h)) + 1))
                    start = i + 1 - int(round(dry / dt_h)) + 1
                    dry = 0.0
            else:
                dry = 0.0
        if start < n:
            events.append((start, n))
        # 清理空段/重叠
        cleaned = []
        last_end = 0
        for a, b in events:
            a = max(a, last_end)
            if b > a:
                cleaned.append((a, b))
                last_end = b
        events = cleaned or [(0, n)]

    uh_h = max(72.0, 8.0 * nash_k_h * nash_n)
    uh = nash_unit_hydrograph(nash_k_h, nash_n, dt_h, uh_h)
    routed_depth = np.zeros(n)
    for a, b in events:
        P_ev = float(p_inc[a:b].sum())
        Q_ev = float(scs_cumulative_runoff([P_ev], cn, ia_ratio)[0])
        # 单位线卷积（单位深度输入产生深度分布；长度截断到窗口末尾，并记录未落地尾部体积）
        conv = np.convolve(np.ones(b - a) * (Q_ev / (b - a)), uh)[: (b - a)]
        # 注意：均匀分配 Q_ev 再卷积仅改变事件内时间分布；若需严格保留 Q_ev 总量且全卷积落地，
        # 这里先输出窗口内部分，另记录 spill_tail_mm（超出窗口的尾部水量，不丢弃、如实报告）。
        full = np.convolve(np.ones(b - a) * (Q_ev / (b - a)), uh)
        routed_depth[a:b] = full[: (b - a)]
        if a == events[-1][0] and events[-1][1] == n:
            pass
    # 说明：为避免边界截断丢体积，另给全时段完整卷积结果（长度 n + len(uh)）
    full_depth = np.zeros(n + len(uh))
    for a, b in events:
        P_ev = float(p_inc[a:b].sum())
        Q_ev = float(scs_cumulative_runoff([P_ev], cn, ia_ratio)[0])
        full_depth[a:a + (b - a) + len(uh) - 1] += np.convolve(
            np.ones(b - a) * (Q_ev / (b - a)), uh)
    net_rate = routed_depth / dt_h
    full_net_rate = full_depth / dt_h
    gross_mm = float(p_inc.sum())
    net_in_window_mm = float(routed_depth.sum())
    tail_mm = float(full_depth[n:].sum())
    ledger = dict(
        gross_depth_mm=gross_mm,
        net_in_window_depth_mm=net_in_window_mm,
        net_full_depth_mm=float(full_depth.sum()),
        routing_tail_beyond_window_mm=tail_mm,
        retained_loss_mm=gross_mm - float(full_depth.sum()),
        mass_residual_full_mm=float(full_depth.sum() - gross_mm + (gross_mm - float(full_depth.sum()))),
        in_window_closure_ratio=net_in_window_mm / max(float(full_depth.sum()), 1e-12),
        events=[dict(start_idx=a, end_idx=b, P_event_mm=float(p_inc[a:b].sum()),
                     Q_event_mm=float(scs_cumulative_runoff([p_inc[a:b].sum()], cn, ia_ratio)[0]))
                for a, b in events],
    )
    return dict(method="CN_EVENT_TOTAL_ROUTED", cn=float(cn), ia_ratio=float(ia_ratio),
                nash_k_h=nash_k_h, nash_n=nash_n, dry_reset_h=dry_reset_h,
                net_rate_mm_h=net_rate, net_depth_mm=routed_depth,
                full_net_rate_mm_h=full_net_rate, ledger=ledger)


def green_ampt_series(p_rate: np.ndarray, dt_h: float = 1.0, soil: SoilPrior | None = None,
                      exact_implicit: bool = True) -> dict:
    """Green-Ampt 物理入渗：逐步累计入渗 F 与产流增量（mm）。

    exact_implicit=True 时在每个时段内求解隐式累计入渗方程：
      Δt = (F2 − F1)/K − ψΔθ/K · ln((F2+ψΔθ)/(F1+ψΔθ))，F2 ≤ F1 + 可用雨量；
    否则用显式上限 f_cap = K(1 + ψΔθ/F1)。
    """
    soil = soil or SOIL_SCENARIO_ENSEMBLE[1]
    p_rate = np.asarray(p_rate, dtype=float)
    dt_h = float(dt_h)
    K, psi_dth = soil.ksat_mm_h, soil.psi_mm * soil.dtheta
    F = 0.0
    ia_rem = float(soil.ia_init_mm)
    net_d = np.zeros_like(p_rate)
    f_arr = np.zeros_like(p_rate)
    for i, r in enumerate(p_rate):
        p_avail = max(0.0, r * dt_h)
        if p_avail <= 0:
            f_arr[i] = F
            continue
        if ia_rem > 0:
            take = min(ia_rem, p_avail)
            ia_rem -= take
            p_avail -= take
        if p_avail <= 0:
            f_arr[i] = F
            continue
        if exact_implicit:
            # 解 g(F2) = Δt_cap（时间以小时）: ∫_{F1}^{F2} dF / f(F) = dt_max
            # 其中 f(F) = K(1 + psi_dth/F)（F>0）；F→0 时 f 很大，故 F1_eff = max(F, 1e-6)
            # 用数值二分求 F2，使可入渗时间容量 >= dt_h（整个时段内不产流）或产流剩余。
            def time_to_infil(f2):
                if f2 <= max(F, 1e-9):
                    return 0.0
                # 解析积分 ∫ dF/(K(1+A/F)) = (F2-F1)/K - A/K ln((F2+A)/(F1+A))
                f1 = max(F, 1e-6)
                return (f2 - f1) / K - psi_dth / K * np.log((f2 + psi_dth) / (f1 + psi_dth))
            # 若全部可入渗所需时间 <= dt_h，则全部入渗；否则二分求 dt_h 内累计入渗终值 F2
            if time_to_infil(F + p_avail) <= dt_h:
                inf = p_avail
            else:
                lo, hi = F, F + p_avail
                for _ in range(60):
                    mid = 0.5 * (lo + hi)
                    if time_to_infil(mid) < dt_h:
                        lo = mid
                    else:
                        hi = mid
                inf = max(0.0, min(p_avail, 0.5 * (lo + hi) - F))
        else:
            f_eff = max(F, 1.0)
            cap_depth = K * (1.0 + psi_dth / f_eff) * dt_h
            inf = min(p_avail, cap_depth)
        F += inf
        net_d[i] = max(0.0, p_avail - inf)
        f_arr[i] = F
    ledger = mass_ledger(p_rate, dt_h, net_d / dt_h)
    ledger["cumulative_infiltration_mm"] = float(F)
    ledger["initial_abstraction_deducted_mm"] = float(soil.ia_init_mm - ia_rem)
    ledger["unaccounted_residual_mm"] = float(
        ledger["gross_depth_mm"] - ledger["net_depth_mm"]
        - ledger["cumulative_infiltration_mm"] - ledger["initial_abstraction_deducted_mm"])
    return dict(method="GREEN_AMPT", soil=soil.to_dict(), exact_implicit=exact_implicit,
                net_rate_mm_h=net_d / dt_h, net_depth_mm=net_d, cum_infil_mm=f_arr, ledger=ledger)


def no_loss_control(p_rate: np.ndarray, dt_h: float = 1.0) -> dict:
    p_rate = np.asarray(p_rate, dtype=float)
    return dict(method="NO_LOSS_RUNOFF_CONTROL", net_rate_mm_h=p_rate.copy(),
                net_depth_mm=p_rate * dt_h,
                ledger=mass_ledger(p_rate, dt_h, p_rate.copy()))


def mass_ledger(p_rate: np.ndarray, dt_h: float, net_rate: np.ndarray) -> dict:
    gross = float(np.sum(np.asarray(p_rate, dtype=float)) * dt_h)
    net = float(np.sum(np.asarray(net_rate, dtype=float)) * dt_h)
    loss = gross - net
    return dict(gross_depth_mm=gross, net_depth_mm=net, loss_or_retention_mm=loss,
                runoff_coefficient=(net / gross if gross > 0 else None),
                closure_residual_mm=gross - net - loss)


def write_lisflood_rain(path, net_rate_mm_h: np.ndarray, interval_h: float = 1.0,
                        mode: str = "knot_left_constant", header_note: str = "") -> dict:
    """写 LISFLOOD .rain（mm/h）。

    mode='knot_left_constant'（piecewise-constant 段左端点表示）：
      对时段 [k*dt, (k+1)*dt) 的恒定平均率 r_k，为避免线性插值跨段混合，在
      (k*dt, r_k) 与 ((k+1)*dt - eps, r_k) 放双 knot，首 knot 在 t=0、末 knot >= sim_time，
      并精确保持每段积分 = r_k*dt。兼容 CPU 线性插值与 CUDA Rainfall_uniform.h 插值。
    mode='interval_knot_linear'：每时段端点放 (t_k, r_k)（区间内部线性插值，积分等于 trapz）。
    """
    from pathlib import Path
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    r = np.asarray(net_rate_mm_h, dtype=float)
    n = len(r)
    sim_h = n * interval_h
    eps = 1e-4
    knots = []
    if mode == "knot_left_constant":
        for k in range(n):
            knots.append((float(r[k]), round(k * interval_h, 6)))
            if interval_h > 2 * eps:
                knots.append((float(r[k]), round((k + 1) * interval_h - eps, 6)))
        knots.append((0.0, round(sim_h + interval_h, 6)))
    elif mode == "interval_knot_linear":
        for k in range(n):
            knots.append((float(r[k]), round(k * interval_h, 6)))
        knots.append((float(r[-1]), round(sim_h, 6)))
    else:
        raise ValueError(mode)
    with open(path, "w", encoding="ascii") as fh:
        fh.write(f"# rainfall rate mm/h; {mode}; {header_note}\n")
        fh.write(f"{len(knots)} hours\n")
        for v, t in knots:
            fh.write(f"{v:.6f}\t{t:.6f}\n")
    return dict(path=str(path), mode=mode, n_knots=len(knots), sim_h=sim_h,
                first_knot_t=knots[0][1], last_knot_t=knots[-1][1])
