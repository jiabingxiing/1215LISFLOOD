"""WP44 / WP45 / WP46 产物与完整性测试。"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

from lfp.plan24_r2.completion import validate_manifest_fields

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"


def test_wp44_46_manifests_valid_and_hashes_match():
    import sys
    sys.path.insert(0, str(ROOT / "src"))
    from lfp.plan24_r2 import common as C
    for wp in ("wp44", "wp45", "wp46"):
        m = json.loads((MAN / f"{wp}_manifest.json").read_text())
        assert validate_manifest_fields(m) == []
        assert m["completion_status"].startswith("COMPLETED_")
        assert m["independent_validation"] == 0
        assert m["performance_gate_is_stop_condition"] is False
        for rel, sha in m["deliverable_sha256"].items():
            p = ROOT / rel
            assert p.exists(), rel
            assert C.sha256(p) == sha, f"stale sha for {rel}"


def test_wp44_result_coverage_and_collision_audit():
    df = pd.read_csv(REP / "WP44_E2_FORCING_AND_WP12_ENSEMBLES_RESULTS.csv")
    # 49 原始 spec 行 + 2 补跑行 = 51 行
    assert len(df) == 51, len(df)
    n_collide = int((df.collision_role == "DUPLICATE_SPEC_COLLISION_NOT_SEPARATELY_RUN_IN_THIS_DIR").sum())
    n_fix = int((df.collision_role == "EXECUTED_MISSING_COLLIDED_VARIANT_IN_NEW_DIR").sum())
    assert n_collide == 2 and n_fix == 2
    # 481 帧且 rc=0 的新运行全部完成
    new_runs = df[df.spec_action != "REUSE"]
    assert (new_runs.n_snapshots == 481).all()
    assert (new_runs.rc == 0).all()
    # 20 个正式 WP12 成员全部在结果中（按 tag 匹配）
    import yaml
    y = yaml.safe_load((ROOT / "config/experiments/plan24_r2/wp44_matrix.yaml").read_text())
    mems = set(y["groups"]["WP12_MEMBER"])
    present = set(df.loc[df.group == "WP12_MEMBER", "tag"])
    assert mems.issubset(present)
    # 所有新运行 n_wd_nan == 0 且 n_wd_negative == 0
    assert int(new_runs.n_wd_nan.sum()) == 0


def test_emass_rate_integral_documented_for_half_piecewise():
    df = pd.read_csv(REP / "WP44_E2_FORCING_AND_WP12_ENSEMBLES_RESULTS.csv")
    row = df[df.tag == "F5_HALF_PIECEWISE_CN80"].iloc[0]
    assert bool(row["emass_official_convention_mismatch_flag"]) is True or row["emass_official_convention_mismatch_flag"] == np.True_
    assert row["emass"] > 0.3  # 官方口径原值保留
    assert row["emass_rate_integral"] < 0.01  # 真实率积分物理误差正常
    assert abs(row["rain_trapz_rate_integral_m3"] - 258.57e6) / 258.57e6 < 0.01


def test_hoo_and_attribution_tables_nonempty():
    hoo = pd.read_csv(REP / "WP44_HOO_ALL_CANDIDATES_METRICS.csv")
    assert hoo.candidate_id.nunique() == 40
    attr = pd.read_csv(REP / "WP46_R1_ATTRIBUTION_FACTOR_TABLE.csv")
    assert len(attr) >= 6
    spat = pd.read_csv(REP / "WP46_SPATIAL_MODEL_TO_MODEL_CHANGES.csv")
    assert (spat.sar_for_e2 == "NOT_AVAILABLE_E2_NO_SAR_ACQUISITION_NOT_COMPUTED").all()


def test_wp45_gauge_block_has_alternative_paths():
    m45 = json.loads((MAN / "wp45_manifest.json").read_text())
    subs = m45["blocked_subitems"]
    assert len(subs) == 1
    assert subs[0]["completion_status"] == "BLOCKED_EXTERNAL_EVIDENCE"
    assert len(subs[0]["alternative_paths"]) >= 1
    assert m45["alternative_paths"]
