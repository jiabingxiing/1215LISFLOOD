# P24R1-07 河曲颈部拓扑缺陷基线审计

> 固定 ROI rows 2895–2930, cols 1450–1640（12.5 m；来源 `reports/s11_resolution_diagnostic.md` §1）；**1.9 km 是 ROI 长度，不是 chainage 阈值**。所有输出为诊断，不覆盖正式 DEM。

## 1. 数据与方法
| 项 | 值 |
|---|---|
| D8 河网 | MERIT native 6000×6000，upa≥50 km²，2579 reaches |
| 中心线/走廊 | centerline_12.5.tif / corridor_12.5.tif (4300×6720) |
| segment 定义 | reach_id*100000 + floor(chainage/50 m) |
| 水力邻接 | 同 reach 相邻 bin / D8 汇流上下游；4-邻域共享面才连通 |
| ROI 中心线样本 | 145；来源 reach [19688401] |
| ROI 走廊格 | 2174；4-邻域分量 2174（单个） |
| ROI 链程跨度 | 2516.8 m |
| ROI 300 m 内非相邻最大链程差 | 389.9 m（因此“链程差>1 km”的判据在固定 ROI 内不存在，只能作为反面负对照） |

## 2. 基线缺陷指标
| metric | baseline | note |
|---|---|---|
| corridor | 4.365e+05 | corridor_12.5 欧氏 buffer union |
| corridor_area | 68.2 | 全图 |
| roi_corridor_cells | 2174 | ROI rows 2895-2930 cols 1450-1640 |
| roi_centerline_cells | 145 | ROI 内中心线格 |
| roi_reaches | 1 | ROI 中心线样本的来自 reach 数（实测 1） |
| roi_chainage_span | 2517 | ROI 中心线样本链程跨度 |
| roi_shortcut_edges | 12 | 非相邻 segment 标签 4-邻域共享边; 基线 |
| roi_chainage_max_sep_300m | 389.9 | ROI 内 300 m 平面内非相邻样本最大链程差 |
| global_shortcut_edges | 1974 | 全图非相邻 4-邻域边；含中心线跨 reach 相邻 |
| collision_cells_12p5 | 601 | 各半宽内两个非相邻 segment 同格的走廊格 |
| baseline_components_4 | 17 | 基线 4-邻域连通分量 |
| candidate_corridor | 4.365e+05 | gap 移除后 |
| candidate_roi_corridor | 2174 |  |
| removed_corridor_cells | 0 |  |

- **ROI 非相邻 shortcut 边（4-邻域）**：基线 12 条 → 候选 0 条；全图基线 1974 → 候选 0。
- **cell collision（12.5 m）**：基线 601 格（ROI 7 格）；需要报告不可表示性，不用最小高程掩盖。
- **基线 4-邻域分量**：17 个；最大 406364 格；ROI 内走廊是 1 个连通体（与 S11 §1 的 2,174 格一致）。同一 reach 多分量的基线已有 11 个（候选 14），说明这不是本轮新引入的分裂，需在结论中保留。
- **ROI 非相邻中心线对**：120 对（距离/链程差/宽度见 `P24R1_07_neck_shortcut_pairs.csv`）——最短链程差约 250.6 m，最大约 372.7 m。

### 2.1 烧槽体积（对照，不把 238.5 当实测真值）

| 项 | 值 |
|---|---|
| 12.5 m corridor 烧槽（dscale 0.75，全图） | 260.37 Mm³ |
| 12.5 m corridor 烧槽（dscale 1.0，全图） | 347.16 Mm³ |
| 12.5 m trim（cols 0:2632，dscale 0.75） | 150.18 Mm³ |
| 50 m 正式口径 has_c=any+min（dscale 0.75，全图） | 601.66 Mm³ |
| 50 m 正式口径 E1 裁剪（dscale 0.75） | 329.50 Mm³ |
| 50 m 正式口径 E2 裁剪（dscale 0.75） | 545.19 Mm³ |
| S11 报告旧值（trim，参考） | 545.2 Mm³（dscale 0.75）/ 238.5 Mm³ 12.5m |

差异来源：本轮为实时重算、未裁剪、聚合口径见 `channel_burn_volume_50m_variants.csv`；S11 旧值来自 trim 后基线，二者不可直接混用。"238.5 Mm³" 仅作对照，不作为真值。
