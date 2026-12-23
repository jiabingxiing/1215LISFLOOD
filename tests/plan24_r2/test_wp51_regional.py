"""WP51 区域参数化层级执行测试。"""
import json
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]


def test_wp51_manifest_valid():
    import sys
    sys.path.insert(0, str(ROOT / "src"))
    from lfp.plan24_r2.completion import validate_manifest_fields
    from lfp.plan24_r2 import common as C
    m = json.loads((ROOT / "manifests/plan24_r2/wp51_manifest.json").read_text())
    assert validate_manifest_fields(m) == []
    assert m["completion_status"].startswith("COMPLETED")
    assert m["independent_validation"] == 0
    assert m["designed_vs_executed"]["DESIGNED"] != m["designed_vs_executed"]["EXECUTED"]


def test_wp51_monte_carlo_repeat_count_and_modes():
    df = pd.read_csv(ROOT / "runs/plan24_r2/_wp51_control/wp51_monte_carlo_repeats.csv")
    assert len(df) == 400
    assert set(df.scenario_mode.unique()) == {"well_specified_class", "misspecified_prior_1region"}
    assert np.isfinite(df.tau_hat).all() and (df.tau_hat > 0).all()


def test_wp51_real_regions_flags_and_columns():
    df = pd.read_csv(ROOT / "reports/plan24_r2/WP51_REGIONAL_PARAMETERIZATION_DIAGNOSTICS.csv")
    real = df[df.record_type == "REAL_REGION_FULL_FEATURE_AND_PARAMETER"]
    assert len(real) == 4
    assert set(real.region_id) == {"E2_ningming_2026", "GUIGANG_2024", "JIULONG_2024", "NINGMING_2024"}
    nm = real[real.region_id == "NINGMING_2024"].iloc[0]
    assert not bool(nm.dem_is_matching_event_geometry)
    for p in ("n_main_channel", "n_floodplain", "cn_event", "ga_ksat_mm_h"):
        assert (real[f"{p}_hier_map_q975"] > real[f"{p}_hier_map_q025"]).all()
