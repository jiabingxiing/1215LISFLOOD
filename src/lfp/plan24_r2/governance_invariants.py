"""WP71：plan24-r2 研究分支的稳定保护不变量（替代过期的 HEAD 相等断言）。

设计原则（WP71）：
- **不得**把“当前 HEAD == 某个历史提交”写成测试断言——任何正常提交前移都会让其过期。
- 只断言跨提交前移仍然成立的受保护不变量：
    1. 当前分支 = plan24-r2；`master` 仍是冻结基线合并提交 a61a244…；
    2. 历史证据提交 e9f0685 / cb27440 / 8ad5a66 仍在 HEAD 的祖先链中（历史被覆盖即失败）；
    3. C0 八个正式输入 SHA-256 不变；
    4. 正式 CUDA 二进制哈希不变；
    5. 官方评分器 scripts/12_evaluate.py 与 src/lfp/metrics.py 哈希不变；
    6. 门禁状态不变（S11 FAIL / S12 LOCKED / E1 shadow_only / E3 NOT_OPEN / WP06 GATE_NOT_PASSED）；
    7. 受保护源码/配置路径无 diff。
- 所有黄金值存 `config/experiments/plan24_r2/wp71_protected_invariants.json`，由
  `scripts/plan24_r2/24r2_wp71_test_governance_repair.py` 生成。
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
GOLDEN = ROOT / "config/experiments/plan24_r2/wp71_protected_invariants.json"
C0_DIR = ROOT / "runs/plan24_r2/P24R2-C0-E2-BASE"
C0_INPUTS = ["dem.asc", "manning.asc", "start.wd", "model.bci", "model.bdy",
             "net_rain.rain", "run.par", "stage.stage"]
CUDA_BIN = ROOT / "models/lisflood-fp-8.3/build/lisflood"
SCORER_FILES = ["scripts/12_evaluate.py", "src/lfp/metrics.py"]
PROTECTED_DIFF_PATHS = ["models/lisflood-fp-8.3/source", "scripts/12_evaluate.py",
                        "src/lfp/metrics.py", "config/plan22.yaml", "config/plan23.yaml"]
EXPECTED_GATE_KEYS = ["S11", "S12", "E1", "E3", "WP06", "allow_e1_execution",
                      "allow_s12_execution", "e3_open", "allow_e3_execution",
                      "S11_e_mass", "S11_e_mass_pass"]


def _sha(path: Path) -> str | None:
    if not path.is_file():
        return None
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def _git(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=str(ROOT), text=True).strip()


def read_gate_state(root: Path = ROOT) -> dict:
    """从既有门禁记录（只读）计算当前门禁状态 dict。"""
    s11 = json.loads((root / "reports/plan22/P22_10_S11_gate.json").read_text(encoding="utf-8"))
    import yaml
    cfg = yaml.safe_load((root / "config/plan23.yaml").read_text(encoding="utf-8"))
    e3rec = json.loads((root / "manifests/plan24_r2/e3_sealed_commitment_record.json").read_text(
        encoding="utf-8"))
    payload = e3rec.get("commitment_payload", {})
    inv = json.loads((root / "reports/plan24_r2/WP32_WP41_GATE_INVARIANT.json").read_text(
        encoding="utf-8"))
    allow_e1 = bool(cfg.get("allow_e1_execution"))
    allow_s12 = bool(cfg.get("allow_s12_execution"))
    e3_open = bool(payload.get("e3_open"))
    allow_e3 = bool(payload.get("allow_e3_execution"))
    return {
        "S11": "FAIL" if not bool(s11.get("s11_pass")) else "PASS",
        "S12": "LOCKED" if not allow_s12 else "OPEN",
        "E1": "shadow_only" if not allow_e1 else "OPEN",
        "E3": "NOT_OPEN" if (not e3_open and not allow_e3) else "OPEN",
        "WP06": str(inv.get("gates", {}).get("WP06", "UNKNOWN")),
        "allow_e1_execution": allow_e1,
        "allow_s12_execution": allow_s12,
        "e3_open": e3_open,
        "allow_e3_execution": allow_e3,
        "S11_e_mass": float(s11.get("e_mass")),
        "S11_e_mass_pass": bool(s11.get("e_mass_pass")),
    }


def observe_current(root: Path = ROOT) -> dict:
    """观察当前仓库状态（供 evaluate 使用）。"""
    branch = _git("rev-parse", "--abbrev-ref", "HEAD")
    head = _git("rev-parse", "HEAD")
    master = _git("rev-parse", "master")
    ancestors = _git("rev-list", "HEAD").split()
    c0 = {f: _sha(root / "runs/plan24_r2/P24R2-C0-E2-BASE" / f) for f in C0_INPUTS}
    scorer = {f: _sha(root / f) for f in SCORER_FILES}
    diff = subprocess.check_output(
        ["git", "diff", "HEAD", "--stat", "--", *PROTECTED_DIFF_PATHS],
        cwd=str(root), text=True).strip()
    return {
        "branch": branch, "head": head, "master": master, "ancestors": ancestors,
        "c0_formal_input_sha256": c0,
        "formal_cuda_binary_sha256": _sha(root / "models/lisflood-fp-8.3/build/lisflood"),
        "official_scorer_sha256": scorer,
        "gate_state": read_gate_state(root),
        "protected_diff": diff,
    }


def evaluate(golden: dict, observed: dict) -> dict:
    """对比 golden 不变量与 observed；返回 {'ok', 'violations', 'checks'}。

    纯函数：不读盘、不 subprocess，便于对“HEAD 前移 / 哈希被改 / 历史被覆盖”做
    正反模拟测试。
    """
    checks: list[dict] = []
    violations: list[str] = []

    def add(name: str, ok: bool, detail: str = ""):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
        if not ok:
            violations.append(name)

    pc = golden.get("protected_commits", {})
    add("branch_is_plan24_r2", observed.get("branch") == golden.get("branch"),
        f"branch={observed.get('branch')}")
    add("master_is_frozen_baseline", observed.get("master") == pc.get("master_baseline"),
        f"master={observed.get('master')}")
    anc = set(observed.get("ancestors") or [])
    missing = [c for c in pc.get("required_ancestors", []) if c not in anc]
    add("required_history_ancestors_present", not missing,
        f"missing={missing}")

    exp = golden.get("c0_formal_input_sha256", {})
    obs = observed.get("c0_formal_input_sha256") or {}
    bad = sorted(k for k in exp if obs.get(k) != exp[k])
    add("c0_formal_input_sha256_unchanged", not bad, f"mismatch={bad}")

    add("formal_cuda_binary_sha256_unchanged",
        observed.get("formal_cuda_binary_sha256") == golden.get("formal_cuda_binary_sha256"),
        f"got={observed.get('formal_cuda_binary_sha256')}")

    exp_s = golden.get("official_scorer_sha256", {})
    obs_s = observed.get("official_scorer_sha256") or {}
    bad_s = sorted(k for k in exp_s if obs_s.get(k) != exp_s[k])
    add("official_scorer_sha256_unchanged", not bad_s, f"mismatch={bad_s}")

    exp_g = golden.get("gate_state", {})
    obs_g = observed.get("gate_state") or {}
    bad_g = sorted(k for k in exp_g if obs_g.get(k) != exp_g[k])
    add("gate_state_unchanged", not bad_g, f"mismatch={bad_g}")

    add("protected_paths_clean", (observed.get("protected_diff") or "") == "",
        str(observed.get("protected_diff") or "")[:300])

    return {"ok": not violations, "violations": violations, "checks": checks,
            "n_checks": len(checks)}


def load_golden(path: Path = GOLDEN) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def check_current_repo() -> dict:
    """当前仓库是否满足全部受保护不变量（WP56 测试与 WP71 测试共用入口）。"""
    return evaluate(load_golden(), observe_current())
