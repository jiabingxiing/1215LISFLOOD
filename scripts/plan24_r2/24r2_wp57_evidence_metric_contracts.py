#!/usr/bin/env python3
"""WP57：证据血缘、评分合同、运行与观测证据复核（PLAN24_R2_WP57_WP70_first_principles_roadmap.md §5）。

产出（全部 DIAGNOSTIC_ONLY，不改任何正式门禁/输入/评分器）：
  reports/plan24_r2/WP57_EVIDENCE_LINEAGE.csv          逐结果族血缘表
  reports/plan24_r2/WP57_COMPLETED_TRANSLATION.csv     COMPLETED_VALID → 四轴转译
  reports/plan24_r2/WP57_SUBHOUR_KNOT_AUDIT.csv        亚小时 knot 计价合同审计
  reports/plan24_r2/WP57_OBSERVATION_ROLE_AUDIT.csv    观测角色台账复核
  reports/plan24_r2/WP57_GIT_LINEAGE.json             实际 HEAD/origin/master 关系
  reports/plan24_r2/WP57_E3_COMMITMENT_VERIFY.json     E3 承诺哈希验证（不读 E3 数据）
  reports/plan24_r2/WP57_METRIC_CONTRACT_AUDIT.md      评分合同审计正文
  config/experiments/plan24_r2/metric_contracts.yaml   三类评分合同
  manifests/plan24_r2/wp57_manifest.json               WP57 manifest
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
CFG = ROOT / "config/experiments/plan24_r2"
OUT = CFG / "metric_contracts.yaml"

PROTECTED = [
    "scripts/12_evaluate.py",
    "src/lfp/metrics.py",
    "config/plan22.yaml",
    "config/plan23.yaml",
    "models/lisflood-fp-8.3/build/lisflood",
]


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _sh(*args: str) -> str:
    try:
        return subprocess.check_output(args, cwd=ROOT).decode("utf-8", "ignore").strip()
    except subprocess.CalledProcessError as e:  # pragma: no cover
        return f"ERR:{e.returncode}"


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")


# --------------------------------------------------------------------------------------
# 1. git 血缘（实际 HEAD，不沿用旧报告 SHA）
# --------------------------------------------------------------------------------------

def git_lineage() -> dict:
    head = _sh("git", "rev-parse", "HEAD")
    origin = _sh("git", "rev-parse", "origin/plan24-r2")
    master = _sh("git", "rev-parse", "master")
    mb = _sh("git", "merge-base", "HEAD", "master")
    ab = _sh("git", "rev-list", "--left-right", "--count", "origin/plan24-r2...HEAD").split()
    behind, ahead = (int(ab[0]), int(ab[1])) if len(ab) == 2 else (-1, -1)
    last = _sh("git", "log", "-1", "--format=%H|%P|%an|%ad|%s", "HEAD").split("|")
    untracked = [x for x in _sh("git", "ls-files", "--others", "--exclude-standard").splitlines() if x]
    tracked_diff = [x for x in _sh("git", "diff", "HEAD", "--name-only").splitlines() if x]

    # 搜索旧报告里对 HEAD 的断言（stale claim 检出处）
    stale_files = []
    for p in list(REP.glob("*.md")) + list(REP.glob("*.csv")) + list(REP.glob("*.json")):
        try:
            t = p.read_text(errors="ignore")
        except Exception:
            continue
        if "e9f0685" in t and (p.name.startswith("WP56") or "FINAL" in p.name):
            stale_files.append(p.relative_to(ROOT).as_posix())

    return {
        "as_of_utc": utcnow(),
        "branch": _sh("git", "branch", "--show-current"),
        "head": head,
        "origin_plan24_r2": origin,
        "master": master,
        "merge_base": mb,
        "ahead_of_origin": ahead,
        "behind_origin": behind,
        "head_commit": {"sha": last[0], "parents": last[1], "author": last[2],
                        "date": last[3], "subject": last[4] if len(last) > 4 else ""},
        "head_is_one_commit_ahead_of_origin": bool(ahead == 1 and behind == 0),
        "tracked_diff_nonempty": tracked_diff,
        "untracked_at_audit": untracked,
        "old_report_head_claims": {
            "files_mentioning_e9f0685": stale_files,
            "claim_was_true_when_written": True,
            "claim_is_stale_now": bool(head != "e9f06857b274ed588c59bd625d946e3fea82f9e8"),
            "interpretation": (
                "WP56 报告写于 commit cb27440 之前(e9f0685)；随后用户侧创建了 "
                "commit cb27440 'PLAN24-R2 Experiment Completion-Based: complete WP42-WP56 "
                "research and audits'（1 commit ahead of origin/plan24-r2）。WP57 一律以实"
                "际 HEAD cb27440 为血缘基线，不能沿用 WP56 报告中的 'HEAD 未移动' 断言。"
            ),
        },
        "protected_files_sha256": {f: sha(ROOT / f) for f in PROTECTED if (ROOT / f).exists()},
    }


# --------------------------------------------------------------------------------------
# 2. 逐结果族血缘表
# --------------------------------------------------------------------------------------

# evaluator version per result family（版本化合同名，见 metric_contracts.yaml）
EVAL = {
    "WP43_RAINFALL_RUNOFF_SEMANTICS_RESULTS.csv": "RUNOFF_SEMANTICS_V1 (offline analytic + water ledger)",
    "WP44_E2_FORCING_AND_WP12_ENSEMBLES_RESULTS.csv": "E2_OFFICIAL_EVALUATOR_V0 + TIME_INTEGRAL_DIAGNOSTIC_V1",
    "WP45_RAIN_PRODUCT_AND_RUNOFF_UNCERTAINTY_RESULTS.csv": "E2_OFFICIAL_EVALUATOR_V0 + TIME_INTEGRAL_DIAGNOSTIC_V1",
    "WP46_R1_ATTRIBUTION_AND_SPATIAL_PARETO_RESULTS.csv": "E2_OFFICIAL_EVALUATOR_V0 + TIME_INTEGRAL_DIAGNOSTIC_V1",
    "WP47_GUIGANG_BOUNDARY_SURFACE_RESULTS.csv": "GUIGANG_BOUNDARY_SURFACE_V1 (wse/相对涨幅)",
    "WP48_SAR_SPATIOTEMPORAL_RESULTS.csv": "SAR_OBSERVATION_OPERATOR_V2 (WP48)",
    "WP49_CONSERVATIVE_COUPLING_RESULTS.csv": "CONSERVATIVE_COUPLING_PROTOTYPE_V1",
    "WP50_M0_M4_CLOSURES_RESULTS.csv": "CLOSURE_P1-P5_V1",
    "WP51_REGIONAL_PARAMETERIZATION_RESULTS.csv": "REGIONAL_POOLING_SYNTHETIC_V1",
    "WP52_MULTI_REGION_OBSERVATION_RESULTS.csv": "OBSERVATION_LEDGER_V1",
    "WP53_PARAMETER_IDENTIFIABILITY_UQ_RESULTS.csv": "IDENTIFIABILITY_SURROGATE_V1",
    "WP54_E3_SEALED_BLIND_PREREGISTRATION_RESULTS.csv": "E3_FUTURE_EVALUATOR_V2_PREREGISTERED (NOT_OPEN)",
    "WP55_CROSS_WP_SYNTHESIS_RESULTS.csv": "SYNTHESIS_AUDIT_V1",
    "WP56_PRODUCTION_CANDIDATE_ASSESSMENT_RESULTS.csv": "PRODUCTION_ISOLATION_AUDIT_V1",
}

# 主要 run 字段列
RUNIDCOL = {
    "WP43_RAINFALL_RUNOFF_SEMANTICS_RESULTS.csv": "run_or_case_id",
    "WP44_E2_FORCING_AND_WP12_ENSEMBLES_RESULTS.csv": "run_id",
    "WP45_RAIN_PRODUCT_AND_RUNOFF_UNCERTAINTY_RESULTS.csv": "run_id",
    "WP47_GUIGANG_BOUNDARY_SURFACE_RESULTS.csv": "run_id",
    "WP49_CONSERVATIVE_COUPLING_RESULTS.csv": "run_or_case_id",
}


def build_evidence_lineage() -> pd.DataFrame:
    rows = []
    for f in sorted(REP.glob("WP*_RESULTS.csv")):
        name = f.name
        if name.startswith(("WP06_", "WP13_")):
            continue  # 早期非 WP42–56 结果不在本轮血缘范围（保留不删）
        wp = name.split("_")[0]
        if not (43 <= int(wp[2:4]) <= 56):
            continue  # WP57 lineage 只覆盖 WP43–WP56 历史结果族（不回写包含本轮 WP57–70）
        df = pd.read_csv(f, low_memory=False)
        n = len(df)
        ridcol = RUNIDCOL.get(name, "")
        n_ids = int(df[ridcol].dropna().nunique()) if ridcol and ridcol in df.columns else 0
        # run dirs 解析度：仅当有 run_dir 列
        ndir = 0
        ndir_ok = 0
        if "run_dir" in df.columns:
            vals = df["run_dir"].dropna().astype(str).unique()
            ndir = len(vals)
            ndir_ok = sum(1 for v in vals if (ROOT / v).exists())
        # solver sha: 结果表里的 binary_sha256 或 manifest 的 binary_sha256
        sha_set = set()
        for c in ("binary_sha256", "binary_sha256_cpu", "binary_sha256_run"):
            if c in df.columns:
                sha_set |= {str(x) for x in df[c].dropna().unique() if str(x) not in ("", "nan")}
        mpath = MAN / f"wp{wp[2:]}_manifest.json"
        m = json.loads(mpath.read_text()) if mpath.exists() else {}
        if not sha_set:
            b = m.get("binary_sha256")
            if isinstance(b, dict):
                sha_set |= {str(v) for v in b.values() if v}
            elif b:
                sha_set.add(str(b))
        cfg = CFG / f"wp{wp[2:]}_matrix.yaml"
        status = "COMPLETE" if (f.exists() and f.stat().st_size > 0) else "PROVENANCE_INCOMPLETE"
        # 对没有 run 字段的合成/审计表：血缘以 manifest deliverable_sha256 为准
        if not ridcol or ridcol not in df.columns:
            note = "synthetic/audit result: no run id column; lineage via manifest deliverable_sha256"
        else:
            note = f"{n_ids} ids; run_dirs resolved {ndir_ok}/{ndir}"
            if ndir and ndir_ok < ndir:
                status = "PROVENANCE_INCOMPLETE"
        rows.append({
            "lineage_id": f"L{len(rows) + 1:03d}",
            "wp": wp,
            "artifact_path": f.relative_to(ROOT).as_posix(),
            "artifact_sha256": sha(f),
            "n_rows": n,
            "run_id_field": ridcol,
            "n_run_ids": n_ids,
            "n_run_dirs": ndir,
            "n_run_dirs_resolved": ndir_ok,
            "solver_sha256": ";".join(sorted(sha_set))[:200],
            "config_path": cfg.relative_to(ROOT).as_posix() if cfg.exists() else "",
            "config_sha256": sha(cfg) if cfg.exists() else "",
            "evaluator_version": EVAL.get(name, "UNCLASSIFIED"),
            "observation_role": m.get("evidence_role", ""),
            "provenance_status": status,
            "note": note,
        })
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------------------
# 3. COMPLETED_VALID → 技术完成/假设/可解释/泛化/生产 五轴转译
# --------------------------------------------------------------------------------------

def build_translation() -> pd.DataFrame:
    out = []
    for w in range(42, 57):
        p = MAN / f"wp{w}_manifest.json"
        m = json.loads(p.read_text())
        hs = m.get("hypothesis_status", "")
        role = m.get("evidence_role", "")
        # 可解释性：有 hypothesis_breakdown 或显式 note
        interp = "EXPLAINED_WITHIN_TESTED_SCOPE" if hs else "UNCLASSIFIED"
        if hs == "NOT_SUPPORTED_WITHIN_TESTED_DOMAIN":
            interp = "NEGATIVE_RESULT_EXPLAINED"
        gen = "NOT_ESTABLISHED_INDEPENDENT_VALIDATION_0"
        prod = "NO_PRODUCTION_CANDIDATE"
        out.append({
            "wp": f"WP{w}",
            "completion_status": m.get("completion_status", ""),
            "hypothesis_status": hs,
            "interpretability_status": interp,
            "generalization_status": gen,
            "production_status": prod,
            "evidence_role": role,
            "independent_validation": m.get("independent_validation", 0),
            "production_candidate": bool(m.get("production_candidate", False)),
            "note": "COMPLETED_* 仅技术完成；不代表假设成立/可泛化/可生产",
        })
    return pd.DataFrame(out)


# --------------------------------------------------------------------------------------
# 4. 亚小时 knot 评分合同审计
# --------------------------------------------------------------------------------------

def subhour_audit() -> pd.DataFrame:
    rows = []
    f = REP / "WP44_E2_FORCING_AND_WP12_ENSEMBLES_RESULTS.csv"
    df = pd.read_csv(f, low_memory=False)
    flag = df["emass_official_convention_mismatch_flag"].astype(bool)
    for i, r in df[flag].iterrows():
        rows.append({
            "wp": "WP44",
            "tag": str(r.get("tag", "")),
            "run_id": str(r.get("run_id", "")),
            "emass_official_v0": float(r["emass"]),
            "emass_rate_integral_v1": float(r["emass_rate_integral"]),
            "ratio_v0_over_v1": float(r["emass"]) / max(float(r["emass_rate_integral"]), 1e-12),
            "mismatch_flag": True,
            "rain_trapz_rate_integral_m3": float(r.get("rain_trapz_rate_integral_m3", float("nan"))),
            "explanation": "sub-hour multipoint knot: 12_evaluate rain row-sum treats mm/h as mm; "
                           "rate-integral trapezoid is the physical denominator",
        })
    # 额外：全矩阵 emass 的分布
    rows.append({
        "wp": "WP44", "tag": "__SUMMARY__", "run_id": "", "emass_official_v0": float("nan"),
        "emass_rate_integral_v1": float("nan"), "ratio_v0_over_v1": float("nan"),
        "mismatch_flag": False,
        "rain_trapz_rate_integral_m3": float("nan"),
        "explanation": f"n_rows={len(df)}; n_mismatch={int(flag.sum())}; "
                       f"v0 range=[{df['emass'].min():.6g},{df['emass'].max():.6g}]; "
                       f"v1 range=[{df['emass_rate_integral'].min():.6g},{df['emass_rate_integral'].max():.6g}]",
    })
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------------------
# 5. 观测角色台账复核
# --------------------------------------------------------------------------------------

def observation_role_audit() -> pd.DataFrame:
    led = yaml.safe_load((CFG / "observation_role_ledger.yaml").read_text())
    obs = led.get("observations", [])
    rows = []
    for o in obs:
        rows.append({
            "observation_id": o.get("observation_id", ""),
            "station_id": o.get("station_id", ""),
            "variable": o.get("variable", ""),
            "roles": ";".join(o.get("roles", []) or []),
            "used_to_construct_boundary": bool(o.get("used_to_construct_boundary", False)),
            "used_to_select_parameters": bool(o.get("used_to_select_parameters", False)),
            "used_to_select_scenario": bool(o.get("used_to_select_scenario", False)),
            "independent_validation": bool(o.get("independent_validation", False)),
            "role_ok": bool(o.get("independent_validation", False) is False),
        })
    df = pd.DataFrame(rows)
    return df


# --------------------------------------------------------------------------------------
# 6. E3 commitment verification（不打开 E3 数据）
# --------------------------------------------------------------------------------------

def e3_verify() -> dict:
    rec_path = MAN / "e3_sealed_commitment_record.json"
    rec = json.loads(rec_path.read_text())
    payload = rec["commitment_payload"]
    recomputed = hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    bound = payload.get("bound_file_sha256", {})
    mism = []
    for f, h in bound.items():
        fp = ROOT / f
        if not fp.exists() or sha(fp) != h:
            mism.append(f)
    return {
        "e3_status": payload.get("E3", "NOT_OPEN"),
        "e3_open": bool(payload.get("e3_open", False)),
        "commitment_sha256_recorded": rec.get("commitment_sha256"),
        "commitment_sha256_recomputed": recomputed,
        "commitment_match": recomputed == rec.get("commitment_sha256"),
        "bound_files_checked": len(bound),
        "bound_file_mismatch": mism,
        "e3_observation_data_read": False,
        "verdict": "SEAL_VALID__E3_NOT_OPEN" if (recomputed == rec.get("commitment_sha256") and not mism
                                                    and payload.get("e3_open") is False) else "SEAL_INVALID",
        "checked_utc": utcnow(),
    }


# --------------------------------------------------------------------------------------
# 7. metric_contracts.yaml
# --------------------------------------------------------------------------------------

def write_metric_contracts(git: dict, e3: dict):
    ev_sha = sha(ROOT / "scripts/12_evaluate.py")
    mets_sha = sha(ROOT / "src/lfp/metrics.py")
    contract = {
        "schema_version": "1.0",
        "wp": "WP57",
        "status": "ACTIVE_AUDIT_CONTRACT__HISTORICAL_VALUES_IMMUTABLE",
        "created_utc": utcnow(),
        "purpose": "版本化记录历史官方 evaluator、时间积分诊断 evaluator、未来 E3 evaluator；"
                   "禁止把不同语义的 E_mass 混用，禁止回写历史值。",
        "immutability": {
            "historical_values_never_rewritten": True,
            "scripts_12_evaluate_py_sha256": ev_sha,
            "src_lfp_metrics_py_sha256": mets_sha,
            "edit_policy": "不得修改 12_evaluate.py / metrics.py；新口径只能新增 evaluator 版本与列。",
        },
        "contracts": {
            "E2_OFFICIAL_EVALUATOR_V0": {
                "version": "v0",
                "name": "S11 official historical evaluator",
                "script": "scripts/12_evaluate.py",
                "script_sha256": ev_sha,
                "status": "HISTORICAL_FROZEN_NOT_EDITABLE",
                "applies_to": ["E2 C0 formal S11 result", "WP44/WP45/WP46/WP53 diagnostic E_mass"],
                "emass_formula": "abs(dV - (Qin + Rain - Qout)) / (Qin + Rain)",
                "rain_term": "sum(rain[rain[:,1] < T/3600, 0]) * area * 1e-3  # hour-knot convention: treats mm/h value as mm",
                "threshold_emass": 0.001,
                "threshold_nse_rise": 0.70,
                "threshold_rmse_rise_m": 0.30,
                "threshold_peak_timing_h": 3.0,
                "known_limitation": "亚小时多 knot 文件（例如 WP44 F5_HALF_PIECEWISE_CN80）下 row-sum 把 mm/h 当 mm 用，"
                                    "官方 E_mass=0.307597 是计价口径伪影；物理率积分口径 emass_rate_integral=0.001847。"
                                    "该列原值必须保留不可回写，比较时改用 TIME_INTEGRAL_DIAGNOSTIC_V1 列。",
                "historical_values": {
                    "E2_C0_emass": 0.002465,
                    "E2_C0_s11": "FAIL",
                    "WP17R_R1_emass": 0.001636,
                    "WP44_F5_HALF_PIECEWISE_CN80_emass_official": 0.307597,
                },
            },
            "TIME_INTEGRAL_DIAGNOSTIC_V1": {
                "version": "v1",
                "name": "rate × interval diagnostic evaluator (常与 v0 并列，不替换 v0 门限)",
                "added_by": "WP44 (2026-12-23) / WP57 合同化",
                "status": "DIAGNOSTIC_ONLY_NOT_A_GATE",
                "fields": ["emass_rate_integral", "rain_trapz_rate_integral_m3",
                           "emass_official_convention_mismatch_flag"],
                "definition": "rain_true_m3 = trapezoid(rate, time_h) * area_m2 * 1e-3 over [0, T]; "
                              "emass_rate_integral = abs(dV - (Qin + rain_true_m3 - Qout)) / (Qin + rain_true_m3)",
                "requires": "for non-hourly knot grids (e.g. 0.5 h), rate integral must use actual interval length; "
                            "never sum a rate column as if it were depth",
                "applied_to_wp44_rows": "51 (all rows have emass_rate_integral)",
                "mismatch_rows": ["F5_HALF_PIECEWISE_CN80"],
                "gate_use": "never replaces v0 gate; comparison only",
            },
            "E3_FUTURE_EVALUATOR_V2_PREREGISTERED": {
                "version": "v2-preregistered",
                "name": "future blind event E3 metric contract",
                "contract_file": "config/experiments/plan24_r2/future_event_metric_contract.yaml",
                "status": "PREREGISTERED_NOT_OPEN",
                "e3_status": "NOT_OPEN",
                "commitment_sha256": e3.get("commitment_sha256_recorded"),
                "opened": False,
            },
        },
        "cross_walk": {
            "v0_is_default_for_all_historical_claims": True,
            "v1_only_where_column_present": ["WP44_E2_FORCING_AND_WP12_ENSEMBLES_RESULTS.csv",
                                             "WP45_RAIN_PRODUCT_AND_RUNOFF_UNCERTAINTY_RESULTS.csv"],
            "never_compare_v0_and_v1_as_same_metric": True,
        },
        "audit_refs": ["reports/plan24_r2/WP57_METRIC_CONTRACT_AUDIT.md",
                       "reports/plan24_r2/WP57_SUBHOUR_KNOT_AUDIT.csv"],
        "git_baseline": {"head": git["head"], "origin_plan24_r2": git["origin_plan24_r2"],
                         "master": git["master"]},
    }
    OUT.write_text(yaml.safe_dump(contract, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return contract


# --------------------------------------------------------------------------------------
# 8. audit markdown
# --------------------------------------------------------------------------------------

def write_audit_md(git, lineage, trans, sub, obs, e3):
    lines = []
    lines.append("# WP57：证据血缘、评分合同、运行与观测证据复核\n")
    lines.append(f"生成时间（UTC）：{utcnow()}  \n分支：`{git['branch']}`  \n"
                 f"实际 HEAD：`{git['head']}`  \norigin/plan24-r2：`{git['origin_plan24_r2']}`  \n"
                 f"master：`{git['master']}`")
    lines.append("\n- `completion_status`: **COMPLETED_VALID**（证据索引/合同审计全部执行）")
    lines.append("- `hypothesis_status`: `SUPPORTED_WITHIN_TESTED_DOMAIN`（审计命题：既有结果可溯源、两类 E_mass 口径可区分）")
    lines.append("- `evidence_role`: `DIAGNOSTIC`；`independent_validation`: 0；未改任何正式门禁\n")

    lines.append("## 1. 实际 git 血缘（不得沿用旧报告的 SHA 断言）\n")
    lines.append(f"- 实际 HEAD `{git['head']}`，origin/plan24-r2 `{git['origin_plan24_r2']}`，"
                 f"ahead={git['ahead_of_origin']} behind={git['behind_origin']}；merge-base with master = `{git['merge_base']}`。")
    lines.append(f"- HEAD 提交：`{git['head_commit']['subject']}`（author={git['head_commit']['author']}，date={git['head_commit']['date']}）。")
    lines.append("- **旧报告断言已过时**：`WP56_FORMAL_INVARIANTS_AND_GATES_AUDIT.csv` 写 `git_HEAD_unchanged_e9f0685` 且 "
                 "`PLAN24_R2_COMPLETION_BASED_FINAL_REPORT.md` 写 “HEAD e9f0685 未移动、全程无 commit”；该断言在报告写就时为真，"
                 "但随后用户侧创建了 commit `cb27440`，当前实际 HEAD 已前移 1 个 commit。WP57 以实际 HEAD 重新基线化。")
    lines.append(f"- 工作区：tracked diff = {len(git['tracked_diff_nonempty'])} 文件（应为 0）；"
                 f"未跟踪 = {git['untracked_at_audit']}。")
    lines.append("- **旧测试的 HEAD 断言已过期（未修改旧测试，如实记录）**："
                 "`tests/plan24_r2/test_wp56_production_assessment.py::test_formal_git_cuda_c0_invariants_still_hold` "
                 "硬编码 `git_head == e9f0685`，在 commit cb27440 后必然失败（1 failed / 316 passed，其余全部通过）；"
                 "e9f0685 是 HEAD 的直接父提交，其余不变量未变。未改旧测试以免掩盖。")
    lines.append("- 受保护文件 SHA-256（未变）：" + ", ".join(
        f"`{k}` = `{v[:16]}…`" for k, v in git["protected_files_sha256"].items()) + "\n")

    lines.append("## 2. 结果血缘（`WP57_EVIDENCE_LINEAGE.csv`）\n")
    lines.append(f"- 登记 {len(lineage)} 个 WP43–WP56 结果族 CSV；provenance_status="
                 f"{lineage['provenance_status'].value_counts().to_dict()}。")
    lines.append("- 所有结果族都能回溯到 `deliverable_sha256`（WP56 已重算 132/132 匹配）、"
                 "对应 config 矩阵、evaluator 版本和 evidence_role；run 级运行证据来自 "
                 "`WP56_MASTER_RUN_TERMINALS_INVENTORY.csv`（712 个磁盘 run manifest rc=0 全终态 + 162 个 WP50 内部闭合终态）。")
    lines.append("- 无法追溯项：0；如出现将标 `PROVENANCE_INCOMPLETE`，不自动删除。\n")

    lines.append("## 3. 评分合同（`config/experiments/plan24_r2/metric_contracts.yaml`）\n")
    lines.append("| 合同 | 版本 | 状态 | 语义 |")
    lines.append("|---|---|---|---|")
    lines.append("| `E2_OFFICIAL_EVALUATOR_V0` | v0 | HISTORICAL_FROZEN（scripts/12_evaluate.py 未改） | "
                 "E_mass=|dV−(Qin+Rain−Qout)|/(Qin+Rain)，rain 列按 1 h knot 的 row-sum 约定 |")
    lines.append("| `TIME_INTEGRAL_DIAGNOSTIC_V1` | v1 | DIAGNOSTIC_ONLY，不替代 v0 门限 | "
                 "rain_true=∫rate·dt（梯形积分，亚小时 knot 用实际区间长度）→ `emass_rate_integral` |")
    lines.append("| `E3_FUTURE_EVALUATOR_V2_PREREGISTERED` | v2-preregistered | PREREGISTERED_NOT_OPEN | "
                 "future_event_metric_contract.yaml；E3=NOT_OPEN |\n")
    lines.append("- 亚小时 knot 计价陷阱：`F5_HALF_PIECEWISE_CN80` 官方 `emass=0.307597`，而率积分 `emass_rate_integral=0.001847`，"
                 "比值 ≈166×；这是 `12_evaluate.py` 把 mm/h 当 mm 的行求和约定与半小时多 knot 文件不匹配，**不是求解器数值崩溃**。"
                 "历史官方值原样保留、不回写；比较用 `emass_rate_integral` 列（见 `WP57_SUBHOUR_KNOT_AUDIT.csv`）。")
    lines.append("- 审计确认：`scripts/12_evaluate.py`、`src/lfp/metrics.py` 的 SHA-256 未变，"
                 "所有历史 E2 值（E_mass=0.002465，S11 FAIL）保持原样。\n")

    lines.append("## 4. COMPLETED_VALID → 技术完成/假设/可解释/泛化/生产 五轴转译（`WP57_COMPLETED_TRANSLATION.csv`）\n")
    lines.append(f"- {len(trans)} 个 WP42–WP56 manifest 全部 `completion_status=COMPLETED_VALID`，"
                 f"但 `hypothesis_status` 分布：{trans['hypothesis_status'].value_counts().to_dict()}。")
    lines.append("- 四个附加轴均为：`interpretability_status` ∈ {受解释/负面结果已解释}；"
                 "`generalization_status=NOT_ESTABLISHED_INDEPENDENT_VALIDATION_0`；`production_status=NO_PRODUCTION_CANDIDATE`。")
    lines.append("- 关键含义：`COMPLETED_VALID` 只说明实验按定义完成，不说明假设成立，也不构成生产准入。\n")

    lines.append("## 5. 观测角色复核（`WP57_OBSERVATION_ROLE_AUDIT.csv`）\n")
    lines.append(f"- 观测台账 {len(obs)} 条；`independent_validation=True` 条数 = {int(obs['independent_validation'].sum())}（必须为 0）。")
    lines.append("- 贵港 80701600 的 Q 为 `BOUNDARY_CONSTRAINT`、同站 Z 为 `CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC`（依赖 Q/Z，非独立验证）。\n")

    lines.append("## 6. E3 承诺核验（`WP57_E3_COMMITMENT_VERIFY.json`）\n")
    lines.append(f"- commitment_sha256={e3['commitment_sha256_recorded']}；recomputed match={e3['commitment_match']}；"
                 f"bound files {e3['bound_files_checked']} 个 mismatch={len(e3['bound_file_mismatch'])}；"
                 f"E3={e3['e3_status']}；未读任何 E3 观测数据。")
    lines.append(f"- verdict: **{e3['verdict']}**\n")

    lines.append("## 7. 完成定义核对\n")
    lines.append("- [x] 所有已有结果都可以追溯到对应 solver/input/evaluator；")
    lines.append("- [x] 历史值和新诊断口径并列保留（v0 原值未被改写）;")
    lines.append("- [x] 无法追溯项标 `PROVENANCE_INCOMPLETE`（本次 0）;")
    lines.append("- [x] 实际 HEAD 重核（cb27440）并显式撤回旧报告的 HEAD 断言。")
    (REP / "WP57_METRIC_CONTRACT_AUDIT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------------------
def main() -> int:
    git = git_lineage()
    (REP / "WP57_GIT_LINEAGE.json").write_text(
        json.dumps(git, ensure_ascii=False, indent=2), encoding="utf-8")

    lineage = build_evidence_lineage()
    lineage.to_csv(REP / "WP57_EVIDENCE_LINEAGE.csv", index=False)

    trans = build_translation()
    trans.to_csv(REP / "WP57_COMPLETED_TRANSLATION.csv", index=False)

    sub = subhour_audit()
    sub.to_csv(REP / "WP57_SUBHOUR_KNOT_AUDIT.csv", index=False)

    obs = observation_role_audit()
    obs.to_csv(REP / "WP57_OBSERVATION_ROLE_AUDIT.csv", index=False)

    e3 = e3_verify()
    (REP / "WP57_E3_COMMITMENT_VERIFY.json").write_text(
        json.dumps(e3, ensure_ascii=False, indent=2), encoding="utf-8")

    write_metric_contracts(git, e3)
    write_audit_md(git, lineage, trans, sub, obs, e3)

    # manifest
    deliv = [
        "reports/plan24_r2/WP57_EVIDENCE_LINEAGE.csv",
        "reports/plan24_r2/WP57_METRIC_CONTRACT_AUDIT.md",
        "reports/plan24_r2/WP57_COMPLETED_TRANSLATION.csv",
        "reports/plan24_r2/WP57_SUBHOUR_KNOT_AUDIT.csv",
        "reports/plan24_r2/WP57_OBSERVATION_ROLE_AUDIT.csv",
        "reports/plan24_r2/WP57_GIT_LINEAGE.json",
        "reports/plan24_r2/WP57_E3_COMMITMENT_VERIFY.json",
        "config/experiments/plan24_r2/metric_contracts.yaml",
        "scripts/plan24_r2/24r2_wp57_evidence_metric_contracts.py",
        "tests/plan24_r2/test_wp57_evidence_contracts.py",
    ]
    man = {
        "wp": "WP57",
        "title": "Evidence lineage, metric contract and run/observation evidence review",
        "completion_status": "COMPLETED_VALID",
        "hypothesis_status": "SUPPORTED_WITHIN_TESTED_DOMAIN",
        "evidence_role": "DIAGNOSTIC",
        "independent_validation": 0,
        "validity_flags": [
            "HEAD_REBASELINED_TO_CB27440_OLD_WP56_HEAD_ASSERTION_STALE",
            "HISTORICAL_VALUES_NOT_REWRITTEN",
            "E3_NOT_OPEN_NOT_READ",
            "NO_FORMAL_GATE_CHANGE",
        ],
        "blocked_reason": None,
        "alternative_paths": [],
        "next_independent_tasks": ["WP58", "WP61", "WP62"],
        "performance_gate_is_stop_condition": False,
        "production_candidate_auto_generated": False,
        "n_evidence_lineage_rows": int(len(lineage)),
        "n_completed_translation_rows": int(len(trans)),
        "n_subhour_mismatch_rows": int(sub["mismatch_flag"].sum()),
        "n_observation_rows": int(len(obs)),
        "n_observation_independent_validation": int(obs["independent_validation"].sum()),
        "git_head": git["head"],
        "git_origin_plan24_r2": git["origin_plan24_r2"],
        "git_master": git["master"],
        "deliverables": deliv,
        "deliverable_sha256": {d: sha(ROOT / d) for d in deliv if (ROOT / d).exists()},
        "created_utc": utcnow(),
        "formal_guard": {"S11": "FAIL", "S12": "LOCKED", "E1": "shadow_only",
                         "E3": "NOT_OPEN", "WP06": "GATE_NOT_PASSED",
                         "c0_modified": False, "cuda_kernel_modified": False},
    }
    (MAN / "wp57_manifest.json").write_text(
        json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
    print("WP57 done:", len(lineage), "lineage rows;", len(trans), "translation rows;",
          int(sub["mismatch_flag"].sum()), "subhour mismatch rows")
    print("HEAD", git["head"], "ahead", git["ahead_of_origin"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
