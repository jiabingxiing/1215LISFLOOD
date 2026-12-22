# PLAN24_R2 综合计划 WP16–WP24 交付索引（2026-12-21）

- 执行计划：`PLAN24_R2_INTEGRATED_WP16_WP24_agent_plan.md`
- 状态：WP16 第一阶段只读审计完成；WP17–WP24 只读/离线设计交付；**全部 DIAGNOSTIC_ONLY，未提交，等人工审查**
- 门禁：S11 FAIL、S12 LOCKED、allow_e1_execution=false、E1 shadow、WP06 GATE_NOT_PASSED（未变）

## 报告
- WP16-A `WP16A_REPO_WORKSPACE_ASSET_AUDIT.md`
- WP16-B `WP16B_OBSERVATION_ROLE_LEDGER.md`
- WP16-C `WP16C_GUIGANG_STATION_BOUNDARY_QZ_AUDIT.md`
- WP16-E `WP16E_GUIGANG_SAR_METADATA_AUDIT.md`
- WP16-F `WP16F_FIRST_PHASE_ADJUDICATION.md`
- WP17 `WP17_IMERG_SEMANTICS_PROPAGATION_AUDIT.md`
- WP18 `WP18_SAR_OBSERVATION_OPERATOR.md`
- WP19 `WP19_EVENT_SITE_VALIDATION_MATRIX.md`
- WP20 `WP20_REGIONAL_PARAMETER_ONTOLOGY.md`
- WP21 `WP21_CALIBRATION_VALIDATION_SPLIT.md`
- WP22 `WP22_CHANNEL_ARCHITECTURE_LOCAL_PROTOTYPE.md`
- WP23 `WP23_EFFECTIVE_RESISTANCE_HOLDOUT.md`
- WP24 `WP24_E3_BLIND_VALIDATION_PREREGISTRATION.md`

## 数据表 / 配置
- `config/experiments/plan24_r2/observation_role_ledger.yaml`（WP16-B）
- `config/experiments/plan24_r2/wp16_guigang_boundary_experiment_contract.yaml`（WP16-D）
- `config/experiments/plan24_r2/e2_rain_semantics_diagnostic.yaml`（WP17）
- `config/experiments/plan24_r2/regional_parameter_ontology.yaml`（WP20）
- `config/experiments/plan24_r2/calibration_validation_split.yaml`（WP21）
- `config/experiments/plan24_r2/wp22_local_prototype_matrix.yaml` / `wp23_holdout_protocol.yaml` / `wp24_e3_blind_preregistration.yaml`
- CSVs: `WP16_*`（7 个）、`WP17_*`（3 个）、`WP18_SAR_*`（2 个）、`event_site_validation_matrix.csv`、`WP20_*`（3 个）、`WP21_LEAKAGE_DEPENDENCY_REPORT.csv`、`WP22_PROTOTYPE_MATRIX.csv`、`WP23_PATTERN_FAMILY_HOLDOUT_SPLIT.csv`

## manifests
- `manifests/plan24_r2/wp16_manifest.json`（含 WP16A–F）
- `manifests/plan24_r2/wp17_manifest.json`
- `manifests/plan24_r2/wp18_wp19_manifest.json`
- `manifests/plan24_r2/wp20_wp21_manifest.json`
- `manifests/plan24_r2/wp22_wp23_wp24_manifest.json`
- `reports/plan24_r2/WP16_WP24_GATE_INVARIANT.json`（C0 8 输入哈希 = baseline lock；0 tracked modified）
- `reports/plan24_r2/WP16_METRIC_SAFETY_GUARD.json`（G7 → absolute WSE null；sparse two-point → NSE/KGE/peak null）

## scripts / tests
- `scripts/plan24_r2/24r2_wp16_observation_audit.py`
- `scripts/plan24_r2/24r2_wp17_imerg_semantics.py`
- `scripts/plan24_r2/24r2_wp18_wp19_sar_event_matrix.py`
- `scripts/plan24_r2/24r2_wp20_wp21_ontology_split.py`
- `scripts/plan24_r2/24r2_wp16_wp24_manifests.py`
- `tests/plan24_r2/test_wp16_wp24_governance.py`（14 passed）→ `tests/plan24_r2` 全量 **155 passed**
