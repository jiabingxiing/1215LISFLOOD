"""WP71：过期 HEAD 断言修复的测试治理回归测试（正反两向）。"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from lfp.plan24_r2 import governance_invariants as GI  # noqa: E402

REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"


def test_golden_protected_invariants_schema():
    g = GI.load_golden()
    assert g["schema"] == "WP71_PROTECTED_INVARIANTS_V1"
    assert g["branch"] == "plan24-r2"
    assert g["protected_commits"]["master_baseline"] == "a61a24481f05c34ae127a74b35a90b5cf007b054"
    assert len(g["protected_commits"]["required_ancestors"]) == 3
    assert len(g["c0_formal_input_sha256"]) == 8
    assert g["gate_state"]["S11"] == "FAIL" and g["gate_state"]["E3"] == "NOT_OPEN"
    assert g["gate_state"]["S12"] == "LOCKED" and g["gate_state"]["E1"] == "shadow_only"


def test_current_repo_meets_protected_invariants():
    r = GI.check_current_repo()
    assert r["ok"], r["violations"]
    assert r["n_checks"] >= 7


def test_head_advance_does_not_fail():
    """HEAD 正常前移（换成任意新 sha）不应触发失败。"""
    g = GI.load_golden()
    o = GI.observe_current()
    o["head"] = "f" * 40
    r = GI.evaluate(g, o)
    assert r["ok"], r["violations"]


def test_formal_baseline_hash_changes_fail():
    """正式基线哈希改变（C0 / CUDA / 评分器）必须失败。"""
    g = GI.load_golden()
    base = GI.observe_current()

    o = json.loads(json.dumps(base))
    o["c0_formal_input_sha256"]["dem.asc"] = "0" * 64
    assert not GI.evaluate(g, o)["ok"]

    o = json.loads(json.dumps(base))
    o["formal_cuda_binary_sha256"] = "0" * 64
    assert not GI.evaluate(g, o)["ok"]

    o = json.loads(json.dumps(base))
    o["official_scorer_sha256"]["scripts/12_evaluate.py"] = "0" * 64
    assert not GI.evaluate(g, o)["ok"]


def test_history_evidence_overwritten_fails():
    """历史证据提交被覆盖（祖先链缺失）必须失败。"""
    g = GI.load_golden()
    o = GI.observe_current()
    victim = g["protected_commits"]["required_ancestors"][0]
    o["ancestors"] = [a for a in o["ancestors"] if a != victim]
    r = GI.evaluate(g, o)
    assert not r["ok"]
    assert "required_history_ancestors_present" in r["violations"]


def test_gate_or_protected_diff_change_fails():
    g = GI.load_golden()
    o = GI.observe_current()
    o["gate_state"]["S11"] = "PASS"
    assert not GI.evaluate(g, o)["ok"]
    o = GI.observe_current()
    o["protected_diff"] = " M scripts/12_evaluate.py | 1 +"
    assert not GI.evaluate(g, o)["ok"]


def test_stale_head_equality_assertion_removed():
    """旧测试不再断言 HEAD 等于任何固定历史提交。"""
    t = (ROOT / "tests/plan24_r2/test_wp56_production_assessment.py").read_text(encoding="utf-8")
    assert "e9f06857b274ed588c59bd625d946e3fea82f9e8" not in t
    assert "git_head ==" not in t
    assert "check_current_repo" in t


def test_wp71_report_manifest_and_simulations():
    d = json.loads((REP / "WP71_PROTECTED_INVARIANTS.json").read_text(encoding="utf-8"))
    assert d["evaluation"]["ok"] is True
    assert d["n_simulations_correct"] == len(d["simulations"]) >= 7
    assert d["required_ancestors_present"] is True
    m = json.loads((MAN / "wp71_manifest.json").read_text(encoding="utf-8"))
    assert m["completion_status"] == "COMPLETED_VALID"
    assert m["independent_validation"] == 0
    for f in m["deliverables"]:
        assert (ROOT / f).exists(), f
    assert (REP / "WP71_TEST_GOVERNANCE_REPAIR.md").exists()
