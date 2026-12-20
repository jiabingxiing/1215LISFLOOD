# WP01：C0/C2a 实验契约和基线复现

## 0. 交付格式

1. **状态：** `PASS`
2. **实际执行命令与退出码：** `.venv/bin/python scripts/plan24_r2/24r2_wp01_contract.py`；重复性 run `P24R2-WP01-REP6H` rc=0
3. **代码与配置：** 新增本脚本与契约文件；未修改任何求解器输入、评分脚本、观测算子或门限。
4. **正式文件未改证明：** 本 WP 只读既有 run 目录与 manifest；新写入仅 `runs/plan24_r2/P24R2-WP01-REP6H`（新目录）与报告/manifest。
5. **输入/输出哈希：** `manifests/plan24_r2/C0_C2a_EXPERIMENT_CONTRACT.json`；`reports/plan24_r2/C0_C2a_INPUT_DIFF.csv`。
6. **测试：** 契约检查即本 WP 通过标准；套件回归见各 WP 汇总。
7. **量化结果：** 单因素门禁 True；非几何差异文件 0 个；run.par 参数一致 True；生产二进制一致 True（C0/C2a/基线锁）；FIXAB 二进制与锁一致 True；HOO 算子与 R1 冻结一致 True；6h 重复性逐位一致 True；全事件重复性引用 P24R2-02（1443/1443 快照逐位）。
8. **证据等级：** `REPRODUCED`（哈希/逐位比较）；`OBSERVED`（本次 6h 运行）；C2a_bed_50m_e2.tif 谱系 `UNKNOWN`（预备版，未入库未引用）。
9. **未解决问题：** 真实测验断面 UNKNOWN（HOO 并列）；绝对水位不可报（datum.yaml）；这些在 WP04 处理，不阻塞契约。
10. **下一步允许性：** 契约闭合，允许进入 WP02（ACC 适用性诊断）。C0 vs C2a 全尺度对照按路线图须待 WP01–WP03 通过且 WP04 强迫输入冻结后启动；既有 P24R2-04 六个 run 已满足同一契约（本文件已登记其 manifest 证据），WP05 启动裁定见 WP04 后汇总。

## 1. 输入 manifest 逐项 diff

| 求解器输入 | C0 SHA | C2a SHA | 差异 | 声明因子 | manifest↔磁盘 |
|---|---|---|---|---|---|
| dem.asc | `38910793c9fd…` | `7c8172543842…` | True | True | True |
| manning.asc | `0a95625adeb8…` | `0a95625adeb8…` | False | False | True |
| start.wd | `74543e4d8ab3…` | `74543e4d8ab3…` | False | False | True |
| model.bci | `d19c8f37254e…` | `d19c8f37254e…` | False | False | True |
| model.bdy | `a7eaa657f7e4…` | `a7eaa657f7e4…` | False | False | True |
| net_rain.rain | `6e20d61d1a6f…` | `6e20d61d1a6f…` | False | False | True |
| run.par | `b896fd2ca027…` | `b896fd2ca027…` | False | False | True |
| stage.stage | `6208e7642fcf…` | `6208e7642fcf…` | False | False | True |

全部行（含 eval 辅助文件）见 `C0_C2a_INPUT_DIFF.csv`。

## 2. 运行配置与采样（C0 ↔ C2a 一致性）

- run.par 参数字典一致 = **True**（sim_time=864000 s，initial_tstep=1.8，CFL=0.7，saveint=1800 s，massint=60 s，output_precision=3）。
- 生产二进制 SHA `e076598c5120c963…` 在 C0/C2a/C2a-FIXAB/基线锁四处一致 = **True**。
- 快照时间规则：每 1800 s 一帧（res-0000…res-0240）；stage 60 s；mass 60 s；评价对齐 stage.stage 序列。
- GPU 策略：运行前 nvidia-smi 实时探测空闲设备（既有 run 记录 CUDA_VISIBLE_DEVICES=2；watchdog 7200 s）。

## 3. 评分与观测算子（契约锁定）

- `scripts/12_evaluate.py` SHA `23191f937000152b…`；`src/lfp/plan24_r2/hoo_extract.py` SHA `13ffe38f2f8f3ab0…`。
- HOO 算子文件/序列 5 项与 P24-R1 冻结哈希一致 = **True**（逐项见契约 JSON）。

## 4. C2a 派生谱系

| 文件 | 状态 | manifest 哈希 | 在盘哈希一致 | 角色 |
|---|---|---|---|---|
| `data/derived/plan24_r2/geometry/C2a_dem_50m_E2.asc` | 在盘 | `7c8172543842…` | True | C2a 求解器输入 dem.asc 的派生源（入库派生文件） |
| `data/derived/plan24_r2/geometry/C2a_builder_50m_E2.tif` | 在盘 | `5b4365e8614b…` | True | C2a 构建器 50 m 输出（GeoTIFF） |
| `data/derived/plan24_r1/topology/corridor_topology_v1_12p5m.tif` | 在盘 | `ec801b2460af…` | True | R1 冻结 12.5 m 走廊（C2a 上游） |
| `data/derived/plan24_r1/topology/channel_burn_candidate_12p5m.tif` | 在盘 | `abd63ce88462…` | True | R1 冻结 12.5 m 候选床面（C2a 上游） |
| `data/processed/plan24_r2/geometry/C2a_bed_50m_e2.tif` | 在盘 | — | — | 路线图点名的 C2a 河床文件：本地存在（2026-12-19 21:13 预备版），未入库、无 manifest 哈希、数值量化/仿射与正式 C2a_builder_50m_E2.tif 不同，未被任何 run 引用 → 谱系 UNKNOWN，不作为 C2a 正式派生文件（正式谱系 = C2a_builder_50m_E2.tif + C2a_dem_50m_E2.asc） |

**C2a_bed_50m_e2.tif 裁定：** 该文件（3.1 MB，2026-12-19 21:13）早于 P24R2-03 正式派生链，数值量化与仿射参数和正式`C2a_builder_50m_E2.tif` 不同，未入库、无 manifest 哈希、未被任何 run 引用 → 标记谱系 UNKNOWN，保留本地不作正式派生文件；C2a 正式谱系 = `corridor_topology_v1_12p5m.tif` + `channel_burn_candidate_12p5m.tif`（R1 冻结）→ 冻结构建器 `scripts/09_case.py` → `C2a_builder_50m_E2.tif` / `C2a_dem_50m_E2.asc`（哈希已锁，= run 输入 dem.asc）。

## 5. 短时段重复性（6 h，当前 GPU 环境）

- run：`runs/plan24_r2/P24R2-WP01-REP6H`（GPU 2，rc=0，wall 5.0 s，快照 13）。
- 与历史锚点 `P24R2_01_E2_6H/gpu_prod`（同配方 2026-12-19 23:36 运行）逐位比较：wd max|Δ|=0.000e+00 m、Qx=0.000e+00、Qy=0.000e+00 m²/s，**逐位一致 = True**（13 快照）。

全事件（240 h）重复性沿用 P24R2-02：C0 重跑 1443/1443 快照逐位一致、eval.json 逐字段相等、E_mass=0.002465 与冻结基线一致。

## 6. 浮点误差容限（预登记）

- 同二进制同 GPU：期望逐位一致（float32 确定性；P24R2-02 全事件实证）。
- fixAB vs prod（R02 数值差异）全事件包络：max|Δh| ≈ 0.575 m（geometry_freeze 登记；P24R2-02 §5 实测 0.499 m）。任何候选−C0 的差异须同时小于该包络才可归因于物理因子。
- 6h 窗口内 fixAB 与 prod 逐位一致（P24R2-01）；全事件差异出现在长积分后的干湿薄水膜格。

## 7. 通过标准对照

| 路线图通过标准 | 结果 |
|---|---|
| 所有非几何输入哈希完全一致 | True |
| 运行配置、观测采样和评价脚本完全一致 | True（run.par/二进制/采样）与 True（评分/算子） |
| C0 重算可以复现既有基线指标 | True（P24R2-02 逐位 + 本次 6h） |
