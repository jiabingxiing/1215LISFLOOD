"""WP64：M2 张量闭合的实现修复（导率平方根缩放 + off-diagonal 失效）。

原实现（src/lfp/closures.py build_coarse_fields → M2_TENSOR）的两处实现缺陷：
  D1  n_cell = n_scale / sqrt(T) — T 是 1/n 量纲的导率，应 n_eff = n_scale / T（或 1/K）。
      均匀极限 n=0.05 时原式给 0.2236 而非 0.05 → 导率差 20 倍（q 比 ~ n^-2）。
  D2  cf.off_x = face_arith(rho)[0] * 0.0 — 非对角项被乘 0 丢弃（且 cross_scale 默认 0）。
本模块给出修正实现，并用纯解析测试验证（不做任何正式 solver 改动）。
"""
from __future__ import annotations

import numpy as np


def tensor_from_fine(n_fine: np.ndarray, factor: int = 5, theta_offset_deg: float = 0.0):
    """返回逐粗格的 2x2 导率张量 K（单位 1/n 的 Manning 导率）与角度。
    轴向：K_t = mean(1/n)（切向并联），K_n = 1/sqrt(mean(n²))（法向串联）。
    旋转角 α 由局部结构张量估计（同 WP50 M2 的 estimate_theta_stripe）。"""
    from lfp.closures import estimate_theta_stripe
    ny, nx = n_fine.shape
    nyc, nxc = ny // factor, nx // factor
    nc = n_fine[: nyc * factor, : nxc * factor].reshape(nyc, factor, nxc, factor)
    K_t = np.mean(1.0 / np.maximum(nc, 1e-6), axis=(1, 3))
    K_n = 1.0 / np.sqrt(np.mean(nc ** 2, axis=(1, 3)))
    alpha = estimate_theta_stripe(n_fine, factor, theta_offset_deg)
    ca, sa = np.cos(alpha), np.sin(alpha)
    Txx = K_t * sa ** 2 + K_n * ca ** 2
    Tyy = K_t * ca ** 2 + K_n * sa ** 2
    Txy = (K_n - K_t) * ca * sa
    return Txx, Tyy, Txy, alpha


def n_face_from_tensor(Txx, Tyy, Txy, n_scale: float = 1.0):
    """修正的等效面糙率：n_eff = n_scale / K（不再 sqrt）。"""
    return n_scale / np.maximum(Txx, 1e-9), n_scale / np.maximum(Tyy, 1e-9)


def flux_with_tensor(Txx, Tyy, Txy, gx, gy, h_flow):
    """局部惯性 Manning 稳态通量：q = h^{5/3} * (K ∇η)，含非对角项。"""
    qx = h_flow ** (5.0 / 3.0) * (Txx * gx + Txy * gy)
    qy = h_flow ** (5.0 / 3.0) * (Txy * gx + Tyy * gy)
    return qx, qy


def rotate_tensor(Txx, Tyy, Txy, theta_rad: float):
    c, s = np.cos(theta_rad), np.sin(theta_rad)
    R = np.array([[c, -s], [s, c]])
    T = np.stack([np.stack([Txx, Txy], -1), np.stack([Txy, Tyy], -1)], -2)
    Tr = R @ T @ R.T
    return Tr[..., 0, 0], Tr[..., 1, 1], Tr[..., 0, 1]
