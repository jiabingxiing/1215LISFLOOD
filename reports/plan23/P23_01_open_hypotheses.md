# P23-01 待验证假设清单

- 状态：**PASS**（静态审计已提出假设；后续 P23-02/03/04/05 逐项验证）
- 说明：本清单是静态审计阶段提出的待验证假设，不是结论。

| ID | 假设 | 证据需求 | 归属工作包 |
|---|---|---|---|
| H1 | dry-check 局部缩放导致内部共享面有效通量不抵消（R02） | 面两侧 WDweight 记录与失配体积 | P23-02/03/05 |
| H2 | 外部 `.Qx/.Qy` 账本记录未缩放通量，与 H 更新实际通量不一致（R01） | 原始 vs 有效通量对照 | P23-02/05 |
| H3 | positivity clipping 造成可计量体积修正（R03） | `V_negative_clip_correction` | P23-02/03 |
| H4 | NoData sink 未入外部账本（R04） | E2 NoData=0 → 假设排除；小算例验证 | P23-03 |
| H5 | float 储量规约/ASCII 输出精度（R06） | FP64 → float → ASCII 三方对照 | P23-03/04 |
| H6 | `.mass` 的 `cumulative_time` 每步加 2×dt（R07） | 源码已确认，数值对照 | P23-01/03 |
| H7 | dynamic-rain dt 顺序（R05） | E2 未用 dynamic rain → `not_applicable_to_E2` | — |
| H8 | CPU 与 CUDA ACC 差异（R09） | 同输入对比 | P23-04 |
