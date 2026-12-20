# P24R2-07 统一分类体系与 50 m 面积分数

## 0. 工作包交付格式（10 项）

1. **状态：** `PASS`
2. **实际执行命令与退出码：** `.venv/bin/python scripts/plan24_r2/24r2_07_fractional.py`（rc=0）。
3. **代码与配置：** 新增 `scripts/plan24_r2/24r2_07_fractional.py`、`landcover_crosswalk.csv`；未修改任何正式输入。
4. **正式文件未改证明：** 目标网格只读取自冻结 C0 dem.asc 头（SHA 前 16 位 `38910793c9fd2a30…`）；原始数据只读。
5. **输入/输出哈希：** `manifests/plan24_r2/P24R2_07_fractional_manifest.json`（源切片、输出栅格、脚本）。
6. **测试：** `tests/plan24_r2/test_landcover_fraction.py`（归一关系、均匀保持、置换不变、主槽保护、NoData 不参与、n 有限为正的预备断言）。
7. **量化结果：** 见 §1。
8. **证据等级：** `OBSERVED`（面积分数与守恒检查）；Esri 类别映射 `INFERRED`（公开文档转写，需人工核验）。
9. **未解决问题：** CLCD Albers ↔ UTM 存在 ~0.6° 网格旋转 → 用最近邻 10 m 重投影处理（边界不确定度 ≤5 m）；Esri 无本地说明 → 映射置信低（Flooded vegetation / Rangeland）。
10. **下一步允许性：** 允许进入 P24R2-08（等效糙率算法与微基准）：两源面积分数与有效/云/无效率齐备，主槽掩膜冻结。

## 1. 关键统计

| 量 | CLCD | Esri |
|---|---:|---:|
| 全域有效覆盖率 | 0.999978 | 0.999917 |
| 无效（NoData/无覆盖） | 0.000022 | 0.000000 |
| 云类占比 | —（无云类） | 0.000083 |
| 有效面积 (km²) | 3990.85 | 3990.61 |
| Σf_k − valid 最大偏差 | 5.96e-08 | 1.19e-07 |
| 边缘/内部 valid | 0.9929/1.0000 | 0.9993/0.9999 |
| 主槽内 valid | 1.0000 | 0.9999 |
| 两源 50 m 主类一致率 | \multicolumn{2}{c}{73.54 %} |

面积守恒：Σ 类别分数 = valid_fraction 逐像元成立（最大偏差 < 1e-6）；无覆盖子格计入 nodata_fraction。
类别分数栅格：`data/derived/plan24_r2/landcover/clcd_fraction_50m.tif`、`esri_fraction_50m.tif`（多波段，band 名=统一类别）；有效/无效率：`landcover_valid_fraction_50m.tif`；不一致与主类：`landcover_disagreement_50m.tif`。大栅格不入库（可由脚本重现）。

## 2. 主槽保护

- 主槽保护掩膜（WP05 冻结，33283 格）：主槽内两源主类直方图 {0: 15436, 1: 4536, 2: 2, 3: 8, 4: 12983, 5: 318} / {0: 21958, 1: 3972, 4: 4262, 5: 876, 6: 6, 9: 415, 10: 1794}。
- P24R2-09 生成糙率场时，`channel_protection_mask=true` 的像元由既有主槽糙率独立控制，土地覆盖类别不得覆盖。

## 3. 两源不一致

- 50 m 主类不一致率：全域 26.46 %；主槽内 33.58 %。
- 混淆矩阵：`reports/plan24_r2/landcover_confusion_50m.csv`；图 `figures/plan24_r2/P24R2_07_disagreement.png`。
- 主要系统性差异（见混淆矩阵）：CLCD 的 crop/grass 细分 vs Esri 的 rangeland 广义类；融合（R3）需按质量权重在语义层处理，不得按类 ID 平均。
