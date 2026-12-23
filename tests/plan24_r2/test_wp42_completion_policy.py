import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import completion as CP  # noqa: E402


def base_manifest(status="COMPLETED_NEGATIVE"):
    return dict(
        wp="WP50", completion_status=status, hypothesis_status="NOT_SUPPORTED_WITHIN_TESTED_DOMAIN",
        evidence_role="DIAGNOSTIC", validity_flags=[], blocked_reason=None,
        alternative_paths=["alternate_closure"], next_independent_tasks=["WP51", "WP55"],
        performance_gate_is_stop_condition=False, production_candidate_auto_generated=False,
    )


def test_schema_sync_and_required_fields():
    schema = CP.load_schema(ROOT / "config/experiments/plan24_r2/experiment_status.schema.json")
    assert set(schema["required"]) == set(CP.REQUIRED_MANIFEST_FIELDS)
    assert set(schema["properties"]["completion_status"]["enum"]) == CP.COMPLETION_STATUSES
    assert CP.validate_manifest_fields(base_manifest()) == []


@pytest.mark.parametrize("status", sorted(CP.COMPLETED_STATUSES))
def test_all_completed_statuses_release_dependents_including_negative(status):
    # WP44 依赖 WP43；WP43 以任意 COMPLETED_* 完成均应释放 WP44（负面结果不阻塞研究依赖）
    st = {w: "COMPLETED_VALID" for w in CP.WP_DEPENDENCIES}
    st["WP43"] = status
    st["WP44"] = "NOT_RUN"
    ready = CP.compute_ready_set(st)
    assert "WP44" in ready


def test_completed_negative_does_not_stop_independent_or_dependent_wp():
    st = {"WP43": "COMPLETED_NEGATIVE", "WP42": "COMPLETED_VALID"}
    ready = CP.compute_ready_set(st)
    assert "WP44" in ready and "WP45" in ready and "WP47" in ready
    dec = CP.check_stop_decision(completion_status="COMPLETED_NEGATIVE", downstream_wp="WP44",
                                 remaining_ready_tasks=["WP44", "WP45"])
    assert dec["allowed_to_stop_globally"] is False
    assert "WP44" in dec["continue_with"]


def test_blocked_technical_releases_non_dependent_tasks():
    rel = CP.blocked_releases_dependents("WP44", {})
    assert "WP46" in rel["blocked_dependents"]  # WP46 directly depends on WP44
    assert "WP48" in rel["released_independent_tasks"]
    assert rel["global_stop"] is False
    m = base_manifest("BLOCKED_TECHNICAL")
    m["blocked_reason"] = "binary unavailable"
    m["alternative_paths"] = ["CPU full-double paired path"]
    assert CP.validate_manifest_fields(m) == []
    m["alternative_paths"] = []
    assert CP.validate_manifest_fields(m) != []


def test_production_candidate_never_auto_from_metrics():
    rm = dict(evidence_role="CALIBRATION",
              metrics={"emass_pass": True, "stations": {"80704100": {"nse_rise": 0.95, "rmse_rise_m": 0.1}}})
    out = CP.derive_production_candidate(rm)
    assert out["metric_gate_would_pass"] is True
    assert out["production_candidate"] is False
    assert out["evidence_role"] == "CALIBRATION"
    out2 = CP.derive_production_candidate(rm, user_authorization="user-approved-2026-12-22",
                                          production_review={"approved": True})
    assert out2["production_candidate"] is True


def test_full_wp42_wp56_dag_acyclic():
    seen = set()
    visiting = set()

    def visit(w):
        assert w not in visiting, "cycle"
        if w in seen:
            return
        visiting.add(w)
        for d in CP.WP_DEPENDENCIES[w]:
            visit(d)
        visiting.remove(w)
        seen.add(w)
    for w in CP.WP_DEPENDENCIES:
        visit(w)
    assert seen == set(CP.WP_DEPENDENCIES)
