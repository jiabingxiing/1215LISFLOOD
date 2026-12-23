# WP66：M4 多通道/图连通闭合

生成 UTC：2026-12-23T08:59:48+00:00；plan24-r2；HEAD cb27440。

- completion_status: **COMPLETED_VALID**
- hypothesis_status: `NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`
- evidence_role: `SYNTHETIC_REFERENCE`；independent_validation=0

## 图连通 / 路径族 分析（`WP66_M4_GRAPH_CONNECTIVITY_MATRIX.csv`）

7 pattern family（同 WP65）：low-n 掩膜（n≤0.05）的连通域数、是否左右贯通、最短路径长度、
bottleneck K、构图耗时（ms）与图规模。

- 与标量/张量/面导通模型比较：CHANNEL_BREAK 上 scalar/tensor 无法表达「断口→不连通」的阈值行为，
  图连通可以（percolates=False → graph_eff_K=0），但需要图规模/构建时间代价（见列）。
- 负面结果：图连通对 RANDOM_PATCH 等 pattern 也只是阈值化的近似；无跨 family 普遍最优。
- 图规模/构建时间/内存：24×24=576 节点，构建 0.43 ms（均值）。
- 多通道并联/串联路径、瓶颈、阈值激活、旋转：见 CSV 的 percolates/shortest_path/bottleneck_K。
