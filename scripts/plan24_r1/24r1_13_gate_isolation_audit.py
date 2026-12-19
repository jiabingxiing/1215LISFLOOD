#!/usr/bin/env python3
"""P24R1-13：正式门禁隔离审计（只读）。

检查项：
1. 所有本轮 manifest 均含 §6 门禁字段且值正确；
2. 所有输出路径都在 PLAN24-R1 允许目录内；
3. 正式输入/配置/S11 gate 的 SHA256 与 P24R1-00 冻结值一致；
4. `config/plan22.yaml` 的 `allow_e1_execution` 仍为 false；
5. 任何报告/JSON 中不出现 S11_PASS / S12_PASS / MODEL_VALIDATED；
6. E1 shadow 输出不在正式 E1 目录，且未声称 E1 盲验证通过；
7. run 目录清单。

输出：reports/plan24_r1/P24R1_13_gate_isolation_audit.md (+json) 与 manifest。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lfp.diagnostics.plan24_r1.manifest import (  # noqa: E402
    ALLOWED, FORMAL_PATHS, GATE_ISOLATION, OUT_REPORTS, md_table, sha256_file,
    write_manifest,
)

REP = OUT_REPORTS
MAN = REP / "manifests"
FORBIDDEN = ["S11_PASS", "S12_PASS", "MODEL_VALIDATED"]
# 这些目录属于正式资产，禁止作为本轮写入目标
PROTECTED_DIRS = [
    "runs/E1/50m-base-imerg", "runs/E2/50m-s11best-imerg", "config",
    "data/processed/terrain", "data/processed/channel",
]


def _load_frozen():
    p = REP / "P24R1_00_manifest.json"
    return json.loads(p.read_text(encoding="utf-8"))


def main() -> int:
    (REP / "manifests").mkdir(parents=True, exist_ok=True)
    frozen = _load_frozen()
    script = "scripts/plan24_r1/24r1_13_gate_isolation_audit.py"

    # 1 + 2. manifest 检查
    checks = []
    manifests = sorted(MAN.glob("*.json"))
    bad_gate = []
    outside = []
    for p in manifests:
        try:
            obj = json.loads(p.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            bad_gate.append((p.name, f"json error {e}"))
            continue
        for k, v in GATE_ISOLATION.items():
            if obj.get(k) != v:
                bad_gate.append((p.name, f"{k}={obj.get(k)!r} != {v!r}"))
        for o in obj.get("outputs", []):
            rp = (ROOT / o["path"]).resolve()
            if not any(str(rp) == str(a.resolve()) or str(rp).startswith(str(a.resolve()) + "/")
                       for a in ALLOWED):
                outside.append((p.name, o["path"]))
    checks.append(dict(check="manifests_all_have_gate_isolation",
                       n_manifests=len(manifests), failures=bad_gate,
                       passed=not bad_gate))
    checks.append(dict(check="manifest_outputs_inside_allowed_dirs",
                       n_outside=len(outside), failures=outside,
                       passed=not outside))

    # 3. 正式输入哈希
    formal = {}
    for key in ("inputs", "outputs"):
        for rec in frozen.get(key, []):
            if isinstance(rec, dict) and rec.get("exists") and rec.get("sha256"):
                formal[rec["path"]] = rec["sha256"]
    # P24R1-00 把正式输入哈希放在 extra.formal_hashes（inputs/outputs 只列了几份文档）；
    # 必须一并复核，否则“正式文件未改”的检查会漏掉 terrain/channel/config/E2。
    formal_from_extra = dict(frozen.get("extra", {}).get("formal_hashes", {}))
    targets_extra = {k: v for k, v in formal_from_extra.items()
                     if k.startswith(("data/processed/terrain/", "data/processed/channel/",
                                      "data/processed/roughness/", "config/",
                                      "runs/E2/50m-s11best-imerg/",
                                      "reports/plan22/P22_10_S11_gate.json"))}
    targets = {k: v for k, v in formal.items()
               if k.startswith(("data/processed/terrain/", "data/processed/channel/",
                                "data/processed/roughness/", "config/",
                                "runs/E2/50m-s11best-imerg/",
                                "reports/plan22/P22_10_S11_gate.json"))}
    targets.update(targets_extra)
    bad_hash = []
    for rel, h in targets.items():
        p = ROOT / rel
        if not p.exists():
            bad_hash.append((rel, "missing"))
        elif sha256_file(p) != h:
            bad_hash.append((rel, "changed"))
    checks.append(dict(check="formal_inputs_unchanged",
                       n_checked=len(targets),
                       n_from_extra=len(targets_extra),
                       failures=bad_hash, passed=not bad_hash))

    # 4. E1 锁
    cfg = yaml.safe_load((ROOT / "config/plan22.yaml").read_text(encoding="utf-8"))
    allowed = cfg.get("allow_e1_execution")
    py = (ROOT / "src/lfp/plan22.py").read_text(encoding="utf-8")
    e1_fn = re.search(r"def e1_allowed\(.*?\n(?:.*\n){0,12}", py)
    checks.append(dict(check="allow_e1_execution_still_false", value=allowed,
                       passed=(allowed is False)))
    checks.append(dict(check="e1_allowed_function_present", passed=bool(e1_fn)))

    # 5. 禁止 verdict 字串（只扫本轮报告/JSON；避免把计划文本自身扫进来）
    hits = []
    for p in list(REP.glob("*.md")) + list(REP.glob("*.json")) + list(REP.glob("*.csv")):
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:  # noqa: BLE001
            continue
        for w in FORBIDDEN:
            if w in txt:
                hits.append((p.name, w))
    checks.append(dict(check="no_forbidden_verdict_strings", hits=hits, passed=not hits))

    # 6. E1 正式目录干净
    e1 = ROOT / "runs/E1/50m-base-imerg"
    e1_extra = []
    for name in ("res.mass", "eval.json", "run.log", "run_manifest.json"):
        if (e1 / name).exists():
            e1_extra.append(name)
    checks.append(dict(check="formal_e1_dir_has_no_run_outputs",
                       unexpected=e1_extra, passed=not e1_extra))
    dirs = sorted(p.name for p in (ROOT / "runs/diagnostics/PLAN24-R1").glob("*")
                  if p.is_dir())
    checks.append(dict(check="diagnostic_run_dirs", dirs=dirs, passed=True))

    # 7. 本轮配置 diagnostic 标记
    cfg_checks = []
    for p in sorted((ROOT / "config/experiments/plan24_r1").glob("*.yaml")):
        c = yaml.safe_load(p.read_text(encoding="utf-8"))
        cfg_checks.append(dict(file=p.name, diagnostic_only=c.get("diagnostic_only"),
                               shadow_diagnostic=c.get("shadow_diagnostic")))
    checks.append(dict(check="plan24r1_configs_marked_diagnostic",
                       configs=cfg_checks,
                       passed=all(c["diagnostic_only"] is True for c in cfg_checks)))

    all_ok = all(c["passed"] for c in checks)

    report = [
        "# P24R1-13 正式门禁隔离审计",
        "",
        f"- 结论：**{'PASS（隔离成立）' if all_ok else 'FAIL（存在越界）'}**",
        "- 本审计只读；不修改 `config/plan22.yaml`、`e1_allowed()`、正式 DEM/配置、"
        "E2 基准或 E1 输入。",
        "- 正式 S11 仍为 FAIL、S12 仍 LOCKED；本轮任何输出均未改门禁。",
        "",
        "| 检查 | 结果 |",
        "|---|---|",
    ]
    for c in checks:
        report.append(f"| {c['check']} | {'PASS' if c['passed'] else 'FAIL'} |")

    report += ["", "## 1. manifest 门禁字段", "",
               f"共检查 {len(manifests)} 个 manifest；失败 {len(bad_gate)} 条。"]
    if bad_gate:
        report += [f"- {a}: {b}" for a, b in bad_gate]
    report += ["", "## 2. 正式输入哈希复核", "",
               f"逐项复核 {len(targets)} 个正式路径；变化/缺失 {len(bad_hash)} 条。"]
    if bad_hash:
        report += [f"- {a}: {b}" for a, b in bad_hash]
    report += ["", "## 3. 禁止字串扫描", "",
               f"扫描 `reports/plan24_r1/` 下 md/json/csv；命中 {len(hits)} 条。"
               "（这些字符串只存在于“不得输出”的说明中时也应改写，避免歧义。）"]
    if hits:
        report += [f"- {a}: {b}" for a, b in hits]
    report += ["", "## 4. 运行目录", "",
               "、".join(f"`{d}`" for d in dirs) or "（无）"]
    report += ["", "## 5. 本轮配置标记", "",
               md_table([dict(file=c["file"], diagnostic_only=str(c["diagnostic_only"]),
                              shadow_diagnostic=str(c["shadow_diagnostic"]))
                         for c in cfg_checks])]
    report += ["", "## 6. 正式 E1 目录", "",
               f"`runs/E1/50m-base-imerg` 未出现运行输出：{not e1_extra}"
               + (f"；异常：{e1_extra}" if e1_extra else "")]

    out_md = REP / "P24R1_13_gate_isolation_audit.md"
    out_json = REP / "P24R1_13_gate_isolation_audit.json"
    out_md.write_text("\n".join(report) + "\n", encoding="utf-8")
    out_json.write_text(json.dumps(dict(
        all_ok=all_ok, checks=checks,
        n_manifests=len(manifests), n_formal_checked=len(targets),
        forbidden_hits=hits, run_dirs=dirs), ensure_ascii=False, indent=2),
        encoding="utf-8")

    write_manifest(
        script,
        [REP / "P24R1_00_manifest.json"] + manifests + [
            ROOT / "config/plan22.yaml", ROOT / "src/lfp/plan22.py",
            ROOT / "reports/plan22/P22_10_S11_gate.json"],
        [out_md, out_json],
        REP / "manifests/P24R1_13_gate_isolation_manifest.json",
        extra=dict(all_ok=all_ok, n_manifests=len(manifests),
                   n_formal_checked=len(targets),
                   n_formal_checked_from_extra=len(targets_extra),
                   checks=[c["check"] for c in checks]))
    print(out_md, "all_ok=", all_ok)
    for c in checks:
        print(("PASS " if c["passed"] else "FAIL ") + c["check"])
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
