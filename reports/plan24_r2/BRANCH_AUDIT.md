# PLAN24-R2 WP00 分支审查报告（BRANCH_AUDIT）

- **计划：** `PLAN24_R2_next_algorithm_roadmap.md` v1.0（2026-12-20）
- **执行：** Agent（远程 GPU 服务器），工作目录 `/data/xiongjiabing/Projects/1215LISFLOOD`
- **执行时间：** 2026-12-20 15:58–2026-12-20 16:10 (+08:00)
- **审查对象：** `master` vs `plan24-r2` 完整差异
- **裁定结论（一句话）：** **不直接整体合并 `plan24-r2` → `master`。** A 类工程资产（36 文件，0.50 MB）满足独立整理为 `P24R2-ENG` PR 的条件；B 类（manifests/reports，31.35 MB）待新一轮实验矩阵冻结后单独 PR；C 类（派生栅格/run 元数据，57.17 MB，含 CLCD/Esri 派生产品、许可 UNKNOWN）**不推公开 GitHub**；D 类（原始数据/凭据）**未发现**。

---

## 1. 分支关系（本地 git 实证）

| 项 | 值 |
|---|---|
| merge-base(master, plan24-r2) | `a61a24481f05c34ae127a74b35a90b5cf007b054`（= master HEAD = PR #1 合并提交） |
| rev-list --left-right --count master...plan24-r2 | **0 ⟵ 22**（master 无独有提交；分支可 fast-forward） |
| plan24-r2 HEAD | `6263759`（与 `origin/plan24-r2` 一致） |
| master | `a61a244`（= `origin/master`） |
| 工作区状态 | plan24-r2 干净（跟踪文件无修改）；未跟踪：本 WP 产物、`C2a_dem_50m_E2.asc`/`C2_R1frozen_dem_50m_E2.asc`（各 11 MB，未跟踪、未被 .gitignore 覆盖——后经负责人指示随分支入库）、`data/derived/plan24_r2/landcover/`（4.5 MB，同上） |

`https://github.com/jiabingxiing/1215LISFLOOD/pull/new/plan24-r2` 仅为 PR 创建入口。本审查基于本地完整 diff，不依赖该 URL。

## 2. 完整差异规模

- `git diff --stat master...plan24-r2`：**624 files changed, 443507 insertions(+), 0 deletions(-)**
- 构成：623 个新增（A）+ 1 个修改（M，`.gitignore`）
- 逐文件清单：`reports/plan24_r2/wp00/diff_name_status.txt`（624 行）、`wp00/diff_stat.txt`
- 跟踪变更文件总体积（工作树实测）：**89.02 MB**；单文件最大 9.58 MB（`data/derived/plan24_r2/roughness/*.asc` ×4）

## 3. 四类资产分类（按目录与体积；逐文件清单见 `wp00/class_{A,B,C,D}_files.txt`）

| 类 | 定义 | 文件数 | 体积 | 明细 |
|---|---|---|---|---|
| **A** 通用代码/测试/工具 | `src/lfp/plan24_r2/`（7）、`tests/plan24_r2/`（10）、`scripts/plan24_r2/`（14）+ `scripts/merge_audit/`、`models/patches/plan24_r2/`（2 个 CUDA 数值修复补丁）、`.gitignore` | 36 | 0.50 MB | 无实验结论依赖；ACC 修复补丁（0001 dt_field 零初始化、0002 逐面唯一 dry-check limiter）已被 5 个二进制构建与 sanitizer 验证 |
| **B** 实验配置/manifests/报告 | `manifests/plan24_r2/`（19）、`reports/plan24_r2/`（92）、`reports/merge_audit/`、`plans/PLAN24_R2.md` | 112 | 31.35 MB | 含基线锁、实验登记、决策日志、STATUS；>1 MB 的 6 个 CSV 为站点时序/断面通量原始输出摘录 |
| **C** 派生栅格与 run 元数据 | `data/derived/plan24_r2/`（15：几何候选 tif ×3、面积分数、粗糙度 ASC ×4、reach gpkg）、`runs/plan24_r2/`（439，全部为 manifest/eval/scan 轻量元数据，2.12 MB）、`figures/plan24_r2/`（22 PNG，7.5 MB） | 476 | 57.17 MB | **其中 R1/R2/R3_n.asc、clcd_fraction、crosswalk 等为 CLCD/Esri 派生产品 → 许可 UNKNOWN，不得对外再分发** |
| **D** 原始数据/许可受限/凭据/个人路径 | **0 个文件** | 0 | 0 | 原始 DEM/GF-3/SWOT/CLCD/Esri 均未入库（位于 `data/processed/`、`/data/xiongjiabing/Datasets/`，被 .gitignore 覆盖） |

`.gitignore` 修改（M）内容合规：新增 p24r2 隔离源码副本/构建目录忽略、`runs/plan24_r2/**` 只保留轻量元数据白名单、DRYWET 最小算例输入/output 白名单。**未发现误忽略导致测试缺件；未发现应忽略而被加入的大文件。**

## 4. 关键差异文件逐一说明（WP00 操作 4 要求）

- `manifests/plan24_r2/P24R2_BASELINE_LOCK.json`（44 KB）：分支/门禁/求解器/环境/28 个正式输入哈希 + r2 二进制与补丁哈希 + landcover 候选路径。**哈希全部本地重建核验通过（见 §6）。**
- `manifests/plan24_r2/geometry_freeze.json`：P24R2-05 几何裁定 = **保留 C0，拒绝 C2/C2a**；冻结 C0 `dem.asc` SHA `389107…`（本地重算 MATCH）。
- `manifests/plan24_r2/P24R2_experiment_registry.json`：预注册 run 矩阵（C0/C2/C2a/C3、R0/R1/R2/R3、FIXAB）与单因素门禁（除因子文件外求解器输入 SHA 逐位一致）。
- `models/patches/plan24_r2/000{1,2}-*.patch`：CUDA ACC 数值修复，入库且哈希锁定；源码副本按 .gitignore 不入库（可由补丁复现）。
- `src/lfp/plan24_r2/*.py`（7 模块）+ `scripts/plan24_r2/24r2_00..12`（14 脚本）+ `tests/plan24_r2/`（10 文件/83 测试）：通用管线、场景、比较、HOO 提取、河段工具；测试设计为"大文件缺失即跳过、不伪称通过"。
- `runs/plan24_r2/**`：仅入库 manifest/eval/scan/p24r2_run.json 与 DRYWET 最小算例；栅格/日志不入库。

## 5. 测试复测（WP00 操作 7）

| 项 | 结果 |
|---|---|
| 命令 | `.venv/bin/python -m pytest tests/ -q` |
| **全量** | **215 passed**，16.64 s，exit 0（`wp00/test_log_full.txt`） |
| 其中 plan24_r2 子集 | **83 passed**（10 文件），4.15 s（`wp00/test_log_plan24_r2.txt`） |
| 既有（master 已含） | 132 passed |
| commit SHA | plan24-r2 @ `6263759`（测试时工作区含未跟踪 wp00 产物，不影响测试） |
| 软件 | Python 3.12.3（uv 管理虚拟环境，无 pip）、pytest 9.2.0、numpy 2.5.5、scipy 1.18.1、pandas 3.1.2、rasterio 1.5.2、geopandas 1.2.1、numba 0.68.1 |
| CUDA | CUDA 12.0（nvcc Build cuda_12.0.r12.0）；GPU：4× RTX PRO 5000 72GB（GPU 0/1 占用 100%，GPU 2/3 空闲——测试阶段未用 GPU） |
| 与负责人汇报的差异 | 汇报"144 项测试"对应 P24R2-00 时点（132+12）；分支最终状态为 215/83（STATUS.md 记录一致）。以本次本地复测 215 passed 为准。 |

**干净环境复现条件（如实记录）：** A+B 类文件即可让代码级测试通过；依赖 C 类大文件（粗糙度 ASC、几何 tif、面积分数 tif）的断言在缺失时**跳过而非失败**（测试文件头注明设计意图）。因此"83 passed"的完整复现需要本地保留 C 类派生数据；仅推 A/B 到 GitHub 时，CI 表现为 passed+skipped，**不得宣称等价于本地全量 83 项断言**。另注意 `test_landcover_inventory.py` 硬编码外部数据集路径 `/data/xiongjiabing/Datasets/...`（缺失即跳过），`test_geometry_audit.py` 依赖 `data/derived/plan24_r1/topology/corridor_topology_v1_12p5m.tif`（**master 已跟踪**，合并后可用）。

## 6. 哈希与正式门禁核验（WP00 操作 6、8）

### 6.1 哈希重建（全部本地 sha256sum 重算）

| 清单 | 项数 | 结果 |
|---|---|---|
| `P24R2_BASELINE_LOCK.json` → `formal_inputs_vs_r1_freeze.files`（28 个正式输入：PLAN/config/runs/E2 冻结目录等） | 42 条记录（含子键） | **42/42 MATCH，0 missing** |
| `r2_inputs`（4 个 p24r2 求解器二进制 + 2 个补丁） | 6 | **6/6 MATCH** |
| `solver.production` / `solver.cpu` | 2 | **MATCH** |
| `geometry_freeze.frozen_geometry.dem`（C0 `runs/E2/50m-s11best-imerg/dem.asc`） | 1 | **MATCH**（`38910793…`） |
| 明细 | — | `wp00/hash_recheck.json` |

### 6.2 正式门禁状态（未变）

- **S11：FAIL（未变）。** `reports/plan22/P22_10_S11_gate.json`：E_mass 0.002465 > 1e-3；RMSE_rise 县城 1.0103 m / 宁明 1.2348 m（门限 0.30 m）；峰时差县城 8.05 h（门限 3 h）；NSE_rise 达标（0.870/0.876）。**门限值 e_mass=1e-3 / nse_rise=0.70 / rmse_rise=0.30 m / peak_lag=3 h 与路线图完全一致，未被修改。**
- **S12：LOCKED（未变）**（`allow_s12=false`）。
- **E1：execution lock 未变**（`allow_e1_execution=false`，P24R2-12 仅影子一致性复核，且如实记录 NOT_RUN_DOMAIN_INCOMPATIBLE；`frozen_after_event: E2`、`absolute_stage_reportable: false` 未变）。
- **事件时间窗未变：** E2 = 2026-07-03 00:00 ~ 07-10 23:00 (+08:00)，240 h + 48 h spin-up（`config/events.yaml`、`P22_10_S11_gate.json` 一致）。
- 全部 11 个 P24R2 run 正式 E_mass 0.00244–0.00262，均 > 1e-3（`P24R2_11_final_adjudication.md`），裁定 `DIAGNOSTIC_ONLY`。

### 6.3 ⚠️ 计划与仓库现状的重大差异（必须人工知悉）

路线图 §0"当前已知状态"称：**"目前尚未看到 C0 vs C2a、R0 vs R1/R2 的完整全尺度 GPU 水动力对照结果"**。仓库实证与此**不一致**：

1. **C0 vs C2（vs C2a）全尺度 E2 对照已完成**（P24R2-04，6 run：C0/C2/C2a × prod/fixAB，GPU 2 串行 rc=0，单因素门禁通过，manifest 齐备）。
2. **几何裁定已完成**（P24R2-05：保留 C0、拒绝 C2/C2a，`geometry_freeze.json` 已冻结）。
3. **R1/R2/R3 漫滩糙率全尺度 E2 对照已完成**（P24R2-10，5 run rc=0；R1 两站微幅改善，R2/R3 峰时提前但宁明 RMSE 恶化；站点权衡 → 暂不替代 R0）。
4. P24R2-11 阶段总结裁定：11 WP 全 PASS，S11 FAIL/S12 LOCKED 不变。

**含义：** 时间线上，P24R2-04/05/10（今日上午完成）先于本路线图（今日 15:57 写入）；其中"P24R2-10 糙率对照先于几何阶段最终冻结之外的裁定"这一点在新路线图框架下属于**既有顺序偏差**（路线图要求几何裁定前不得启动 R1/R2），系路线图起草前发生，非本次执行所致。本 Agent 未重跑、未覆盖任何既有裁定。对路线图后续 WP 的影响：

- WP05（C0 vs C2a）的"运行"环节已有合格先例，本轮应先按 WP01 契约核验既有 run 是否满足"同一 binary/forcing/采样"要求，再决定是否需要新 run（待 WP01–WP04 完成后裁定）；
- WP07（R0/R1/R2）结论已有 DIAGNOSTIC 级先例，新路线图下其有效性与 WP06（二维等效性验证）挂钩，P24R2-08 微基准（PAR=rms/SER=harmonic）仅为部分覆盖。

## 7. 安全与合规扫描（WP00 操作 9）

| 扫描 | 结果 |
|---|---|
| `git diff --check master...plan24-r2` | 仅 2 个 patch 文件内部尾随空格/缩进警告（补丁引用 LISFLOOD-FP 源码原格式，非代码风格问题；不阻塞） |
| 凭据扫描（624 文件，password/secret/api_key/token/私钥/AKIA/ghp 模式） | 4 文件命中均为良性（字段名 `nan_tokens_in_log`、审计报告自述"无凭据"、扫描正则定义本身）；**未发现真实凭据** |
| 路径扫描（/home//Users/C:\Users） | 仅 `P24R2_BASELINE_LOCK.json` 内 GPU 进程快照元数据含 `/home/ubuntu/miniforge3/...`（低风险个人路径记录，不影响可复现性；建议后续版本改记相对信息） |
| 依赖审计 | uv 管理环境：63 个分发、无重复、`pip check` 等价物（import + metadata 校验）通过；pyproject 声明依赖全部可导入；**仓库无 uv.lock/requirements.lock → 依赖版本仅由 manifest 文字记录，建议后续补充锁文件**（非阻塞） |
| 体积审计 | 单文件 ≤9.58 MB；无 >100 MB 文件；无 LFS 需求 |
| 数据许可 | CLCD：license UNKNOWN（本地无许可文件）；Esri：UNKNOWN（须人工核对 JSW 条款）。**两源派生产品（面积分数、R1/R2/R3 糙率场、crosswalk/混淆表）不得再分发** → 支持 C 类不推公开 GitHub 的裁定 |

## 8. 合并裁定与 PR 拆分建议

### 裁定：不直接整体合并 master

理由：
1. **许可阻塞：** C 类中 CLCD/Esri 派生产品许可 UNKNOWN，推公开 GitHub 构成再分发，违反"派生产品不得对外再分发"（P24R2-11 问题 3）。
2. **科学状态：** 分支承载的 11 个 run 全部 E_mass>1e-3、S11 FAIL——整体合并会被误读为"水动力验证完成"，违反 WP00 禁止事项第 2/3 条。
3. **路线图接力：** 新路线图 WP01–WP05 将重建实验契约并可能产生新 run；现在整体合并会把"未完成新一轮验证的实验方案与候选场"带入 master，违背两条路线分离的总体裁定。

### PR 拆分（P24R2-ENG）

| PR | 内容 | 体积 | 前置条件 |
|---|---|---|---|
| **PR-1（可立即整理）** | A 类 36 文件：`src/lfp/plan24_r2/`、`scripts/{plan24_r2,merge_audit}/`、`tests/plan24_r2/`、`models/patches/plan24_r2/`、`.gitignore` | 0.50 MB | 无（代码/测试/工具独立成立；CI 上部分测试会 skip，属设计行为，须在 PR 描述注明） |
| **PR-2（待矩阵冻结）** | B 类 112 文件：manifests + reports + plans | 31.35 MB | 新路线图 WP01–WP05 完成且实验矩阵冻结后，作为记录型 PR |
| **不推 GitHub** | C 类全部（尤其 4×9.13 MB 糙度 ASC、几何 tif、CLCD/Esri 派生栅格）+ 本地 runs 大文件 | 57.17 MB | 永久（除非 CLCD/Esri 许可澄清允许再分发） |
| **不存在** | D 类 | — | 扫描未发现 |

### 本轮未执行的动作（禁止事项遵守声明）

- 未 push 任何分支；未强推；未创建/合并 PR；未修改 master。
- 未修改 S11 门限/时间窗/质量审计定义；未解锁 S12/E1；未改动 `P24R2_BASELINE_LOCK.json` 及任何正式输入。
- 本 WP 产物仅写入 `reports/plan24_r2/`（新增文件 + git 提交在 plan24-r2 上，不触碰 master）。

## 9. 产物清单

- `reports/plan24_r2/BRANCH_AUDIT.md`（本文件）
- `reports/plan24_r2/MERGE_SCOPE.yaml`
- `reports/plan24_r2/wp00/diff_name_status.txt`、`wp00/diff_stat.txt`
- `reports/plan24_r2/wp00/class_A_files.txt`、`class_B_files.txt`、`class_C_files.txt`（D 为空集）
- `reports/plan24_r2/wp00/hash_recheck.json`
- `reports/plan24_r2/wp00/test_log_full.txt`、`wp00/test_log_plan24_r2.txt`
- `reports/plan24_r2/wp00/env_snapshot.txt`（GPU/软件环境）
