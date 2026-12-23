"""WP55 跨工作包综合与生产候选隔离测试。"""
import json
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]


def test_wp55_manifest_valid_and_deps_all_terminal():
    import sys
    sys.path.insert(0, str(ROOT / "src"))
    from lfp.plan24_r2.completion import WP_DEPENDENCIES, TERMINAL_WP_STATUSES, validate_manifest_fields
    m = json.loads((ROOT / "manifests/plan24_r2/wp55_manifest.json").read_text())
    assert validate_manifest_fields(m) == []
    assert m["production_candidate"] is False
    assert m["independent_validation"] == 0
    for d in WP_DEPENDENCIES["WP55"]:
        md = json.loads((ROOT / f"manifests/plan24_r2/{d.lower()}_manifest.json").read_text())
        assert md["completion_status"] in TERMINAL_WP_STATUSES


def test_no_production_candidate_any_wp():
    p = pd.read_csv(ROOT / "reports/plan24_r2/WP55_PRODUCTION_CANDIDATE_ISOLATION_AUDIT.csv")
    assert (~p.auto_promoted.astype(bool)).all()
    assert (~p.production_candidate_with_user_only.astype(bool)).all()
    assert (~p.production_candidate_authorized.astype(bool)).all()


def test_all_included_wp_results_present():
    r = pd.read_csv(ROOT / "reports/plan24_r2/WP55_CROSS_WP_SYNTHESIS_RESULTS.csv")
    expected = {f"WP{i}" for i in range(42, 55)}
    assert set(r.wp) == expected
    assert r.sha256_all_match.all()
    assert r.all_dependencies_terminal.all()
