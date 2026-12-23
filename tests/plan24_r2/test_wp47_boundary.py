"""WP47 贵港边界响应面与单锚点不可识别测试。"""
import json
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]


def test_wp47_manifest_valid():
    import sys
    sys.path.insert(0, str(ROOT / "src"))
    from lfp.plan24_r2.completion import validate_manifest_fields
    m = json.loads((ROOT / "manifests/plan24_r2/wp47_manifest.json").read_text())
    assert validate_manifest_fields(m) == []
    assert m["completion_status"].startswith("COMPLETED")
    assert m["independent_validation"] == 0


def test_all_44_runs_terminal_same_binary():
    t = pd.read_csv(ROOT / "reports/plan24_r2/WP47_GUIGANG_BOUNDARY_SURFACE_RUN_TERMINALS.csv")
    assert len(t) == 44
    assert (t.returncode == 0).all()
    assert (t.n_wd == 337).all()
    assert t.binary_sha256.nunique() == 1
    assert t.binary_sha256.iloc[0] == "067376a68e5992ab788bff343074d0ff1f0a5a6c716c26ff5054fa9061778674"


def test_single_anchor_strict_equivalence_and_nonuniqueness():
    r = pd.read_csv(ROOT / "reports/plan24_r2/WP47_GUIGANG_BOUNDARY_SURFACE_RESULTS.csv")
    assert len(r) == 44
    anc = r[r.anchor_locked]
    assert len(anc) == 6
    assert (anc.Q_at_t230_m3s - 10500.0).abs().max() < 1e-3
    assert (anc.wse_peak_t_h.max() - anc.wse_peak_t_h.min()) > 40.0
    assert (anc.V_input_boundary_m3.max() / anc.V_input_boundary_m3.min()) > 1.5
    m26 = pd.read_csv(ROOT / "reports/plan24_r2/WP26_B0_CPU_CONTROL_METRICS.csv", index_col=0).loc["B0_CPU_CONTROL"]
    b0 = r[r.run_id == "B0_SAMEGRID_CONTROL"].iloc[0]
    assert abs(b0.v_end_m3 - m26.v_end) / m26.v_end < 1e-5
