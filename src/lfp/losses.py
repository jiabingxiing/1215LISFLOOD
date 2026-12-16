"""S7 产流损失模型（SCS-CN 与简化 Green-Ampt）。

放在 `src/lfp/losses.py` 是为了让 `scripts/08_forcing.py`（生成全域 .rain）
与 `scripts/09_case.py`（按裁剪域重算后施加损失）**共用同一份实现**，
避免两处公式漂移。

单位约定：输入输出都是 **mm/h**（与 LISFLOOD .rain 要求一致，
见 input.cpp:2157-2159 的 `/= (1000*3600)`）。
"""
from __future__ import annotations

import numpy as np

# E2 由观测净径流反推标定的曲线号（见 reports/rainfall.md）
CN_E2 = 65.0


def scs_net_rain(p_mm_h: np.ndarray, cn: float = CN_E2,
                 ia_ratio: float = 0.2) -> np.ndarray:
    """逐时 SCS-CN 净雨（mm/h）：累计 P → 累计 Q，再差分回逐时。

    Q_cum = (P − Ia)² / (P − Ia + S)，S = 25400/CN − 254，Ia = 0.2S。

    两个必须记住的坑：

    1. **不得在差分后再扣稳定下渗**。旧版逐时扣 1 mm/h，288 h 共扣 288 mm，
       把 E2 净雨从 85.0 mm 砍到 27.6 mm（观测需 136.5 mm）。SCS 的 Ia 已经
       代表全部初损、截留与洼蓄，再扣属于重复扣损。
    2. **重算面平均时必须先对「总降雨」加权，再施加损失模型**。
       对已扣损的 net_*.rain 再做面平均没有物理意义。

    CN=65 由 E2 标定：模拟 135.5 mm vs 观测 136.5 mm（差 0.7%）。
    E1 上 SCS 会高估（638.6 vs 470.5，+36%），是长历时饱和下的已知结构局限，
    不调参掩盖。
    """
    s = 25400.0 / cn - 254.0
    ia = ia_ratio * s
    p_cum = np.cumsum(np.asarray(p_mm_h, dtype=float))
    q_cum = np.where(p_cum > ia, (p_cum - ia) ** 2 / (p_cum - ia + s), 0.0)
    return np.diff(np.concatenate([[0.0], q_cum]))


def green_ampt(p_mm_h: np.ndarray, ksat_mm_h: float = 2.0, psi_mm: float = 100.0,
               dtheta: float = 0.25, ia_init_mm: float = 5.0) -> np.ndarray:
    """简化 Green-Ampt 逐时净雨：超过下渗能力部分产流，初损 5 mm。

    这是**敏感性下界**口径，不是主口径：用固定 Ksat/ψ/Δθ，未考虑喀斯特裂隙
    优先流，在本流域会明显低估产流（E2 仅 60.8 mm，观测需 136.5 mm）。
    """
    F = 0.0
    net = np.zeros_like(np.asarray(p_mm_h, dtype=float))
    ia_remain = float(ia_init_mm)
    for i, p in enumerate(np.asarray(p_mm_h, dtype=float)):
        if p <= 0:
            continue
        if ia_remain > 0:
            take = min(ia_remain, p)
            ia_remain -= take
            p -= take
        if p <= 0:
            continue
        cap = ksat_mm_h * (1.0 + psi_mm * dtheta / max(F, 1e-6))
        infil = min(p, cap)
        F += infil
        net[i] = p - infil
    return net
