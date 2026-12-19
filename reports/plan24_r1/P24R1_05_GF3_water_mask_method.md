# P24R1-05 GF-3 水体掩膜与独立差分方法

脚本：`scripts/plan24_r1/24r1_05_gf3_water_masks.py`；模块：`src/lfp/diagnostics/plan24_r1/gf3_registration.py`, `gf3_water_mask.py`。仅使用两期原始 TIFF 重新生成，不使用 8/6→8/24 的所谓差值 SHP（已确认是 8/24 副本链）。

## 1. 网格与重采样

| 项 | 值 |
|---|---|
| 目标 CRS | EPSG:32648 |
| 分辨率 | 30 m |
| 尺寸 | 2643×2923 |
| 原点 | 697290, 2477100（与 GRWL 30 m 对齐） |
| 分类重采样 | nearest（自实现） |
| 强度 | bilinear（仅 QA） |
| NoData 处理 | DN 0 = 无效；不当作干地 |

## 2. 分类定义

- `valid = DN > 0`（0 为无效/无观测；254 也保留为高值，不当作水体）。
- `water(thr) = valid AND DN <= thr`；thr=10/20/40 分别为 conservative/primary/permissive。阈值由 PLAN 先验固定，**不按模型 CSI 选择**。
- 永久水体：GRWL_mask_V01.01 NF48.tif river(255)，多时相数据集；**不是**用单次 8/6 影像当全年永久水体。
- 城市：CLCD v01 2025 30 m class 8 (Impervious)；植被：class 2/3/4/9。两者只作为独立不确定层输出，不并入主掩膜。
- layover/shadow：产品无轨道/入射角/几何元数据，只能给低可信度地形代理（坡度>25° 或 5×5 起伏>80 m）；明确标为 proxy，不是真实 SAR 几何模拟。

## 3. 共同有效区与严格新水体

valid_common = valid_0806 AND valid_0824；

new_water = water_0824 AND NOT water_0806 AND valid_common。

common_valid 面积 = 2758.27 km²；只在这之内做严格差分。

## 4. 结果（真实地表面积）

| threshold | dn_max | water_0806_km2 | water_0824_km2 | new_water_km2 | share_of_0824_water |
|---|---|---|---|---|---|
| conservative | 10 | 36.57 | 58.55 | 43.22 | 0.738 |
| primary | 20 | 48.41 | 90.15 | 65.21 | 0.723 |
| permissive | 40 | 80.92 | 172.4 | 121.5 | 0.705 |

永久水体（GRWL ∩ common_valid）：27.02 km²。


新增水体中落在辅助不确定层的面积（km²）：

| 层 | conservative | primary | permissive |
|---|---|---|---|
| shadow/layover proxy | 7.06 | 11.12 | 20.98 |
| urban (CLCD class 8) | 0.286 | 0.386 | 0.583 |
| vegetation (CLCD 2/3/4/9) | 15.99 | 26.32 | 57.85 |

## 5. 最小斑块筛选敏感性

- conservative: ≥0.0 ha → 19980 斑块 / 43.22 km²; ≥0.1 ha → 6584 斑块 / 31.17 km²; ≥0.5 ha → 1251 斑块 / 18.21 km²; ≥1.0 ha → 400 斑块 / 12.31 km²; ≥5.0 ha → 39 斑块 / 5.60 km²
- primary: ≥0.0 ha → 23130 斑块 / 65.21 km²; ≥0.1 ha → 7815 斑块 / 51.44 km²; ≥0.5 ha → 1770 斑块 / 36.68 km²; ≥1.0 ha → 734 斑块 / 29.40 km²; ≥5.0 ha → 85 斑块 / 17.03 km²
- permissive: ≥0.0 ha → 32570 斑块 / 121.51 km²; ≥0.1 ha → 11279 斑块 / 102.35 km²; ≥0.5 ha → 2525 斑块 / 81.26 km²; ≥1.0 ha → 1124 斑块 / 71.40 km²; ≥5.0 ha → 182 斑块 / 52.07 km²

## 6. 限制

1. 极化/模式/入射角/处理等级/辐射定标均未知；两期强度可比性风险保留。
2. 无 RPC/GCP/轨道，绝对地理定位精度未知；相对配准 <0.02 像元，边坡/山区地形畸变不可量化。
3. 254 高值像元保留为有效高值，其成因（强散射/饱和）未知。
4. layover/shadow 只是低可信度代理，不是真实几何模拟。
5. 城区双次反射与植被淹没只能标记，不能确认；不并入主掩膜。
6. 30 m 目标网格是分析网格，不改变原始产品；所有原始文件只读。
