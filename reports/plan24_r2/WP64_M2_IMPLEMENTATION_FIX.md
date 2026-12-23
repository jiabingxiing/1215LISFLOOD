# WP64：M2 张量闭合的实现修复与验证

生成 UTC：2026-12-23T08:58:32+00:00；plan24-r2；HEAD cb27440。

- completion_status: **COMPLETED_VALID**
- hypothesis_status: `NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`（修正后仍需更大范围验证）
- evidence_role: `SYNTHETIC_REFERENCE`；independent_validation=0

## 1. 实现缺陷回溯（`WP64_M2_DEFECT_DIAGNOSIS.csv`）

- **D1 导率平方根缩放**：原 `n_cell = n_scale/sqrt(T)`，而 T=1/n 是导率 → 应为 `n_eff = n_scale/T`。
  均匀 n=0.05：原式给 0.2236 而非 0.05（4.47 倍），q∝1/n 只剩 22.4%。
- **D2 off-diagonal 被乘 0**：`cf.off_x = face_arith(rho)[0] * 0.0`，且 cross_scale 默认 0、solver cross 路径索引还有单侧更新 bug。
  张量非对角从未生效 → M2 退化为对角 M1 类。
- D3：WP50 的 M2 结果整批为 `IMPLEMENTATION_DEFECT`，**旧结果保留不回写**，不能当理论否定。

## 2. 张量解析测试（`WP64_TENSOR_ANALYTIC_TESTS.csv`） ok=True

各向同性退化、SPD、旋转 0/15/30/45/90 协变、非负耗散、零坡度零通量、湿干极限全部通过。
`WP64_ROTATION_COVARIANCE.csv` 给出旋转角度下的 q 分量与 |q|。

## 3. 修正后小规模验证（`WP64_M2_FIXED_VALIDATION.csv`）

对 8 个 WP06 场景用修正的 n_eff=n_scale/T 重新运行（新方法 `M2_FIXED`）：见 Q_rel_err / h_rmse / t50。
**注意：修正后仍 `NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`——修复实现缺陷不等于模型形式成立。**

## 4. 未改事项

未改正式 CUDA / 正式 solver；仅在离线 closure 模块内。
