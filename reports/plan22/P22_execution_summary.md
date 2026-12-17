# PLAN22 S11.1 执行总结

**状态：已完成可执行工作包 P22-00 至 P22-05，以及 P22-06/P22-07 的数据条件审查；
P22-08/P22-09 因门禁阻塞未启动；P22-10 裁定 S11 仍 FAIL，S12/E1 维持禁止。**

## 1. 工作包结果一览

| 工作包 | 状态 | 关键结论 | 主要产物 |
|---|---|---|---|
| P22-00 基线冻结 | ✅ 完成 | 由 eval.json 指标反向定位唯一失败基线 `runs/E2/50m-s11best-imerg`；全部输入哈希齐全，无缺失资产 | `P22_00_baseline_manifest.json`、`P22_00_baseline_hashes.sha256`、`runs/ningming/E2/PLAN22_BASELINE_50m-s11best-imerg/` |
| P22-01 观测/指标复核 | ✅ 完成 | 时区 Asia/Shanghai；宁明原缺 9 h（≤2 h 插补、长缺口保留）；峰现时差符号 `sim-obs` 复核为 +8.05/+1.47 h，与用户汇报一致；legacy 口径与 S11 逐位一致；纯涨水段口径 NSE 0.917/0.934 | `P22_01_*`（QC/峰值/指标重算/口径说明/过程图） |
| P22-02 静态几何审计 | ✅ 完成 | 走廊 436,502 格（68.2 km²），8 邻域 11 个连通分量（最大 406,370 格）；走廊独有（非 channel_mask）191,310 格、烧槽 123.86 Mm³（其中非 GRWL 22.1 Mm³）；纵剖面 250 m 采样存在 130 处 >0.5 m 反坡、42 处 >2 m 跳变（DEM 整米台阶/台地切槽） | `P22_02_*`（中心线偏距/纵剖面/横断面 gpkg/异常 gpkg/图件） |
| P22-03 水量账目审计 | ✅ 完成 | 输入 1498.088（QVAR）+496.002（雨）=1994.090 Mm³；输出 1506.200 Mm³ 全部北边界；残差 −4.618 Mm³（wd）/ −4.849 Mm³（mass）；**E_mass=0.002316（wd）/0.002465（S11 eval）→ mass_gate_blocked**；外围边界通量零、无出口短路；高频重跑（300/600 s）证实残差不是采样积分误差（末残差仍 −4.05/−4.18 Mm³；首快照即出现残差，100–140 h 增长后部分回落） | `P22_03_*` |
| P22-04 走廊试验 | ✅ 完成（diagnostic_only） | E04-A 逐位复现基线（0.870/1.010/+8.05；0.876/1.235/+1.47）；E04-B 宁明改善、县城恶化；E04-C 两站均未同时改善 | `P22_04_*` |
| P22-05 分段河床试验 | ✅ 完成（diagnostic_only） | E05-B（满先验 D）宁明略好、县城恶化；E05-C 仅 R2 段 D 0.75/1.0/1.25 缩放：宁明随 D 增大改善（RMSE 1.235→0.926），县城基本不变或略差（RMSE 1.010→1.021）；无候选同时改善两站 → 无法由 D 单独归因 | `P22_05_*` |
| P22-06 支流诊断 | ✅ 数据受限 | 无板祝/派连河逐时观测（仅 shp 峰值），无法构造有来源上下界；**不运行 E06-B、不以任意支流流量拟合** | `P22_06_*` |
| P22-07 出口/域试验 | ⚠️ 部分完成 | E07-A 基线出口验证（北边界 100%、无侧向出流、出口距县城 35.4 km / 宁明 37.3 km）；E07-B 下游域延伸未执行；E07-C `blocked_datum`（崇左基准差 17–30 m） | `P22_07_*` |
| P22-08 候选复核 | ⛔ 阻塞 | 质量门未过 + 无同时改善两站的可解释组件 | `P22_08_*` |
| P22-09 受限率定 | ⛔ 阻塞 | `E_mass` 未通过，不得启动 | `P22_09_parameter_identifiability.md` |
| P22-10 门禁 | ✅ 完成 | **S11 FAIL**：E_mass=0.002465 > 1e-3；两站 RMSE_rise 1.010/1.235 > 0.30 m；县城峰差 +8.05 h > 3 h；不放宽阈值、不进入 S12/E1 | `P22_10_S11_gate.md/.json` |

## 2. 结论

- **S11 未通过，S12/E1 保持禁止**（`config/plan22.yaml` `allow_e1_execution: false`；
  `lfp.plan22.e1_allowed()` 在无通过 gate 时返回 False）。
- **结构误差不能由单一 D、走廊掩膜或（已扫描过的）糙率解释**：
  - 走廊/床面单因素试验均无法同时改善宁明与县城；
  - 宁明随 R2 段 D 增大而改善、县城反而略差，说明误差在空间上由不同机制主导；
  - 峰现时差 +8.05 h 与涨水幅度误差（县城高估、宁明低估）持续存在。
- **E_mass 残差机制未闭合**（−4.05 至 −4.85 Mm³，E_mass≈0.002）；已排除采样积分、
  降雨/ QVAR 口径、外围边界通量、出口短路；属求解器时间步级数值不平衡，需按
  PLAN22 §8 继续追查（源项账本与边界通量账本均一致）。
- **下游回水/出口影响尚未隔离**（E07-B 未执行、E07-C 基准未闭合），因此不得宣称
  域影响稳定。

## 3. 后续（按 PLAN22）

1. 补做 E07-B（下游域延伸 5 km）与 E07-C（基准闭合后 HVAR）——需扩展 case builder
   的域延伸支持，保持原点/分辨率/强迫一致；
2. 追查 E_mass 残差来源（CUDA acc 每步数值不平衡）；
3. 在质量门通过前，不冻结候选、不启动 P22-09、不进入 S12。

## 4. 复现入口

```text
.venv/bin/python scripts/22_01_freeze_baseline.py
.venv/bin/python scripts/22_02_audit_observations.py
.venv/bin/python scripts/22_03_audit_channel_geometry.py
.venv/bin/python scripts/22_04_audit_mass_balance.py
.venv/bin/python scripts/22_05_run_structure_matrix.py --experiment prepare
.venv/bin/python scripts/22_05_run_structure_matrix.py --experiment E04
.venv/bin/python scripts/22_05_run_structure_matrix.py --experiment E05
.venv/bin/python scripts/22_07_s11_gate_diagnostics.py
.venv/bin/python scripts/22_06_compare_structure_runs.py
.venv/bin/python scripts/22_08_complete_assets.py
.venv/bin/python -m pytest tests/test_plan22.py -q
```

全部 GPU run 均为 `diagnostic_only=true`（P22-03 `mass_gate_blocked`）。
