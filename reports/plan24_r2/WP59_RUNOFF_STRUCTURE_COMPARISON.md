# WP59：产流结构对照（CN-SMA / MCN-TVR / Green-Ampt / XAJ / karst）

生成 UTC：2026-12-23T08:53:40+00:00；plan24-r2；HEAD cb27440。

- completion_status: **COMPLETED_VALID**
- hypothesis_status: `NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`（没有单一产流结构能在全部雨型上占优）
- evidence_role: `SYNTHETIC_REFERENCE`；independent_validation=0

## 矩阵

`WP59_RUNOFF_STRUCTURE_MATRIX.csv`：5 雨型 × 11 结构配置 = 55 行。
结构：R0 NO_LOSS（上界）、R1 CN_EVENT、R2a SMA_CN、R2b MCN_TVR-like、R3 GREEN_AMPT ×3 土壤、
R4 XAJ bucket ×2、R5 KARST_DUAL ×2。每行给 gross/net 深度、径流系数、peak net rate、peak time、
退水 10% 时间、累计入渗、质量闭合残差=0。

## 关键结构与负面结果

- **同总雨量不同雨强**：short_heavy / long_duration / intermittent 的净雨与峰值对结构选择高度敏感；
  CN 类结构按累计量（不区分雨强）→ 时间分布只有很弱的调节；SMA-CN / MCN-TVR 对前期土壤水
  和雨强有响应；GA 的入渗随雨强增大而相对减少（物理正确方向）。
- **没有普适最优**：    structure  n_rows  net_depth_mean  rc_mean   rc_min   rc_max  peak_rate_mean
   R0_NO_LOSS       5      123.200000 1.000000 1.000000 1.000000       21.800000
  R1_CN_EVENT       5       34.253556 0.274060 0.218669 0.338524       12.498244
   R2a_SMA_CN       5       22.448519 0.155468 0.004460 0.322035        9.713495
  R2b_MCN_TVR       5       61.939262 0.479186 0.370204 0.625716       17.526288
R3_GREEN_AMPT      15       71.866025 0.559751 0.000000 0.887285       17.107002
R4_XAJ_BUCKET      10       37.754457 0.269576 0.000000 0.583271        3.891037
R5_KARST_DUAL      10       33.550495 0.268543 0.216946 0.334677        6.448772 → 不能以单一结构或单一 CN 当“真值”。
- **Green-Ampt 参数不可实测**：3 个土壤情景跨度大（文献范围情景，非实测）→ `LITERATURE_SCENARIO_RANGE_NOT_SITE_MEASURED`；
  不能给唯一值。
- **XAJ / karst**：概念结构，只做合成对照，无真实参数标定；`SYNTHETIC_REFERENCE`。
- **负结果**：没有任何结构同时优化全部雨型，`NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`。
