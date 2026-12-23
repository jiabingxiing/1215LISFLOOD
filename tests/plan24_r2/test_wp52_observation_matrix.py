"""WP52 多区域观测矩阵与泄漏审计测试。"""
import json
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]


def test_wp52_manifest_valid_and_independent_zero():
    import sys
    sys.path.insert(0, str(ROOT / "src"))
    from lfp.plan24_r2.completion import validate_manifest_fields
    m = json.loads((ROOT / "manifests/plan24_r2/wp52_manifest.json").read_text())
    assert validate_manifest_fields(m) == []
    assert m["independent_validation"] == 0


def test_exclusivity_violations_zero():
    ex = pd.read_csv(ROOT / "reports/plan24_r2/WP52_STATION_BOUNDARY_VALIDATION_EXCLUSIVITY.csv")
    viol = ex[(ex.n_independent_validation_claims > 0) &
              ((ex.n_boundary_records > 0) | (ex.n_used_to_select_parameters > 0) | (ex.n_calibration_target > 0))]
    assert len(viol) == 0


def test_leakage_updated_rows_and_graph_integrity():
    lk = pd.read_csv(ROOT / "reports/plan24_r2/WP52_LEAKAGE_DEPENDENCY_UPDATED.csv")
    assert (lk.wp52_independent_validation == 0).all()
    # 所有 used_to_construct_boundary=True 行必须标为 BOUNDARY_INPUT_NEVER_INDEPENDENT
    b = lk[lk.used_to_construct_boundary]
    assert (b.wp52_leakage_class == "BOUNDARY_INPUT_NEVER_INDEPENDENT").all()
    nd = pd.read_csv(ROOT / "reports/plan24_r2/WP52_DEPENDENCY_GRAPH_NODES.csv")
    ed = pd.read_csv(ROOT / "reports/plan24_r2/WP52_DEPENDENCY_GRAPH_EDGES.csv")
    node_ids = set(nd.node_id)
    assert set(ed.src).issubset(node_ids)
    assert set(ed.dst).issubset(node_ids)
