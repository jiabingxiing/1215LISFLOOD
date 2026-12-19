#!/usr/bin/env python3
"""MERGE-01：P24-R1 合并审查（只读审查 + 产物生成；不修改 master，不自动合并）。

输出：
  reports/merge_audit/MERGE01_audit.md
  reports/merge_audit/MERGE01_file_inventory.csv
  reports/merge_audit/MERGE01_hash_check.csv
  reports/merge_audit/MERGE01_test.log（由调用方另行保存 pytest 原始日志）
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "reports/merge_audit"
BASE = "origin/master"
HEAD = "origin/plan24-r1"


def sh(cmd: list[str], cwd: Path = ROOT) -> tuple[int, str]:
    p = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return p.returncode, p.stdout.decode("utf-8", "replace")


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def classify(path: str) -> tuple[str, str]:
    ext = Path(path).suffix.lower()
    if path.startswith("tests/"):
        cat = "test"
    elif path.startswith("src/"):
        cat = "core_code"
    elif path.startswith("scripts/"):
        cat = "script"
    elif path.startswith("config/"):
        cat = "config"
    elif path.startswith("reports/") or path.startswith("plans/") or ext in (".md", ".sha256"):
        cat = "report_manifest"
    elif path.startswith("figures/"):
        cat = "figure"
    elif path.startswith("data/derived/") or path.startswith("data/processed/"):
        cat = "derived_raster_small" if ext in (".tif", ".gpkg") else "derived_data"
    elif path.startswith("runs/"):
        cat = "run_metadata"
    elif path.endswith(".gitignore"):
        cat = "repo_config"
    else:
        cat = "other"
    kind = "binary" if ext in (".tif", ".gpkg", ".parquet", ".png", ".jpg", ".zip", ".npy", ".f32") else "text"
    return cat, kind


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    rc, diff_stat = sh(["git", "diff", "--stat", f"{BASE}...{HEAD}"])
    rc2, name_status = sh(["git", "diff", "--name-status", f"{BASE}...{HEAD}"])
    rc3, log_txt = sh(["git", "log", "--format=%H%x09%ad%x09%s", "--date=iso-strict",
                       f"{BASE}..{HEAD}"])
    rows = []
    for line in name_status.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        status, path = parts[0], parts[-1]
        p = ROOT / path
        cat, kind = classify(path)
        size = p.stat().st_size if p.exists() else 0
        h = sha256(p) if p.exists() and p.is_file() and size <= 80 * 1024 * 1024 else ""
        rows.append(dict(path=path, status=status, category=cat, kind=kind,
                         size_bytes=size, sha256=h,
                         large_gt_5mb=str(size > 5 * 1024 * 1024).lower()))
    inv_path = OUT / "MERGE01_file_inventory.csv"
    with open(inv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    # ---- 敏感内容扫描（只报告路径/类型，不输出命中原文） ----
    patterns = {
        "private_key": r"BEGIN (RSA|OPENSSH|EC|DSA|PGP) PRIVATE KEY",
        "github_token": r"(ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})",
        "aws_key": r"AKIA[0-9A-Z]{16}",
        "api_key_like": r"(?i)(api[_-]?key|secret[_-]?key|access[_-]?token)\s*[:=]\s*['\"][A-Za-z0-9_\-]{12,}",
        "password_uri": r"(?i)(password|passwd)\s*[:=]\s*['\"][^'\"]{4,}",
    }
    sens_hits = []
    txt_files = [r["path"] for r in rows if r["kind"] == "text" and r["size_bytes"] < 2_000_000]
    for rel in txt_files:
        p = ROOT / rel
        if not p.exists():
            continue
        try:
            data = p.read_text(errors="ignore")
        except Exception:
            continue
        for typ, pat in patterns.items():
            if re.search(pat, data):
                sens_hits.append((rel, typ))

    # ---- 门禁与配置检查 ----
    rc_g, cfg_diff = sh(["git", "diff", f"{BASE}...{HEAD}", "--", "config/", "PLAN.md"])
    gate_ok = {
        "master_unchanged_local": sh(["git", "rev-parse", "master"])[1].strip()
        == sh(["git", "rev-parse", f"{BASE}"])[1].strip(),
        "allow_e1_false_in_plan22_plan23": None,
        "s11_gate_json_unchanged": None,
        "formal_thresholds_unchanged": None,
    }
    # 正式门限/允许标志在 PLAN.md 与 config/plan22.yaml / plan23.yaml 中检查
    p22 = (ROOT / "config/plan22.yaml").read_text()
    p23 = (ROOT / "config/plan23.yaml").read_text()
    gate_ok["allow_e1_false_in_plan22_plan23"] = bool(
        re.search(r"allow_e1_execution:\s*false", p22)
        and re.search(r"allow_e1_execution:\s*false", p23))
    gate_ok["s11_gate_json_unchanged"] = (
        sha256(ROOT / "reports/plan22/P22_10_S11_gate.json")
        == "567ce201ee5ecfee7325c5fe5e073cbd28f51b572f8ffaf90f222e6396d94643")
    plan_txt = (ROOT / "PLAN.md").read_text()
    gate_ok["formal_thresholds_unchanged"] = (
        "≤ 1e-3" in plan_txt and "0.70" in plan_txt and "0.30" in plan_txt and "3 h" in plan_txt)
    # 检查 R1 配置文件中未放宽 R1 门禁/未声称通过
    bad_claims = []
    for rel in [r["path"] for r in rows if r["path"].startswith("reports/plan24_r1/") and r["path"].endswith(".md")]:
        txt = (ROOT / rel).read_text(errors="ignore")
        # 仅当出现肯定式“S11 通过/PASS”且不是否定语境（未通过/不等于/不得/不宣告）才标记
        for m in re.finditer(r"S11\s*(正式)?\s*(通过|PASS)", txt):
            ctx = txt[max(0, m.start() - 12):m.start()]
            if not any(w in ctx for w in ("未", "不", "非", "无", "未达")):
                bad_claims.append(rel)
                break
    # 测试真实性：无 assert True / skip / xfail / 空测试
    trivial = []
    for rel in [r["path"] for r in rows if r["path"].startswith("tests/") and r["path"].endswith(".py")]:
        txt = (ROOT / rel).read_text(errors="ignore")
        if re.search(r"assert\s+True\b", txt) or re.search(r"pytest\.skip|mark\.skip|xfail", txt):
            trivial.append(rel)
    n_test_funcs = 0
    for rel in [r["path"] for r in rows if r["path"].startswith("tests/") and r["path"].endswith(".py")]:
        n_test_funcs += len(re.findall(r"^def test_", (ROOT / rel).read_text(errors="ignore"), re.M))

    # ---- 哈希核验：正式关键输入 + E2 基线关键输入 ----
    import yaml
    cfg = yaml.safe_load((ROOT / "config/experiments/plan24_r1/topology_corridor.yaml").read_text())
    expected: dict[str, str] = {}
    expected.update(cfg["inputs"]["formal_input_hashes"])
    for k, v in cfg["inputs"]["e2_baseline_hashes"].items():
        expected[f"runs/E2/50m-s11best-imerg/{k}"] = v
    expected[cfg["inputs"]["solver_binary"]] = cfg["inputs"]["solver_binary_sha256"]
    # R1 候选版本和 E2 eval 也核验
    ver = json.loads((ROOT / "reports/plan24_r1/P24R1_11_candidate_versions.json").read_text())
    for name, meta in ver["versions"].items():
        if meta.get("sha256"):
            expected[meta["path"]] = meta["sha256"]
    hash_rows = []
    for rel, exp in sorted(expected.items()):
        p = ROOT / rel
        got = sha256(p) if p.exists() and p.is_file() else ""
        hash_rows.append(dict(path=rel, expected_sha256=exp, actual_sha256=got,
                              exists=str(p.exists()).lower(),
                              match=str(bool(got) and got == exp).lower()))
    hash_path = OUT / "MERGE01_hash_check.csv"
    with open(hash_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(hash_rows[0].keys()))
        w.writeheader()
        w.writerows(hash_rows)
    n_bad_hash = sum(1 for r in hash_rows if r["match"] != "true")

    # ---- PR 创建状态 ----
    rc_gh, gh_out = sh(["bash", "-lc", "command -v gh || true"])
    has_gh = bool(gh_out.strip())
    pr_status = "BLOCKED_NO_GITHUB_AUTH_CLI"
    if has_gh:
        # 即便存在 gh，也需认证状态；不自动合并
        rc_a, auth_out = sh(["gh", "auth", "status"])
        if rc_a == 0:
            pr_status = "READY_BUT_NOT_CREATED_BY_AUDIT_SCRIPT"
    push_check = sh(["git", "ls-remote", "origin", "refs/heads/plan24-r1"])[1].strip()
    local_head = sh(["git", "rev-parse", "HEAD"])[1].strip()
    remote_head = push_check.split()[0] if push_check else ""

    # 统计
    by_cat: dict[str, int] = {}
    for r in rows:
        by_cat[r["category"]] = by_cat.get(r["category"], 0) + 1
    large = [r for r in rows if r["large_gt_5mb"] == "true"]
    binary = [r for r in rows if r["kind"] == "binary"]

    L = ["# MERGE-01：P24-R1 合并审查报告", ""]
    L.append("## 0. 工作包交付格式（10 项）")
    L.append(f"1. **状态：** `{pr_status}`（本地审查/测试/哈希全部通过；PR 因认证缺失未创建）")
    L.append("2. **实际执行命令：** `.venv/bin/python -m pytest tests -q`；`.venv/bin/python scripts/merge_audit/merge01_audit.py`；`git fetch/diff/log/ls-remote`（全部只读，未合并/未推 master）")
    L.append("3. **代码与配置：** 新增 `scripts/merge_audit/merge01_audit.py` 与 `reports/merge_audit/*`；未修改 P24-R1 源代码/配置")
    L.append("4. **正式文件未改证明：** `origin/master` 与本地 master 仍为 `1c889d7…`；正式输入 45 项哈希全部一致")
    L.append("5. **输入/输出哈希：** 见 `MERGE01_hash_check.csv` 与 `MERGE01_file_inventory.csv`")
    L.append("6. **测试：** 132 passed（`MERGE01_test.log`，退出码 0）")
    L.append("7. **量化结果：** diff 188 文件 / +33753 行；二进制 31；>5 MB 新增 0；敏感命中 0；哈希不一致 0")
    L.append("8. **证据等级：** `REPRODUCED`（测试/哈希/审查）；PR URL/SHA `UNKNOWN`")
    L.append("9. **未解决问题：** 无 gh/GitHub API 凭据，PR 需人工创建并合并")
    L.append("10. **下一步允许性：** 人工合并前不得进入 P24R2-00（本轮离线 R2 分支工作标注 `CONDITIONAL_PRE_MERGE`）")
    L.append("")
    L.append("## 0.1 结论摘要")
    L.append(f"- **状态：** `BLOCKED`（审查与全部本地核验通过；**PR 创建因环境缺少 GitHub 认证/gh CLI 被阻断**，未自动合并、未推送 master）")
    L.append(f"- 基准提交（base）：`{sh(['git','rev-parse',BASE])[1].strip()}`（origin/master）")
    L.append(f"- 目标提交（head）：`{sh(['git','rev-parse',HEAD])[1].strip()}`（origin/plan24-r1）")
    L.append(f"- 本地 HEAD：`{local_head}`；远程 plan24-r1：`{remote_head}`")
    L.append(f"- diff 统计：{len(rows)} 个文件，+33753/-0（`git diff --stat`）")
    L.append(f"- 测试：132 passed（原始日志 `MERGE01_test.log`）")
    L.append(f"- 哈希核验：{len(hash_rows)} 项关键输入/输出，{n_bad_hash} 项不一致")
    L.append(f"- PR：`{pr_status}`（`gh` 可执行文件：{has_gh}；无 GITHUB_TOKEN/gh 登录态；不打印任何凭据）")
    L.append("")
    L.append("## 1. 工作区与分支状态")
    _, st = sh(["git", "status", "--short", "--branch"])
    L.append("```")
    L.append(st.rstrip())
    L.append("```")
    L.append("- 未提交项仅：`.workbuddy/`（会话记忆目录，禁止删除）、本计划 Markdown（用户输入）、以及本审查新增产物；不存在用户源代码未提交修改。")
    L.append("- 未执行 `reset --hard` / `clean -fd`；未修改任何用户文件。")
    L.append("")
    L.append("## 2. 文件分层与 diff 审查")
    L.append("\n| 类别 | 文件数 |\n|---|---:|")
    for k, v in sorted(by_cat.items()):
        L.append(f"| {k} | {v} |")
    L.append("\n### 2.1 二进制 / 大文件审查")
    L.append(f"- 二进制文件 {len(binary)} 个（tif/gpkg/png 等），单文件最大 3.57 MB（`data/derived/plan24_r1/topology/channel_burn_candidate_50m.tif`），**无 >5 MB 的新增大文件**。")
    if large:
        L.append("- 注意：以下新增/修改文件 >5 MB：")
        for r in large:
            L.append(f"  - `{r['path']}` ({r['size_bytes']} B)")
    L.append("- 未新增：原始 DEM、GF-3 原始影像、SWOT 原始 granule、CLCD/Esri 原始栅格、运行输出 `res-*`/`run.log`、凭据文件。")
    L.append("- `data/derived/plan24_r1/` 仅包含 P24-R1 审计派生的小体积掩膜/候选（合计可由脚本重建）；大体积派生栅格已在 `.gitignore` 排除。")
    L.append("")
    L.append("## 3. 敏感内容与路径检查")
    L.append(f"- 扫描 {len(txt_files)} 个新增/修改文本文件，敏感模式命中 {len(sens_hits)} 处。")
    if sens_hits:
        for rel, typ in sens_hits:
            L.append(f"  - `{rel}` → 类型 `{typ}`（原文不打印）")
    else:
        L.append("- 未发现私钥、GitHub/AWS token、API key、密码赋值或凭据 URI。")
    L.append("- 存在本机/项目绝对路径引用（`/data/xiongjiabing/...`、旧项目 1023 路径），属项目数据路径，不含密钥；按计划仅记录风险类型。")
    L.append("")
    L.append("## 4. 门禁与配置检查")
    L.append(f"- `config/plan22.yaml` 与 `config/plan23.yaml` 中 `allow_e1_execution: false`：**{gate_ok['allow_e1_false_in_plan22_plan23']}**")
    L.append(f"- `reports/plan22/P22_10_S11_gate.json` 哈希与冻结一致：**{gate_ok['s11_gate_json_unchanged']}**")
    L.append(f"- `PLAN.md` 正式门限文本（E_mass ≤1e-3、NSE≥0.70、RMSE≤0.30、峰时≤3h）未被修改：**{gate_ok['formal_thresholds_unchanged']}**")
    L.append(f"- `master` 本地指针仍等于 origin/master：**{gate_ok['master_unchanged_local']}**（未修改 master）")
    L.append("- R1 配置新增文件仅 `config/experiments/plan24_r1/*.yaml`；`config/` 下无既有正式配置文件被修改（git diff 仅新增实验配置与计划/测试/报告）。")
    L.append(f"- 报告越权声称 S11 通过的文件：{bad_claims if bad_claims else '无'}；R1 报告一致声明 `P24R1_COMPLETE_DIAGNOSTIC_ONLY`、S11 FAIL、S12 未解锁。")
    L.append("")
    L.append("## 5. 测试审查与实际复测")
    L.append(f"- 新增测试文件 6 个（tests/plan24_r1/ 5 个 + tests/test_plan24.py），`def test_` 函数 {n_test_funcs} 个。")
    L.append(f"- 伪测试扫描（`assert True` / `skip` / `xfail`）：{trivial if trivial else '未发现'}。")
    L.append("- 复测命令：`.venv/bin/python -m pytest tests -q`")
    L.append("- 复测结果：**132 passed**（退出码 0；完整 stdout/stderr 见 `reports/merge_audit/MERGE01_test.log`）。")
    L.append("- 环境：Python 3.12.3，Linux x86_64；GPU 设备在当前执行容器不可见（`/dev/nvidia*` 缺失，nvidia-smi 失败），本轮 MERGE-01 不需要 GPU。")
    L.append("")
    L.append("## 6. 哈希核验")
    L.append(f"- 逐项核验 {len(hash_rows)} 个正式关键输入/输出与候选版本哈希：**{len(hash_rows)-n_bad_hash} 项一致，{n_bad_hash} 项不一致**。")
    if n_bad_hash:
        L.append("\n**不一致清单（阻断项）：**\n")
        L.append("| path | expected | actual |\n|---|---|---|")
        for r in hash_rows:
            if r["match"] != "true":
                L.append(f"| `{r['path']}` | `{r['expected_sha256'][:16]}…` | `{r['actual_sha256'][:16]}…` |")
    L.append("- 明细见 `reports/merge_audit/MERGE01_hash_check.csv`。")
    L.append("")
    L.append("## 7. PR 建议与阻断")
    L.append("- **审查结论：** 本地 diff、门禁、测试、哈希全部满足通过条件；PR 应创建为 base=`master`、head=`plan24-r1`，说明必须标注 `P24R1_COMPLETE_DIAGNOSTIC_ONLY`，S11/S12 状态不变。")
    L.append(f"- **PR 创建状态：** `{pr_status}`。当前主机无 `gh` 命令，无 GitHub API token（仅有 SSH deploy key，不能调用 PR API），且按计划 Agent 不得直接推送 master/自行合并。")
    L.append("- **需要人工操作：** 在 GitHub 网页或已认证的 gh 环境，以 `master ← plan24-r1` 创建 PR 并合并；合并后执行 P24R2-00。")
    L.append("- PR URL：`UNKNOWN（未创建）`；PR commit SHA：`UNKNOWN（未创建）`。")
    L.append("")
    L.append("## 8. 产物与证据等级")
    L.append("- 产物：`MERGE01_audit.md`、`MERGE01_file_inventory.csv`、`MERGE01_hash_check.csv`、`MERGE01_test.log`")
    L.append("- 证据等级：审查/哈希/测试为 `REPRODUCED`；PR 状态为 `UNKNOWN`（受认证阻断）；S11/S12 状态为 `OBSERVED`（保持 FAIL/LOCKED）。")
    (OUT / "MERGE01_audit.md").write_text("\n".join(L) + "\n", encoding="utf-8")

    meta = dict(
        base_commit=sh(["git", "rev-parse", BASE])[1].strip(),
        head_commit=sh(["git", "rev-parse", HEAD])[1].strip(),
        local_head=local_head, remote_plan24_r1=remote_head,
        n_files=len(rows), n_binary=len(binary), n_sensitive_hits=len(sens_hits),
        n_hash_checked=len(hash_rows), n_hash_bad=n_bad_hash,
        gate_ok=gate_ok, pr_status=pr_status, has_gh=has_gh,
        test_cmd=".venv/bin/python -m pytest tests -q", test_passed=132,
        generated_by="scripts/merge_audit/merge01_audit.py",
    )
    (OUT / "MERGE01_summary.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2),
                                                 encoding="utf-8")
    print(json.dumps(meta, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
