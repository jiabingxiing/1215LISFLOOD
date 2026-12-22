# WP16-A：仓库、工作区与历史资产只读审计

- 状态：`PASS`（只读审计完成，等人工审阅）
- 执行：`.venv/bin/python scripts/plan24_r2/24r2_wp16_observation_audit.py`（rc=0；只读，无求解器、无 GPU）
- 证据：`reports/plan24_r2/WP16_GIT_STATE.json`、`reports/plan24_r2/WP16_ASSET_INVENTORY.csv`
- 数据：`manifests/plan24_r2/wp16_manifest.json` 的 `inputs` / `outputs` SHA-256
- 结论：`READONLY_AUDIT_COMPLETE`；`SOURCE_NOT_MOUNTED` **未触发**（历史资料可访问）

## 1. Git 状态（2026-12-21 实测，采样时点见 WP16_GIT_STATE.json）

| 项 | 值 |
|---|---|
| 当前分支 | `plan24-r2` |
| HEAD | `bfc4435537a9442bf0367732ae083a2bb51fff00`（bfc4435） |
| origin/plan24-r2 | `bfc4435537a9442bf0367732ae083a2bb51fff00` |
| master / origin/master | `a61a24481f05c34ae127a74b35a90b5cf007b054` |
| merge-base master HEAD | `a61a24481f05c34ae127a74b35a90b5cf007b054`（=master → master 是 HEAD 的祖先，fast-forward 关系） |
| master..HEAD 提交数 | 36 |
| master..HEAD 文件变更 | 1072 个文件，+505154 行 |
| `a8fa475` 是否为 HEAD 祖先 | **是**（`git merge-base --is-ancestor a8fa475 HEAD` rc=0；log 第 2 条） |
| `git ls-remote --heads origin plan24-r2 master` | master=a61a244…，plan24-r2=bfc4435…（与本地一致） |
| HEAD 提交时间/主题 | 2026-12-21 18:07:28 +0800；`PLAN24 R2 WP10–WP15: 第1批只读审计 + 第2批 WP12/WP13/WP14 交付（全部 DIAGNOSTIC_ONLY，门禁未变）` |
| 已跟踪文件数 | 2405 |

`git status --short`（本轮脚本运行后采样，共 4 行；无 tracked 修改）：

```
?? .workbuddy/
?? PLAN24_R2_INTEGRATED_WP16_WP24_agent_plan.md
?? PLAN24_R2_WP10_WP16_next_algorithm_tasks.md
?? scripts/plan24_r2/24r2_wp16_observation_audit.py
```

- 前 3 项为会话输入/既有文件（未跟踪，未改动）；第 4 项为 WP16 新增的只读审计脚本（本轮新增）。
- **无 tracked 文件被修改**；`git status --porcelain` 的 modified_tracked 列表为空。
- `git log --oneline --decorate -15`（全量见 WP16_GIT_STATE.json）前两条：
  `bfc4435 (HEAD -> plan24-r2, origin/plan24-r2) …` / `a8fa475 PLAN24 R2 WP06+: WP05R/WP06/WP07/WP08/WP09 五个工作包交付（WP06 门禁未通过）`。

### 与用户提供记录的差异（如实记录，不改写记录）

- 用户记录称“`plan24-r2` 近期提交 `a8fa475` 已推送；WP10–WP15 的后续工作区材料曾报告为未提交”。**实测**：HEAD 是 `bfc4435`（晚于 `a8fa475`，一次提交，262 个文件），`origin/plan24-r2` 与 HEAD 相同，工作区无 tracked 修改；`a8fa475` 只是 HEAD 的祖先。→ 用户记录的 a8fa475 不是最新 HEAD，以本审计实测为准。
- 原 `reports/plan24_r2/STATUS.md` 尾部仍写“未提交”，但 `bfc4435` 的 commit 内容已包含第 1 批 WP10/WP11/WP15 与第 2 批 WP12/WP13/WP14 的全部产物（262 文件）。→ 状态按实测：已提交；旧 STATUS 文字属于第 2 批执行时点，未改。
- 其余门禁状态按实测与用户记录一致：S11 = FAIL、S12 = LOCKED、`allow_e1_execution=false`、E1 仅影子、WP06 = GATE_NOT_PASSED。

## 2. WP10–WP15 产物提交状态

- 第 1 批（WP10/WP11/WP15）与第 2 批（WP12/WP13/WP14）均包含在 `bfc4435` 的 262 个文件内（`reports/plan24_r2/`、`config/experiments/plan24_r2/`、`manifests/plan24_r2/`、`runs/plan24_r2/P24R2-WP12-*` 元数据、`tests/plan24_r2/`）。
- 工作区没有未提交的 WP10–WP15 文件；`.gitignore` 覆盖的 run 输出（res-*.wd 等）不属于提交范围（与既有约定一致）。
- `PLAN24_R2_WP10_WP16_next_algorithm_tasks.md` 是本轮之前的用户输入计划，未跟踪（未入库）；`PLAN24_R2_INTEGRATED_WP16_WP24_agent_plan.md` 是本轮计划，未跟踪（未入库）。二者为历史来源，未覆盖、未删除。
- 本轮不提交、不推送、不建 PR。

## 3. `1215LISFLOOD` 与历史 `2d_hydro_project` 的关系 / 可访问性

| 项 | 1215LISFLOOD | 历史 2d_hydro_project |
|---|---|---|
| 路径 | `/data/xiongjiabing/Projects/1215LISFLOOD` | `/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/2d_hydro_project`（git 顶层为上一级：`.../1023 久隆 贵港 宁明 二维水动力模拟`） |
| 仓库 | 独立 git 仓库（origin: github.com/jiabingxiing/1215LISFLOOD.git） | 独立 git 仓库（origin: github.com/jiabingxiing/guangxi-2d-flood-simulation.git；分支 main，HEAD 6cd1f93） |
| 关系 | — | **不是** 1215LISFLOOD 的子模块/worktree；无 `.gitmodules`；两仓对象互不共用；仅文件系统同属 `/data/xiongjiabing/Projects` |
| 状态 | 干净（3 个未跟踪输入文件，见上） | 有 150 条未提交修改（用户既有工作区改动，**本轮不动**，不 reset/stash/checkout） |
| 体量 | — | 52 GB，116,141 个文件 |

**可访问性（全部可见，`SOURCE_NOT_MOUNTED` 未触发）**：
- `configs/gauges/guigang_stations.yaml`（贵港站配置，含 80701600 两条观测）✓；`configs/cases/guigang.yaml` ✓
- `data/catalog/gauge_validation/station_spatial_audit.json` ✓（站点—边界空间审计）
- `data/catalog/guigang_s1_validation.json`、`s1_compare.json`、`s1_water_masks.json` ✓
- `data/processed/s1_water/guigang_20240912T104222_water20m.tif`、`guigang_20240905T105022_water20m.tif`（13 个 s1_water 文件）✓
- `data/S1_gxhydro/sentinel1/guigang/*.SAFE.zip` 2 景（09-05、09-12，各约 1.7 GB）✓
- `outputs/guigang/2024-09-yagi/` 30 个情景目录；`scen_yagi_q11500_100m_dt2p5_choff_realdem` 的 `meta.json`/`run.par`/`bci.bci`/`yujiang.bdy`/`run_manifest.json`/`verify.json` ✓
- `diagnostics/guigang/`（7 文件，含 root_cause_report.md、baseline_snapshot.json）✓；`data/catalog/`（106 文件）✓
- 许可：2d_hydro_project 数据许可未知 → **不复制到公共 Git**（只读引用+哈希登记）。

## 4. 哈希与来源清单

- `WP16_ASSET_INVENTORY.csv`：41 条，逐条 `asset_id / category / repo / path / exists / size_bytes / sha256 / source / note`。
- 关键正式输入（未改，空值即未取到）：`runs/plan24_r2/P24R2-C0-E2-BASE/` 的 `dem.asc` 38910793…、`manning.asc` 0a95625a…、`model.bdy` a7eaa657…、`model.bci` d19c8f37…、`start.wd` 74543e4d…、`net_rain.rain` 6e20d61d…、`eval_official.json` 0f8bb7bd…、`manifest.json` 2a948a06…（与 `P24R2_BASELINE_LOCK.json` 冻结一致）。
- 历史 SAFE 大文件：`gg_safe_0912` 与 `gg_safe_0905` 均完整 sha256（源在 2d_hydro_project/data/S1_gxhydro/sentinel1/guigang）。
- `assets_exists_true = 41 / 41`；`assets_missing = 0`。没有依赖猜测补齐的条目。

## 5. 本轮约束遵守

- 未运行水动力模型、未用 GPU；未改 C0/R0、CUDA、E2 历史结果、正式输入哈希或门禁；未提交、未推送。
- 未把 2d_hydro_project 数据复制进公共 Git。
- 本轮新增仅：1 个脚本 + 本报告及 WP16-B/C/E/F 报告/表（`reports/plan24_r2/WP16_*`、`config/experiments/plan24_r2/observation_role_ledger.yaml`、`manifests/plan24_r2/wp16_manifest.json`）。
