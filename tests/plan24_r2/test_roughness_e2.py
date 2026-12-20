"""PLAN24-R2 §P24R2-10 回归测试：固定几何的 R0/R1/R2/R3 糙率对照（单因素门禁、主槽保护、多目标并列）。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

MF = C.MAN / "P24R2_10_roughness_e2_manifest.json"
BASE = "P24R2-C0-E2-BASE"
RUNS_R = ("P24R2-R1-E2-CLCD", "P24R2-R2-E2-ESRI", "P24R2-R3-E2-FUSION")
GATE = 1e-3


def _man() -> dict:
    if not MF.exists():
        pytest.skip(f"缺少 {MF}（P24R2-10 未运行）")
    return json.loads(MF.read_text())


def _skip_unless(*paths: Path):
    for p in paths:
        if not p.exists():
            pytest.skip(f"缺少 {p}")


def test_status_pass_and_single_factor_gates():
    m = _man()
    assert m["status"] == "PASS"
    assert all(m["checks"].values()), m["checks"]
    for rid, g in m["gates"].items():
        assert g["staging_passed"] and g["other_inputs_identical"]
        if rid.startswith("P24R2-R"):
            assert g["factor_file"] == "manning.asc" and g["channel_protected"] is True
            # 因子 SHA 与 WP09 产物一致
            rough_sha = C.sha256(C.ROOT / "data/derived/plan24_r2/roughness" /
                                 {"P24R2-R1-E2-CLCD": "R1_CLCD_n.asc", "P24R2-R2-E2-ESRI": "R2_ESRI_n.asc",
                                  "P24R2-R3-E2-FUSION": "R3_FUSION_n.asc"}[rid])
            assert g["manning_sha256"] == rough_sha, rid


def test_r0_equals_frozen_baseline():
    m = _man()
    assert m["checks"]["r0_equals_baseline"] is True
    assert m["gates"][BASE]["manning_sha256"] == C.sha256(C.C0 / "manning.asc")


def test_healthy_and_formal_gate_unchanged():
    m = _man()
    for rid, v in m["emass"].items():
        assert v > GATE, rid                       # 正式 E_mass 门限未被改写，S11 保持 FAIL
    for rid, g in m["gates"].items():
        assert g["healthy"] is True


def test_pareto_table_both_stations_all_runs():
    _skip_unless(C.REP / "P24R2_10_pareto_table.csv")
    p = pd.read_csv(C.REP / "P24R2_10_pareto_table.csv", dtype={"station_id": str, "run_id": str})
    for rid in (BASE, *RUNS_R):
        s = p[p.run_id == rid]
        assert set(s.station_id) == {"80704000", "80704100"}, rid
    # 多指标并列：每 run 含 NSE/RMSE/峰时/E_mass/槽蓄/面闭合
    for col in ("nse_rise", "rmse_rise_m", "peak_timing_h", "emass", "S_max_Mm3", "face_closure_pct"):
        assert col in p.columns and p[col].notna().all()


def test_report_pareto_and_statements():
    rep = C.REP / "P24R2_10_landcover_roughness_e2_comparison.md"
    _skip_unless(rep)
    txt = rep.read_text(encoding="utf-8")
    assert "`PASS`" in txt
    assert "DIAGNOSTIC_ONLY" in txt and "S11 FAIL 不变" in txt.replace("`DIAGNOSTIC_ONLY`（正式 E_mass 全部 >1e-3，S11 FAIL 不变）", "DIAGNOSTIC_ONLY")
    assert "不得表述为已验证范围" in txt
    assert "R1 vs C0" in txt and "R2 vs C0" in txt and "R3 vs C0" in txt
    assert "P24R2-11" in txt


def test_inundation_and_figures_exist():
    _skip_unless(C.REP / "P24R2_10_inundation.csv")
    i = pd.read_csv(C.REP / "P24R2_10_inundation.csv")
    assert len(i) == 7                                     # C0 + C0-FIXAB + R1/R1-F + R2/R2-F + R3
    assert (C.ROOT / "figures/plan24_r2/P24R2_10_hydrographs.png").exists()
    assert (C.ROOT / "figures/plan24_r2/P24R2_10_inundation_diff.png").exists()
