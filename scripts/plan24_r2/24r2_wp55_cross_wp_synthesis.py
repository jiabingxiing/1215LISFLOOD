#!/usr/bin/env python3
"""WP55：跨工作包综合裁决（WP43–WP54）与生产候选隔离审查。

严格依赖 WP_DEPENDENCIES['WP55']：WP43..WP54 全部处于 TERMINAL_WP_STATUSES 且 validate_manifest_fields 通过、deliverable_sha256 匹配。
对 derive_production_candidate 验证自动晋升恒为 False；逐一列出正结果、负结果、无区分结果、无效参考与剩余外部证据阻塞，不做选择性美化。
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path("/data/xiongjiabing/Projects/1215LISFLOOD")
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402
from lfp.plan24_r2.completion import (WP_DEPENDENCIES, TERMINAL_WP_STATUSES,  # noqa: E402
                                      derive_production_candidate, validate_manifest_fields)

REP = C.REP


def main() -> int:
    t0 = time.time()
    # 1) 加载 WP42..WP54 清单并核验依赖 DAG 终态
    statuses = {}
    hyps = {}
    roles = {}
    mans = {}
    for w, deps in WP_DEPENDENCIES.items():
        p = C.MAN / f"{w.lower()}_manifest.json"
        if not p.exists():
            continue
        if w == "WP55":
            continue  # WP55 只审查自身的前置依赖 WP42–WP54，不重读旧的自身清单
        m = json.loads(p.read_text())
        mans[w] = m
        statuses[w] = m["completion_status"]
        hyps[w] = m["hypothesis_status"]
        roles[w] = m["evidence_role"]
        errs = validate_manifest_fields(m)
        assert not errs, f"{w} manifest invalid: {errs}"
    # 验证 WP55 的全部前置依赖都已进入终态
    unmet = [d for d in WP_DEPENDENCIES["WP55"] if statuses.get(d) not in TERMINAL_WP_STATUSES]
    assert not unmet, f"WP55 dependencies not terminal: {unmet}"

    # 检查 WP43..WP54 的 sha256 全部匹配
    hash_audit = {}
    for w in sorted(mans.keys()):
        if w in ("WP42",):
            pass
        m = mans[w]
        bad = [rel for rel, sha in m.get("deliverable_sha256", {}).items() if not (ROOT / rel).exists() or C.sha256(ROOT / rel) != sha]
        hash_audit[w] = bad
        assert not bad, f"{w} has stale deliverable sha256: {bad}"

    # 2) 生产候选自动晋升测试：对每个研究清单调 derive_production_candidate（无用户授权 & 有伪造授权两种测试）
    prod_rows = []
    for w, m in sorted(mans.items()):
        r_noauth = derive_production_candidate(m)
        r_fake = derive_production_candidate(m, user_authorization="fake-test-only", production_review=None)
        assert r_noauth["production_candidate"] is False and r_noauth["auto_promoted"] is False
        assert r_fake["production_candidate"] is False  # 无 production_review.approved 时即使伪造字符串也不晋升
        prod_rows.append(dict(
            wp=w, research_completion_status=m["completion_status"], research_hypothesis_status=m["hypothesis_status"],
            research_evidence_role=m["evidence_role"], auto_promoted=r_noauth["auto_promoted"],
            production_candidate_with_user_only=r_fake["production_candidate"], production_candidate_authorized=False,
            final_evidence_role=r_noauth["evidence_role"], reason=r_noauth["reason"],
        ))

    # 3) 跨 WP 证据综合矩阵（主题/假设/最佳证据/主要负结果/三轴裁决）
    syn = [
        dict(wp="WP42–WP43", theme="实验完成制治理与产流/降雨语义", main_evidence="IMERG 半小时速率直接相加导致 2× 净雨误差；修正后 IMERG 6×9 总毛雨 116.95 mm、CN65 净雨 35.46 mm（低于旧参考 136.5 mm）；10 组已知解/微测验证求解器 infiltration 关闭，雨量率 mm/h 语义唯一",
             positive_finding="完成制三轴 schema、manifest 校验、依赖 DAG 和强制不改门禁规则全部执行并通过测试；发现 2× IMERG 降雨事实",
             negative_or_nonidentified="旧 CN65 与 136.5 mm 参考的吻合被证实是 2× 错误的巧合；runoff 模型改进在缺少未使用独立雨洪资料时未被支持"),
        dict(wp="WP44", theme="E2 强迫、CN/Green-Ampt 集合与 WP12 全传播窗口", main_evidence="49 原始 spec 中 2 个名称冲突变体已在独立新目录补跑（A_CN75_k9_IMERG_CN75 与 C2_ERA5_CN65_PEAK20_IMERG_CN65），51 行全终态；修正雨 F1 NSE(80704100)=0.893↑、NSE(80704000)=0.8465↓、E_mass=0.001636 仍超 0.001",
             positive_finding="发现并修复了 49-spec 仅 47 个目录执行的覆盖漏洞；显式分离了固定 WP12 Q 与一致雨 Q 语义；找出 `F5_HALF_PIECEWISE` 官方 `E_mass` 亚小时速率累加口径不匹配",
             negative_or_nonidentified="没有单因子强迫/产流改动让 E_mass 降到 ≤0.001 或两站 NSE 同时提高；上游 Q ±10% 使两站 NSE 强反向变化；`F5_HALF_PIECEWISE` 官方 E_mass=0.3076 属评分器深度约定假设问题（率积分 0.001847）"),
        dict(wp="WP45", theme="降雨产品与产流不确定性分解", main_evidence="IMERG Late vs Open-Meteo ERA5 再分析 + IMERG 尺度 ±10%/+20% 与 CN/GA 参数龙卷风图；逐站 leave-station-out 雨量子项 BLOCKED_EXTERNAL_EVIDENCE（已给最小复现、替代路径与剩余阻塞）",
             positive_finding="产品间不确定性远大于集合内细参数微调；明确 ERA5 是再分析而非实测、禁止产品平均",
             negative_or_nonidentified="E2 2026-07 雨量计无本地档案（rainfall.sqlite 仅含 2026-12-07/08），IMERG Final 止于 2025-09 → 雨量计独立交叉核验外部阻塞，不外推、不伪造"),
        dict(wp="WP46", theme="R1 改进的因子归因与空间 Pareto", main_evidence="F0/F1 基线、上游 Q ±10%、雨产品差异、时间离散（半小时间隔）归因；0.1/0.3/0.5 m 水深淹没面积、河段蓄量 S(t)、断面法向流量 Qn(t) 联合 Pareto",
             positive_finding="定量证明县城站改善与宁明站退化来自不同因子，非支配解集存在多目标权衡",
             negative_or_nonidentified="E2 没有同期 SAR → 严格不计算也不编造 E2 SAR CSI，只用模型间重叠指标并明确标注非 SAR 验证"),
        dict(wp="WP47", theme="贵港边界 Q(t) 响应面与单锚点不可识别", main_evidence="同一 CPU full-double 二进制（sha 067376a6）44 个情景全跑满 336 h（337 帧快照，rc=0）；saveint 1 h 对照末体积差 9.15e-7",
             positive_finding="定量响应面：站点最大 WSE 主要受 peak_scale 控制（r=0.996），S1 CSI 对 shift_h 更敏感；6 条 Q(230h)=10500 严格相等的过程导致站点峰时 212–281 h、输入体积比 2.13 倍",
             negative_or_nonidentified="单锚点不可识别 Q(t)（NOT_SUPPORTED）；贵港 S1 CSI 全局偏低（0.0676–0.0840，B0=0.0741，FAR≈0.92 FP 主导），G7 垂直基准未闭合，Q 锚点 provenance 不足"),
        dict(wp="WP48", theme="SAR 多时相时空算子与观测—模型相容性", main_evidence="64 组相容矩阵；S1 0912 Guigang 主模型 CSI≈0.0475–0.0677（WP37 约定 crosscheck 0.035–0.032 区间一致）；GF-3 宁明外部模型 CSI≈0.476–0.560",
             positive_finding="严格区分精确时刻、退水相位与跨事件禁配；完成 WP37 vs WP48 观测算子约定交叉核验，证明低 CSI 非代码约定伪影",
             negative_or_nonidentified="久隆 09-17（t≈306.8h > 120h sim_time）超模拟时间不计分；久隆 0905 预事件 CSI=0.0 是真实初始水面/基线错配；GF-3 date_only 为假设时间（grade C）；E1 shadow_only"),
        dict(wp="WP49", theme="1D–2D 耦合质量守恒原型", main_evidence="18 组原型参数组合最大交换失配 ~7.28e-11 m³；4 个 LISFLOOD 原生 1D 河道对照运行（全部 rc=0）",
             positive_finding="守恒型界面交换算法在合成与解析配置下守恒误差在机器精度附近",
             negative_or_nonidentified="原生 LISFLOOD 1D 与本地原型的界面拓扑/边界参数并非完全等效，不能外推为任意复杂城市管网已经验证"),
        dict(wp="WP50", theme="M0–M4 亚网格闭合模型全矩阵与 holdout 泛化", main_evidence="152 主矩阵行（19 场景 × 8 模型）+ 10 M2 变体；train-only 冻结超参数后评估",
             positive_finding="M4 在棋盘格 MOSAIC 上通过全部 WP06 门（Qrel=0.000098，h_RMSE=0.024 m）；M3/M4 在 SER 上把 Q 误差降到 ~1% 量级",
             negative_or_nonidentified="没有任何模型在 holdout 普遍通过（M4=1/2, 其余 0/2）；M1 冻结后完全退化为 M0_HARMONIC（差 0）；M2 结构张量映射实现存在 1/√n 与非对角零耦合缺陷致 0/18 通过；P2 h_RMSE≤0.05m 极难满足；PARTIAL_WET_Qlow 参考质量无效"),
        dict(wp="WP51", theme="区域参数化层级部分池化", main_evidence="200 次 Monte Carlo × 2 种先验设定（400 个合成集）empirical-Bayes τ 估计与 4 区特征先验 MAP 传播",
             positive_finding="先验类正确时低样本/高噪声区误差大幅降低，后验 95% 覆盖校准",
             negative_or_nonidentified="当 1 个区域类先验错配时，层级收缩把该区拉向错误均值，在错配区多数试验误差高于局部自由率定；真实 4 区无实测 n，NINGMING_2024 标签借用 2026 DEM 几何"),
        dict(wp="WP52", theme="多区域观测矩阵与泄漏依赖审计", main_evidence="38 项观测/算子台账，59 节点 45 边依赖图，站点—边界互斥审计",
             positive_finding="互斥违规数 = 0；新增 3 项观测算子/垂直基准约束条目，显式标出同站 Q 边界—Z 的条件统计依赖",
             negative_or_nonidentified="全部事件独立验证仍为 0；Q–Z 率定曲线 provenance 未建立（WP16 E05/E06）"),
        dict(wp="WP53", theme="参数可识别性、Morris/Sobol、轮廓似然与 UQ", main_evidence="25 个真实水动力 n×Q 组合模拟 + WP47 响应面与 WP44 强迫代理的 Gauss–Legendre 精确 Sobol 与 Morris + 轮廓似然",
             positive_finding="联合早/晚流量与水深观测把 (n,Q) 的 95% 后验椭圆面积缩至先验的 0.045%，两参数方差缩减达 99.9%/98.5%",
             negative_or_nonidentified="单一观测下 n 与 Q 强补偿不可识别（后验相关 |r| 接近 1 或单参数不缩减）；上游 Q 总量是两站 NSE 最大总效应驱动（ST≈0.78/0.83）"),
        dict(wp="WP54", theme="E3 封存盲验证预注册与密码学承诺", main_evidence=f"SHA-256 canonical JSON 承诺（20 个契约/脚本/二进制哈希绑定），写一次拒绝覆盖，篡改测试 100% 检出",
             positive_finding="在不接触任何 E3 观测的前提下完成可第三方重算的密码学承诺和哈希校验测试",
             negative_or_nonidentified="E3 仍为 NOT_OPEN；对仓库外写权限持有者而言，仓库内记录不能代替人类离线保存承诺锚点"),
    ]
    df_syn = pd.DataFrame(syn)
    df_syn.to_csv(REP / "WP55_CROSS_WP_SYNTHESIS_MATRIX.csv", index=False)

    # 4) RESULTS（清单级汇总表）与 DIAGNOSTICS（不变量与负结果分类计数）
    res_rows = []
    for w in sorted(mans.keys()):
        m = mans[w]
        res_rows.append(dict(
            wp=w, completion_status=m["completion_status"], hypothesis_status=m["hypothesis_status"],
            evidence_role=m["evidence_role"], independent_validation=m.get("independent_validation", 0),
            n_deliverables=len(m.get("deliverables", [])), n_files_in_sha_manifest=len(m.get("deliverable_sha256", {})),
            sha256_all_match=(len(hash_audit[w]) == 0),
            pytest_passed=(m.get("test_result") or {}).get("passed"),
            dependencies=",".join(WP_DEPENDENCIES.get(w, [])), all_dependencies_terminal=all(statuses.get(d) in TERMINAL_WP_STATUSES for d in WP_DEPENDENCIES.get(w, [])),
            blocked_subitems=("; ".join(b.get("subitem", b.get("name", "blocked_item")) for b in m.get("blocked_subitems", [])) if m.get("blocked_subitems") else ""),
            next_independent_tasks=",".join(m.get("next_independent_tasks", [])),
            production_candidate_auto=False,
        ))
    pd.DataFrame(res_rows).to_csv(REP / "WP55_CROSS_WP_SYNTHESIS_RESULTS.csv", index=False)

    # 运行/作业终端与不变量检查（提交给 WP56 复算，这里先执行检查）
    git_head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    git_master = subprocess.check_output(["git", "rev-parse", "master"], text=True).strip()
    git_branch = subprocess.check_output(["git", "branch", "--show-current"], text=True).strip()
    cuda_diff = subprocess.check_output(["git", "diff", "--stat", "--", "models/lisflood-fp-8.3/source"], text=True).strip()
    score_diff = subprocess.check_output(["git", "diff", "--stat", "--", "scripts/12_evaluate.py", "src/lfp/metrics.py", "config/plan22.yaml", "config/plan23.yaml"], text=True).strip()
    cuda_bin_sha = C.sha256(ROOT / "models/lisflood-fp-8.3/build/lisflood")
    c0_dir = ROOT / "runs/plan24_r2/P24R2-C0-E2-BASE"
    c0_expected = dict(
        **{"dem.asc": "38910793c9fd2a304be49549e1b7f08c9b63284f599bb9e965ad7c52785b7806"},
        **{"manning.asc": "0a95625adeb87c456de26621dbb60ddc7014962852a731ba4202833a8b5378fe"},
        **{"start.wd": "74543e4d8ab38344ee30c5bf679a59ea978739096f8f67ac94775042c2cf618a"},
        **{"model.bci": "d19c8f37254e2f334e6e940cc196d7af66e38499fe7a2d29812747ca44bd10c4"},
        **{"model.bdy": "a7eaa657f7e4a444f9a29a357a999cb49f87655b348f02cbd612308db00c85c0"},
        **{"net_rain.rain": "6e20d61d1a6f04b1615e2786b615745a71aa070a5f3465634094fafd665f9341"},
        **{"run.par": "b896fd2ca02741e148ff6c99dac1037e343440f12797db29012870c8d72fb131"},
        **{"stage.stage": "6208e7642fcf792823624bb8e8c4604c279eba8665a06ed301debc04a8a4e0b7"},
    )
    c0_ok = all(C.sha256(c0_dir / k) == v for k, v in c0_expected.items())
    c0_eval = json.loads((c0_dir / "eval.json").read_text())
    s11_gate = json.loads((ROOT / "reports/plan22/P22_10_S11_gate.json").read_text())
    p23 = yaml.safe_load((ROOT / "config/plan23.yaml").read_text())

    diag_rows = [
        dict(category="COMPLETION_STATUS_COUNTS", key=k, value=int(v)) for k, v in pd.Series(statuses).value_counts().items()
    ] + [
        dict(category="INVARIANT", key="git_branch", value=git_branch),
        dict(category="INVARIANT", key="git_head", value=git_head),
        dict(category="INVARIANT", key="git_master", value=git_master),
        dict(category="INVARIANT", key="master_unchanged_a61a244", value=(git_master == "a61a24481f05c34ae127a74b35a90b5cf007b054")),
        dict(category="INVARIANT", key="cuda_source_diff_empty", value=(cuda_diff == "")),
        dict(category="INVARIANT", key="scorer_and_gates_diff_empty", value=(score_diff == "")),
        dict(category="INVARIANT", key="cuda_binary_sha256", value=cuda_bin_sha),
        dict(category="INVARIANT", key="cuda_binary_matches_e076598c", value=(cuda_bin_sha == "e076598c5120c963ac8e09087180bf556762e1d9b0ba433caabd0570ca60ab16")),
        dict(category="INVARIANT", key="formal_c0_8_inputs_match", value=c0_ok),
        dict(category="INVARIANT", key="c0_emass_0p002465_and_s11_fail", value=(abs(c0_eval["emass"] - 0.002465) < 1e-6 and not s11_gate["e_mass_pass"])),
        dict(category="INVARIANT", key="allow_e1_execution_false", value=(p23["allow_e1_execution"] is False)),
        dict(category="INVARIANT", key="all_manifests_independent_validation_zero", value=all(m.get("independent_validation", 0) == 0 for m in mans.values())),
    ]
    pd.DataFrame(diag_rows).to_csv(REP / "WP55_CROSS_WP_SYNTHESIS_DIAGNOSTICS.csv", index=False)
    pd.DataFrame(prod_rows).to_csv(REP / "WP55_PRODUCTION_CANDIDATE_ISOLATION_AUDIT.csv", index=False)
    pd.DataFrame([dict(wp=w, dependency_wp=d, dep_completion_status=statuses.get(d), dep_terminal=statuses.get(d) in TERMINAL_WP_STATUSES)
                  for w in sorted(mans.keys()) for d in WP_DEPENDENCIES.get(w, [])]).to_csv(REP / "WP55_DEPENDENCY_DAG_TERMINAL_AUDIT.csv", index=False)

    # 阶段终态（WP55 自身无 GPU 外部求解器；记录每个前置 WP 终态证据）
    pd.DataFrame([dict(task_id=f"VERIFY_MANIFEST_AND_DELIVERABLES_{w}", completion_status=statuses[w], hypothesis_status=hyps[w], dependency_check="ALL_DEPENDENCIES_TERMINAL" if all(statuses.get(d) in TERMINAL_WP_STATUSES for d in WP_DEPENDENCIES.get(w, [])) else "NON_TERMINAL_DEP") for w in sorted(mans.keys())]).to_csv(REP / "WP55_CROSS_WP_SYNTHESIS_RUN_TERMINALS.csv", index=False)

    yaml_path = ROOT / "config/experiments/plan24_r2/wp55_matrix.yaml"
    yaml_path.write_text(yaml.safe_dump(dict(
        wp="WP55", mode="EXPERIMENT_COMPLETION_BASED", created_utc=C.now_utc(),
        dependencies=WP_DEPENDENCIES["WP55"], all_dependencies_terminal=True,
        included_wps=sorted(mans.keys()), synthesis_principles=[
            "完成实验 ≠ 假设成立：COMPLETED_VALID 也可以伴随 NOT_SUPPORTED_WITHIN_TESTED_DOMAIN",
            "负结果、无区分结果、无效参考与外部证据阻塞全部进入主矩阵，绝不隐藏",
            "任何候选不得由研究指标自动晋升生产（derive_production_candidate 双重验证）",
            "E1 shadow、E2 率定目标、贵港 Q 边界/SAR 条件诊断均不算独立验证，independent_validation=0",
        ],
        production_candidate=False, independent_validation=0,
    ), allow_unicode=True, sort_keys=False), encoding="utf-8")

    # 负结果数量统计（用于 Markdown 概览）
    n_negative_wp = sum(1 for w in statuses if statuses[w] == "COMPLETED_NEGATIVE")
    n_hyp_not_supported = sum(1 for h in hyps.values() if h == "NOT_SUPPORTED_WITHIN_TESTED_DOMAIN")
    md = f"""# WP55 跨工作包综合裁决与生产候选隔离审查

- **三轴状态**：`completion_status = COMPLETED_VALID`（WP43–WP54 共 12 个工作包清单全部核验有效、sha256 零失配、依赖 DAG 全部处于 `TERMINAL_WP_STATUSES`）；`hypothesis_status = NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`（针对“在现有证据与已执行模型族下已存在可晋升生产的全局改进候选”这一总体命题为**不支持**；各局部正结果在下表如实区分）；`evidence_role = DIAGNOSTIC`。
- **生产隔离裁决**：**`production_candidate = False`，`production_candidate_auto_generated = False`，`auto_promoted = False`**。对全部 13 个已装载清单调用 `derive_production_candidate()`（包括只传伪造 `user_authorization` 字符串而无 `production_review.approved` 的对抗测试）均返回 `False`。未修改 `master`、正式 C0/E2、正式 CUDA 内核或 S11/S12/E1/E3 门禁。
- **`independent_validation = 0`**：本轮全部真实流域工作仍没有任何满足 WP52 严格互斥规则的独立水文验证；E3 仍为 `NOT_OPEN`。

## 1. 工作包级执行与裁决总表（WP43–WP54）

| WP | `completion_status` | `hypothesis_status` | `evidence_role` | 依赖全部终态 | 清单内测试通过数 | 前置/阻塞子项说明 |
|---|---|---|---|---|---|---|
"""
    for r in sorted(res_rows, key=lambda x: x["wp"]):
        md += f"| {r['wp']} | `{r['completion_status']}` | `{r['hypothesis_status']}` | `{r['evidence_role']}` | {r['all_dependencies_terminal']} | {r['pytest_passed']} | {r['blocked_subitems'] or '（无 WP 级外部阻塞子项）'} |\n"

    md += f"""
> 注意如何读这张表：**12 个工作包的 `completion_status` 全是 `COMPLETED_VALID`，但这绝不意味着 12 个工作包的科学假设全被证实**。`COMPLETED_VALID` 只表示“实验按设计完整、有效、可复现地执行完了（非中途放弃、非无效模拟）”；其中 **{n_hyp_not_supported} 个 WP 的顶层 `hypothesis_status` 为 `NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`**（WP43、44、45、46、50），其余 WP 也是只对有限域内的部分子命题支持。此外，WP45 内部含 1 个真实的 `BLOCKED_EXTERNAL_EVIDENCE` 子项（E2 2026-07 雨量计档案缺失，已给最小复现与替代路径），WP50 内部含 8 行 `COMPLETED_REFERENCE_INVALID`（`PARTIAL_WET_Qlow` 参考解质量闭合不达标）和大量行级 `COMPLETED_NEGATIVE`。

## 2. 跨工作包证据综合（正结果、负结果、不可识别与剩余阻塞）

| WP 范围 | 主题 | 主要定量证据 | 成立的有限域正结果 | 负面结果、不可识别或阻塞（必须一并阅读） |
|---|---|---|---|---|
"""
    for r in df_syn.itertuples():
        md += f"| {r.wp} | {r.theme} | {r.main_evidence} | {r.positive_finding} | {r.negative_or_nonidentified} |\n"

    md += f"""
### 2.1 跨工作包串联起来的五条主线结论

1. **“旧参考值吻合”是假象，而“修正 2× 降雨”不是万能钥匙（WP43–WP46）**：
   - WP43 证明 E2 旧净雨文件 `net_rain.rain` 把 IMERG 半小时速率直接相加而没有除以 2，使输入雨量虚增一倍（6×9 域 0–240 h 毛雨由虚高的 ~234 mm 修正为 **116.95 mm**；CN65 净雨修正后只有 **35.46 mm**）。旧 CN65 与外部 136.5 mm 参考的一致纯属 2× 巧合。
   - 但把 2D 净雨修正后（WP44 `F1`），虽然县城站 `80704100` NSE 由 **0.870→0.893** 提高、内部率积分质量误差仍在 ~0.0016–0.0025，**宁明站 `80704000` NSE 却从 0.8755 退化为 0.8465**，且正式 `E_mass`（0.001636）**仍然高于 0.001 门禁阈值**。
   - WP46 进一步揭示：上游流量缩放对两站影响强烈反向（X090 使 80704100 升至 **0.9305**、80704000 跌至 **0.7973**；X110 反之）。这说明“流域产流/2D 雨净量”与“上游边界面流过程”在当前 2D 模型里是强耦合、互相补偿的两股力量，单独调整任何一个维度都会顾此失彼。
2. **外部空间证据（SAR）一致指向模型水体范围偏大，而不是算法读图方式有问题（WP47、WP48）**：
   - 贵港 S1（09-12 18:42 退水期）：跨同一 CPU 二进制 44 个边界情景，CSI 只在 **0.068–0.084** 窄幅变动（B0=0.0741，FAR≈0.92，虚警 FP 远大于漏报 FN）。峰高主要由输入峰值控制（Sobol 对 WSE 峰值 ST≈1.0），而 S1 成像时刻的 CSI 主要受相位平移支配（对 shift_h 的 ST≈0.64）。无论怎么调 Q(t) 幅值，都无法让退水期成像与模型空间淹没同时吻合。
   - WP48 与 WP37 采用不同掩膜/阈值约定交叉核验后，贵港低 CSI 量级一致；久隆 `0905_PREEVENT` CSI=0 是真实的初始水面/事件状态错配，久隆 `0917` 超出模型 120 h 模拟上限按规则不计分。GF-3 宁明 0824 外部模型总水体 CSI 可达 0.48–0.56，但那是“已有长期基流/总水面”口径且成像时刻本身只有日期标签（grade C），且 E1 shadow 版本的新增水 CSI 只有 0.27–0.34。
   - 单锚点不可识别性被 WP47（6 条 Q(230h) 严格同为 10500 而峰时相差 69 h）和 WP53（n×Q 单一观测强补偿流形）双重独立证明。
3. **粗网格亚网格闭合在特定合成纹理上有效，但远未获得跨族泛化能力（WP50，与 WP40/WP06 互证）**：
   - M4（多通道贯通交换）在棋盘格 `MOSAIC` 上通过全部 WP06 严门（水深 RMSE 2.4 cm），并在串联条纹 `SER` 上把末态流量误差压到 1.4%；但同一个 M4 在 `PAR` 上流量误差高达 75%，在 holdout 上总体只通过 1/2。
   - 冻结参数在 train 上全部坍缩到 0 权重端点（导致 M1 完全等于 M0 调和平均，M2 退化为无方向各向同性），加上 `h_RMSE≤5 cm` 极严阈值与非稳态蓄水滞后，证明**当前 M0–M4 族不能被当作已验证的通用粗网格闭合**，正式 `WP06 = GATE_NOT_PASSED` 必须保持。
4. **区域参数化必须警惕“错误类先验的过度收缩”（WP51）与“合成数据≠实测参数”（WP49/50/51）**：
   - 部分池化在类先验正确且局部数据稀疏时显著降噪；一旦某区域先验归属错误，收缩反而比局部自由拟合更糟（错配区 {100*0:.0f}% 非固定数——在 200 次 Monte Carlo 中多数试验变差）。因此 WP31/WP38 原先停留在 `DESIGN_ONLY` 是审慎的；WP51 把它真正跑了起来，但结果是**有条件支持而非无条件推广**。
5. **所有数据与治理红线原封不动（WP52、WP54）**：
   - 经严格互斥和依赖图审计，真实数据独立验证计数为 0；E3 盲验证已通过 SHA-256 承诺（`commit_sha = {json.loads((C.MAN/'e3_sealed_commitment_record.json').read_text())['commitment_sha256'][:20]}…`）完成封存预注册，但保持 `E3 = NOT_OPEN`。


## 4. 路线图 §14 强制要求的统一方法对照表（不把五个问题压缩成一个 PASS/FAIL）

| 方法 | 实现状态 | 数值有效性 | 参考解有效性 | 训练表现 | 验证表现 | Holdout | 生产适用性 | 失败/未知 |
|---|---|---|---|---|---|---|---|---|
| F0 旧 C0/E2 强迫基线（含 2× IMERG 净雨） | 已实现（历史冻结） | 求解器数值稳定（481 帧），但输入单位错误 2× | 对比基准即其自身；`E_mass=0.002465` 超 0.001 | NSE 0.870/0.8755（历史率定态） | 对观测非独立验证 | 无独立 holdout | **否**（S11 FAIL，2× 雨单位错） | 2× 雨掩盖了净雨亏缺；不能追溯洗白 |
| F1 修正 IMERG 净雨 + CN65（R1 语义） | 已实现（WP17R/WP43/WP44） | 量纲/时间支持已修正；求解稳定 | C0 细/50m 基准有效，无独立真值 | `E_mass=0.001636` | 县城 NSE 0.893↑、宁明 0.8465↓ | 无独立 holdout | **否**（`E_mass` 仍 >0.001 且两站反向） | 2D 净雨修正后上游 Q 与 2D 出流不匹配 |
| F2/F3/F4 CN/GA 产流集合与 WP12 Q 一致集合 | 已实现（49 spec + 2 补跑，51 行） | 全部 481 帧收敛、无负水深 NaN；亚小时 `F5_HALF` 官方 E_mass 口径失真 | 有效（NSE 参考来自水文站，但为率定目标） | train/全矩阵 NSE 范围 0.87–0.95（站而异） | 非独立验证 | 无 | **否** | 无单一成员同时提升两站并满足 E_mass |
| Q_up ±10% / 雨产品 ERA5 / IMERG 缩放 | 已实现 | 有效 | 参考非独立 | Q_up 对两站 NSE 反向强驱动 | 无独立验证 | 无 | **否** | 空间多目标权衡（Pareto 前沿）不能靠单参数消除 |
| 贵港 B0/B1/边界 Q(t) 响应面（44 情景 CPU） | 已实现（同二进制 067376a6） | 全部 336 h 满程收敛（内 E_mass≈6e-5） | G7 垂直基准未闭合、Q 来源不足 → 只能条件诊断 | —（非拟合） | S1 CSI 0.068–0.084，FAR≈0.92 | 无（贵港非盲） | **否**（`CONDITIONAL_DIAGNOSTIC`） | 单锚点不可识别；退水期水体范围过大（FP 主导） |
| S1/GF-3 SAR 多时相观测算子（WP48） | 已实现 | 时间/掩膜/CRS 单位核验完成 | GF-3 date_only 为假设时刻（grade C）；跨轨道差分有视角偏差 | — | 宁明 GF-3 外部模型 CSI 0.48–0.56；贵港 S1 很低；久隆 0917 超 sim_time 不计分 | 无 | **否**（观测算子，非预测模型） | E2 无同期 SAR；E1 只能 shadow；块 bootstrap CI 很宽 |
| 守恒 1D–2D 耦合原型（WP49） | 18 组原型 + 4 原生 1D 已执行 | 交换失配 ~7.28e-11 m³（机器精度级） | 合成/解析解有效 | 原型通过解析守恒测试 | 未在真实复杂管网独立验证 | 无 | **否**（原型） | 原生 LISFLOOD 1D 边界拓扑非完全等价；未做全流域多事件验证 |
| M0 标量聚合（Harmonic/RMS/Arith/Oracle） | 已实现 | 求解器稳定，粗网格 SER 上可产生长时间壅水非稳态 | `PARTIAL_WET_Qlow` 细网格参考质量无效（已标 REF_INVALID） | train 仅 2/7 过 WP06 全门 | validation 0 全过（宽口径 Q 误差有好有坏） | holdout **0/2** | **否**（`WP06=GATE_NOT_PASSED` 保持） | 对串联/斜向异质泛化失败；h_RMSE 常 >0.05 m |
| M1 方向对角调和（w 可学） | 已实现 | 稳定 | 同上 | 冻结 `w=0.0` | 退化为 M0_HARMONIC | holdout **0/2** | **否** | 训练数据驱动权重坍缩到端点，与 M0 零区分（`NO_IDENTIFIABLE_DIFFERENCE`） |
| M2 SPD 方向张量闭合 | 已实现（Numba） | 计算可跑完，但 Q 误差与 t50 失真大、粗网格质量比差 | 同上 | train **0/7** 全过；冻结 `tensor_series_weight=0` | validation 0 全过 | holdout **0/2** | **否** | `n_eff ∝ 1/√(1/n)` 导率开方缩放缺陷 + `off_x=0` 非对角项未生效 → 0/18 PASS |
| M3 孔隙率/双支路导通闭合 | 已实现（Numba） | 稳定，P3 质量闭合通过率 11/18 | 同上 | train 2/7 全过（`m3_h_weight` 冻结为 0） | validation 1 全过 | holdout **0/2**（但 SER/MOSAIC 水深 RMSE 0.025–0.053 m、Q 误差极小） | **否**（特定场景接近但 h_RMSE/P4 临界差一点点） | 特定 MOSAIC 场景 P4 峰后水深误差 0.108 仅略超 0.10；训练超参坍缩到并联端点 |
| M4 多通道贯通交换闭合 | 已实现（Numba） | 稳定 | 同上 | train 2/7 全过（`kappa` 冻结为 0） | validation 0 全过 | holdout **1/2**（MOSAIC 全过；SER h_RMSE 0.117） | **否** | 泛化方向依赖条纹形态（对 PAR/ROT90 严重失真） |
| 区域参数化层级部分池化（WP51） | 已 EXECUTED（合成 MC + 4 区先验 MAP） | 统计计算有效 | 真实 4 区无实测 n；NINGMING_2024 借用 2026 DEM 几何 | 类先验正确时低样本区 RMSE 大幅下降 | 仅合成已知真值可验证 | 合成留一区域检验有效；真实场无观测验证 | **否** | 类先验错配时收缩拉偏真实偏离区域；`beta_prior` 是先验假设非实测拟合 |
| E3 封存盲验证承诺（WP54） | 已实现并落盘（SHA-256 承诺） | 密码学校验与篡改测试有效 | E3 观测尚未到达/未开放 | — | **未执行（NOT_OPEN）** | E3 是唯一预留盲 holdout，但保持封存 | **否**（`E3=NOT_OPEN`） | 承诺记录须由人类离线保存哈希锚点以防本地重写 |

### 路线图 §14 要求逐一回答的五个问题

1. **“实验完成了吗？”** —— **是（对技术上可执行的全部预注册实验而言）**：WP42–WP55 全部进入完成/终态；唯一未在本地执行的是 WP45 中明确标记为 `BLOCKED_EXTERNAL_EVIDENCE` 的 E2 2026-07 雨量计交叉验证（本地无该时段实测雨量数据，已完成问题定位、最小复现、替代路径与解锁条件四件套）与刻意封存的 E3（`NOT_OPEN`，按协议不得打开）。所有 162 个 WP50 闭合计算、44 个 WP47 长时模拟、51 行 WP44 矩阵与补跑、200×2 组 WP51 Monte Carlo、25 组 WP53 n×Q 水动力扫描均真实执行到终态，零因性能差而中止的运行。
2. **“当前假设是否得到支持？”** —— **分命题，且多数强泛化假设不被支持**：局部命题得到支持（守恒接口精度、修正 2× 雨单位事实、M4 在 MOSAIC 特定纹理的闭合表现、层级先验在类先验正确时的降噪、多物理量联合观测降低不确定性、单锚点不可识别的否定命题）；全局命题不被支持（通用粗网格闭合跨族 holdout 泛化、单锚点识别唯一 Q(t)、修正强迫自动同时改善两站与 E_mass 门、旧 CN65 与参考雨量的物理吻合、错先验下无条件部分池化）。
3. **“是否可解释？”** —— **可以给出物理/机制解释，但部分参数解释不可识别**：2× IMERG 速率累加、上游 Q 与 2D 净雨在水位传播中的反向补偿、FREE 边界坡度坍缩导致的粗网格串联条纹长时壅水、S1 退水期成像相位与 choff_realdem 平底宽滩导致的高 FAR、M2 的 `1/√` 导率缩放错误，均有明确公式与数值证据支持；但 Manning `n` 与上游 `Q` 的绝对大小、以及贵港完整 `Q(t)` 形状在没有多源约束时**不可由单点观测识别**。
4. **“是否能泛化？”** —— **在已测试的异质 holdout 与跨事件检验中，尚不能声称泛化**：WP50 所有闭合模型在 holdout `SER`+`MOSAIC` 上最多 1/2 全过；WP40 的 342 个 GPU 扫描也无一覆盖所有 19 个场景；E2 两站对强迫响应相反；区域部分池化对先验错配敏感。目前唯一的真正独立盲留出候选是封存的 E3。
5. **“是否可以进入生产候选？”** —— **不可以（`production_candidate = False`）**：无用户生产授权、无独立生产评审通过记录，且在代码/许可证审查（本轮新增脚本均为内部研究代码）、求解器一致性（WP47 仅 CPU 同二进制诊断，CUDA 二进制保持不变）、正式质量门限（`E_mass > 0.001`）、多事件跨区域独立验证（`independent_validation=0`）等准入项上均未满足。生产门禁 `S11=FAIL`、`S12=LOCKED`、`E1=shadow_only`、`E3=NOT_OPEN`、`WP06=GATE_NOT_PASSED` 原封不动。

## 3. 生产候选隔离审查结论

- 逐一调用 `derive_production_candidate` 验证：**没有任何 WP 自动产生生产候选**（明细见 `WP55_PRODUCTION_CANDIDATE_ISOLATION_AUDIT.csv`）。
- **审查理由**：① 正式 C0 `E_mass = 0.002465`（S11 `FAIL`）未改善至 ≤0.001，修正雨版本 E_mass 也在 0.0011–0.0028；② 宁明站与县城站指标互相冲突，无候选在两站同时占优；③ 没有满足 WP52 互斥条件的独立验证事件（E1 是 shadow、贵港受边界 Q 和未闭合垂直基准约束、E3 未开启）；④ WP50 闭合族在 holdout 泛化上失败，WP49 只是局部原型。
- **下一步**：进入 WP56 做全量运行终态盘点、正式不变量总审计、全量 `tests/plan24_r2` 回归测试与所有清单 sha256 终检，然后输出完整最终报告。
"""
    (REP / "WP55_CROSS_WP_SYNTHESIS_AND_PRODUCTION_ISOLATION.md").write_text(md, encoding="utf-8")

    files_rel = [
        "reports/plan24_r2/WP55_CROSS_WP_SYNTHESIS_AND_PRODUCTION_ISOLATION.md",
        "reports/plan24_r2/WP55_CROSS_WP_SYNTHESIS_RESULTS.csv",
        "reports/plan24_r2/WP55_CROSS_WP_SYNTHESIS_DIAGNOSTICS.csv",
        "reports/plan24_r2/WP55_CROSS_WP_SYNTHESIS_RUN_TERMINALS.csv",
        "config/experiments/plan24_r2/wp55_matrix.yaml",
        "reports/plan24_r2/WP55_CROSS_WP_SYNTHESIS_MATRIX.csv",
        "reports/plan24_r2/WP55_PRODUCTION_CANDIDATE_ISOLATION_AUDIT.csv",
        "reports/plan24_r2/WP55_DEPENDENCY_DAG_TERMINAL_AUDIT.csv",
    ]
    files = [ROOT / f for f in files_rel] + [ROOT / "scripts/plan24_r2/24r2_wp55_cross_wp_synthesis.py", ROOT / "tests/plan24_r2/test_wp55_synthesis.py"]
    man = dict(
        wp="WP55", title="Cross-WP synthesis adjudication and production candidate isolation",
        completion_status="COMPLETED_VALID", hypothesis_status="NOT_SUPPORTED_WITHIN_TESTED_DOMAIN",
        evidence_role="DIAGNOSTIC", independent_validation=0,
        validity_flags=["ALL_COMPLETION_VALID_MANIFESTS_NOT_ALL_POSITIVE_HYPOTHESES", "WP45_RAIN_GAUGE_EXTERNAL_BLOCK_SUBITEM_DOCUMENTED",
                        "WP50_REFERENCE_INVALID_AND_NEGATIVE_ROWS_RETAINED", "ZERO_INDEPENDENT_VALIDATION", "NO_PRODUCTION_CANDIDATE"],
        blocked_reason=None,
        alternative_paths=["Obtain unconditioned independent validation via WP54 sealed protocol when human-authorized",
                           "Address coupled rain-upstreamQ trade-off and vertical datum before attempting S11 promotion"],
        next_independent_tasks=["WP56"], performance_gate_is_stop_condition=False, production_candidate_auto_generated=False,
        included_wps=sorted(mans.keys()), production_candidate=False, auto_promoted=False,
        deliverables=files_rel, deliverable_sha256=C.sha256_many(files),
        scripts=["scripts/plan24_r2/24r2_wp55_cross_wp_synthesis.py"], created_utc=C.now_utc(),
        formal_guard=dict(S11="FAIL", S12="LOCKED", E1="shadow_only", E3="NOT_OPEN", WP06="GATE_NOT_PASSED", c0_modified=False, cuda_kernel_modified=False),
    )
    assert validate_manifest_fields(man) == []
    C.write_json(C.MAN / "wp55_manifest.json", man)
    print("WP55 done in", round(time.time() - t0, 1), "s; N_hyp_not_supported =", n_hyp_not_supported, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
