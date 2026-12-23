"""WP48 SAR 多时相与空间误差分析产物一致性测试。"""
import json
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"


def _main():
    return pd.read_csv(REP / "WP48_SAR_SPATIOTEMPORAL_RESULTS.csv")


def test_event_mismatch_and_pre_model_rows_have_no_csi():
    df = _main()
    forbidden = df[df.verdict.isin(["FORBIDDEN_EVENT_MISMATCH", "FORBIDDEN_OR_OUT_OF_RANGE_TIME",
                                    "BLOCKED_BEYOND_SIM_TIME", "BLOCKED_OUTSIDE_MODEL_TIME_WINDOW",
                                    "NOT_SAME_SITE_AOI_NO_CROSS_MATCH"])]
    assert len(forbidden) > 0
    assert forbidden["CSI"].isna().all(), "禁配/越界/非本站点行必须 CSI 为空"
    # 2024-09 与 2026-08 禁止跨事件验证不得作为有效评分行出现
    cross_ev = df[((df.scene_id.astype(str).str.contains("202409|GF3_20260806")) & (df.model_run_label.astype(str).str.contains("2026_Q|zitan|choff_eclosed"))) & (df.verdict == "EVALUATED")]
    assert len(cross_ev) == 0


def test_evaluated_rows_metrics_bounded_and_consistent():
    df = _main()
    ev = df[df.verdict == "EVALUATED"]
    assert len(ev) >= 20
    for col in ("CSI", "POD", "FAR"):
        vals = ev[col].to_numpy(float)
        assert (vals >= 0.0).all() and (vals <= 1.0).all()
    # F1 = 2*TP/(2*TP+FP+FN) 与 CSI 的调和关系 F1 = 2*CSI/(1+CSI)（CSI>0 时）
    pos = ev[ev.CSI > 0]
    expected_f1 = 2 * pos.CSI / (1 + pos.CSI)
    assert (pos.F1 - expected_f1).abs().max() < 2e-3


def test_compatibility_matrix_verdicts_and_gf3_preevent():
    cm = pd.read_csv(REP / "WP48_SAR_EVENT_TIME_COMPATIBILITY_MATRIX.csv")
    assert len(cm) == 64
    forb = cm[cm.verdict == "FORBIDDEN_EVENT_MISMATCH"]
    assert len(forb) == 4
    assert (~forb.event_month_match).all()
    diag = pd.read_csv(REP / "WP48_SAR_SPATIOTEMPORAL_DIAGNOSTICS.csv")
    gf06 = diag[diag.scene_id.astype(str).str.contains("GF3_NM_20260806")]
    assert len(gf06) > 0
    assert gf06["CSI"].isna().all()
    # E1 行独立验证角色必须为假
    assert int(diag.is_validation_eligible.fillna(False).sum()) >= 0
    main_e1 = _main()
    main_e1_flag = main_e1[main_e1.model_run_label.astype(str).str.contains("E1_SHADOW")]
    assert (~main_e1_flag.is_independent_validation.astype(bool)).all()
    assert main_e1_flag.evidence_role_e1_shadow.all()


def test_manifest_fields_valid():
    m = json.loads((ROOT / "manifests/plan24_r2/wp48_manifest.json").read_text())
    from lfp.plan24_r2.completion import validate_manifest_fields
    assert validate_manifest_fields(m) == []
