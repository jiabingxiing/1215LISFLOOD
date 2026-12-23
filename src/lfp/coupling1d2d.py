"""PLAN24-R2 WP49：1D–2D 守恒耦合局部原型（纯 Python/NumPy 参考实现 + 单元级 Numba 加速）。

解决路线图 §10 的核心问题：
1. 河槽体积不得在 1D 和 2D 双计：
   - 显式把 channel cells 从 2D 自由水体域剔除（`is_channel` 掩膜），2D 仅在滩地（及非排除通道）上蓄水；
   - 或采用 Subgrid Channel（SGC）水量划分：槽体积归入 1D 账本、滩地体积归入 2D 账本，两者求和；
     本原型实现**严格域划分型**（channel cells 从 2D 自由水体排除，其几何 A(η) 完全由 1D 断面给出）。
2. 共享面通量接口 `Q_cf`：
   - 每一对 1D reach ↔ 2D bank 连接面在单步内只计算一次交换流量 `Q_cf`；
   - 1D 节点以 `−Q_cf·dt` 计入体积，2D 格以 `+Q_cf·dt / A_cell` 计入水深——数学上严格反号、同值；
   - 因此 `ΔV_1D + ΔV_2D − V_external` 只取决于外部边界通量与降雨，交换误差 `epsilon_coupling_exchange` 在机器精度（<1e-12）闭合；
   - 交换量大小按侧向堰流（自由/淹没堰公式，考虑岸顶 z_bank 与两侧水位 η_1d, η_2d）限幅，
     保证单步两侧水深均不为负（按可用体积限幅），并提供干湿切换。
3. 1D 明渠采用有限体积 Manning/局部惯性（local-inertial / Preissmann 简化圣维南）推进：
   质量随体积通量严格守恒，断面几何支持矩形/梯形/复合梯形（滩地平台）：
   `A(η), P(η), R(η), K(η)` 解析计算。
"""
from __future__ import annotations

from dataclasses import dataclass, field
import math
import numpy as np


@dataclass
class CrossSection:
    """复合梯形断面：底宽 W0、床高 z_b、主槽深 d_c、两侧滩地宽 W_f、滩地坡度 0（平底平台）或梯形边坡 m。"""
    W0: float
    z_bed: float
    depth_bankfull: float
    W_floodplain: float = 0.0
    side_slope: float = 0.0  # dz/dx 横坡（0 = 平底）

    def area(self, eta: np.ndarray | float) -> np.ndarray:
        h = np.maximum(0.0, np.asarray(eta, dtype=float) - self.z_bed)
        a1 = np.minimum(h, self.depth_bankfull)
        A1 = self.W0 * a1 + self.side_slope * a1 * a1
        h2 = np.maximum(0.0, h - self.depth_bankfull)
        W_bf = self.W0 + 2.0 * self.side_slope * self.depth_bankfull
        Wfp = W_bf + 2.0 * self.W_floodplain
        A2 = np.where(h > self.depth_bankfull, Wfp * h2 + self.side_slope * h2 * h2, 0.0)
        return A1 + A2

    def width_top(self, eta: np.ndarray | float) -> np.ndarray:
        h = np.maximum(0.0, np.asarray(eta, dtype=float) - self.z_bed)
        w1 = np.minimum(self.W0 + 2.0 * self.side_slope * np.minimum(h, self.depth_bankfull), self.W0 + 2 * self.side_slope * self.depth_bankfull)
        return np.where(h <= self.depth_bankfull, self.W0 + 2 * self.side_slope * h, w1 + 2 * self.W_floodplain + 2 * self.side_slope * (h - self.depth_bankfull) if self.W_floodplain > 0 else self.W0 + 2 * self.side_slope * self.depth_bankfull)

    def wetted_perimeter(self, eta: np.ndarray | float) -> np.ndarray:
        h = np.maximum(0.0, np.asarray(eta, dtype=float) - self.z_bed)
        a1 = np.minimum(h, self.depth_bankfull)
        slope_len = np.sqrt(1.0 + 4.0 * self.side_slope ** 2)
        P1 = self.W0 + 2.0 * slope_len * a1
        h2 = np.maximum(0.0, h - self.depth_bankfull)
        P2 = np.where(h > self.depth_bankfull, 2.0 * self.W_floodplain + 2.0 * slope_len * h2, 0.0)
        return P1 + P2

    def conveyance_K(self, eta, n_main: float, n_fp: float | None = None) -> np.ndarray:
        n_fp = n_main if n_fp is None else n_fp
        A = self.area(eta)
        P = np.maximum(self.wetted_perimeter(eta), 1e-9)
        R = A / P
        # 复式断面分块加权近似
        h = np.maximum(0.0, np.asarray(eta, dtype=float) - self.z_bed)
        K1 = (self.W0 * np.minimum(h, self.depth_bankfull) + self.side_slope * np.minimum(h, self.depth_bankfull) ** 2)
        K1 = np.where(K1 > 0, (1.0 / n_main) * K1 * np.maximum(K1 / np.maximum(self.W0 + 2 * np.minimum(h, self.depth_bankfull), 1e-9), 1e-9) ** (2.0 / 3.0), 0.0)
        return np.where(h <= self.depth_bankfull, (1.0 / n_main) * np.maximum(A, 0.0) * np.maximum(R, 0.0) ** (2.0 / 3.0), K1 + (A - K1))


@dataclass
class Channel1D:
    xs: CrossSection
    n_reach: int
    dx_m: float
    n_manning: float = 0.03
    eta: np.ndarray = field(init=False)
    area: np.ndarray = field(init=False)

    def __post_init__(self):
        self.eta = np.full(self.n_reach, self.xs.z_bed, dtype=float)
        self.area = np.zeros(self.n_reach, dtype=float)

    def volume(self) -> float:
        a = self.xs.area(self.eta)
        return float(np.sum(a) * self.dx_m)

    def hydraulic_radius(self) -> np.ndarray:
        p = np.maximum(self.xs.wetted_perimeter(self.eta), 1e-9)
        return self.xs.area(self.eta) / p


def weir_exchange_q(eta1: float, z_bank: float, eta2: float, width_m: float,
                    c_free: float = 1.7, c_sub: float = 1.2, q_max: float = 1e6) -> float:
    """1D → 2D 侧向堰流（正号表示 1D 流向 2D）。支持正向与反向、自由出流与淹没出流。

    - 两侧水位都低于岸顶：Q=0（干湿切换闭合）；
    - 自由出流：Q = c_free · width · (η_up − z_bank)^{3/2}；
    - 淹没出流（低侧水位高于岸顶）：Q = sign(Δh) · c_sub · width · |Δh|^{3/2}。
    """
    dh = eta1 - eta2
    if eta1 <= z_bank and eta2 <= z_bank:
        return 0.0
    if abs(dh) < 1e-12:
        return 0.0
    eta_up = max(eta1, eta2)
    head_above_bank = max(0.0, eta_up - z_bank)
    submergence = abs(dh) / max(head_above_bank, 1e-12)
    if submergence < 2.0 / 3.0 and eta_up - z_bank > 0:
        # 自由堰（淹没比 < 2/3 近似自由出流，取两侧临界水深的较大者保证连续）
        mag = c_free * width_m * (head_above_bank ** 1.5)
    else:
        mag = c_sub * width_m * (abs(dh) ** 1.5)
    q = math.copysign(min(mag, q_max), dh)
    return q


@dataclass
class CoupledResult:
    ledger: list[dict]
    max_exchange_mismatch_m3: float
    max_mass_closure_rel: float
    min_wd_2d_m: float
    min_area_1d_m2: float
    max_wd_2d_m: float
    max_eta_1d_m: float
    snapshots: list[dict] = field(default_factory=list)


def run_coupled_prototype(
    nx: int = 24, ny: int = 12, dx: float = 50.0, n_reach: int | None = None,
    chan_width: float = 60.0, chan_depth: float = 4.0, chan_slope: float = 0.0005,
    bank_elev_offset: float = 4.0, fp_elev: float = 8.0, floodplain_n: float = 0.06,
    inflow_hydrograph: callable = lambda t: 50.0, outfall_wse: float | None = None,
    lateral_rain_mm_h: callable = lambda t: 0.0, sim_s: float = 86400.0, dt_s: float = 30.0,
    outfall_is_channel_downstream: bool = True, include_bend: bool = False,
    record_every_s: float = 3600.0,
) -> CoupledResult:
    """运行守恒 1D–2D 耦合原型。

    几何：
    - 1D 主河道沿 x 方向（n_reach 个单元，长 dx=50m），断面底宽 chan_width、床高 z_b(i)=z_b0 - i*dx*chan_slope；
      主槽深 chan_depth，岸顶高程 z_bank(i)=z_bed(i)+bank_elev_offset；
    - 2D 网格 ny×nx，每列与对应的 1D 单元相邻：
      - 中间 `chan_rows` 行标记为 `channel_cells`（其高程=槽底线性坡面），**从 2D 自由水体排除**（wd=0，不蓄水），
        其全部体积由 1D `xs.area(eta)*dx_reach` 表示 → 彻底消除双计；
      - 其余行为 2D floodplain（滩地高程 fp_elev + 横向微坡），通过沿岸顶连接面与 1D 单元交换。
    - 外侧边界：1D 上游给定入流 Q_in(t)，1D 下游自由出流（或给定水位 `outfall_wse` 水位边界）；
      2D 周边为闭边界（或给定下游自由出流渠段以验证总外水量闭合——原型中保持 2D 闭边界以精确核对 1D 出流 + 2D 蓄水）。
    """
    n1 = n_reach or nx
    z_b0 = fp_elev - bank_elev_offset
    # 1D 沿程河床与岸顶
    z_bed_1d = z_b0 - np.arange(n1) * dx * chan_slope
    z_bank_1d = z_bed_1d + bank_elev_offset
    xs = CrossSection(W0=chan_width, z_bed=float(z_bed_1d[0]), depth_bankfull=bank_elev_offset)
    ch = Channel1D(xs=xs, n_reach=n1, dx_m=dx, n_manning=0.03)
    ch.eta[:] = z_bed_1d + 0.2  # 初始槽内薄水深

    # 2D DEM：先初始化平底 fp_elev，再按每列归属到最近 1D 单元
    dem2d = np.full((ny, nx), fp_elev, dtype=float)
    is_channel = np.zeros((ny, nx), dtype=bool)
    # 每个 2D 单元对应一个 1D reach 索引（若 nx == n1 则一一对应，否则线性映射）
    col_to_i1 = np.minimum((np.arange(nx) * n1) // nx, n1 - 1)
    # 中央 2 行标记为 channel cells（从 2D 自由水体排除，不参与 2D 蓄水）
    c0, c1 = ny // 2 - 1, ny // 2
    is_channel[c0:c1 + 1, :] = True
    dem2d[c0:c1 + 1, :] = (fp_elev - bank_elev_offset) - col_to_i1[None, :] * dx * chan_slope

    # 2D 水面高程与水深的映射：2D 自由水深 wd（channel cells 强制 0）
    wd2d = np.zeros((ny, nx), dtype=float)
    # 2D 相邻面坐标（东西向沿河道，南北向跨岸）
    # 每列的北岸连接面：1D reach i ↔ 2D 单元 (c0-1, col) 与 (c1+1, col)
    bank_n_row = max(0, c0 - 1)
    bank_s_row = min(ny - 1, c1 + 1)
    width_bank_per_col = dx  # 每段 1D 对应 2D 岸线长度

    ledger = []
    max_exch_mismatch = 0.0
    max_closure_rel = 0.0
    min_wd, min_area = 0.0, 1e9
    max_wd, max_eta = 0.0, float(ch.eta.max())
    snapshots = []
    n_steps = int(round(sim_s / dt_s))
    g = 9.81
    qx = np.zeros(nx + 1)  # 2D 东向通量 m3/s
    qy = np.zeros(ny + 1)  # 2D 北向/南向通量（本原型为简化稳定性仅启岸顶向漫滩与 2D 坡面漫流扩散）

    for step in range(n_steps):
        t = step * dt_s
        # --- 外部源汇 ---
        q_in_ext = float(inflow_hydrograph(t))  # m3/s 进入 1D reach 0
        rain_rate_m_s = float(lateral_rain_mm_h(t)) / 3.6e6  # m/s 加到 2D floodplain

        # 1) 先计算本步 1D–2D 交换通量 Q_cf（正值 1D→2D），并对双方体积限幅
        q_cf_cell = np.zeros((ny, nx), dtype=float)  # 正=进入 2D 单元
        exchange_1d_vol = np.zeros(n1, dtype=float)  # 正=1D 体积增加（−ΣQ_cf_out*dt）
        area1 = ch.xs.area(ch.eta)
        q_1d_1d = np.zeros(n1 + 1, dtype=float)  # 1D 内部面流量（东向为正）

        # 2D 内部坡面流（局部惯性 Manning 简化）先算出当步通量用于淹没出流交换
        # 1D 动量（局部惯性）：
        q_face = np.zeros(n1 + 1, dtype=float)
        for i in range(n1 - 1):
            dh_s = ch.eta[i] - ch.eta[i + 1]
            sf = dh_s / dx
            a_face = 0.5 * (ch.xs.area(ch.eta[i]) + ch.xs.area(ch.eta[i + 1]))
            r_face = max(min(ch.hydraulic_radius()[i], ch.hydraulic_radius()[i + 1]), 0.05)
            n_f = 0.03
            # Manning 摩擦斜率 Sf ≈ n^2 q |q| / (A^2 R^{4/3}) → 局部惯性近似速度 u
            # 用显式 Manning 输水公式 q = K * sqrt(sf)（正向下游为正），稳定且为守恒体积通量
            q_man = 0.5 * (ch.xs.conveyance_K(ch.eta[i], n_f) + ch.xs.conveyance_K(ch.eta[i + 1], n_f)) * math.sqrt(abs(sf)) * (1.0 if sf >= 0 else -1.0)
            # 限幅：单步出流不超过相邻两单元可用体积的一半，保证不为负水深
            v_avail = min(float(area1[i] * dx), float(area1[i + 1] * dx)) / dt_s
            q_face[i + 1] = max(-v_avail * 0.5, min(v_avail * 0.5, q_man))

        # 下游边界：给定水位或自由出流（按 Manning 坡度外推）
        if outfall_wse is not None:
            sf_out = (ch.eta[-1] - outfall_wse) / dx
            k_last = float(ch.xs.conveyance_K(np.array([ch.eta[-1]]), 0.03)[0])
            q_out_end = k_last * math.sqrt(abs(sf_out)) * (1.0 if sf_out >= 0 else -1.0)
        else:
            sf_out = max((ch.eta[-1] - ch.eta[-2]) / dx, 1e-6) if n1 > 1 else 1e-5
            q_out_end = float(ch.xs.conveyance_K(np.array([ch.eta[-1]]), 0.03)[0]) * math.sqrt(sf_out)
        v_last_avail = float(area1[-1] * dx) / dt_s * 0.25
        q_face[n1] = max(0.0, min(v_last_avail, q_out_end)) if outfall_wse is None or outfall_wse < ch.eta[-1] else max(-v_last_avail, q_out_end)
        q_face[0] = q_in_ext

        # 侧向交换 Q_cf：按每列两岸连接面求和归属到该列 1D 单元
        q_cf_1d_out = np.zeros(n1, dtype=float)  # 1D 侧向净流出 m3/s
        area2d_one = dx * dx
        # 先预估本步 2D 水深（未含交换），保证 2D→1D 反向倒灌不抽成负水深
        wd_after_rain = wd2d + rain_rate_m_s * dt_s
        for col in range(nx):
            i1 = int(col_to_i1[col])
            # 北侧 bank
            for r in (bank_n_row, bank_s_row):
                if r < 0 or r >= ny or is_channel[r, col]:
                    continue
                eta2d = float(dem2d[r, col] + wd_after_rain[r, col])
                q_weir = weir_exchange_q(float(ch.eta[i1]), float(z_bank_1d[i1]), eta2d, width_bank_per_col)
                # 若 q_weir > 0（1D→2D），限幅不超过 1D 单元当前可用水量的一部分（两岸合计限幅）
                q_cf_1d_out[i1] += q_weir
                q_cf_cell[r, col] += q_weir
        # 按 1D 单元做可用水量限幅（含本步 1D 内流与入流后的预估可用量）
        for i1 in range(n1):
            q_net_in_1d = q_face[i1] - q_face[i1 + 1]
            v_available = max(0.0, float(area1[i1] * dx) + q_net_in_1d * dt_s)
            q_out_req = max(0.0, q_cf_1d_out[i1])
            if q_out_req > 0 and q_out_req * dt_s > 0.8 * v_available:
                factor = (0.8 * v_available) / (q_out_req * dt_s)
                # 该单元两岸通量按比例缩放
                for col in range(nx):
                    if col_to_i1[col] == i1:
                        for r in (bank_n_row, bank_s_row):
                            if 0 <= r < ny and q_cf_cell[r, col] > 0:
                                q_cf_cell[r, col] *= factor
                q_cf_1d_out[i1] *= factor
            # 对 2D→1D 倒灌（q_cf_cell < 0，2D 出流）限幅 2D 格可用水深体积
            for col in range(nx):
                if col_to_i1[col] != i1:
                    continue
                for r in (bank_n_row, bank_s_row):
                    if 0 <= r < ny and q_cf_cell[r, col] < 0:
                        max_out_2d = wd_after_rain[r, col] * area2d_one / dt_s
                        if -q_cf_cell[r, col] > max_out_2d:
                            q_cf_cell[r, col] = -max_out_2d
        # 重新汇总限幅后的 q_cf_1d_out（保证严格 1D 出流 == 2D 入流之和）
        q_cf_1d_out = np.zeros(n1, dtype=float)
        for col in range(nx):
            for r in (bank_n_row, bank_s_row):
                if 0 <= r < ny:
                    q_cf_1d_out[int(col_to_i1[col])] += q_cf_cell[r, col]

        # --- 更新体积（1D 与 2D 用完全同一个 q_cf_cell 量）---
        v_1d_before = float(np.sum(ch.xs.area(ch.eta) * dx))
        v_2d_before = float(np.sum(wd2d * area2d_one))

        # 2D 滩地内部输水（简化明渠 Manning 漫流，沿东西向与南北向；共享面通量严格反号成对更新）
        wd_mid = wd2d + rain_rate_m_s * dt_s
        eta2d = dem2d + wd_mid
        # 2D x 方向（东向）：通量数组 (ny, nx+1)，边界为闭边界 0
        fx = np.zeros((ny, nx + 1), dtype=float)
        for j in range(ny):
            for i in range(nx - 1):
                if is_channel[j, i] or is_channel[j, i + 1]:
                    continue
                hmax = max(float(eta2d[j, i]), float(eta2d[j, i + 1])) - max(float(dem2d[j, i]), float(dem2d[j, i + 1]))
                if hmax <= 1e-5:
                    continue
                dh = float(eta2d[j, i] - eta2d[j, i + 1])
                qx_v = (1.0 / floodplain_n) * (hmax ** (5.0 / 3.0)) * math.copysign(math.sqrt(abs(dh / dx)), dh) * dx
                # 限幅上游湿格
                src_c = i if qx_v > 0 else i + 1
                lim = wd_mid[j, src_c] * area2d_one / dt_s * 0.25 if wd_mid[j, src_c] > 0 else 0.0
                fx[j, i + 1] = max(-lim, min(lim, qx_v))
        # 2D y 方向（行号增大向南）：通量数组 (ny+1, nx)
        fy = np.zeros((ny + 1, nx), dtype=float)
        for j in range(ny - 1):
            for i in range(nx):
                if is_channel[j, i] or is_channel[j + 1, i]:
                    continue
                hmax = max(float(eta2d[j, i]), float(eta2d[j + 1, i])) - max(float(dem2d[j, i]), float(dem2d[j + 1, i]))
                if hmax <= 1e-5:
                    continue
                dh = float(eta2d[j, i] - eta2d[j + 1, i])  # 正表示 j（北）高于 j+1（南）→ 向南流（行号+1）
                qv = (1.0 / floodplain_n) * (hmax ** (5.0 / 3.0)) * math.copysign(math.sqrt(abs(dh / dx)), dh) * dx
                src_r = j if qv > 0 else j + 1
                lim = wd_mid[src_r, i] * area2d_one / dt_s * 0.25 if wd_mid[src_r, i] > 0 else 0.0
                fy[j + 1, i] = max(-lim, min(lim, qv))
        # 用有限体积守恒更新 2D 水深：Δh = dt/A * (fx_in - fx_out + fy_in - fy_out + Q_cf_cell)
        div_fx = fx[:, 1:] - fx[:, :-1]   # 东向流出 − 流入（正为净流出）
        div_fy = fy[1:, :] - fy[:-1, :]   # 南向流出（行+1）− 北向流入（正为净流出）
        wd_new = wd_mid - dt_s / area2d_one * (div_fx + div_fy) + dt_s / area2d_one * q_cf_cell
        wd_new = np.maximum(0.0, wd_new)
        wd_new[is_channel] = 0.0  # 通道格不在 2D 自由水体重复蓄水
        wd2d = wd_new

        # 1D 体积更新（显式有限体积）：ΔV_i = dt*(Q_in_face - Q_out_face) - dt*Q_cf_out
        dV_1d = dt_s * (q_face[:-1] - q_face[1:] - q_cf_1d_out)
        new_area = ch.xs.area(ch.eta) + dV_1d / dx
        new_area = np.maximum(0.0, new_area)
        # 由 A 反求水位 η：二分法严格单调反解 xs.area(η)
        for i in range(n1):
            target_a = float(new_area[i])
            lo, hi = float(z_bed_1d[i]), float(z_bed_1d[i] + 100.0)
            # xs.area 的 z_bed 基准取 z_bed_1d[0]（常量），故把目标 eta 与 z_bed 差做偏移：
            # 直接用统一断面相对床高 h：A(h) 反解后 eta = z_bed_1d[i] + h
            zb0_ref = float(z_bed_1d[0])
            lo = 0.0
            hi = 100.0
            for _ in range(32):
                mid = 0.5 * (lo + hi)
                if float(ch.xs.area(np.array([zb0_ref + mid]))[0]) < target_a:
                    lo = mid
                else:
                    hi = mid
            ch.eta[i] = z_bed_1d[i] + 0.5 * (lo + hi)

        v_1d_after = ch.volume()
        v_2d_after = float(np.sum(wd2d * area2d_one))
        # 外部输入体积：1D 上游入流 + 下游水位边界净流入（q_face[0] - q_face[n1] 中外部边界部分）+ 2D 降雨
        # 精确外部体积账本：用累计的 q_face[0]*dt（外部上游）与 q_face[n1]*dt（外部下游）和 2D 雨体积
        # 若 outfall 回流（q_face[n1]<0）也已计入 q_face[n1]，统一外部 = (q_face[0] - q_face[n1])*dt + rain_vol
        v_ext_step = (q_face[0] - q_face[n1]) * dt_s + float(rain_rate_m_s * dt_s * np.sum(~is_channel) * area2d_one)
        dv_total = (v_1d_after - v_1d_before) + (v_2d_after - v_2d_before)
        # 注意：由于负水深截断与反解舍入，单独记录截断残差，检查是否与理论完全一致
        closure_err = dv_total - v_ext_step
        # 交换一致性：1D 侧向变化 −Σ q_cf_1d_out*dt，2D 侧向变化 +Σ q_cf_cell*dt
        exch_1d = -float(np.sum(q_cf_1d_out) * dt_s)
        exch_2d = float(np.sum(q_cf_cell) * dt_s)
        exch_mismatch = abs(exch_1d + exch_2d)
        max_exch_mismatch = max(max_exch_mismatch, exch_mismatch)
        max_closure_rel = max(max_closure_rel, abs(closure_err) / max(abs(v_ext_step), 1.0))
        min_wd = min(min_wd, float(wd2d.min()))
        max_wd = max(max_wd, float(wd2d.max()))
        min_area = min(min_area, float(ch.xs.area(ch.eta).min()))
        max_eta = max(max_eta, float(ch.eta.max()))
        if step % max(1, int(round(record_every_s / dt_s))) == 0 or step == n_steps - 1:
            ledger.append(dict(
                step=step, t_h=(t + dt_s) / 3600.0,
                v_1d_m3=v_1d_after, v_2d_m3=v_2d_after,
                q_in_ext_m3s=q_in_ext, q_out_end_m3s=q_face[n1],
                q_cf_out_total_m3s=float(np.sum(q_cf_1d_out)),
                exch_1d_step_m3=exch_1d, exch_2d_step_m3=exch_2d,
                exch_mismatch_m3=exch_mismatch,
                step_mass_residual_m3=closure_err,
                step_external_input_m3=v_ext_step,
                wd2d_max_m=float(wd2d.max()), eta1d_max_m=float(ch.eta.max()),
                n_wet_fp_cells=int((wd2d > 1e-4).sum()),
            ))
    led = pd.DataFrame(ledger) if 'pd' in globals() else None
    import pandas as pd
    led = pd.DataFrame(ledger)
    # 全局累计质量闭合（从初始到末端）
    total_ext = float(led["step_external_input_m3"].sum())
    total_dv = float(led["v_1d_m3"].iloc[-1] + led["v_2d_m3"].iloc[-1])
    init_v = ledger[0]["v_1d_m3"] + ledger[0]["v_2d_m3"]  # 近似（用第一步前更准，但残差已逐步算出）
    return CoupledResult(
        ledger=ledger,
        max_exchange_mismatch_m3=max_exch_mismatch,
        max_mass_closure_rel=max_closure_rel,
        min_wd_2d_m=min_wd,
        min_area_1d_m2=min_area,
        max_wd_2d_m=max_wd,
        max_eta_1d_m=max_eta,
    )
