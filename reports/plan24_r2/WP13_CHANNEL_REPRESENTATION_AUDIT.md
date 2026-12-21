# WP13：河道表达方式审计 —— `subgrid_channel` / `supergrid_channel_1d` 的源码、运行能力与断面不确定性

## 0. 工作包交付格式（10 项）

1. **状态：** `READONLY_AUDIT_COMPLETE + LOCAL_PROTOTYPE_DIAGNOSTIC_COMPLETE`（`DIAGNOSTIC_ONLY`，未提交，待人工审查）。
   **结论用语（必须原样保留）：架构可行性已验证、真实参数未识别。** 本文不声称 `subgrid_channel` 或
   `supergrid_channel_1d` 改进了 E2（没有全流域运行，也未动正式输入/评分）。
2. **实际执行命令与退出码：**
   - `.venv/bin/python scripts/plan24_r2/24r2_wp13_channel_audit.py` → rc=0（只读源码审计，~2 s）
   - `.venv/bin/python scripts/plan24_r2/24r2_wp13_section_ranges.py` → rc=0（109 断面参数区间表，~1 s）
   - `.venv/bin/python scripts/plan24_r2/24r2_wp13_local_arch.py build` → rc=0；`run` → rc=0（84/84 rc=0，121 s，16 路 CPU）；
     `post` → rc=0
   - 全部 CPU：`models/lisflood-fp-8.3/build-cpu/lisflood`（`OMP_NUM_THREADS=1`, `CUDA_VISIBLE_DEVICES=''`），未用 GPU。
3. **代码与配置：** 新增 `scripts/plan24_r2/24r2_wp13_channel_audit.py`、`24r2_wp13_section_ranges.py`、
   `24r2_wp13_local_arch.py`；预注册矩阵 `config/experiments/plan24_r2/wp13_local_architecture_matrix.yaml`
   （`PREREGISTERED_BEFORE_RUNS__DIAGNOSTIC_ONLY`）；测试 `tests/plan24_r2/test_wp13_channel_representation.py`。
   复用 WP08 的 `band_geometry` / `band_offsets` / `at_stage`（不改其代码）、`src/lfp/plan24_r2/common.py` 的 `read_asc_fast`/`sha256`/`write_json`。
4. **正式文件未改证明：** 只读 `models/lisflood-fp-8.3/source/**`（`git diff --quiet` 无改动）、`runs/plan24_r2/P24R2-C0-E2-BASE/*`、
   `reports/plan24_r2/WP08_SECTION_HYDRAULIC_GEOMETRY.csv`、`data/derived/plan24_r2/reach/reach_definition.json`（**未重建**）、
   `data/derived/plan24_r2/geometry/channel_protection_mask_50m_C0.tif`。未改 CUDA/CPU 任何源码；未改 C0、S11/S12/E1 门禁。
5. **输入/输出 SHA-256：** `manifests/plan24_r2/wp13_manifest.json`（含 inputs、outputs、solver sha、script sha）。
   独立审计快照 `manifests/plan24_r2/P24R2_WP13_channel_audit.json`、`P24R2_WP13_section_ranges.json`、`P24R2_WP13_local_arch.json`。
6. **测试：** `tests/plan24_r2/test_wp13_channel_representation.py`（命名契约、审计关键事实、断面区间表行列/区间、
   原型 5 个、结果表 84 行、无单一宽度阈值、结论用语、CPU-only 约束）。
7. **量化结果：** 见 §1–§5；关键：源码同时含 `subgrid_channel`（SGC*，通道形 1–7 类）与 `supergrid_channel_1d`
   （`riverfile`/`ChannelPresent`），**两者都是 CPU-only**：`lisflood.cpp:420–456` 的 CUDA 分支只认
   fv1/fv2/dg2/acc/acc_nugrid/adaptive；CUDA 源码去注释后 channel 关键词出现 **0** 次（原文 27 次全在注释里）。
   109 断面全部 `remote_sensing_width__dem_derived_bed`（无实测断面）；宽度 1 格 4 / 2 格 20 / 3 格 43 / 4 格 32 / 5+ 格 9
   （k=32 无效）；夹角中位 33.1°、最大 89.8°（21 个 ≥60°）；曲率半径最小 292 m（11 个 top10% 弯道）；
   无任何断面有实测 n（n 仅有 C0 固定 `n_c=0.03` 标定参数）。
8. **证据等级：** `OBSERVED`（源码行号/计数、断面表，可复现）；`REPRODUCED`（sha256、run 表 rc=0）；
   `DIAGNOSTIC`（5 个局部原型 84 个 50 m 合成算例：可实现性/量级，不是全流域真值）；`UNKNOWN`（真实断面几何、
   真实河床、真实河道 n、是否全流域可运行）。
9. **未解决问题：** ①无实测断面/测深——断面是 `remote_sensing_width__dem_derived_bed`，参数只能给区间；
   ②`subgrid_channel` 宽度 >= 半格 (0.5·(dx+dy)=50 m) 走 `is_large` 分支，我们只以“宽度均摊到多行、每行 ≤45 m”的
   等价表示做了原型（不是原生长大宽道实现）；③`supergrid_channel_1d` 的汇口/回水组合在本局部原型出现不稳定
   （见 §5.6，仅此标注，不作结论）；④本原型是合成直槽（非真实河段 DEM），未做全流域；
   ⑤“更合理的断面 D”用 WP03 的 `area_bf_C0_m2` 做 V 形等效（见 §5），只是一个候选，不是定论。
10. **下一步允许性：** 只允许在“局部原型/离线”层面继续；**不得**据此改 CUDA、不得启动全流域 SGC/1D 矩阵、
    不得调 n 声称改善 E2；S11 保持 FAIL、S12 保持 LOCKED、E1 仅 shadow、WP06 保持 GATE_NOT_PASSED。
    下一检查点 = 人工阅读本报告 + `WP13_ARCHITECTURE_COMPARISON.md` 后再决定是否给更多授权。

> **命名契约（全文强制）**：本文只用两个显式名称：**`subgrid_channel`**（LISFLOOD-FP 8.3 的 SGC* 子网格河道：
> 网格格内子网格断面，`SGCwidth`/`SGCbank`/`SGCbed`/`SGCn`/`SGCchan`）与 **`supergrid_channel_1d`**（独立的 1D 河道：
> `riverfile` 逐节点 x y w n z，`ChannelPresent`）。下文出现的 `SGC*` 仅是源码关键词的原文引用，不能单独当作
> 架构名使用。

---

## 1. 版本、构建、解析器（WP13.2 只读审计）

- 仓库分支 `plan24-r2`，HEAD 见 `manifests/plan24_r2/wp13_manifest.json`。
- 模型源码 `models/lisflood-fp-8.3/source`：`VersionHistory.h` 的 `LF_Release "8.3"`；版本号宏仍是 8.1.0
  （`LF_VersionMajor 8 / Minor 1 / Inc 0`，未 bump）。= LISFLOOD-FP 8.3（Release）。
- 两个二进制（`manifests/plan24_r2/P24R2_WP13_channel_audit.json`）：
  - GPU 生产构建 `models/lisflood-fp-8.3/build/lisflood`（18,225,088 B，sha256 `e076598c…`，CMake CUDA compiler `/usr/bin/nvcc`，arch 90）；
  - CPU 构建 `models/lisflood-fp-8.3/build-cpu/lisflood`（559,360 B，sha256 `da32cda8…`，无 CUDA）；
    本次 WP13 的 84 个局部原型只用 CPU 二进制。
- 源文件 570 个，其中 `source/cuda/**` 485 个。
- 输入解析器：`source/pars.cpp`（关键词）、`source/input.cpp`（`LoadSGC` ~2202、`LoadSGCChanPrams` ~2359、
  `LoadRiverNetwork` ~337）见 `WP13_SOURCE_CAPABILITY_MATRIX.csv` 的 evidence 列（file:line）。

## 2. 两种 channel representation 的能力（有/无、谁在调用）

### 2.1 `subgrid_channel`（源码 SGC* 子网格河道）—— CPU 有，CUDA 无

- 输入关键词（均为 `pars.cpp`/`input.cpp` 解析）：
  `SGC_enable`, `SGCwidth` (栅格), `SGCbank` (栅格), `SGCbed` (栅格, 可选), `SGCn` (标量/文件),
  `SGCchan` (通道形), `SGCchanprams` (组参数), `SGCm` (弯曲系数), `SGCs`, `SGCc`, `SGCcat_area`,
  `SGCmanningfile`, `SGCdirnfile`, `SGCbfh_mode`, `SGCA_mode`, `SGCvoutput`, `SGCd8`。
- 通道形 1–7（`sgc.cpp` 的 `CalcSGC_A/R/UpV/UpH`）：1 矩形、2 指数、3 线性坡、4 三角、5 抛物、6 矩形无岸、
  7 梯形。`SGCn` 在 `CalcSGCz` 里被平方后使用、`SGCm` 取 `min(1,m)`（必须是 0<m<=1）。
- 进入方式：`SGC_enable`（`pars.cpp:805`）→ `SimStates.SGC=ON` → `lisflood.cpp:490–492` 的
  `LoadSGC` / `LoadSGCChanPrams` / `CalcSGCz` → **`lisflood.cpp:773–775`：`if (Statesptr->SGC == ON)` 直接调
  `Fast_MainStart(...)`（`sgm_fast.cpp`，CPU/OpenMP）**；`iterateq.cpp:366` 也有 SGC 的入口。
  `SGC_enable` 强制 `acceleration=ON`、`adaptive_ts=OFF`、`qlim=OFF`。
- 输入必须同时给 `SGCwidth` 和 `SGCbank`（只给 width 时 `ERROR: Loading SGCbank . Aborting.`），`SGCbed` 可选。
- 水位-体积：`SGCVol` 由 `CalcSGC_UpV`/`CalcSGC_UpH` 换算；超过 `SGCbfH=DEM−SGCz` 后按 `SGCbfV + (H−SGCbfH)·dA`。
  `SGCwidth >= 0.5*(dx+dy)` 时 `is_large` 走另一分支（**大宽道不能直接当子网格道**）。
- **CUDA 端：没有。** CUDA 分支（`lisflood.cpp:420–456`）只认 `fv1 / fv2 / dg2 / acceleration / acc_nugrid / adaptive`；
  否则 `cuda only available for acc, fv1, fv2 and dg2 solvers`（`lisflood.cpp:454`）。`source/cuda/**` 去注释后
  channel 关键词（SGC / ChannelPresent / ChannelQ / riverfile / ChanMask / ChannelSegments / ch_start_h）出现
  **0 次**（代码原文有 27 次，全在 `//` 或 `/* */` 注释里，例如 `cuda_acc_solver.cu:718,818` 的注释）。
  → **GPU ACC 路径根本不调用 `subgrid_channel`**。

### 2.2 `supergrid_channel_1d`（riverfile 1D 河道）—— CPU 有，CUDA 无

- `riverfile` / `multiriverfilename`（`input.cpp:337/371` `LoadRiverNetwork`/`LoadRiver`）：每条河段按节点给
  `x y w n z [QVAR name | QFIX val | FREE -1]`；`ChannelPresent=ON`。
- 运行时：`iterateq.cpp:104` 的 `if (ChannelPresent == ON)` → `ChannelQ/ChannelQ_Diff`
  （`ch_flow.cpp:9` Newton–Raphson）→ `BankQ` 与 2D 交换 → `QChanOut` 计入 `BCptr->Qout`（`boundary.cpp:1382–1384`）。
  `ch_start_h` 默认 2.0 m（`ch_flow.cpp:56` `SetChannelStartH` 把它写进河道格 `Arrptr->H`）。
  `ChannelVol` = Σ H·dA，只计 `ChanMask != -1` 的格（`ch_flow.cpp:557`）。
- **河涉–滩地交换/干温**：`fp_flow.cpp:352` 的 `MaskTest` 允许 channel 格与滩地格互换；`ChanMask`（131 处，含 18 in CUDA 注释）
  只有 1D 的 CPU 代码使用。
- **CUDA 端：没有。** 同 §2.1：CUDA 源码 0 个 channel token。
- **只存在 CPU 实现**（`sgm_fast.cpp` / `iterateq.cpp` / `ch_flow.cpp`，OpenMP）。

### 2.3 C0 的 50 m DEM 与 burn-in 是否冲突

- `runs/plan24_r2/P24R2-C0-E2-BASE/run.par` 无 `SGC*` 关键词、无 `riverfile`/`ChannelPresent`（读它即可见）。
- C0 的 50 m DEM 是**烧槽**过的：`manifest.json` 的 `bed_aggregation.method` =
  “50 m 格内有任一走廊（12.5 m）子格 → 取走廊内最小床面（保留烧槽深槽）；否则取 16 子格均值”。
- **冲突**：`subgrid_channel` 的 `SGCbank`/`SGCbed` 假定 2D DEM 是滩地面（无槽）。若在 C0 的烧槽 DEM 上再加 `SGCwidth/bank/bed`，
  会双计河槽（DEM 里已有一条槽）→ **必须另造无烧槽的滩地 DEM**；`supergrid_channel_1d` 同样需要
  2D DEM 是“河床已被 1D 河道替代”的滩地（代码在 `sgc.cpp:527–528` 还说明 ChanMask 存在时会把 SGC bed 设大数防 2D 计）。
  所以 **当前 C0 的 50 m DEM 与独立 channel representation 直接冲突**，不能原样叠用。

## 3. 109 断面分级与参数不确定性（WP13.3）

`data_catalog/plan24_r2/channel_section_parameter_ranges.csv`（109 行 × 62 列）+ `reports/plan24_r2/WP13_SECTION_STAGE_CURVES.csv`
（109 断面 × 32 水位台阶的 A/P/R/K/V 曲线）。**全部 109 断面 `confidence_tier = remote_sensing_width__dem_derived_bed`**
（没有 measured cross-section）。

**不设单一宽度阈值**：用多维标签组合（`width_class` / `tag_narrow_le2` / `tag_wide_ge5` / `tag_oblique_ge60` /
`tag_bend_top10` / `tag_offset_ge30` / `tag_confluence`）：

| 量 | 中位 | P10–P90 | 最值 |
|---|---:|---:|---:|
| `W / dx`（W_m_band/50） | 2.95 | — | 1.25–4.55 |
| 断面-河道夹角（°） | 33.1 | — | 0–89.8；21 个 ≥60° |
| 曲率（deg/km） | 36.6 | — | 0.4–200.2；`bend_radius_m` 最小 292 m；11 个 top10% 弯道 |
| 中心线偏移 C0（m） | 15.0 | — | 1.2–73.8；`tag_offset_ge30`=24 个 |
| 宽度来源差 W_hi/W_lo | 1.55 | — | 1.15–5.25（跨 GRWL/band/empirical 三来源） |
| bankfull 高程 C0 vs C2a 差 (m) | 0.0 | — | ≤0.76（多数 0：C0 与 C2a 同床） |

- `width_class`：1 格 4、2 格 20、3 格 43、4 格 32、5+ 格 9（k=32 无效 1）。`tag_narrow_le2`=24，`tag_wide_ge5`=9，
  `tag_oblique_ge60`=21，`tag_bend_top10`=11，`tag_confluence`=1（k=89，upa 4313→6076 km²，+34.9%）。
- A/P/R/K/V(η)：`WP13_SECTION_STAGE_CURVES.csv` 每断面 32 个相对水位台阶；主表在 bankfull 的
  `P_bf_m`, `R_bf_m`, `K_bf_50m`。
- **来源与置信区间**（不造假数）：宽度 = GRWL 点中值（`W_grwl_m`）/ 断面带宽（`W_m_band`）/ 经验式（`W_emp_m`）
  三源给 `W_lo_m..W_hi_m`；河床/岸顶 = DEM 派生（C0 vs C2a 差给不确定度）；
  **n：无实测，`n_channel_c0=0.03`（C0 标定参数 `n_c`，固定未调）；`n_confidence=UNKNOWN`**，
  `n_prior_lo/hi=0.03/0.10` 只是 WP06 的 floodplain/effective 区间，其 `n_prior.csv` 的 water 行明说“主槽掩膜内不得使用”。
- **5 个局部原型**（`prototype_id`）：
  P1_narrow_1cell (k=33, W=77.5, 1 格, 夹角 52.8°),
  P2_2cell (k=4, W=110, 2 格), P3_wide_5cell (k=9, W=205, 5 格),
  P4_bend_R292m (k=59, 曲率 200 deg/km, R=292 m, 3 格),
  P5_confluence (k=89, 4 格, upa 跳变 +34.9%)。

## 4. 证据等级

- `OBSERVED`：§1–§2 全部（源码文件行号、计数表 `WP13_SOURCE_CAPABILITY_MATRIX.csv`）、§3 的断面量（WP08 + reach 几何重算）。
- `REPRODUCED`：`P24R2_WP13_channel_audit.json`、`P24R2_WP13_section_ranges.json` 的 sha256（脚本可重跑）。
- `DIAGNOSTIC`：§5 的 84 个 50 m 局部原型算例（合成/理想化，非实测断面、非全流域）。
- `UNKNOWN`：真实断面几何、真实河床、真实河道 n；GPU ACC 若启用 SGC 会怎样（未改）。

完整数值、逐 run 表在 `reports/plan24_r2/WP13_LOCAL_ARCH_RESULTS.csv`（84 行）与 `WP13_STATIC_SECTION_METRICS.csv`（80 行），
比较结论见 `reports/plan24_r2/WP13_ARCHITECTURE_COMPARISON.md`。
