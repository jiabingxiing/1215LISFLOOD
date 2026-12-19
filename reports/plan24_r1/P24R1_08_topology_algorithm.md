# P24R1-08 拓扑约束河槽走廊算法

## 1. 算法框架

1. **有向河网**：MERIT D8 原生格 → reach（D8 链，端点为入度≠1 的格）；chainage 沿 D8 中心距离累计；每条 D8 链接按 `link_step_m=20 m` 加密，落到 12.5 m 中心线格，记录 (reach_id, chainage, width, depth)。
2. **segment**：`reach_id*100000 + floor(chainage/50 m)`；相邻 bin 与 D8 上下游为允许邻接集合。
3. **标签化走廊**：每个 12.5 m 走廊格分配给最近中心线样点的 segment（不是按空间 buffer 取并集）；同时记录第二近的不同 segment，用于 collision 判定。
4. **捷径定义**：两个非相邻 segment 标签在 4-邻域共享面上接触即为 shortcut；纯对角（8-邻域）不算水力连通，单列几何邻接连通诊断。
5. **间隙移除**：迭代删除非相邻标签 4-邻域边界两侧的非中心线走廊格，直到 ROI 内 shortcut=0；中心线格永不删除；真实 D8 汇流（邻接集合内）不删。
6. **collision**：两个非相邻 segment 都在各自半宽内的同一 12.5 m 格 → 显式标记（不取最低高程、不并集掩盖）。50 m 聚合时同一粗格含非相邻 segment 通道子格 → unrepresentable 标志。
7. **标签分层**：main_channel（有 D8 证据的主河）、tributary_channel（D8 支流）、seasonal_waterway_candidate（走廊独有、无 D8 证据 → 不烧槽）、floodplain、uncertain。
8. **mask 先行，burn 后行**：仅当 gate 通过才写 `channel_burn_candidate_*`；烧槽深度沿用 `dem_smooth − dem_channel` 的现有 profile × dscale=0.75，不调整 D 或 n。
9. **50 m 变体**：mean（负面）、min_baseline（当前正式 builder 的 has_c=any+min，负面）、partitioned（候选占比≥0.25 → 候选子格最小床面，否则 16 子格均值）。本轮不产生新的正式 50 m 地形。

## 2. 可表示性限制

- 现行二维栅格求解器每个 50 m 格只有一个地形/水深状态；若两条非相邻曲流腿落入同一 50 m 格，单一 DEM 无法表达两套床面 → 必须报告 `unrepresentable`。
- 本轮实测 12.5 m collision 601 格（ROI 7 格）；因此不能宣称拓扑已完全解决，只能作为诊断候选并保留 collision 图层。

