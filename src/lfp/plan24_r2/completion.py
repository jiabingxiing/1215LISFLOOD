"""PLAN24-R2 Experiment Completion-Based 治理状态机（WP42）。

核心区分：
- completion_status：工作包/实验是否按定义完成（COMPLETED_* 均表示研究任务完成）；
- hypothesis_status：科学假设是否被证据支持；
- evidence_role：CALIBRATION / DIAGNOSTIC / INDEPENDENT_VALIDATION / PRODUCTION_CANDIDATE 等；
- 生产准入独立：PRODUCTION_CANDIDATE 只能由独立授权审查产生，不能由研究指标自动推导。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

COMPLETION_STATUSES = {
    "COMPLETED_VALID",
    "COMPLETED_NEGATIVE",
    "COMPLETED_NO_DISTINCTION",
    "COMPLETED_INCONCLUSIVE",
    "COMPLETED_REFERENCE_INVALID",
    "COMPLETED_NUMERICAL_FAILURE",
    "BLOCKED_TECHNICAL",
    "BLOCKED_EXTERNAL_EVIDENCE",
    "BLOCKED_SOLVER_IDENTITY",
    "NOT_RUN",
    "DEFERRED",
}
COMPLETED_STATUSES = {s for s in COMPLETION_STATUSES if s.startswith("COMPLETED_")}
TERMINAL_WP_STATUSES = COMPLETED_STATUSES | {
    "BLOCKED_TECHNICAL", "BLOCKED_EXTERNAL_EVIDENCE", "BLOCKED_SOLVER_IDENTITY", "DEFERRED"
}
HYPOTHESIS_STATUSES = {
    "SUPPORTED_WITHIN_TESTED_DOMAIN",
    "NOT_SUPPORTED_WITHIN_TESTED_DOMAIN",
    "NO_IDENTIFIABLE_DIFFERENCE",
    "UNDERDETERMINED",
    "INVALID_REFERENCE",
    "NOT_TESTED",
}
EVIDENCE_ROLES = {
    "SYNTHETIC_REFERENCE", "DIAGNOSTIC", "CONDITIONAL_DIAGNOSTIC", "CALIBRATION",
    "FORCING", "INDEPENDENT_VALIDATION", "PRODUCTION_CANDIDATE",
}

REQUIRED_MANIFEST_FIELDS = [
    "wp", "completion_status", "hypothesis_status", "evidence_role",
    "validity_flags", "blocked_reason", "next_independent_tasks",
]

# WP42–WP56 依赖 DAG（PLAN24_R2_EXPERIMENT_COMPLETION_BASED_ROADMAP.md §4）
WP_DEPENDENCIES: dict[str, list[str]] = {
    "WP42": [],
    "WP43": ["WP42"],
    "WP44": ["WP43"],
    "WP45": ["WP43"],
    "WP46": ["WP44"],
    "WP47": [],  # 外部依赖 WP26/27/36 已完成
    "WP48": [],  # 外部依赖 WP29/37 已完成
    "WP49": [],  # 外部依赖 WP13/39 已完成
    "WP50": [],  # 外部依赖 WP14/40 已完成
    "WP51": [],  # 外部依赖 WP38 已完成
    "WP52": [],  # 外部依赖 WP18/19/37/41 已完成
    "WP53": ["WP44", "WP47", "WP48"],
    "WP54": ["WP52", "WP53"],
    "WP55": [f"WP{i}" for i in range(43, 55)],
    "WP56": ["WP55"],
}


class PolicyViolation(ValueError):
    """违反 Experiment Completion-Based 或生产隔离规则。"""


def validate_manifest_fields(m: dict[str, Any]) -> list[str]:
    """最小 schema 校验（环境无 jsonschema 包时的确定性实现，并与 schema 文件同步）。"""
    errors: list[str] = []
    for k in REQUIRED_MANIFEST_FIELDS:
        if k not in m:
            errors.append(f"missing required field: {k}")
    if "completion_status" in m and m["completion_status"] not in COMPLETION_STATUSES:
        errors.append(f"invalid completion_status: {m['completion_status']}")
    if "hypothesis_status" in m and m["hypothesis_status"] not in HYPOTHESIS_STATUSES:
        errors.append(f"invalid hypothesis_status: {m['hypothesis_status']}")
    if "evidence_role" in m and m["evidence_role"] not in EVIDENCE_ROLES:
        errors.append(f"invalid evidence_role: {m['evidence_role']}")
    if "validity_flags" in m and not isinstance(m["validity_flags"], list):
        errors.append("validity_flags must be list")
    if "next_independent_tasks" in m and not isinstance(m["next_independent_tasks"], list):
        errors.append("next_independent_tasks must be list")
    if m.get("completion_status") in {"BLOCKED_TECHNICAL", "BLOCKED_EXTERNAL_EVIDENCE", "BLOCKED_SOLVER_IDENTITY"}:
        if not m.get("blocked_reason"):
            errors.append("blocked status requires non-empty blocked_reason")
        if not m.get("alternative_paths"):
            errors.append("blocked status requires alternative_paths")
    return errors


def load_schema(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def check_stop_decision(*, completion_status: str, downstream_wp: str,
                        remaining_ready_tasks: list[str]) -> dict:
    """判定一次停止是否合法；负面结果/未达性能门限不构成停止理由。"""
    if downstream_wp in WP_DEPENDENCIES and remaining_ready_tasks:
        return {
            "allowed_to_stop_globally": False,
            "reason": f"independent executable tasks remain: {remaining_ready_tasks}",
            "continue_with": remaining_ready_tasks,
        }
    return {
        "allowed_to_stop_globally": True,
        "reason": "no remaining independent executable tasks in ready set",
        "continue_with": [],
    }


def blocked_releases_dependents(wp: str, statuses: dict[str, str]) -> dict[str, Any]:
    """BLOCKED_TECHNICAL 仅阻塞真正依赖该 WP 未满足物理前提的任务，不阻塞非依赖任务。

    对路线图 DAG：若某下游 WP 依赖 wp，且 wp 仅处于 BLOCKED_*，则下游能否执行由
    `physically_dependent` 参数决定——这里返回明确拆分。
    """
    dependents = [w for w, deps in WP_DEPENDENCIES.items() if wp in deps]
    independent = [w for w in WP_DEPENDENCIES if w != wp and w not in dependents]
    return {
        "blocked_wp": wp,
        "blocked_dependents": dependents,
        "released_independent_tasks": independent,
        "global_stop": False,
    }


def derive_production_candidate(research_manifest: dict, user_authorization: str | None = None,
                                production_review: dict | None = None) -> dict:
    """生产候选不能从研究指标自动生成。只有显式用户授权 + 独立审查通过才返回 True。"""
    metrics = research_manifest.get("metrics", {})
    metric_pass = bool(metrics.get("emass_pass")) and all(
        v.get("nse_rise", 0) >= 0.70 and v.get("rmse_rise_m", 999) <= 0.30
        for v in metrics.get("stations", {}).values()
    )
    auto_allowed = bool(user_authorization) and bool(production_review and production_review.get("approved"))
    return {
        "metric_gate_would_pass": metric_pass,
        "auto_promoted": False,
        "production_candidate": auto_allowed,
        "evidence_role": "PRODUCTION_CANDIDATE" if auto_allowed else research_manifest.get("evidence_role", "DIAGNOSTIC"),
        "reason": ("explicit user authorization and independent production review present"
                   if auto_allowed else
                   "research metrics never auto-generate PRODUCTION_CANDIDATE; formal S11/S12/E1/E3 unchanged"),
    }


def compute_ready_set(statuses: dict[str, str]) -> list[str]:
    """基于依赖 DAG 计算当前 READY 的工作包（依赖达到终态即可释放研究依赖；
    COMPLETED_NEGATIVE 与 COMPLETED_VALID 同等释放下游研究）。"""
    ready = []
    for wp in sorted(WP_DEPENDENCIES):
        st = statuses.get(wp, "NOT_RUN")
        if st in TERMINAL_WP_STATUSES:
            continue
        deps = WP_DEPENDENCIES[wp]
        if all(statuses.get(d) in TERMINAL_WP_STATUSES for d in deps):
            ready.append(wp)
    return ready
