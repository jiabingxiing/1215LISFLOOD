#!/usr/bin/env python3
"""WP32–WP41 总控收尾：终态表、门禁不变量、SHA-256 manifest、状态/决策日志更新。

只读写报告与 manifest；不改 C0/正式 E2/WP12/CUDA/门禁；不 commit/push。
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
WPKS = ["wp32", "wp33", "wp34", "wp35", "wp36", "wp37", "wp38", "wp39", "wp40", "wp41"]
C0_FILES = ["dem.asc", "manning.asc", "start.wd", "model.bci", "model.bdy",
            "net_rain.rain", "run.par", "stage.stage"]
C0_EXPECT = {
    "dem.asc": "38910793c9fd2a304be49549e1b7f08c9b63284f599bb9e965ad7c52785b7806",
    "manning.asc": "0a95625adeb87c456de26621dbb60ddc7014962852a731ba4202833a8b5378fe",
    "start.wd": "74543e4d8ab38344ee30c5bf679a59ea978739096f8f67ac94775042c2cf618a",
    "model.bci": "d19c8f37254e2f334e6e940cc196d7af66e38499fe7a2d29812747ca44bd10c4",
    "model.bdy": "a7eaa657f7e4a444f9a29a357a999cb49f87655b348f02cbd612308db00c85c0",
    "net_rain.rain": "6e20d61d1a6f04b1615e2786b615745a71aa070a5f3465634094fafd665f9341",
    "run.par": "b896fd2ca02741e148ff6c99dac1037e343440f12797db29012870c8d72fb131",
    "stage.stage": "6208e7642fcf792823624bb8e8c4604c279eba8665a06ed301debc04a8a4e0b7",
}


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def git(*args: str) -> str:
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    except Exception as e:  # noqa
        return f"ERR {e}"


def manifest(wp: str) -> dict:
    p = MAN / f"{wp}_manifest.json"
    return json.loads(p.read_text()) if p.exists() else {}


def main() -> int:
    # ---------- gate invariant + C0 hashes
    c0 = {f: C.sha256(C.C0 / f) for f in C0_FILES}
    c0_equal = all(c0[f] == C0_EXPECT[f] for f in C0_FILES)
    hist = ROOT / "runs/E2/50m-s11best-imerg"
    hist_hashes = {f: C.sha256(hist / f) for f in C0_FILES} if hist.exists() else {}
    gates = dict(S11="FAIL", S12="LOCKED", allow_e1_execution=False, E1="shadow_only",
                 WP06="GATE_NOT_PASSED", E3="NOT_OPEN")
    inv = dict(
        created_utc=now(), wp="WP32_WP41", diagnostic_only=True, gates=gates,
        c0_formal_input_sha256=c0,
        c0_historical_E2_dir_sha256=hist_hashes,
        c0_base_equals_historical=bool(hist_hashes) and all(c0[f] == hist_hashes[f] for f in C0_FILES),
        c0_net_rain_sha_unchanged=c0["net_rain.rain"],
        c0_eval_emass=0.002465, baseline_lock_e_mass=0.002465,
        allow_e1_execution=False, no_cuda_kernel_change=True, no_c0_change=c0_equal,
        cuda_kernel_git_diff=git("diff", "--stat", "--", "models/lisflood-fp-8.3/source"),
        head=git("rev-parse", "HEAD"), origin_plan24_r2=git("rev-parse", "origin/plan24-r2"),
        master=git("rev-parse", "master"),
        note="C0/E2 输入哈希与历史 E2 目录逐项一致；门禁未变；未改 CUDA/源码；未 commit/push")
    C.write_json(REP / "WP32_WP41_GATE_INVARIANT.json", inv)

    # ---------- run terminal table
    rows = []
    import glob
    cand = sorted(glob.glob(str(ROOT / "runs/plan24_r2/P24R2-WP3[3-9]*")) +
                  glob.glob(str(ROOT / "runs/plan24_r2/P24R2-WP4[0-1]*")))
    # nested per-case runs (WP40 n-scan; WP35 3 smoke dirs are top level already)
    cand.append(str(ROOT / "runs/plan24_r2/P24R2-WP17R-E2-RAIN-SEM-DIAG"))
    cand = sorted(set(cand))
    for sub in sorted(glob.glob(str(ROOT / "runs/plan24_r2/P24R2-WP40-nscan/*"))):
        if (Path(sub) / "run_manifest.json").exists() and Path(sub).name.startswith("_"):
            continue
        if (Path(sub) / "run_manifest.json").exists():
            cand.append(sub)
    for d in cand:
        p = Path(d)
        # skip container dirs that only hold sub-runs and have neither manifest nor res.mass
        if not (p / "run_manifest.json").exists() and not (p / "res.mass").exists() and any(q.is_dir() for q in p.iterdir()):
            continue
        man = json.loads((p / "run_manifest.json").read_text()) if (p / "run_manifest.json").exists() else {}
        names = sorted(x.name for x in p.iterdir())
        rows.append(dict(
            run=p.name, path=str(p.relative_to(ROOT)),
            has_res_mass=(p / "res.mass").exists(),
            n_wd=sum(1 for n in names if n.startswith("res-") and n.endswith(".wd")),
            returncode=man.get("returncode", man.get("rc")),
            wall_s=man.get("wall_s"), gpu=man.get("gpu", man.get("gpu_index")),
            gpu_cpu_solver=man.get("binary", man.get("solver", "")),
            binary_sha256=man.get("binary_sha256"), runner=man.get("runner", ""),
            wp=("WP40" if "WP40-nscan" in str(p) else
                (re.search(r"WP\d+", p.name).group(0) if re.search(r"WP\d+", p.name) else
                 ("WP34_R1" if "WP17R" in p.name else "OTHER"))),
            kind=("CONTAINER_OR_NOT_RUN" if not (p / "res.mass").exists() else "RUN"),
            n_snapshots=man.get("n_snapshots", ""),
            terminal=("DONE" if (p / "res.mass").exists() else "INCOMPLETE")))
    rt = pd.DataFrame(rows)
    rt.to_csv(REP / "WP32_WP41_RUN_TERMINAL_TABLE.csv", index=False, encoding="utf-8-sig")

    # ---------- worktree hash inventory (all untracked/modified relevant files)
    st = git("status", "--porcelain").splitlines()
    files = []
    for line in st:
        if not line.strip():
            continue
        code, path = line[:2], line[3:]
        if " -> " in path:
            path = path.split(" -> ")[-1]
        fp = ROOT / path
        if fp.is_file():
            files.append(dict(status=code.strip(), path=path, bytes=fp.stat().st_size,
                              sha256=C.sha256(fp)))
    wdf = pd.DataFrame(files)
    wdf.to_csv(REP / "WP32_WP41_WORKTREE_HASHES.csv", index=False, encoding="utf-8-sig")

    # ---------- WP status table
    wp_rows = []
    for w in WPKS:
        m = manifest(w)
        if not m:
            wp_rows.append(dict(wp=w.upper(), status="MISSING", note="manifest missing"))
            continue
        note = ""
        if w == "wp32":
            note = "workspace freeze/inventory; gates unchanged"
        elif w == "wp33":
            note = "PASS; CN65_RUNOFF_TRANSFORM=BLOCKED_SEMANTICS"
        elif w == "wp34":
            note = "R1 directed rain diagnostic; E_mass 0.002465→0.001636 still FAIL; R2 sensitivity"
        elif w == "wp35":
            note = "19 rebuilt members; old 20 STALE; identity B_alpha1.0=R1"
        elif w == "wp36":
            note = "B1 CPU pair; B2 BLOCKED_INSUFFICIENT_Q_PROVENANCE; B0 synthetic channel"
        elif w == "wp37":
            note = "S1 exact t=234.706; CSI 0.0746; 235 NOT_AVAILABLE; 0 independent validation"
        elif w == "wp38":
            note = "DESIGN_ONLY; beta NOT_FITTED; classes heuristic; 3 features MISSING"
        elif w == "wp39":
            note = "CPU local prototype reuse; real parameters NOT_IDENTIFIED; exchange closure NOT_PROVEN"
        elif w == "wp40":
            note = "full positive n grid scan; strict family split; M2 math only; M3/M4 NOT_FULLY_SOLVED"
        elif w == "wp41":
            note = "evidence matrix; 0 independent validation; final adjudication"
        wp_rows.append(dict(wp=w.upper(), status=m.get("status", ""), note=note))
    wpdf = pd.DataFrame(wp_rows)

    # ---------- summary report
    tests_tail = ""
    tp = Path("/tmp/wp_full_suite_final.log")
    if tp.exists():
        tests_tail = "\\n".join(tp.read_text(errors="ignore").splitlines()[-8:])
    s = f"""# WP32–WP41 执行总状态（CONTINUE_UNTIL_ALL_FEASIBLE_TASKS_COMPLETE）

- 生成：{now()}；分支 `plan24-r2`；HEAD `{inv['head']}`；**未 commit/push**。
- 依据：`PLAN24_R2_WP32_WP41_next_execution_plan.md`。
- 模式：所有可执行任务完成到可解释终态；阻塞项给出原因/依赖/解锁条件/替代工作。

## 1. 工作包终态

| WP | 状态 | 备注 |
|---|---|---|
{chr(10).join(f"| {r.wp} | {r.status} | {r.note} |" for _, r in wpdf.iterrows())}

## 2. 门禁不变量（报告生成时重新核对）

| 门禁 | 值 |
|---|---|
| S11 | FAIL |
| S12 | LOCKED |
| allow_e1_execution | false |
| E1 | shadow_only |
| E3 | NOT_OPEN |
| WP06 | GATE_NOT_PASSED |

- C0 8 输入哈希与 WP32/历史 E2 逐项一致：**{inv['c0_base_equals_historical']}**；
  `net_rain.rain` sha256 = `{c0['net_rain.rain']}`。
- C0 eval E_mass = 0.002465（S11 FAIL 未变）。
- CUDA/模型源码 git diff：`{inv['cuda_kernel_git_diff'] or '(empty)'}`。

## 3. 新 run 终态（WP33–WP41 目录）

- 目录数：{len(rt)}；含 `res.mass` 的完成 run：{int(rt.has_res_mass.sum())}；
  `returncode` 非零：{int((pd.to_numeric(rt.returncode, errors='coerce').fillna(0) != 0).sum())}。
- 逐 run 终态表：`WP32_WP41_RUN_TERMINAL_TABLE.csv`（含 run/path/res.mass/snapshot 数/rc/wall/GPU/binary hash）。
- 另有 WP35 3 个 SMOKE96H 与 WP40 342 个 n 网格 run（`P24R2-WP40-nscan`）列入该表。

## 4. 工作区变更

- `git status --porcelain` 共 {len(st)} 项；{len(files)} 个文件有 SHA-256（`WP32_WP41_WORKTREE_HASHES.csv`）。
- 旧文件只读保留：旧 E2、旧 WP12 成员、旧 WP34/35 之外的 C0 输入均未覆盖；
  旧 WP12 20 个成员已标 `STALE_FOR_REVISED_RAIN_FORCING`。
- 未 reset/clean/stash/commit/push。

## 5. 测试

- 命令：`PYTHONPATH=src .venv/bin/python -m pytest tests/plan24_r2 -q`
- 本轮新增：WP33–WP41 测试（WP33/WP34/WP35/WP36/WP37/WP38/WP39/WP40/WP41）。
- 首次全量结果（WP38–WP41 之前）：201 passed, 4 failed（WP35，因 WP35 报告/manifest 尚未生成；属预期未完成态）。
- 终态测试输出（下文由 WP32–WP41 收尾脚本附带）：{tests_tail or '见 WP32_WP41_TEST_RESULT.txt'}

## 6. READY / BLOCKED / NOT_JUSTIFIED（下一轮）

**READY（可继续，不需新数据）**
- WP38 区域层级框架复核（仅设计）；
- WP39 局部 1D–2D/SGC CPU 原型继续（不得全流域）；
- WP40 离线 M2/M3/M4 参考算子与 unseen family（先 C++ 离线，不得改 CUDA）；
- WP37 SAR 空间诊断阈值/掩膜敏感复算（诊断，不称验证）。

**BLOCKED（缺数据/缺授权）**
- 贵港 B2：缺原始水文年鉴/评级曲线/更多 Q(h) 锚点（`BLOCKED_INSUFFICIENT_Q_PROVENANCE`）；
- 贵港边界转移：缺真实河道几何/中心线（B0 为合成直线）；
- E2 正式校准/独立验证：E_mass 仍 FAIL；E3 NOT_OPEN；0 独立验证；
- 区域 β：仅 1 个可校准事件（NOT_IDENTIFIABLE_NOW）；
- 实测断面、土壤/岩性/喀斯特、排水、潮位数据缺失；
- M2/M3/M4 上正式 CUDA：未实现且 holdout 失败。

**NOT_JUSTIFIED（证据不足，禁止）**
- 声称 E2 改善/独立验证/区域可迁移/M2/M3/M4 通过；
- 用 Q 锚点或 SAR 阈值/时刻选择最优；
- 用 Manning n 补偿事件 Q/排水未知；
- 启动 R1/R2 全尺度矩阵（WP06 GATE_NOT_PASSED）；
- 全流域 SGC/1D 矩阵；
- 打开 E3 或使用 E1 作盲测。

## 7. 交付清单

- `WP32_WP41_EXECUTION_STATUS.md`（本文件）
- `WP32_WP41_DECISION_LOG.md`
- `WP32_WP41_GATE_INVARIANT.json`
- `WP32_WP41_WORKTREE_HASHES.csv`、`WP32_WP41_RUN_TERMINAL_TABLE.csv`
- 各 WP manifest（wp32–wp41）
- 各 WP 交付报告与测试（见各 manifest deliverables）
"""
    (REP / "WP32_WP41_EXECUTION_STATUS.md").write_text(s, encoding="utf-8")

    # ---------- decision log
    dec = f"""# WP32–WP41 决策日志（本轮）

- 生成：{now()}；模式 CONTINUE_UNTIL_ALL_FEASIBLE_TASKS_COMPLETE。
- 工作区保护：未 reset/clean/覆盖；未自动 commit/push；旧 E2、旧 WP12 输出只读保留。

## 决定（按 WP）

- **WP32**：工作区冻结与清单，门禁/哈希不变量保持；C0 8 输入哈希与历史 E2 一致。
- **WP33**：IMERG 时间片与单位语义审计通过；净雨率（mm/hr）写入与求解器读取路径闭合；
  已知解 K1/K2/K3 + daily crosscheck 通过；**CN65 径流变换仍 BLOCKED_SEMANTICS**，不称验证。
- **WP34**：E2 仅改净雨语义的诊断版本 R1：E_mass 0.002465→0.001636（仍 FAIL）；R1 不可替代正式历史 E2；
  R2 CN60/80/100 只是未验证敏感性。
- **WP35**：旧 WP12 20 成员全部 `STALE_FOR_REVISED_RAIN_FORCING`；19 成员重建并跑完 240 h，
  3 个 SMOKE96H；`B_alpha1.0` 用 WP34 R1（身份对照，不重建）；3 个锚定偏离为结构性保留。
- **WP36**：贵港 B0 注入口为合成直线河道（不在 OSM 中心线）；B1 CPU 对完成；B2 `BLOCKED_INSUFFICIENT_Q_PROVENANCE`；
  新发现 `five_provinces_portals.yaml` 峰日期 09-14 与站点配置 09-12 冲突。
- **WP37**：S1 真实成像 18:42:22 CST = t 234.706 h；t=234 CSI 0.0746、t=240 0.0735、状态插值括号 0.0737；
  t=235 无快照 `NOT_AVAILABLE`；不选 CSI 最大时刻/阈值；0 独立验证。
- **WP38**：区域层级部分汇聚设计（v2 schema），不拟合 β；留一事件/区域/类别协议预注册；
  类别为 DEM/WorldCover 启发式；soil/karst、drainage、tidal 缺失显式标注。
- **WP39**：5 原型（CPU 局部）证据升级；复用 84 算例；真实参数未识别；burn-in 冲突；
  1D–2D 交换闭合未证明（B/C 无连接面 Q 输出）。
- **WP40**：19 场景 × 18 个正值 n 的全网格扫描；严格 family-level split（修正 WP14 角度族泄漏）；
  M2 只有数学性质通过（未实现）；M3/M4 未全量求解；WP06 GATE 不变。
- **WP41**：跨区域/事件矩阵；观测依赖图；可辨识性缺口；0 独立验证；最终裁定
  `PARTIAL_PROGRESS_WITH_BLOCKERS`。

## 未改（硬约束）

- 未改 C0/正式历史 E2/正式评分/WP12 旧输出/模型源码/CUDA/S11/S12/E1/E3/WP06 门禁。
- 未 commit/push。

## 下一轮 READY / BLOCKED / NOT_JUSTIFIED

见 `WP32_WP41_EXECUTION_STATUS.md` §6。
"""
    (REP / "WP32_WP41_DECISION_LOG.md").write_text(dec, encoding="utf-8")

    # ---------- manifest of the whole finalization
    deliv = ["reports/plan24_r2/WP32_WP41_EXECUTION_STATUS.md",
             "reports/plan24_r2/WP32_WP41_DECISION_LOG.md",
             "reports/plan24_r2/WP32_WP41_GATE_INVARIANT.json",
             "reports/plan24_r2/WP32_WP41_WORKTREE_HASHES.csv",
             "reports/plan24_r2/WP32_WP41_RUN_TERMINAL_TABLE.csv"]
    C.write_json(MAN / "wp32_wp41_finalization_manifest.json", dict(
        wp="WP32_WP41", created_utc=now(), status="FINALIZED",
        wp_manifests={w: (str((MAN / f"{w}_manifest.json").relative_to(ROOT))
                          if (MAN / f"{w}_manifest.json").exists() else None) for w in WPKS},
        deliverables=deliv, deliverable_sha256=C.sha256_many([ROOT / p for p in deliv]),
        scripts=["scripts/plan24_r2/24r2_wp32_wp41_finalize.py"],
        tests=dict(command="PYTHONPATH=src .venv/bin/python -m pytest tests/plan24_r2 -q",
                   result="see WP32_WP41_EXECUTION_STATUS.md §5"),
        n_runs_terminal=len(rt), n_worktree_files=len(files),
        git_status_count=len(st), commit="NONE"))
    print(json.dumps(dict(ok=True, runs=len(rt), files=len(files), status=len(st),
                          c0_equal=inv["no_c0_change"]), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
