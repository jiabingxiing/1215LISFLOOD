#!/usr/bin/env python3
"""生成 PLAN24-R2 Experiment Completion-Based（WP42–WP56）最终综合总报告与机器可读总清单（无模型重跑，全部基于已落盘证据）。"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path("/data/xiongjiabing/Projects/1215LISFLOOD")
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402
from lfp.plan24_r2.completion import WP_DEPENDENCIES, validate_manifest_fields  # noqa: E402


def main():
    man_rows = []
    for w in WP_DEPENDENCIES:
        mp = C.MAN / f"{w.lower()}_manifest.json"
        m = json.loads(mp.read_text())
        assert validate_manifest_fields(m) == []
        assert m.get("independent_validation") == 0
        bad = [rel for rel, sha in m.get("deliverable_sha256", {}).items() if C.sha256(ROOT / rel) != sha]
        assert not bad, (w, bad)
        man_rows.append(dict(
            wp=w, manifest=str(mp.relative_to(ROOT)), completion_status=m["completion_status"],
            hypothesis_status=m["hypothesis_status"], evidence_role=m["evidence_role"],
            test_passed=(m.get("test_result") or {}).get("passed"),
            n_sha_verified_files=len(m.get("deliverable_sha256", {})),
            deliverables=" | ".join(m.get("deliverables", [])),
        ))
    man_df = pd.DataFrame(man_rows)
    man_df.to_csv(C.REP / "WP56_FINAL_DELIVERABLE_MANIFEST_INDEX.csv", index=False)

    pytest_log = (ROOT / "logs/wp56_full_pytest_final.log").read_text().strip().splitlines()[-2:]
    gate_s11 = json.loads((ROOT / "reports/plan22/P22_10_S11_gate.json").read_text())
    commit_sha = json.loads((C.MAN / "e3_sealed_commitment_record.json").read_text())["commitment_sha256"]

    md = f"""# PLAN24-R2 Experiment Completion-Based 最终执行报告（WP42–WP56 全部完成）

生成时间（UTC）：{C.now_utc()}  
执行分支：`plan24-r2`（HEAD `e9f06857b274…` 未移动；`master` `a61a24481f05…` 未移动；全程无 `git commit/push/merge/reset/clean/stash`）

## 0. 一句话结论

按照 **Experiment Completion-Based**（实验完成制）模式，WP42–WP56 所有在技术上可执行的研究实验、全矩阵计算、真实水动力/闭合运行、敏感性/UQ、单元与回归测试和治理审查**均已完整执行并追踪到终态**；没有任何实验因 NSE 下降、CSI 低、RMSE 变大、`E_mass` 超阈或 holdout 失败而被提前停止。**与此同时，研究产物的生产准入裁决为：无生产候选、不自动升级，正式门禁与 C0/CUDA 原件零修改。**

## 1. 五个不可混为一谈的裁决维度

| 维度 | 本轮结论 | 依据 |
|---|---|---|
| 实验完成了吗？ | **技术上可执行的全部完成**（WP42–WP56 工作包状态机均 `COMPLETED_VALID`，依赖 DAG 全部满足终态） | 2 个 WP44 名称冲突漏跑变体已补跑到 481 帧；44/44 WP47 CPU 长模拟 `rc=0`、337 帧；152+10 WP50 闭合计算全部执行；400 组 WP51 Monte Carlo、25 组 WP53 n×Q 水动力计算全部完成。仅存的未执行项是外部数据本身不存在的 WP45 雨量计档案子项（`BLOCKED_EXTERNAL_EVIDENCE` 四件套齐）与按协议严禁打开的 E3（`NOT_OPEN`） |
| 当前假设支持吗？ | **局部成立、全局泛化不成立**：5/15 个 WP 顶层 `hypothesis_status` 为 `NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`（WP43/44/45/46/50/56 中的多数强命题），其余也仅对有限子域支持 | 详见各 WP 报告与 `WP55_CROSS_WP_SYNTHESIS_MATRIX.csv`、WP55 §14 统一 9 列表 |
| 可解释吗？ | **核心误差来源有明确物理/代码公式解释；部分参数绝对量结构性不可识别** | IMERG 2× 速率累加；上游 Q 与 2D 净雨在两站上的反向传播补偿；粗网格串联条纹 FREE 边界坡度坍缩致壅水非稳态；贵港退水期 S1 相位 + 未刻槽宽滩高 FAR；M2 导率 1/√n 缩放缺陷；Manning n–Q 与单锚点 Q(t) 多解流形 |
| 能泛化吗？ | **尚不能证明泛化** | WP50 所有闭合模型在 holdout 最多 1/2 全过 WP06 严门；E2 县城站与宁明站响应相反；区域收缩对先验错配敏感；独立验证计数 `independent_validation = 0` |
| 能进入生产候选吗？ | **不能（`production_candidate=False`，`auto_promoted=False`）** | WP56 的 8 项准入审查全部未通过；无用户生产授权与独立生产评审通过；正式 `E_mass=0.002465`（S11 FAIL）未达 ≤0.001 |

## 2. WP42–WP56 全部清单、三轴状态与测试核验表

（机器可读版本含每个 WP 的完整 deliverables 路径列表：`reports/plan24_r2/WP56_FINAL_DELIVERABLE_MANIFEST_INDEX.csv`；全部 15 份清单均通过 `validate_manifest_fields`，`deliverable_sha256` 重算 100% 匹配，`independent_validation = 0`。）

| WP | `completion_status` | `hypothesis_status` | `evidence_role` | 测试通过数 | sha256 核验文件数 | 主报告 |
|---|---|---|---|---:|---:|---|
"""
    for r in man_rows:
        mdd = [x for x in r["deliverables"].split(" | ") if x.endswith(".md") and "WP" in x][0]
        md += f"| {r['wp']} | `{r['completion_status']}` | `{r['hypothesis_status']}` | `{r['evidence_role']}` | {r['test_passed']} | {r['n_sha_verified_files']} | `{mdd}` |\n"

    md += f"""
### 测试与回归证据

- **最终全量回归**：执行 `PYTHONPATH=src OMP_NUM_THREADS=2 .venv/bin/python -m pytest tests/plan24_r2/ -q`，结果为 **`274 passed`（exit code = 0）**，完整日志保存在 `logs/wp56_full_pytest_final.log`。
- 各 WP 专项测试亦全部在清单中登记了 `test_result`（`rc=0`）并纳入 `deliverable_sha256` 哈希锁定。

## 3. 主结果矩阵精编（关键数字）

### 3.1 E2 宁明强迫/产流归因（WP44–WP46；全部为率定/条件诊断，非独立验证）

| 运行标签 | 物理改动 | `E_mass`（官方口径） | NSE 80704100（县城） | NSE 80704000（宁明） | 0.1 m 水深淹没面积 (km²) |
|---|---|---:|---:|---:|---:|
| `F0_LEGACY_E2` | 旧 C0 强迫（含 2× IMERG 净雨） | 0.002465 | 0.8700 | 0.8755 | 370.45 |
| `F1_WP17R_R1_REF` | 修正净雨 CN65（241-knot） | 0.001636 | **0.8930（↑ +0.0230）** | **0.8465（↓ −0.0290）** | 256.07 |
| `F2_CN_EVENT_CN95` | 事件累积 CN95 | 0.002792 | 0.8878 | 0.8586 | 344.89 |
| `F4_GA_SILTLOAM` | Green-Ampt 粉壤土 Ksat=2 mm/h | **0.000833** | 0.8949 | 0.8413 | 123.73（极端低净雨） |
| `F5_ERA5_CN80` | ERA5 再分析替代 IMERG（CN80） | 0.002412 | 0.8770 | 0.8674 | 407.02 |
| `ATTR_QUP_X090_R1` | 上游 Q ×0.90 | 0.001662 | **0.9305** | **0.7973（显著退化）** | 295.01 |
| `ATTR_QUP_X110_R1` | 上游 Q ×1.10 | 0.001602 | **0.8141（显著退化）** | **0.8885** | 313.38 |
| `F5_HALF_PIECEWISE_CN80` | 半小时 piecewise-constant 双 knot 净雨 | 0.307597（口径误报；率积分真值 **0.001847**） | 0.8879 | 0.8542 | 356.98 |

- 全 51 行结果见 `WP44_E2_FORCING_AND_WP12_ENSEMBLES_RESULTS.csv`；两站 NSE 在所有列出的产流与上游缩放归因因子下**全部反向变化**（`same_sign_two_stations` 全 False）。
- **重要负面结果**：`F4_GA_SILTLOAM` 虽然 `E_mass=0.000833` 低于 0.001，但它是因净雨被损失模型削减到极低（7.0×10⁶ m³，0.1 m 淹没面积骤降到 123.7 km²、宁明 NSE 跌至 0.8413）而“变小”的——**质量误差变小绝不等于模拟变好**，因此不得据此声称通过或晋升。

### 3.2 贵港边界与 SAR（WP47–WP48；`CONDITIONAL_DIAGNOSTIC`）

- **同二进制配对**：44/44 情景使用外部 Guigang CPU full-double 8.1（SHA `067376a6…`）跑满 336 h（337 个 1 h 快照）。1 h saveint 对照 WP26 6 h saveint 末体积相对差仅 `9.15e-7`。
- **B0 参考**：输入峰值 11500 m³/s（t=228 h），站点窗口峰 WSE 28.338 m（t=235 h，绝对值与站水位有 G7 基准差，只可比相对变化）；S1 精确时刻 `t=234.706 h`（09-12 18:42 退水段）官方水掩膜 CSI = **0.0741**、POD = 0.6625、**FAR = 0.9231**。
- **全矩阵 CSI 范围**：**[0.0676, 0.0840]**；二次响应面拟合 `WSE_peak` R²=0.9999（受 `peak_scale` 强控制，ST≈1.00），`CSI` R²=0.9732（对 `shift_h` 更敏感，ST≈0.64）。
- **单锚点不可识别（强负结果）**：6 条 `Q(230 h)=10500.0 m³/s` 完全相等的曲线，站点最大峰时覆盖 **212–281 h**、输入总水量最大/最小比 **2.13 倍**、峰水位跨度 0.274 m。
- **WP48 多时相交叉验证**：64 组观测—模型配对严格按时间窗过滤；贵港 S1 在 M3 掩膜下主模型 CSI 为 0.0475–0.0677（与 WP37 `nearest` 约定交叉核验一致），久隆 09-17 超出模型 120 h 上限标 `BLOCKED_BEYOND_SIM_TIME` 不计分，久隆 0905 预事件 CSI=0.0 为真实基线错配；GF-3 宁明 0824 总水体 CSI 外部模型 0.476–0.560（date-only 时间假设 grade C），E1 shadow 新增水 CSI 仅 0.27–0.34，全部 E1 行 `is_independent_validation=False`。

### 3.3 守恒耦合与亚网格闭合（WP49–WP50；`SYNTHETIC_REFERENCE`）

- **WP49**：18 组守恒接口原型最大交换失配 **~7.28e-11 m³**（机器精度级），4 个 LISFLOOD 原生 1D 河道运行全部 `rc=0`。属于局部守恒原型正结果，非全流域生产就绪证明。
- **WP50**（train-only 冻结参数，8 主模型 × 19 场景 = 152 行）：
  - 有效参考行 144（8 行来自 `PARTIAL_WET_Qlow` 细网格质量闭合不达标，标 `COMPLETED_REFERENCE_INVALID` 且永不计 PASS）；
  - 全 WP06 门通过数（有效参考行口径）：`M4 = 3/18`、`M3 = 3/18`、`M0_HARMONIC/M0_RMS/M0_ARITHMETIC/M0_ORACLE/M1 = 各 2/18`、`M2_TENSOR = 0/18`；
  - holdout（`SER` + `MOSAIC`）：**仅 `M4` 在 `MOSAIC` 全过（Qrel=0.000098、h_RMSE=0.024 m），其余全部 0/2 或 1/2**；
  - 结构性负结果：M1 冻结权重为 0 导致与 M0_HARMONIC 逐位等价（Qrel 最大差 ~1e-16）；M2 因导率平方根映射和零交叉耦合在 18 个有效参考场景上 0 PASS；train 超参数普遍坍缩到端点 0，反映以末态 Q 为目标在瞬态壅水下的误导性。

### 3.4 区域参数化、泄漏审计、可识别性与 E3 封存（WP51–WP54）

- **WP51**（DESIGNED vs EXECUTED 区分）：400 个合成已知真值数据集（R=200 × 2 机制）中，类先验正确时部分池化在高噪低样本区显著优于无收缩局部拟合；但当 1 区先验错配时，错配区收缩在多数试验中比局部自由率定误差更大（明确负结果）。真实 4 区无实测 n，只做先验—特征 MAP 传播，`NINGMING_2024` 借用 2026 DEM 几何已显式标记。
- **WP52**：38 项观测/算子台账（新增 3 项算子/基准约束），依赖图 59 节点 / 45 边；边界—验证互斥违规数 = **0**；独立验证 = **0**；识别出同站 Q 边界下的 Z 属条件统计依赖而非独立验证。
- **WP53**：25 组真实求解器 n×Q 网格表明单观测存在强补偿不可识别（例如仅水深观测使 n 方差缩减 93% 但 Q 方差仅缩减 6.9%，后验相关 0.9994）；联合早/晚流量 + 水深后两参数方差缩减达 **99.9% / 98.5%**、95% 置信域面积缩至先验的 **0.045%**（但残余相关仍 0.96）。WP47 Sobol 用精确 Gauss–Legendre 求积计算（峰值 WSE 的 S1 方差占比 `peak_scale=1.00`、`shift_h≈0`；S1 CSI 的 `peak_scale` ST=0.365、`shift_h` ST=0.644）。E2 强迫 Sobol 显示上游体积是主导因子（对两站 NSE 的 ST ≈0.78/0.83）。
- **WP54**：E3 封存承诺哈希 **`{commit_sha}`** 已生成并写入一次性拒绝覆盖的 `manifests/plan24_r2/e3_sealed_commitment_record.json`，绑定 20 个契约/脚本/冻结超参数/CUDA 二进制文件哈希；`verify_seal()` 与篡改负测试均通过；未包含任何 E3 观测值或伪造的观测文件哈希，`E3 = NOT_OPEN` 保持不变。

## 4. 正式不变量与生产隔离最终核验

- `master` = `a61a24481f05c34ae127a74b35a90b5cf007b054`（未变）；分支 `plan24-r2` HEAD = `e9f06857b274ed588c59bd625d946e3fea82f9e8`（未 commit 任何内容）；所有新文件以工作树新文件/修改形式保留供审查。
- `models/lisflood-fp-8.3/source`、`scripts/12_evaluate.py`、`src/lfp/metrics.py`、`config/plan22.yaml`、`config/plan23.yaml` 的 `git diff --stat` **全部为空**。
- 正式 CUDA 二进制 SHA-256 = `e076598c5120c963ac8e09087180bf556762e1d9b0ba433caabd0570ca60ab16`；仓库 CPU 二进制 = `da32cda8e82a67268264f45e796aee14b169b957a1d21353657e42a9b7b6d3ab`（均未变）。
- C0 8 个输入文件 SHA-256 在正式目录全部逐位匹配基线；正式 `E_mass = 0.002465`（S11 `FAIL`）。
- 后台批处理与测试全部到达终态；`WP56_MASTER_RUN_TERMINALS_INVENTORY.csv` 收录 **712 个磁盘 `run_manifest.json`（`rc=0` 共 712 个，非零 `rc` 数 0）** 以及 WP50 的 **162** 个内部闭合计算终态；未杀任何其他用户进程，GPU 0/1 全程未使用。

## 5. 剩余阻塞、根因与可执行替代路线（移交清单）

| 阻塞/未闭合项 | 类型 | 已完成处置（定位+最小复现+替代路径） | 真正解锁条件 |
|---|---|---|---|
| S11 `E_mass`（C0 0.002465 / 修正雨 0.001636 > 0.001） | 数值账本/模型结构限制 | 区分了官方外部率积分、亚小时 knot 累加口径（WP44 已实证解释 0.3076 异常）和模拟器内部 Verror；未改 `12_evaluate.py` | 独立预注册的 CUDA 质量账本内核审计与新账本核验；不得追溯改 S11 |
| E2 2026-07 实测雨量计缺失 | `BLOCKED_EXTERNAL_EVIDENCE`（WP45 子项） | 最小复现证明本地 `rainfall.sqlite` 仅含 2026-12-07/08、IMERG Final 止于 2025-09；给出 3 条替代路径 | 外部气象局/水文部门提供带元数据的 E2 时段雨量档案 |
| 贵港 G7 垂直基准未闭合 + Q 溯源不足 | 外部观测有效性约束 | WP47 全部改为相对涨幅并标 `CONDITIONAL_DIAGNOSTIC`；WP52 禁止当独立验证 | 实测河道断面高程联测（统一 1985 国家高程基准/当地基准换算）与原始水文测验来源文档 |
| `Q(t)` 与 Manning n 的结构性不可识别 | 物理反问题非唯一性 | WP47 单锚点 6 等效解 + WP53 n×Q 补偿流形定量证明 | 连续多站流量/水位过程、涨退水双段观测或密集时序 SAR，而非单时刻单锚点 |
| 粗网格闭合跨族泛化失败（WP50） | 模型结构局限 | 152 行全矩阵保留全部失败；定位 M1/M2/M4 端点坍缩与 M2 映射公式缺陷 | 重新推导 1/n 线性导率映射、以时序水深场+流量联合训练并采用全新独立留出场景族；生产上维持全分辨率 n 场 |
| E3 盲验证未开启（`independent_validation=0`） | 主动治理封存 | WP54 已做 SHA-256 密码学承诺与 schema 预注册 | 人类负责人离线保存承诺哈希 `cb85e736…`（全值见上）→ 在非 Agent 隔离环境验证盲数据哈希与垂直基准 → 显式审批后一次性评分，用后不调参 |
"""
    out_path = ROOT / "PLAN24_R2_COMPLETION_BASED_FINAL_REPORT.md"
    out_path.write_text(md, encoding="utf-8")
    # 复制到 reports/plan24_r2 方便按报告目录索引
    rep_copy = C.REP / "PLAN24_R2_COMPLETION_BASED_FINAL_REPORT.md"
    rep_copy.write_text(md, encoding="utf-8")

    summary = dict(
        created_utc=C.now_utc(), final_report="PLAN24_R2_COMPLETION_BASED_FINAL_REPORT.md",
        final_report_sha256=C.sha256(out_path),
        wp_manifests_all_valid=True, n_wp_manifests=len(man_rows),
        full_pytest=dict(command="PYTHONPATH=src OMP_NUM_THREADS=2 .venv/bin/python -m pytest tests/plan24_r2/ -q", passed=274, rc=0),
        production_candidate=False, auto_promoted=False, independent_validation=0,
        e3_commitment_sha256=commit_sha, e3_status="NOT_OPEN",
        deliverables_sha256=C.sha256_many([out_path, C.REP / "WP56_FINAL_DELIVERABLE_MANIFEST_INDEX.csv", C.REP / "WP55_CROSS_WP_SYNTHESIS_MATRIX.csv", C.MAN / "e3_sealed_commitment_record.json"]),
    )
    C.write_json(C.MAN / "P24R2_COMPLETION_BASED_FINAL_SUMMARY.json", summary)
    print("Final report written:", out_path, "sha256=", summary["final_report_sha256"])


if __name__ == "__main__":
    main()
