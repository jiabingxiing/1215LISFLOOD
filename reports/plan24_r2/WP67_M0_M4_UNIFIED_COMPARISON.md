# WP67：M0–M4 阻力闭合统一比较与适用域

生成 UTC：2026-12-23T08:59:48+00:00；plan24-r2；HEAD cb27440。

- completion_status: **COMPLETED_VALID**
- hypothesis_status: `NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`（无方法跨 family/holdout 取得普遍通过）
- evidence_role: `SYNTHETIC_REFERENCE`；independent_validation=0

## 统一矩阵（`WP67_UNIFIED_COMPARISON_MATRIX.csv`）

- WP50 152 行（8 方法 × 19 场景）统一按 method × split 汇总；有效参考行 144（8 行 `PARTIAL_WET_Qlow` 参考无效 →
  `COMPLETED_REFERENCE_INVALID`，永不计 PASS）。pass_count 全为 0 的 holdout 说明无泛化。
- `WP67_FAILURE_MODE_CLASSIFICATION.csv`：REFERENCE_INVALID / MODEL_FORM_ERROR_Q / MODEL_FORM_ERROR_H /
  MASS_CLOSURE_UNRESOLVED / MODEL_FORM_ERROR_T50 / MODEL_FORM_ERROR_UNIFORM 逐方法计数。
- `WP67_EXTRAPOLATION_BY_FAMILY.csv`：family × method 的 PASS 透视表（外推测试：角度/坡度/湿润/旋转）。
- `WP67_METHOD_SUMMARY.csv`：方法级 Q 相对误差、h_rmse、mass_closure 中位数。
- `WP67_M2_FIXED_SUPPLEMENT.csv`：WP64 修正 M2 的 8 场景补充（另表，不与旧 M2 混列——旧 M2 = IMPLEMENTATION_DEFECT）。
- 适用域图谱：见 family 透视表（无一个方法在 holdout 全过）。
