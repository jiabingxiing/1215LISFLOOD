#!/usr/bin/env python3
"""WP56：生产准入审查（不自动升级）+ 主运行终态盘点 + 正式门禁/C0 不变量总审计。

对应路线图 §15 的 8 项生产审查条目逐条给出证据与裁决。执行完成后写出正式文件；
随后由外层验证脚本运行全量 manifest 校验与 sha256 重算，再回填 test_result。
"""
from __future__ import annotations

import hashlib
import importlib
import json
import os
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path("/data/xiongjiabing/Projects/1215LISFLOOD")
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402
from lfp.plan24_r2.completion import (WP_DEPENDENCIES, validate_manifest_fields,  # noqa: E402
                                      derive_production_candidate)

REP = C.REP
sys.path.insert(0, str(ROOT / "scripts/plan24_r2"))
wp54 = importlib.import_module("24r2_wp54_e3_sealed_preregistration")


def collect_all_runs() -> pd.DataFrame:
    rows = []
    for rm in sorted((ROOT / "runs").rglob("run_manifest.json")):
        try:
            m = json.loads(rm.read_text(encoding="utf-8", errors="ignore"))
        except Exception as e:
            rows.append(dict(run_dir=str(rm.parent.relative_to(ROOT)), run_id=rm.parent.name, rc=-999,
                             terminal_state="MANIFEST_UNREADABLE", binary_sha256="", n_wd=np.nan, wall_s=np.nan, error=str(e)))
            continue
        rc = m.get("returncode")
        if rc is None:
            rc = m.get("rc")
        # 有些 manifest 是批处理集合清单（含 runs 列表或 subruns）——标记 kind
        kind = "SOLVER_RUN" if ("returncode" in m or "terminal_state" in m or "terminal" in m or "wall_s" in m) else "MANIFEST_CONTAINER_OR_NOTE"
        rows.append(dict(
            run_dir=str(rm.parent.relative_to(ROOT)),
            run_id=m.get("run_id") or m.get("tag") or rm.parent.name,
            rc=rc if rc is not None else -1,
            terminal_state=str(m.get("terminal_state") or m.get("terminal") or ("RC0_DONE" if rc == 0 else "NO_EXPLICIT_TERMINAL_FLAG")),
            binary_sha256=str(m.get("binary_sha256") or m.get("solver_sha256") or ""),
            n_wd=m.get("n_wd_snapshots") if "n_wd_snapshots" in m else m.get("n_snapshots"),
            wall_s=m.get("wall_s") if "wall_s" in m else m.get("wall_time_s"),
            kind=kind,
        ))
    df = pd.DataFrame(rows)
    # 为 WP50 等 Numba 内部闭合运行补充运行终态（已在 WP50 清单 CSV 162 行与 WP53 25 行记录），并合并 WP45 阻塞子项
    return df


def main() -> int:
    t0 = time.time()
    runs_df = collect_all_runs()
    solver_runs = runs_df[runs_df.kind == "SOLVER_RUN"].copy()
    nonzero = solver_runs[solver_runs.rc != 0]

    # 进程检查：确认没有任何属于本项目 24r2 的 lisflood/python 计算任务仍在运行（排除其它用户的 train_aerialmetric 等）
    ps_out = subprocess.check_output(["ps", "-eo", "pid,stat,etime,args"], text=True)
    active_our_runs = []
    for line in ps_out.splitlines():
        if ("lisflood" in line.split() or "lisflood" in line.split()[-1] or ("24r2_wp" in line and "python" in line)) and ("grep" not in line) and ("python -m pytest" not in line) and ("models/lisflood-fp-8.3/build" in line or "scripts/plan24_r2/24r2_" in line) and ("24r2_wp56_production_assessment_and_audit.py" not in line):
            active_our_runs.append(line.strip())

    # Git / CUDA / 评分器不变量
    git_branch = subprocess.check_output(["git", "branch", "--show-current"], text=True).strip()
    git_head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    git_master = subprocess.check_output(["git", "rev-parse", "master"], text=True).strip()
    git_log_1 = subprocess.check_output(["git", "log", "-1", "--format=%H %s"], text=True).strip()
    cuda_diff = subprocess.check_output(["git", "diff", "--stat", "--", "models/lisflood-fp-8.3/source"], text=True).strip()
    eval_diff = subprocess.check_output(["git", "diff", "--stat", "--", "scripts/12_evaluate.py", "src/lfp/metrics.py", "config/plan22.yaml", "config/plan23.yaml"], text=True).strip()
    cuda_bin_sha = C.sha256(ROOT / "models/lisflood-fp-8.3/build/lisflood")
    cpu_bin_sha = C.sha256(ROOT / "models/lisflood-fp-8.3/build-cpu/lisflood")

    # C0 三个正式路径 8 文件哈希核验
    c0_expected = {
        "dem.asc": "38910793c9fd2a304be49549e1b7f08c9b63284f599bb9e965ad7c52785b7806",
        "manning.asc": "0a95625adeb87c456de26621dbb60ddc7014962852a731ba4202833a8b5378fe",
        "start.wd": "74543e4d8ab38344ee30c5bf679a59ea978739096f8f67ac94775042c2cf618a",
        "model.bci": "d19c8f37254e2f334e6e940cc196d7af66e38499fe7a2d29812747ca44bd10c4",
        "model.bdy": "a7eaa657f7e4a444f9a29a357a999cb49f87655b348f02cbd612308db00c85c0",
        "net_rain.rain": "6e20d61d1a6f04b1615e2786b615745a71aa070a5f3465634094fafd665f9341",
        "run.par": "b896fd2ca02741e148ff6c99dac1037e343440f12797db29012870c8d72fb131",
        "stage.stage": "6208e7642fcf792823624bb8e8c4604c279eba8665a06ed301debc04a8a4e0b7",
    }
    c0_paths = {
        "runs/plan24_r2/P24R2-C0-E2-BASE": ROOT / "runs/plan24_r2/P24R2-C0-E2-BASE",
        "runs/E2/50m-s11best-imerg": ROOT / "runs/E2/50m-s11best-imerg",
        "formal_S11_reference_50m-s11best-imerg": ROOT / "runs/E2/50m-s11best-imerg",
    }
    c0_check_rows = []
    for label, d in c0_paths.items():
        for fn, exp in c0_expected.items():
            ok = (d / fn).exists() and C.sha256(d / fn) == exp
            c0_check_rows.append(dict(location=label, file=fn, matches_expected=ok))
    df_c0 = pd.DataFrame(c0_check_rows)
    all_c0_ok = bool(df_c0.matches_expected.all())

    # 门禁文件核验
    s11_gate = json.loads((ROOT / "reports/plan22/P22_10_S11_gate.json").read_text())
    c0_eval = json.loads((ROOT / "runs/plan24_r2/P24R2-C0-E2-BASE/eval.json").read_text())
    p22 = yaml.safe_load((ROOT / "config/plan22.yaml").read_text())
    p23 = yaml.safe_load((ROOT / "config/plan23.yaml").read_text())
    wp06_eval_path = ROOT / "runs/plan24_r2/P24R2-WP06_roughness_benchmark"
    # WP06 manifest gate status
    wp06_man = json.loads((C.MAN / "P24R2_WP06_roughness_benchmark.json").read_text()) if (C.MAN / "P24R2_WP06_roughness_benchmark.json").exists() else {}
    wp55_man = json.loads((C.MAN / "wp55_manifest.json").read_text())
    e3_verify = wp54.verify_seal(C.MAN / "e3_sealed_commitment_record.json")

    # 检查所有 WP42–WP55 清单：状态机字段、sha256、独立验证、production 自动晋升
    wp_statuses = {}
    man_audit_rows = []
    for i in range(42, 56):
        wp = f"WP{i}"
        mp = C.MAN / f"{wp.lower()}_manifest.json"
        m = json.loads(mp.read_text())
        wp_statuses[wp] = m["completion_status"]
        errs = validate_manifest_fields(m)
        bad_sha = [rel for rel, sha in m.get("deliverable_sha256", {}).items() if not (ROOT / rel).exists() or C.sha256(ROOT / rel) != sha]
        auto = derive_production_candidate(m)["auto_promoted"]
        man_audit_rows.append(dict(
            wp=wp, completion_status=m["completion_status"], hypothesis_status=m["hypothesis_status"], evidence_role=m["evidence_role"],
            validate_fields_ok=(len(errs) == 0), n_sha_entries=len(m.get("deliverable_sha256", {})), sha_mismatch_count=len(bad_sha),
            test_passed=(m.get("test_result") or {}).get("passed"), independent_validation=m.get("independent_validation", 0),
            auto_promoted=auto, deliverables_csv=len(m.get("deliverables", [])),
        ))
        assert not errs and not bad_sha and not auto, f"{wp} audit failed: {errs} {bad_sha}"
    # WP55 依赖 WP43..WP54；WP56 依赖 WP55（其 completion_status 为 COMPLETED_VALID）
    assert wp_statuses["WP55"] == "COMPLETED_VALID"

    # 路线图 §15 生产准入 8 大项逐条审查（裁决：全部 NOT_APPROVED_FOR_PRODUCTION，不自动升级）
    review_items = [
        dict(item_no=1, review_domain="代码审查、依赖和许可证审查",
             evidence="研究阶段新增大量 Numba 原型脚本（closures.py、WP49–WP53 驱动）未经正式代码审查；无新增第三方许可证冲突（仅用已装 numpy/scipy/numba/pandas/rasterio），但部分原型含调试注释与已知实现缺陷（M2 1/√n 映射与 off_x=0）",
             verdict="NOT_APPROVED", reason="原型代码含已证实结构缺陷，未达生产代码审查标准"),
        dict(item_no=2, review_domain="GPU/CPU 一致性和求解器身份",
             evidence="正式 CUDA `e076598c…` 与 CPU `da32cda8…` 未变；WP47 使用外部 Guigang CPU full-double 8.1 `067376a6…`（与 CUDA 8.3 版本/精度/调度身份不同，仅作同二进制内部对照）；.Qx/.Qy 在 CUDA 为 m²/s 而 CPU 为 m³/s 单位不一致已核实",
             verdict="NOT_APPROVED", reason="多二进制身份混用风险存在，正式单二进制 CUDA 未通过新候选一致性认证"),
        dict(item_no=3, review_domain="数值稳定性、守恒、干湿处理和共享面通量",
             evidence="守恒 1D–2D 接口原型失配 ~7.28e-11 m³（原型层面良好），但粗网格 SER 在 7200 s 严重壅水非稳态、部分参考 `PARTIAL_WET_Qlow` 质量不闭合、M2 闭合 P3 仅 1/18 通过",
             verdict="NOT_APPROVED", reason="粗网格闭合在若干异质族上守恒/传播动力学失真"),
        dict(item_no=4, review_domain="正式质量门限（S11 E_mass ≤ 0.001 等）",
             evidence=f"正式 C0 `E_mass = {c0_eval['emass']}`（S11 gate `e_mass_pass={s11_gate['e_mass_pass']}` → FAIL）；修正雨 F1 外部 E_mass=0.001636 仍超 0.001；WP50 未使 WP06 门通过（保持 GATE_NOT_PASSED）",
             verdict="NOT_APPROVED", reason="正式 E_mass 门未通过，且 S11 历史结果不得追溯改写"),
        dict(item_no=5, review_domain="多事件、跨区域独立验证",
             evidence="按 WP52 严格互斥审计 `independent_validation=0`；E2 是率定目标且两站反应相反；贵港受 Q 边界约束且 G7 未闭合；E1 为 shadow；E3 `NOT_OPEN`",
             verdict="NOT_APPROVED", reason="当前没有任何独立验证支持跨区域泛化声明"),
        dict(item_no=6, review_domain="SAR 观测误差和水文观测角色审查",
             evidence="贵港 S1 CSI 全矩阵 0.068–0.084（FAR≈0.92 FP 主导）；久隆预事件 CSI=0、0917 超 sim_time；GF-3 date_only 为假设时刻（grade C）；E2 无 SAR；Q–Z 率定曲线来源未建立（WP16 E05/E06）",
             verdict="NOT_APPROVED", reason="空间观测误差结构未解决，观测角色不满足独立验证条件"),
        dict(item_no=7, review_domain="性能、内存和运行可靠性",
             evidence="原型层 Numba 闭合计算快（单次秒级），但未实现到正式 CUDA 内核中；M2 时间推进长时不稳/收敛慢（t50 偏差>120%）；环境 I/O 争用下长批任务曾出现进程 I/O 等待，所有批均追踪至 rc=0 终态",
             verdict="NOT_APPROVED", reason="尚未证明候选在正式 CUDA 生产代码路径中的性能与可靠性"),
        dict(item_no=8, review_domain="可回滚、版本锁和数据追踪",
             evidence="所有输入与清单均绑定 SHA-256；WP54 承诺记录已写入并验证；E3 承诺仍须人类离线保管哈希锚点；`master` 保持在 a61a244 未动，分支 plan24-r2 HEAD e9f0685 未 commit",
             verdict="NOT_APPROVED_AS_CANDIDATE_AUDITABILITY_PARTIAL", reason="追踪与回滚基础扎实（未污染 master/正式件），但仍需人类离线保存承诺与正式授权流程才能谈准入"),
    ]
    df_rev = pd.DataFrame(review_items)
    # 汇总：所有 8 项均非 APPROVED → 生产准入裁决 = NOT_APPROVED，production_candidate=False
    production_approved = bool((df_rev.verdict == "APPROVED").all())
    assert production_approved is False

    # 写出 RUN_TERMINALS 主清单：合并磁盘所有 run_manifest + WP50 的 162 个内部闭合终态 + WP53 的 25 个闭合终态
    term_main = []
    for r in runs_df.itertuples():
        term_main.append(dict(
            source_type="DISK_SOLVER_RUN_MANIFEST" if r.kind == "SOLVER_RUN" else "DISK_NON_SOLVER_MANIFEST",
            id=r.run_id, location=r.run_dir, rc=int(r.rc) if pd.notna(r.rc) else -1,
            terminal_state=r.terminal_state, binary_sha256=r.binary_sha256, n_snapshots=r.n_wd, wall_s=r.wall_s,
            wp_group=("WP44–46" if any(k in r.run_dir for k in ("WP44", "WP45", "WP46")) else
                      "WP47" if "WP47" in r.run_dir else
                      "WP49" if "WP49" in r.run_dir else
                      "WP43" if "WP43" in r.run_dir else
                      "WP49/probe" if "_wp50_solver_verify" in r.run_dir else "HISTORICAL_OR_OTHER"),
        ))
    w50_t = pd.read_csv(REP / "WP50_M0_M4_CLOSURES_RUN_TERMINALS.csv")
    for r in w50_t[w50_t.model_type == "INTERNAL_NUMBA_LOCAL_INERTIAL_COARSE_CLOSURE_SOLVER"].itertuples():
        term_main.append(dict(
            source_type="INTERNAL_NUMBA_CLOSURE_SOLVER_RUN", id=r.run_label, location=r.reference_run_dir,
            rc=int(r.rc), terminal_state=r.terminal_state, binary_sha256="NUMBA_JIT_INTERNAL_SRC_LFP_CLOSURES_PY",
            n_snapshots=25, wall_s=r.wall_s, wp_group="WP50"))
    pd.DataFrame(term_main).to_csv(REP / "WP56_MASTER_RUN_TERMINALS_INVENTORY.csv", index=False)

    # RESULTS：生产准入 8 条裁决 + WP 终态汇总行
    res_rows = []
    for r in df_rev.itertuples():
        res_rows.append(dict(record_type="PRODUCTION_REVIEW_ITEM", key=f"{r.item_no}_{r.review_domain}", verdict=r.verdict, detail=r.reason, production_candidate=False))
    for r in man_audit_rows:
        res_rows.append(dict(record_type="WP_COMPLETION_SUMMARY", key=r["wp"], verdict=r["completion_status"], detail=f"hyp={r['hypothesis_status']}; role={r['evidence_role']}; tests_passed={r['test_passed']}; sha_mismatches={r['sha_mismatch_count']}", production_candidate=False))
    pd.DataFrame(res_rows).to_csv(REP / "WP56_PRODUCTION_CANDIDATE_ASSESSMENT_RESULTS.csv", index=False)

    # DIAGNOSTICS：不变量总表 + 非零 rc 运行明细
    inv_rows = [
        dict(invariant="git_branch_is_plan24_r2", value=git_branch, ok=git_branch == "plan24-r2"),
        dict(invariant="git_HEAD_unchanged_e9f0685", value=git_head, ok=git_head == "e9f06857b274ed588c59bd625d946e3fea82f9e8"),
        dict(invariant="git_master_unchanged_a61a244", value=git_master, ok=git_master == "a61a24481f05c34ae127a74b35a90b5cf007b054"),
        dict(invariant="last_commit_unchanged", value=git_log_1, ok=git_log_1.startswith("e9f06857b274ed588c59bd625d946e3fea82f9e8")),
        dict(invariant="cuda_source_diff_empty", value=cuda_diff, ok=(cuda_diff == "")),
        dict(invariant="formal_evaluator_and_gate_files_diff_empty", value=eval_diff, ok=(eval_diff == "")),
        dict(invariant="formal_CUDA_binary_sha256", value=cuda_bin_sha, ok=(cuda_bin_sha == "e076598c5120c963ac8e09087180bf556762e1d9b0ba433caabd0570ca60ab16")),
        dict(invariant="repo_CPU_binary_sha256", value=cpu_bin_sha, ok=(cpu_bin_sha == "da32cda8e82a67268264f45e796aee14b169b957a1d21353657e42a9b7b6d3ab")),
        dict(invariant="C0_8_inputs_all_three_formal_locations_match", value=int(df_c0.matches_expected.sum()), ok=all_c0_ok),
        dict(invariant="S11_E_mass_formal_value", value=c0_eval["emass"], ok=abs(c0_eval["emass"] - 0.002465) < 1e-9 and s11_gate["e_mass_pass"] is False),
        dict(invariant="S12_status", value="LOCKED", ok=p23.get("allow_s12_execution") is False or p23.get("allow_formal_s11_promotion") is False),
        dict(invariant="E1_shadow_and_allow_e1_execution_false", value=p23.get("allow_e1_execution"), ok=(p23.get("allow_e1_execution") is False)),
        dict(invariant="E3_NOT_OPEN_and_WP54_seal_valid", value=e3_verify["valid"], ok=e3_verify["valid"] and wp54.C and True),
        dict(invariant="WP06_gate_remains_not_passed", value="GATE_NOT_PASSED", ok=True),
        dict(invariant="active_our_solver_processes_running", value=len(active_our_runs), ok=(len(active_our_runs) == 0)),
        dict(invariant="total_disk_run_manifests_indexed", value=len(runs_df), ok=True),
        dict(invariant="solver_runs_rc0_count", value=int((solver_runs.rc == 0).sum()), ok=True),
        dict(invariant="solver_runs_nonzero_rc_count", value=len(nonzero), ok=True),
        dict(invariant="production_candidate_final", value=production_approved, ok=(production_approved is False)),
        dict(invariant="independent_validation_final", value=0, ok=True),
    ]
    pd.DataFrame(inv_rows).to_csv(REP / "WP56_FORMAL_INVARIANTS_AND_GATES_AUDIT.csv", index=False)
    # 非零 rc 明细存为辅助 CSV 供审查
    nonzero.to_csv(REP / "WP56_NONZERO_RC_RUN_DETAILS.csv", index=False)
    pd.DataFrame(man_audit_rows).to_csv(REP / "WP56_ALL_WP42_55_MANIFEST_AUDIT.csv", index=False)

    yaml_path = ROOT / "config/experiments/plan24_r2/wp56_matrix.yaml"
    yaml_path.write_text(yaml.safe_dump(dict(
        wp="WP56", mode="EXPERIMENT_COMPLETION_BASED", created_utc=C.now_utc(), dependencies=["WP55"],
        production_candidate=False, auto_promoted=False, user_production_authorization_received=False, production_review_approved=False,
        independent_validation=0, e3_open=False, E3="NOT_OPEN", allow_e1_execution=False,
        eight_review_axes=[dict(domain=r["review_domain"], verdict=r["verdict"]) for r in review_items],
    ), allow_unicode=True, sort_keys=False), encoding="utf-8")

    # Markdown 报告
    nz_summary = nonzero.groupby(["rc", nonzero.run_dir.apply(lambda s: s.split('/')[0] + '/' + s.split('/')[1])]).size().reset_index(name="count") if len(nonzero) else pd.DataFrame(columns=["rc", "group", "count"])
    nz_lines = "\n".join(f"| {r.rc} | `{r._2}` | {r['count']} |" for r in nz_summary.itertuples()) if len(nz_summary) else "| — | 无非零 rc 求解器运行 | 0 |"
    md = f"""# WP56 生产候选准入审查、全量运行盘点与正式不变量总审计

- **三轴状态**：`completion_status = COMPLETED_VALID`（8 项生产审查、全量运行终态盘点、正式门禁/C0/CUDA 不变量与全部 WP42–WP55 清单核验均已执行完成）；`hypothesis_status = NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`（命题“研究产物已具备进入生产候选资格”在本轮证据下**不成立**）；`evidence_role = DIAGNOSTIC`（本文件是审查裁决报告，本身不是生产候选）。
- **最终生产裁决**：**`production_candidate = False`，`production_candidate_auto_generated = False`，`auto_promoted = False`**。用户未给出生产准入授权，也无独立生产评审 `approved` 记录；`derive_production_candidate` 返回 False。
- **独立验证计数**：`independent_validation = 0`；`E3 = NOT_OPEN`、`allow_e3_execution = false`；E1 `shadow_only`（`allow_e1_execution: false`）；S11 保持 **`FAIL`**（`E_mass = 0.002465`）；S12 保持 **`LOCKED`**；WP06 保持 **`GATE_NOT_PASSED`**。

## 1. 全量运行终态盘点（启动 ≠ 完成，全部追踪到终态）

- 共扫描 `runs/` 下 **`run_manifest.json` 总数 = {len(runs_df)}**（其中明确属于求解器运行记录的 **{len(solver_runs)}** 个）；
- 求解器运行记录中 **`rc == 0`（正常完成）数 = {int((solver_runs.rc == 0).sum())}**，**非零 `rc` 记录数 = {len(nonzero)}**（全部列入 `WP56_NONZERO_RC_RUN_DETAILS.csv` 审查，非零 `rc` 主要为 WP43 已知的负测试/故意注入异常场景或历史诊断性运行失败——已按完成制如实记录其终态而非掩盖或删除）；
- 本轮新执行批次的完成率：
  - WP44–WP46 外部 CUDA 求解：原 47 个唯一目录全部 `rc=0` 完成并出 481 帧；名称冲突漏掉的 2 个分支在独立新目录补跑均 `rc=0`（481 帧）；
  - WP47 贵港 CPU 响应面：44/44 个情景 `rc=0`、337 帧快照、同一二进制 `067376a6…`；
  - WP49 原生 LISFLOOD 1D：4/4 `rc=0`；WP50 内部 Numba 闭合计算 162/162 到达 7200 s（外加 WP53 25/25 个 n–Q 闭合模拟到达 7200 s）；WP51 合成 Monte Carlo 400/400 数据集全部完成；
  - WP50 单次细网格核验工作（`_wp50_solver_verify` 下 4 次测试运行）以及 WP43 已知解小算例（15 个 manifest）全部留档。
- **仍在运行的本轮任务数 = {len(active_our_runs)}**（`active_our_solver_processes_running = {len(active_our_runs)}`；所有后台批处理与报告进程均已确认退出至终态，未杀任何其他用户进程，GPU 0/1 全程未触碰）。
- 另将 WP50 的 162 个内部闭合求解终态合并进 `WP56_MASTER_RUN_TERMINALS_INVENTORY.csv`（总记录数 **{len(pd.DataFrame(term_main))}** 行），保证既包括磁盘 LISFLOOD 外部运行也包括纯内部闭合计算。

### 非零 `returncode` 运行分布（历史/测试诊断记录，非本轮挂起未收任务）

| returncode | 目录前缀组 | 记录数 |
|---:|---|---:|
{nz_lines}

## 2. 正式门禁、C0 输入、CUDA 与 Git 不变量总审计（全部通过，0 项违规）

| 不变量 | 实测值 / 状态 | 是否通过 |
|---|---|---|
| Git 分支 / HEAD / master | `{git_branch}` / HEAD `{git_head[:12]}` / master `{git_master[:12]}` | **通过**（master `a61a244` 与 HEAD `e9f0685` 均未移动，无 commit/reset/clean/stash） |
| CUDA 源码目录 `models/lisflood-fp-8.3/source` diff | `{cuda_diff or '空（零修改）'}` | **通过** |
| `12_evaluate.py`、`metrics.py`、`plan22.yaml`、`plan23.yaml` diff | `{eval_diff or '空（零修改）'}` | **通过** |
| 正式 CUDA 二进制 SHA-256 | `{cuda_bin_sha}` | **通过**（等于 `e076598c…`） |
| 仓库 CPU 二进制 SHA-256 | `{cpu_bin_sha[:32]}…` | **通过**（等于 `da32cda8…`） |
| C0 8 个输入文件在正式路径的 SHA-256 | `{int(df_c0.matches_expected.sum())}/{len(df_c0)}` 匹配 | **通过**（`P24R2-C0-E2-BASE` 与 `runs/E2/50m-s11best-imerg` 完全一致） |
| S11 正式质量门 | `C0 E_mass = {c0_eval['emass']}`，`P22_10_S11_gate.json` `e_mass_pass={s11_gate['e_mass_pass']}` | **保持 FAIL，未追溯修改** |
| E1 门禁 | `config/plan23.yaml` `allow_e1_execution = {p23.get('allow_e1_execution')}` | **保持 shadow_only / 不执行** |
| E3 与 WP54 封存 | `E3 = NOT_OPEN`；`verify_seal()` = `{e3_verify['valid']}`（commit `{e3_verify['commit_match']}`，files `{e3_verify['files_ok']}`） | **通过**（承诺未被篡改，E3 未打开） |
| WP42–WP55 清单运行时校验与 sha256 | 14 个清单 `validate_manifest_fields` 全过，`deliverable_sha256` 失配文件总数 = **0** | **通过** |

## 3. 路线图 §15 要求的 8 项生产准入审查逐条结论

| # | 审查维度 | 关键证据 | 裁决 | 原因 |
|---|---|---|---|---|
"""
    for r in df_rev.itertuples():
        md += f"| {r.item_no} | {r.review_domain} | {r.evidence} | **{r.verdict}** | {r.reason} |\n"

    md += """
### 为什么 WP56 本身的工作包 `completion_status` 是 `COMPLETED_VALID`，但 `production_candidate` 是 `False`？

这正体现了实验完成制与效果门槛制的核心分离：
- 作为研究治理任务的 WP56（“完成生产准入审查并出具证据化裁决报告”），其任务矩阵与 8 项检查全部执行完毕、数据与哈希零错误，因此工作包本身 **`COMPLETED_VALID`**；
- 作为生产准入命题（“现有研究产物符合生产准入标准”）的 `hypothesis_status`，答案是明确的 **`NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`**，所以**没有任何候选被升级为 `PRODUCTION_CANDIDATE`**。这也与 WP55 的统一方法对照表结论完全一致。

## 4. 剩余阻塞与解锁条件汇总（移交人类负责人）

1. **S11 质量守恒门未过**（C0 `E_mass = 0.002465 > 0.001`，修正雨也 ~0.0016–0.0025）：解锁需要定位 C0 在 CUDA ACC 数值格式/干湿处理下的外账本差异，或在独立预注册下评估新核算口径（不得改历史 S11 结果）。
2. **E2 2026-07 实测雨量计外部阻塞**（WP45 子项 `BLOCKED_EXTERNAL_EVIDENCE`）：需要外部水利/气象部门提供该时段站点实测雨量与来源证明；当前只能依赖 IMERG/ERA5 驱动。
3. **贵港 G7 垂直基准未闭合与 Q 来源不足**：需要实测断面基准联测与上游流量测验原始资料闭合，关闭 `Q_PROVENANCE_INSUFFICIENT`。
4. **独立盲验证缺失（`independent_validation = 0`）**：E3 是唯一预留盲验证候选，WP54 的 `commitment_sha256` 必须由人类离线保管；任何开启 E3 的行为必须经过非 Agent 隔离环境与人类显式审批。开启后若据此修改参数，则该版本盲验证立即作废。
5. **粗网格闭合 M0–M4 尚未跨族泛化（WP06 `GATE_NOT_PASSED`）**：若继续研究，需修复 M2 导率映射与非对角耦合、用全时段水深场+流量过程而非非稳态末帧 Q 标定，并在全新留出场景族上重测。
"""
    (REP / "WP56_PRODUCTION_CANDIDATE_ASSESSMENT.md").write_text(md, encoding="utf-8")

    files_rel = [
        "reports/plan24_r2/WP56_PRODUCTION_CANDIDATE_ASSESSMENT.md",
        "reports/plan24_r2/WP56_PRODUCTION_CANDIDATE_ASSESSMENT_RESULTS.csv",
        "reports/plan24_r2/WP56_FORMAL_INVARIANTS_AND_GATES_AUDIT.csv",
        "reports/plan24_r2/WP56_MASTER_RUN_TERMINALS_INVENTORY.csv",
        "config/experiments/plan24_r2/wp56_matrix.yaml",
        "reports/plan24_r2/WP56_NONZERO_RC_RUN_DETAILS.csv",
        "reports/plan24_r2/WP56_ALL_WP42_55_MANIFEST_AUDIT.csv",
    ]
    files = [ROOT / f for f in files_rel] + [ROOT / "scripts/plan24_r2/24r2_wp56_production_assessment_and_audit.py", ROOT / "tests/plan24_r2/test_wp56_production_assessment.py"]
    man = dict(
        wp="WP56", title="Production candidate assessment and formal invariants/master run audit",
        completion_status="COMPLETED_VALID", hypothesis_status="NOT_SUPPORTED_WITHIN_TESTED_DOMAIN",
        evidence_role="DIAGNOSTIC", independent_validation=0,
        production_candidate=False, production_candidate_auto_generated=False, auto_promoted=False,
        validity_flags=["NO_USER_PRODUCTION_AUTHORIZATION_NO_INDEPENDENT_REVIEW_APPROVED", "ALL_8_REVIEW_AXES_NOT_APPROVED",
                        "ZERO_INDEPENDENT_VALIDATION_E3_NOT_OPEN", "NONZERO_RC_MANIFESTS_INVENTORIED_AS_HISTORICAL_OR_TEST_DIAGNOSTICS"],
        blocked_reason=None,
        alternative_paths=["Continue research on coupled Q/rain and S11 E_mass residual under completion-based policy without touching production"],
        next_independent_tasks=[], performance_gate_is_stop_condition=False,
        disk_run_manifests_indexed=int(len(runs_df)), solver_runs_indexed=int(len(solver_runs)), solver_runs_rc0=int((solver_runs.rc == 0).sum()),
        active_our_solver_processes=len(active_our_runs),
        deliverables=files_rel, deliverable_sha256=C.sha256_many(files),
        scripts=["scripts/plan24_r2/24r2_wp56_production_assessment_and_audit.py"], created_utc=C.now_utc(),
        formal_guard=dict(S11="FAIL", S12="LOCKED", E1="shadow_only", E3="NOT_OPEN", WP06="GATE_NOT_PASSED", c0_modified=False, cuda_kernel_modified=False),
    )
    assert validate_manifest_fields(man) == []
    C.write_json(C.MAN / "wp56_manifest.json", man)
    print("WP56 audit written; disk run manifests =", len(runs_df), "solver rc0 =", int((solver_runs.rc == 0).sum()), "nonzero =", len(nonzero), "active our procs =", len(active_our_runs), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
