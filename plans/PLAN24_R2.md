# PLAN24-R2 执行协议（项目内冻结摘要）

- 来源：用户提供的 `PLAN24-R2：河槽拓扑水动力验证与土地覆盖驱动的糙率重构.md`（位于仓库根，未入库）。本文件只摘录执行约束；逐 WP 证据见 `reports/plan24_r2/`，状态见 `reports/plan24_r2/STATUS.md`，决策见 `P24R2_DECISION_LOG.md`。
- 阶段：A MERGE-01（PR #1 已人工合并，merge commit `a61a244`）→ B P24R2-00/01/02 → C P24R2-03/04/05（河槽几何）→ D P24R2-06/07/08/09/10（土地覆盖糙率）→ E P24R2-11/12（总结与可选 E1 影子）。按序执行；硬门禁未过则停止依赖 WP，只提交失败原因、日志和最小修复建议。

## 不变量
- 预注册门限不改：`E_mass ≤ 1e-3`；`NSE_rise ≥ 0.70`；`RMSE_rise ≤ 0.30 m`；`|峰时差| ≤ 3 h`；NaN=0；负水深=0。
- `allow_e1_execution=false`；S11 保持 FAIL；S12 保持 LOCKED；E1 只做影子诊断；不以 E1 GF-3 CSI 调参。
- 不移动测站、不改观测口径；所有 HOO 候选并列报告；宁明河曲断面用局部法向通量 `Q_n`。
- 不覆盖正式 DEM/糙率/边界/E2 基线与历史运行目录；候选写入独立版本化目录；不直接修改 `master`，不自动合并 PR。
- 原始 DEM/GF-3/SWOT/CLCD/Esri 大文件与凭据不入公开仓库。

## 冻结基线（`manifests/plan24_r2/P24R2_BASELINE_LOCK.json`）
- C0：`runs/E2/50m-s11best-imerg`（1075×1485 @ 50 m，EPSG:32648，240 h；n_c=0.03、k_c=1.0、k_f=0.8、dscale=0.75；IMERG net_scs）。
- 生产求解器 `models/lisflood-fp-8.3/build/lisflood`（SHA-256 `e076598c…`）保持冻结；修复二进制 `models/build-plan24r2-acc-AB/lisflood`（补丁 0001+0002）只用于稳健性矩阵。

## 实验编号与单因素门禁（`P24R2_experiment_registry.json`）
| run_id | WP | 唯一变化文件 | 二进制 |
|---|---|---|---|
| `P24R2-C0-E2-BASE` | 02 | 无（C0 原样） | prod |
| `P24R2-C2-E2-GEOM` | 04 | `dem.asc` | prod |
| `P24R2-R0-E2-BASE` | 10 | 无（冻结几何 + 基准糙率） | prod |
| `P24R2-R1-E2-CLCD` | 10 | `manning.asc` | prod |
| `P24R2-R2-E2-ESRI` | 10 | `manning.asc` | prod |
| `P24R2-R3-E2-FUSION` | 10 | `manning.asc`（条件生成） | prod |
| 同名加 `-FIXAB` | 02/04/10 | 同上 | fixAB（数值稳健性，不是物理因子） |

C3 与 C2 共用同一走廊栅格（仅事件不同），E2 不重复运行；E1 影子在 P24R2-12。

## 运行规则
- 每次运行前读取 `nvidia-smi` 记录设备状态；项目使用 GPU 2、GPU 3，可同时使用这两张卡并行运行任务；不使用 GPU 0/1；不终止他人进程；输出目录唯一；失败运行保留现场。
- 运行前比对除因子文件外全部求解器输入 SHA-256，不一致即拒绝启动；运行后检查退出码、NaN/Inf/负水深、质量账本。

## 每个 WP 的交付格式（10 项）
状态 / 实际命令与退出码 / 代码与配置变更 / 正式文件未改证明 / 输入输出 SHA-256 / 测试 / 量化结果 / 证据等级（OBSERVED、REPRODUCED、DIAGNOSTIC、INFERRED、UNKNOWN）/ 未解决问题 / 下一步允许性。

## 提交粒度
按 WP 提交（数值修复补丁与地理/物理参数改动分开提交）；只提交代码、配置、轻量 manifest 与报告；运行输出留在 `runs/plan24_r2/`（`.gitignore` 只放行 manifest/eval/最小算例输入与 res.mass）。
