# WP70：跨 WP 综合归因与研究/生产隔离裁定（WP57–WP70 最终报告）

生成 UTC：2026-12-23T09:04:43+00:00；分支 plan24-r2；实际 HEAD `cb27440`；master `a61a244`；
**全程未 commit/push/merge，未改正式 C0/CUDA/评分器/门禁；E3 = NOT_OPEN。**

## 0. 一句话结论

WP57–WP70 的 14 个 WP 全部 `COMPLETED_VALID`（技术完成），但 **`independent_validation = 0`、
`production_candidate = False`、无生产候选、无自动晋升**。所有可执行矩阵（含失败、无效参考、
模型形式不足、不确定性）均已跑完并留档；剩余的是外部证据缺口（见 §7）。

## 1. 八个核心问题的回答

1. **降雨率与净雨变换是否闭合？** 是（数值与语义）：IMERG `Grid/precipitation` 是 mm/hr 速率，
   累计深度=Σrate·Δt（WP58 合成解析：10 mm/hr×0.5h=5 mm）；6 个契约偏差全部归档（含 2× 双计、
   亚小时 knot 评分误报 0.307597 vs 率积分 0.001847）；CN65→35.46 mm、GA、SMA-CN/MCN-TVR/XAJ
   的产流结构对照见 WP59；**CN65 不是已验证参数**。修正毛雨 116.95 mm < 旧参考净雨 136.5 mm →
   剩余水量必须来自上游边界，不能靠 2D 面雨硬凑。
2. **上游/侧向边界可辨识程度？** 单锚点 Q(t*) 是 1 个标量约束；6 条 Q(230h)=10500 曲线体积差 2.13×、
   峰值 10500–15000、峰时 205–258 h、站点峰水位差 0.274 m（WP61）；站点到注入口 33.58 km 有
   1D routing/storage 时滞（Muskingum K 4h 峰时 +3 h）。**不可辨识，B2 不解锁**（Q_PROVENANCE_INSUFFICIENT）。
3. **1D–2D 是否在所有控制体守恒、真实参数有无证据？** 局部原型守恒到机器精度：解析断面闭式一致，
   7 场景 max exchange mismatch ≤ 3.49e-10 m³，单一接口 720 步逐时步 ledger
   dV1+dV2=0；C0 烧槽 channel mask 互斥 → 消除 2D/1D 双计；**0/109 实测断面 → PARAMETERS_UNIDENTIFIED**。
4. **M0–M4 各自适用域？** WP67 152 行统一比较：有效参考 144，holdout 无方法全过（M4 只在 MOSAIC 1 例）；
   WP64 定位并修正 M2 的 `n=1/sqrt(T)` 缩放缺陷（uniform 0.2236 vs 0.05）与 off-diagonal 被乘 0，
   修正后 analytic 全过但**仍 NOT_SUPPORTED**；WP65 无单一面导通估计跨 family 最优；WP66 图连通只在
   阈值化 pattern 有效。**旧 M2 结果 = IMPLEMENTATION_DEFECT（不回写）**。
5. **哪些参数可共享/局部化/不可辨识？** WP68：单观测 n–Q 强补偿（post_corr 0.999）→ 单水位只约束 n（93%）、
   单流量只约束 Q、联合才 99.9%/98.5%；WP69 7 层本体：数值参数共享、河道按 reach、地表按 landcover、
   产流按 soil/geology、边界按 event；**无真实独立数据不拟合 β**（DESIGN_ONLY）。
6. **SAR 低 CSI/FAR 中多少来自模型/输入/时间/掩膜？** WP62：67.1% footprint 无变化图 → UNOBSERVED
   不得当干地；44 条 hydrograph 的影像时刻阶段不是统一退水期（RISING 15/NEAR_PEAK 13/RECESSION 13/PRE_PEAK 3）；
   阈值族 −19…−15 dB、1/2 km 块 bootstrap；分层（WorldCover+坡度）显示 FP 主导；低 CSI/FAR 如实保留。
7. **哪些负结果已充分研究、哪些因缺外部证据未研究？** 见负结果表 N01–N12 与外部阻塞表 B01–B08。
8. **是否有候选进入生产评估？** **无**。8 项生产准入轴全未通过；S11 FAIL（E_mass 0.002465）不变。

## 2. 本批 WP 交付清单

| WP | completion | hypothesis | evidence_role | 关键产出 |
|---|---|---|---|---|
| WP57 | COMPLETED_VALID | SUPPORTED_WITHIN_TESTED_DOMAIN | DIAGNOSTIC | 14 行结果血缘、metric_contracts.yaml（v0/v1/v2）、实际 HEAD 重核（cb27440）、E3 承诺核验 |
| WP58 | COMPLETED_VALID | SUPPORTED_WITHIN_TESTED_DOMAIN | DIAGNOSTIC | 10 条契约检查、9 合成序列、6 偏差、三层账本 |
| WP59 | COMPLETED_VALID | NOT_SUPPORTED_WITHIN_TESTED_DOMAIN | SYNTHETIC_REFERENCE | 5 雨型×11 结构=55 行产流结构矩阵 |
| WP60 | COMPLETED_VALID | NOT_SUPPORTED_WITHIN_TESTED_DOMAIN | DIAGNOSTIC | 51 行因果矩阵 + 响应分解 + 两因素交互 |
| WP61 | COMPLETED_VALID | SUPPORTED_WITHIN_TESTED_DOMAIN | CONDITIONAL_DIAGNOSTIC | 44 曲线 stats、6 条锚点零空间、1D 传递、函数族 |
| WP62 | COMPLETED_VALID | SUPPORTED_WITHIN_TESTED_DOMAIN | DIAGNOSTIC | 8 景时间线、67.1% 未观测 mask、44 阶段、分层/阈值/bootstrap |
| WP63 | COMPLETED_VALID | SUPPORTED_WITHIN_TESTED_DOMAIN | SYNTHETIC_REFERENCE | 解析断面、互斥控制体、7 场景、单接口 ledger、几何不确定性 |
| WP64 | COMPLETED_VALID | NOT_SUPPORTED_WITHIN_TESTED_DOMAIN | SYNTHETIC_REFERENCE | M2 D1/D2 缺陷、解析测试、M2_FIXED 8 场景验证 |
| WP65 | COMPLETED_VALID | NOT_SUPPORTED_WITHIN_TESTED_DOMAIN | SYNTHETIC_REFERENCE | 7 family×5 estimator=35 面导通矩阵 |
| WP66 | COMPLETED_VALID | NOT_SUPPORTED_WITHIN_TESTED_DOMAIN | SYNTHETIC_REFERENCE | 图连通/路径族/规模账 |
| WP67 | COMPLETED_VALID | NOT_SUPPORTED_WITHIN_TESTED_DOMAIN | SYNTHETIC_REFERENCE | 152 行统一比较、失败模式分类、适用域 |
| WP68 | COMPLETED_VALID | SUPPORTED_WITHIN_TESTED_DOMAIN | CONDITIONAL_DIAGNOSTIC | 可辨识性矩阵 + 数据获取价值表 |
| WP69 | COMPLETED_VALID | UNDERDETERMINED | SYNTHETIC_REFERENCE | 层级本体、池化证据、迁移协议、数据需求 |
| WP70 | COMPLETED_VALID | — | SYNTHESIS | 本报告 + 证据矩阵 + 负面清单 + 阻塞清单 + 总 SHA |

## 3. 全部矩阵（可复算 CSV）
WP57_EVIDENCE_LINEAGE.csv · WP58_CONTRACT_MATRIX.csv · WP59_RUNOFF_STRUCTURE_MATRIX.csv ·
WP60_CAUSAL_RESPONSE_MATRIX.csv · WP61_BOUNDARY_CURVE_STATS.csv · WP62_SAR_MASK_ACCOUNTING.csv ·
WP63_SCENARIO_MATRIX.csv · WP64_TENSOR_ANALYTIC_TESTS.csv · WP65_FACE_CONDUCTANCE_MATRIX.csv ·
WP66_M4_GRAPH_CONNECTIVITY_MATRIX.csv · WP67_UNIFIED_COMPARISON_MATRIX.csv ·
WP68_IDENTIFIABILITY_MATRIX.csv · WP69_POOLING_EVIDENCE.csv

## 4. manifest 与 SHA-256
- 各 WP manifest: `manifests/plan24_r2/wp57_manifest.json` … `wp70_manifest.json`
- 总索引：`reports/plan24_r2/WP70_MANIFEST_SHA256_INDEX.csv`（104 文件，逐文件 SHA-256）
- 所有交付文件在 `deliverable_sha256` 中；`WP70_FINAL_STATUS.json` 记录最终不变量。

## 5. 测试
- 新增 WP57–WP70 测试文件在 `tests/plan24_r2/test_wp57_…` … `test_wp70_…`；
- 全量回归 `PYTHONPATH=src OMP_NUM_THREADS=2 .venv/bin/python -m pytest tests/plan24_r2/ -q`
  见 `logs/wp70_full_pytest.log`（见 WP70 manifest test_result）。

## 6. 正式不变量（未变）
S11 FAIL（E_mass 0.002465）/ S12 LOCKED / E1 shadow_only / E3 NOT_OPEN / WP06 GATE_NOT_PASSED；
C0 8 输入、正式 CUDA、scripts/12_evaluate.py、src/lfp/metrics.py 未改；未 commit/push。

## 7. 外部证据阻塞清单（`WP70_EXTERNAL_BLOCKERS.csv`）
B01 E2 雨量计 · B02 实测断面 0/109 · B03 贵港 Q 来源/评级曲线 · B04 G7 基准 · B05 土壤/岩性 ·
B06 E3 盲事件 NOT_OPEN · B07 久隆排水 · B08 SAR 独立样本。

## 8. 负面结果清单（`WP70_NEGATIVE_RESULTS.csv`）
N01–N12：两站反向、单锚不可辨识、SAR 低 CSI、断面未实测、M2 缺陷、无单一面导通最优、无 holdout 通过、
无普适产流结构、n–Q 补偿、先验错配、修正毛雨 < 旧净雨 等。
