# WP09：E_mass 外部与内部账本统一（对账 + 时间轴契约）

## 0. 工作包交付格式（10 项）

1. **状态：** `PASS`（对账与时间轴契约完成）。**外部 E_mass = 0.002465 仍 > 1e-3 → S11 FAIL 维持不变；门限未改、旧审计定义未删、未用内部闭合覆盖外部 E_mass。**
2. **实际执行命令与退出码：** `.venv/bin/python scripts/plan24_r2/24r2_wp09_mass_ledger.py`（rc=0，约 20 s，**只读**；未运行求解器）。
3. **代码与配置：** 新增 `scripts/plan24_r2/24r2_wp09_mass_ledger.py`；复用 `src/lfp/metrics.py::read_bdy`/`cumulative_inflow` 与 `src/lfp/plan24_r2/common.py::sha256`。不改任何输入、门限、旧审计定义。
4. **正式文件未改证明：** 只读 `runs/diagnostics/PLAN23/P23_E2AUDIT_full240h_v3/*`、`runs/plan24_r2/P24R2-C0-E2-BASE/{eval_official.json,model.bdy,net_rain.rain,res.mass,start.wd,run.log}`、`data/processed/hydro/E2_hydro_long.csv`、`data/raw/{imerg,era5}/E2/*`；只写 `reports/plan24_r2/WP09_*`、`manifests/plan24_r2/P24R2_WP09_mass_ledger.json`。
5. **输入/输出 SHA-256：** `manifests/plan24_r2/P24R2_WP09_mass_ledger.json`（10 项输入哈希 + 5 项输出哈希）。
6. **测试：** 新增 `tests/plan24_r2/test_wp09_mass_ledger.py`（时间契约、外部/内部账本合计、gap 分解闭合、时钟份额、门限未改用）。
7. **量化结果：** 见 §1–§5。关键：**外部 residual = −4,915,552.8 m³ → E_mass 0.002465（= 0.00246497 自算复现）**；内部恒等式 ΣR_step = 3,842.463 m³（占输入 1.9e-6）；差 −4,919,395.3 m³ 的逐项重构（残差 0.0）：**0.443% 时钟漂移 −2,162,422 m³（占 E_mass 44.0%，等价 E_mass 0.001084）**、采样/定义差 −3,049,407 m³（62.0%）、dV ASCII/res.mass 舍入 +3,407 m³、dry-check+clip +289,026 m³（5.9%）、内部 R_step +3,842 m³。
8. **证据等级：** `OBSERVED`（账本合计、时间字段）；`REPRODUCED`（从原始文件复算 Qin/Rain/V0/dV 与 eval 一致）；`INFERRED`（时钟漂移的“按比例拆分”解释）；`UNKNOWN`（除 0.443% 外其余采样差的具体软件路径）。
9. **未解决问题：** ①0.443% 时钟漂移的**机制**已定位（float32 solver.t 累计：Σdt=860,171.38 s vs solver.t=864,000.24 s），但它是 solver 内部时钟，无法通过外部文件修正——只能在下一构建改 float64 或改积分窗；②采样差 −3.05 Mm³ 是多种约定混合（左矩形 vs 分段线性、rain 多取 t=240 行 137,288 m³、float32 雨量舍入 863,923 m³），未逐劈到单源码行；③内部 face-mismatch 249,705 m³ 只做 reference，不进恒等式；④所有数字是 `DIAGNOSTIC_ONLY`，不构成 S11 重新评分。
10. **下一步允许性：** 无新全尺度 run；**不得**改 E_mass 门限、**不得**用内部闭合（0.000639 的诊断重建）宣布 S11 PASS、**不得**改 DEM/n 降指标。本次只统一时间语义与账本口径。

## 1. 时间轴契约（`WP09_TIME_AXIS_CONTRACT.json`）

**规范标尺：UTC epoch 秒；sim_time_s = epoch_s − 1782835200（= 2026-07-01 00:00:00+08:00 = 2026-06-30T16:00:00Z）。**
事件窗 2026-07-03 00:00 → 07-10 23:00（+08:00）= sim 172,800 → 864,000 s（48 h spin-up）；t_end = 864,000.25 s。

| 源 | 时间字段/单位 | 语义与解析规则 | 原始时区 |
|---|---|---|---:|
| `model.bdy`（240 行） | col2，s（0→860,400，3600 s） | 瞬时边界值；**分段线性**，t≥t_last 用末值钳制；积分 [0,T] | 相对秒 |
| `net_rain.rain`（241 行） | col2，h（0→240） | mm/h → 作用于 **[t, t+1h)**；阶跃；eval 用 `time < T/3600` 取到 **t=240 行**（多 137,288 m³） | 相对小时 |
| `res.mass` Time | s（1.8→864,000.25，n=14,401） | solver 时钟（float32 累计，见 §4）| 相对秒 |
| `run.log` 快照 t | regex，s，481 个（步长 1,799.81 s） | 快照时刻 == res.mass 末 Time（差 0.0） | 相对秒 |
| `E2_hydro_long.csv` | ISO 8601 带 `+08:00`，2,111 行 / 192 个时刻（07-03 00:00 → 07-10 23:00） | `t_obs_h=(time−sim0)/3600`，sim0=EV_START−48h | Asia/Shanghai |
| IMERG E2（593 HDF5） | 文件名 UTC start/end（30 min） | 半半小时层；文件 UTC → +8h 对齐 sim 0 | UTC |
| ERA5 E2 hourly（288） | `time` 无时区字符串 `2026-07-01T00:00`… | 小时点，**按 UTC+8 解读（UNKNOWN，无时区字段）** | （推定 UTC+8） |
| `plan23_mass_steps` t0/t1/dt | s，477,873 行，dt=1.79999995 | solver 时钟字段；Σdt=860,171.376 | 相对秒 |

**端点/积分规则：** 模拟区间 [0,T] 闭；boundary 分段线性 + t≥t_last 钳制；rain 左闭右开 `[t,t+1h)`；**质量积分用模型实际时间步/快照时刻，不把不等距序列当等距**（Snapshot 步长 1,799.81 s，非整 1800 s）。
**时间轴检查：** res.mass 末 Time = 快照末 t = 864,000.25 ✓；boundary 末 860,400；rain 241 行；hydro 192 时刻；ERA5 288；IMERG 593。

## 2. 外部账本（`WP09_EXTERNAL_LEDGER.csv`；官方 `eval_official.json`，S11 口径）

| 项 | 值 (m³) | 复算=(自算) |
|---|---:|---:|
| V0 | 212,525,017.5 | 212,525,017.50（start.wd sum×2500＝✓）|
| V_end | 695,570,000.0 | res.mass 末 Vol |
| ΔV | 483,044,982.5 | = V_end − V0 ✓ |
| Qin（boundary） | 1,498,090,651.1 | 1,498,090,651.1 ✓（cumulative_inflow）|
| Rain | 496,070,338.5 | 496,070,338.5 ✓（241 行）|
| Qin+Rain | 1,994,160,989.6 | ✓ |
| Qout（north 100%）| 1,506,200,454.3 | 1,506,200,454.264 ✓（481 快照梯形）|
| **residual** | **−4,915,552.8** | = ΔV−(Qin+Rain−Qout) ✓ |
| **E_mass** | **0.002465** | 0.002464973 ✓ |
| 门限 | 0.001 | **emass_pass = FALSE（S11 FAIL 不变）** |

## 3. 内部账本（`WP09_INTERNAL_LEDGER.csv`；PLAN23 P23_E2AUDIT_full240h_v3 逐内部步账本，477,873 步）

恒等式：`R_step = dV_valid − V_rain − V_point − V_ext + V_to_nodata − V_drycheck − V_clip`；逐 step 最大偏差 1.047e-7 m³。
合计：dV 483,041,575.547；rain 491,768,079.201；point 1,490,560,405.427；ext −1,499,579,778.012；dry 289,026.434；clip 0.0332；**ΣR_step = 3,842.463 m³（占输入 1.9e-6）**；V_internal_face_mismatch 249,705（ref）；V_rain_expected 492,632,001.83（比 actual 多 863,922.63 = float32 雨量舍入）。

## 4. 外部−内部 gap 分解 + 0.443% 时钟漂移的定量贡献（`WP09_GAP_DECOMPOSITION.csv`）

**gap = 外部 residual − 内部 ΣR_step = −4,915,552.8 − 3,842.46 = −4,919,395.26 m³。**
完全重构（重构误差 = 0.0）：

| 分量 | m³ | 绝对值 / E_mass |
|---|---:|---:|
| 内部恒等式残差 ΣR_step | +3,842.5 | 0.0000019 (0.08%) |
| **0.443% 时钟漂移** | **−2,162,422.4** | **0.001084 (44.0%)** |
| 采样/定义差（左矩形 vs 分段线性等） | −3,049,407.4 | 0.001529 (62.0%) |
| dV 外(res.mass 舍入)−内 | +3,407.0 | 0.0000017 (0.07%) |
| dry-check + 负深截断（仅内部账本） | +289,026.4 | 0.000145 (5.9%) |

**时钟漂移逐项（`share = e·(1−r)`，r=860,171.376/864,000.238=0.995568448）：** rain −2,198,361 m³、qin −6,638,866 m³、out +6,674,805 m³ → 净 −2,162,422 m³；**等价 E_mass = 0.001084（E_mass 0.002465 的 44.0%）**。
**机制（OBSERVED/INFERRED）：** solver.t 为 float32 逐步骤 `+= dt`：477,873×1.79999995=860,171.376 s（物理时间）而 solver.t 走到 864,000.238 s → 多走 3,828.862 s（0.443%）。强迫/输出按 solver.t 采样，**时间轴被拉长 0.443%**。采样差未再逐项拆：含左矩形（vs 分段线性）1.17 Mm³、**float32 雨量增量舍入 863,923 m³（R11）**、eval 雨量多取 t=240 行 137,288 m³（见 §1）。

**复核：把时钟改到物理时间轴（Σdt 累计）+ 审计实际源项的“诊断性 E_mass=0.000639”只在 P23-05 记录为 diagnostic_only；不得用它修改正式 E_mass。**本轮不重复该重建，也不据此宣布 S11 PASS（门限与口径未改）。

## 5. 边界账本（`WP09_BOUNDARY_LEDGER.csv`）

| 边界 | 类型 | 站点 | n | q min/max (m³/s) | 体积 (m³) | 占输入 |
|---|---|---:|---:|---:|---:|---:|
| upstream | QVAR 点源（格内） | 80703500 那堪 | 240 | 35.2 / 5,760 | 590,224,333.6 | 29.6% |
| zuojiang | QVAR 点源 | 80702200 龙州 | 240 | 584 / 1,380 | 907,866,317.5 | 45.5% |
| net_rain | 均匀面雨（IMERG 面平均） | — | 241 | — | 496,070,338.5 | 24.9% |
| north_outlet | FREE 出口（北边界，份额 1.000） | 左江干流 | 481 | — | 1,506,200,454.3 | 75.5%（对总输入）|
| east_closed | 闭合（无通量） | — | 0 | 0 | 0 | 0 |

- **注：** E2 的 bci 无 east P 边界 —— 明江上游 1270 km² **未注入**（并入净雨/初场，WP04）；upstream 是 那堪站 QVAR 点源（Q/dx 值 ×50=Q）。QVAR 存 m²/s，×dx 才得 m³/s。E2 无缺测。
- 独立复算：Qin = 1,498,090,651.1 = upstream+zuojiang 体积之和 ✓（`cumulative_inflow` 相同口径）。

## 6. 禁止事项与状态（未改）

- **未改 E_mass 门限（1e-3）；未删旧审计定义；未用内部闭合覆盖外部 E_mass；未改 DEM/n。**
- `S11 FAIL`（E_mass 0.002465 > 1e-3）；S12 LOCKED；E1 锁定 不变。

## 7. 产物

| 文件 | 内容 |
|---|---|
| `WP09_TIME_AXIS_CONTRACT.json` | 时间契约：canonical/sources/rules/clock_defect/checks |
| `WP09_INTERNAL_LEDGER.csv` | 内部逐内部步账本 13 项 + ΣR_step |
| `WP09_EXTERNAL_LEDGER.csv` | 外部官方账本 11 项（value/recomputed） |
| `WP09_BOUNDARY_LEDGER.csv` | 边界账本 5 行（upstream/zuojiang/rain/north/east_closed） |
| `WP09_GAP_DECOMPOSITION.csv` | gap 5 分量重构 |
| `manifests/plan24_r2/P24R2_WP09_mass_ledger.json` | 汇总 manifest |
