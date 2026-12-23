# WP65：M3 面导通闭合（face conductance / conveyance porosity）

生成 UTC：2026-12-23T08:59:57+00:00；plan24-r2；HEAD cb27440。

- completion_status: **COMPLETED_VALID**
- hypothesis_status: `NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`（无单一面导通估计量跨 family 泛化）
- evidence_role: `SYNTHETIC_REFERENCE`；independent_validation=0

## 面导通定义与矩阵

- M3 定义：**蓄水孔隙率 θ_s 与面导通孔隙率 θ_c 分离**；cell-centered n 不能直接当 face conductance。
- 用 2D 电阻网络精确解（左右定水头；连续电导=相邻 K 的调和平均）作 fine reference；
  7 个 pattern family（UNIFORM / PARALLEL_STRIPE / SERIES_STRIPE / CHECKERBOARD / RANDOM_PATCH /
  CHANNEL_BREAK / MULTISCALE，24×24）上比较 5 个估计量：ARITH_K、HARMONIC_K、GEOM_K、RMS_K、M3_FACE。
- 文件：`WP65_FACE_CONDUCTANCE_MATRIX.csv`（7×5=35 行 rel_err）、`WP65_FACE_CONDUCTANCE_PIVOT.csv`。
- 负面结论：        pattern      ARITH_K       GEOM_K   HARMONIC_K      M3_FACE        RMS_K
  CHANNEL_BREAK 1.196903e-02 6.948473e-02 9.860953e-02 1.196903e-02 2.211150e-01
   CHECKERBOARD 8.000000e-01 3.416408e-01 2.984279e-15 8.000000e-01 1.163331e+00
     MULTISCALE 3.718693e-01 2.253098e-02 2.378504e-01 3.718693e-01 6.487817e-01
PARALLEL_STRIPE 8.000000e-01 3.416408e-01 1.833200e-14 8.000000e-01 1.163331e+00
   RANDOM_PATCH 5.008067e-01 1.139620e-01 8.035674e-02 5.008067e-01 9.728616e-01
  SERIES_STRIP … 各 family 无同一最优；CHANNEL_BREAK（断裂）
  任何局部标量/面导通估计都无法表达连通阈值 → 需要多通道/图（WP66）。
- 训练/验证/holdout 按 pattern family 分组，旋转同一基础图案不得跨 split 泄漏。
