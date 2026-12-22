# WP16-B：全项目观测角色台账（observation_role_ledger）

- 状态：`PASS`（只读审计完成，等人工审阅）— `READONLY_AUDIT_COMPLETE__WAITING_HUMAN_REVIEW`
- 交付：`config/experiments/plan24_r2/observation_role_ledger.yaml`（主件，35 条 observation 记录）＋ `reports/plan24_r2/WP16_OBSERVATION_ROLE_LEDGER.csv`（CSV 镜像）
- 依赖图：`reports/plan24_r2/WP16_QZ_DEPENDENCY.csv`（19 条边，edge_id E01–E19）
- 执行：`.venv/bin/python scripts/plan24_r2/24r2_wp16_observation_audit.py`（rc=0）
- 必填字段（逐条）：`observation_id, station_id, station_name, region, variable, value, unit, valid_time_utc, valid_time_local, source_type, source_uri, source_file, source_sha256, measurement_method, rating_curve_id, rating_curve_version, uncertainty, roles, used_to_construct_boundary, used_to_select_parameters, used_to_select_scenario, independent_validation, independence_reason`（另附 `valid_time_start_utc`, `valid_time_end_utc`, `evidence_level`, `experiment`, `notes`）

## 1. 规则（冻结）

- 角色按 **变量 × 站点/影像 × 时间窗 × 实验** 记录（不得站点级整体登记）；枚举：
  `FORCING`, `BOUNDARY_CONSTRAINT`, `CALIBRATION_TARGET`, `CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC`,
  `SPATIAL_DIAGNOSTIC`, `INDEPENDENT_VALIDATION`, `BACKGROUND`, `INVALID_OR_EXCLUDED`。
- 一项资料可有多个角色，但必须写明实验条件与依赖关系。
- `INDEPENDENT_VALIDATION` 的前提：未参与该实验的边界构造、参数选择、场景选择和阈值选择；否则降级并解释。
- **本台账中 `independent_validation=true` 的记录数 = 0**（本轮没有任何观测满足独立验证条件）。
- `independent_validation=true` 与 `used_to_select_parameters=true` / `used_to_select_scenario=true` 互斥（测试强制）。

## 2. 台账分布（35 条）

| 角色 | 条数 |
|---|---:|
| FORCING | 9 |
| BACKGROUND | 8 |
| INVALID_OR_EXCLUDED | 6 |
| BOUNDARY_CONSTRAINT | 4 |
| CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC | 3 |
| SPATIAL_DIAGNOSTIC | 3 |
| CALIBRATION_TARGET | 2 |
| INDEPENDENT_VALIDATION | **0** |

## 3. 关键角色裁定（贵港 80701600，双重角色正式接受）

| observation_id | 变量 | 值 | 角色 | 边界构造 | 独立验证 |
|---|---|---:|---|---|---|
| `guigang_80701600_q_20240912_1400` | discharge | 10500.0 m3/s | `BOUNDARY_CONSTRAINT` | **是** | 否（“Q conditions boundary；同事件 Z 是条件性诊断”） |
| `guigang_80701600_z_20240912_1400` | water_level | 43.09 m | `CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC` | 否 | 否 |
| `guigang_80701600_z_20240914_0500` | water_level | 44.00 m（洪峰） | `CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC` | 否 | 否 |
| `guigang_80700200_z_20240912_1930` / `..._q_...` | water_level / discharge | 76.28 m / 11900 m3/s | `FORCING`（上游参考，驱动锚定，域外） | 否 | 否，`exclude_from_validation=true` |

- **80701600 Q → `BOUNDARY_CONSTRAINT`；同站 Z → `CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC`**。这是“边界约束后的条件性诊断”，**不是独立站点验证**。
- `rating_curve_id` / `rating_curve_version` 为 `null`（全库无评级曲线记录，见 WP16-C）→ 若 Q 由 Z 评级曲线推算则必须登记 Q-Z 统计依赖；当前**未建立**该曲线记录。
- `guigang_80700200`（南宁站）在既有配置中角色 `upstream_reference`、`in_model_domain=false`、`boundary_status=requires_routing`、`exclude_from_validation=true` → **只作驱动锚定，验证结果中排除**（已登记 `FORCING`，非独立验证）。
- E2/E1 的站点角色沿用 `config/sites.yaml`：E2 80703500 / 80702200 = `BOUNDARY_CONSTRAINT`，80704100 / 80704000 = `CALIBRATION_TARGET`（E2 用于率定/过程验证，不能当独立验证）；E1 全部为 `CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC`（E1 仅影子诊断）。
- SAR：贵港 S1 09-12 = `SPATIAL_DIAGNOSTIC`，09-05 = `BACKGROUND`；宁明 GF-3 08-06/08-24 = `SPATIAL_DIAGNOSTIC`（日期级、已用于 E1 诊断，**非独立**）；宁明 2024 S1 两景 = `INVALID_OR_EXCLUDED`（非 2026-08 同期）；2026-09 景不存在（登记 `INVALID_OR_EXCLUDED`）。
- 强制不可用站（Q 全缺/恒值）：80703300、80704400、80702800 → `INVALID_OR_EXCLUDED`。

## 4. 依赖关系图（文本，对应 WP16_QZ_DEPENDENCY.csv）

```text
80701600 Q  -> boundary hydrograph/anchor -> LISFLOOD run
LISFLOOD run -> simulated 80701600 Z
80701600 observed Z -> conditional hydrodynamic diagnostic

若 Q 由 Z 评级曲线推算（UNESTABLISHED，无曲线记录）:
observed Z -> rating curve -> reported Q -> boundary
observed Z ---------------------> conditional diagnostic

S1 SAFE -> water mask + valid footprint -> spatial metrics
若 S1 参与参数/场景选择 -> calibration/spatial diagnostic，不是独立验证
```

- E01–E06：贵港 Q/Z 的边界约束→模拟→条件性诊断链；E05/E06 用 **`HYPOTHESIS_NOT_ESTABLISHED`** 标注“评级曲线推算”这条路径（仓库内未找到任何评级曲线记录，见 WP16-C §4）。
- E07：80700200 仅驱动锚定（不是模型边界）；E11–E16：E2/E1 站点与 GF-3 角色；E17–E19：强迫链（E2 IMERG→C0 net_rain 已受 WP17 影响；Guigang/Jiulong 是 ERA5，非遗漏）。
- 规则：SAR 若曾用于选参数/情景/最优 run → 必须降级 `SPATIAL_DIAGNOSTIC`/`CALIBRATION_TARGET`，不能称独立空间验证。本轮台账无任何 `INDEPENDENT_VALIDATION` 记录。

## 5. 未解决 / 限制

- `measurement_method` 贵港 80701600 两条 = `UNKNOWN_PENDING_AUDIT`；`uncertainty = null`（无公开误差/置信度）。
- 贵港站坐标存在 3411.282 m 冲突（`gauge_yaml` 109.6/23.11 vs 官方快照 109.61667/23.08333），已按官方快照为坐标（见 WP16-C）；`cross_section_status = not_measured`。
- 台账是只读证据，不是新观测；无新增采样。
