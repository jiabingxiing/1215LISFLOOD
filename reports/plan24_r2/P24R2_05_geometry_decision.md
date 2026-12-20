# P24R2-05 河槽几何决策与冻结

## 0. 工作包交付格式（10 项）

1. **状态：** `PASS`
2. **实际执行命令与退出码：** `.venv/bin/python scripts/plan24_r2/24r2_05_geometry_decision.py`（rc=0）。
3. **代码与配置：** 新增 `scripts/plan24_r2/24r2_05_geometry_decision.py`、`manifests/plan24_r2/geometry_freeze.json`、`reports/plan24_r2/geometry_pareto_table.csv`；未修改任何正式输入或门限。
4. **正式文件未改证明：** 冻结几何 = C0 冻结目录 `runs/E2/50m-s11best-imerg` 原样（dem.asc SHA `38910793c9fd2a30…` 不变，P24R2-02/03 已核对）；本 WP 只写决策产物。
5. **输入/输出哈希：** `manifests/plan24_r2/geometry_freeze.json`（含 WP03/WP04 manifest 哈希与决策脚本哈希）。
6. **测试：** `tests/plan24_r2/test_geometry_decision.py`（冻结哈希一致、决策一致性、Pareto 完整性）；全量结果见 P24R2-11。
7. **量化结果：** 见 §1 Pareto 表与 §2 规则命中。裁定：**C0 保留**；拒绝 C2/C2a；C3 无独立裁定对象。
8. **证据等级：** `OBSERVED`（WP04 6 run 实测输出）；裁定过程 `REPRODUCED`（决策脚本机械应用计划规则）；由于正式 E_mass 未达 1e-3，全部几何对照的结论为 `DIAGNOSTIC`。
9. **未解决问题：** 正式 E_mass 未达标；RMSE_rise（县城 1.01 m vs 门限 0.30 m）与县城峰时差（8.0 h vs 3 h）未达——河槽几何候选均未改善这两项，几何不是其主导因子；真实测验断面 UNKNOWN；垂向基准未闭合。
10. **下一步允许性：** 允许进入 P24R2-06（土地覆盖审计）：后续糙率实验固定使用冻结几何 C0；S11 FAIL / S12 LOCKED / E1 不解锁。

## 1. 多指标 Pareto 表（并列展示，不做单指标总排名）

| 候选 | 二进制 | E_mass | 门限 | 宁明 NSE/RMSE/峰时 | 县城 NSE/RMSE/峰时 | max|Δh| (m) | ≥0.1 m 面积 (km²) | 面闭合 (%) | 槽蓄峰增量 (Mm³) |
|---|---|---:|---|---|---|---:|---:|---:|---:|
| C0 | prod | 0.002465 | FAIL | 0.8755/1.2348/1.47 | 0.8700/1.0103/8.05 | 0.575 | 0.155 | 0.11 | 30.782 |
| C0 | fixAB | 0.002614 | FAIL | 0.8755/1.2348/1.47 | 0.8700/1.0102/7.98 | 0.575 | 0.155 | 0.12 | 30.782 |
| C2 | prod | 0.002440 | FAIL | 0.8922/1.1491/1.87 | 0.8460/1.0998/8.77 | 11.946 | 85.433 | 0.16 | 31.113 |
| C2 | fixAB | 0.002616 | FAIL | 0.8922/1.1491/1.88 | 0.8460/1.0997/8.82 | 11.946 | 85.450 | 0.16 | 31.113 |
| C2a | prod | 0.002466 | FAIL | 0.8757/1.2342/1.52 | 0.8696/1.0118/7.98 | 3.995 | 0.152 | 0.11 | 30.783 |
| C2a | fixAB | 0.002610 | FAIL | 0.8757/1.2342/1.50 | 0.8696/1.0118/8.05 | 3.995 | 0.152 | 0.11 | 30.783 |

全表（含全部列）：`reports/plan24_r2/geometry_pareto_table.csv`。max|Δh| 相对 C0 同二进制；数值包络（C0-FIXAB − C0-prod）max|Δh| = 0.575 m。

## 2. 决策规则逐条裁定

- **C2（R1 冻结 partitioned 原样）：** HOO 指标 2 改善 / 4 恶化 / 0 包络内；站点间权衡=True。逆链程穿面峰值 1045→2623 m³/s（规则门槛泄流），孤立水体/面闭合与 C0 同量级。
- **C2a（单因素走廊几何）：** HOO 指标 2 改善 / 3 恶化 / 1 包络内；两站官方指标变化 ≤0.002，变化断面集中于预期段及上游（80 个改变断面中预期段 2、上游 41、下游 37），量级接近包络。
- **C3：** C3 与 C2 同一走廊栅格（R1 冻结矩阵 C2=E2/C3=E1 影子），对 E2 不是独立几何，无独立裁定对象。

规则命中：
- rule2_tradeoff_reject_C2: True
- rule1_no_consistent_multimetric_gain_C2a: True
- rule5_formal_emass_above_gate: True

裁定理由：
- 规则2命中：C2 改善宁明（RMSE −0.086 m）但显著恶化县城（NSE −0.024、RMSE +0.090 m、|峰时差| +0.72 h）；机制可解释部分为 partitioned 聚合规则（第二因子，非走廊拓扑）：C2 与 C2a 在规则格外逐位相同（P24R2-03），C2 相对 C2a 的全部指标增量均来自该规则，解释成立但说明该'改善'不可归因于河槽拓扑候选本身
- 规则1命中：C2a（纯走廊几何单因素）两站官方指标变化 ≤0.002，方向不一致（宁明 NSE 微升/县城 NSE 微降），HOO 候选中 82 恶化 / 61 改善 / 57 包络内，无多指标一致改善；max|Δh| 集中在改造格附近（0.152 km²），变化局部可解释但幅度接近数值包络（0.499 m）与噪声
- 规则5：全部 run 正式 E_mass > 0.001，裁定为 'DIAGNOSTIC_ONLY'，S11 保持 FAIL，S12 不解锁

## 3. 冻结与后续约束

- 冻结几何 = **C0**（`runs/E2/50m-s11best-imerg/dem.asc`，SHA `38910793c9fd2a30…`；走廊 `data/processed/channel/corridor_12.5.tif`）；构建器 `scripts/09_case.py` 原样重建逐位一致=True。
- 主槽保护掩膜 `channel_protection_mask_50m_C0.tif`（糙率主槽格，manning.asc==0.03）：后续土地覆盖糙率不得覆盖。
- P24R2-06 起的糙率实验唯一允许变化文件 = `manning.asc`；几何、降雨、边界、初始场、求解器、观测算子全部锁定。
- 正式状态：S11 **FAIL**（E_mass 0.002465 > 1e-3）；S12 **LOCKED**；`allow_e1_execution=false`；E1 仅影子诊断。