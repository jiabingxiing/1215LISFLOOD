"""PLAN24-R2 §P24R2-04 回归测试：几何单因素水动力对照（单因素门禁、包络判定、河段闭合、决策规则表述）。

只依赖入库的 manifest/CSV/报告轻量产物；WP04 未运行时整体跳过，不伪称通过。
"""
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

REP, MAN = C.REP, C.MAN
MF = MAN / "P24R2_04_geometry_hydro_manifest.json"
RUNS_GEOM = ("P24R2-C2-E2-GEOM", "P24R2-C2-E2-GEOM-FIXAB", "P24R2-C2A-E2-GEOM", "P24R2-C2A-E2-GEOM-FIXAB")
RUN_C0 = "P24R2-C0-E2-BASE"


def _man() -> dict:
    if not MF.exists():
        pytest.skip(f"缺少 {MF}（P24R2-04 未运行）")
    return json.loads(MF.read_text())


def _skip_unless(*paths: Path):
    for p in paths:
        if not p.exists():
            pytest.skip(f"缺少 {p}")


# ---------------------------------------------------------------- 状态与单因素门禁
def test_status_pass_and_gates():
    m = _man()
    assert m["status"] == "PASS", m["gates"]["checks"]
    gc = m["gates"]["checks"]
    assert set(gc) >= {"only_geometry_differs", "runs_healthy", "all_runs_present", "registry_consistent"}
    for rid in RUNS_GEOM:
        g = m["gates"]["runs"][rid]
        assert g["staging_passed"] and g["other_inputs_identical"] and g["only_factor_differs"]
        assert g["no_nan_inf_negative"] and g["health_pass"] and g["binary_consistent"]
    # 因子文件 SHA-256 与 P24R2-03 审计对象一致
    g3 = json.loads((MAN / "P24R2_03_geometry_manifest.json").read_text())
    sha = g3["ascii_dem_sha256"]
    for rid, lab in (("P24R2-C2-E2-GEOM", "C2"), ("P24R2-C2-E2-GEOM-FIXAB", "C2"),
                     ("P24R2-C2A-E2-GEOM", "C2a"), ("P24R2-C2A-E2-GEOM-FIXAB", "C2a")):
        st = json.loads((C.RUNS / rid / "staging_manifest.json").read_text())
        assert st["factor_file"] == "dem.asc" and st["replacement_sha256"] == sha[lab], rid


def test_binary_robustness_matrix_same_hash_within_pair():
    """同一二进制族内 binary_sha256 一致；prod 与 fixAB 不同（稳健性矩阵不是隐藏的第二因子）。"""
    m = _man()
    b = m["binary_sha256"]
    assert b[RUN_C0] == b["P24R2-C2-E2-GEOM"] == b["P24R2-C2A-E2-GEOM"]
    assert b["P24R2-C0-E2-BASE-FIXAB"] == b["P24R2-C2-E2-GEOM-FIXAB"] == b["P24R2-C2A-E2-GEOM-FIXAB"]
    assert b[RUN_C0] != b["P24R2-C0-E2-BASE-FIXAB"]


def test_e2_emass_still_fails_formal_gate():
    """正式 E_mass 门限未被改写：全部 run 的 E_mass > 1e-3，S11 状态保持 FAIL。"""
    m = _man()
    for rid, v in m["emass"].items():
        assert v > 1e-3, rid
    assert all(m["emass"][r] > 1e-3 for r in m["emass"])


# ---------------------------------------------------------------- 包络判定逻辑
def test_station_delta_verdict_logic():
    """robust ⇔ (prod/fixAB 同号且 |Δ|>包络)；verdict 与 better 方向一致；包络 = |C0-FIXAB − C0|。"""
    _skip_unless(REP / "P24R2_04_station_deltas.csv")
    sd = pd.read_csv(REP / "P24R2_04_station_deltas.csv", dtype={"station_id": str})
    for r in sd.itertuples():
        dp, df_, env = r.delta_prod, r.delta_fixAB, abs(r.envelope)
        if np.isfinite(r.base_fixAB) and np.isfinite(r.base_prod):
            assert abs(env - abs(r.base_fixAB - r.base_prod)) < 1e-9     # 包络口径 = |C0-FIXAB − C0|
        ok = np.isfinite(dp) and np.isfinite(df_)
        same = ok and (np.sign(dp) == np.sign(df_)) and dp != 0
        robust = same and min(abs(dp), abs(df_)) > env
        assert bool(r.robust) == robust, r
        if not robust:
            assert r.verdict == "within_envelope"
        else:
            better_sign = 1.0 if r.better.startswith("↑") else -1.0
            assert r.verdict == ("improved" if np.sign(dp) == better_sign else "worsened")


def test_both_stations_reported_no_single_station_selection():
    """两站并列报告（80704000/80704100 × prod/fixAB），无按单站选优。"""
    _skip_unless(REP / "P24R2_04_station_metrics.csv")
    st = pd.read_csv(REP / "P24R2_04_station_metrics.csv", dtype={"station_id": str})
    for rid in (RUN_C0, "P24R2-C0-E2-BASE-FIXAB", *RUNS_GEOM):
        s = st[st.run_id == rid]
        assert set(s.station_id) == {"80704000", "80704100"}, rid
        assert s[["nse_rise", "rmse_rise_m", "peak_timing_h"]].notna().all().all()


# ---------------------------------------------------------------- 河段闭合与 Q_n
def test_reach_ledger_closure_reported():
    """面闭合误差有限且已报告；量级不高于 15 %（断面/面口径只检验连续方程一致性）。"""
    _skip_unless(REP / "P24R2_04_reach_summary.csv")
    rs = pd.read_csv(REP / "P24R2_04_reach_summary.csv")
    assert (rs.face_closure_max_abs_pct <= 15.0).all(), rs[["run_id", "face_closure_max_abs_pct"]]
    assert (rs.transect_closure_max_abs_Mm3.notna()).all()
    # 全部 run 的河段定义一致（同一掩膜、同一断面）
    assert rs.n_sections.nunique() == 1 if "n_sections" in rs.columns else True


def test_key_section_qn_series_exist():
    _skip_unless(REP / "P24R2_04_key_section_Qn.csv")
    qn = pd.read_csv(REP / "P24R2_04_key_section_Qn.csv", dtype={"geometry_id": str, "run_id": str})
    for rid in (RUN_C0, "P24R2-C0-E2-BASE-FIXAB", *RUNS_GEOM):
        g = qn[qn.run_id == rid]
        assert {"80704000_WEST_LEG", "80704000_EAST_LEG", "80704100_NEAREST_SECTION"} <= set(g.geometry_id), rid
        assert g.Q_n_m3s.notna().all()


# ---------------------------------------------------------------- 决策规则与正式状态表述
def test_report_decision_rules_and_gate_statements():
    rep = REP / "P24R2_04_geometry_hydrodynamic_comparison.md"
    _skip_unless(rep)
    txt = rep.read_text(encoding="utf-8")
    assert "`PASS`" in txt or "状态：** `PASS`" in txt
    assert "S11 保持 FAIL" in txt and "S12 LOCKED" in txt          # 门禁状态未被改写
    assert "真实测验断面 UNKNOWN" in txt or "UNKNOWN" in txt        # 观测算子不确定性表述保留
    assert "DIAGNOSTIC_ONLY" in txt                                # 正式 E_mass 未达 → 全部诊断
    # 多指标并列：结论段同时给出两站判读（不以单一 NSE/RMSE 排名）
    assert "C2 vs C0（生产二进制）" in txt and "C2a vs C0（生产二进制）" in txt
    assert "宁明：" in txt and "宁明县城：" in txt


def test_report_pareto_and_expected_sections():
    rep = REP / "P24R2_04_geometry_hydrodynamic_comparison.md"
    _skip_unless(rep)
    txt = rep.read_text(encoding="utf-8")
    assert "变化是否发生在预期河段" in txt
    m = _man()
    for lab in ("C2", "C2a"):
        e = m["expected_sections"][lab]
        assert e["n_expected_sections"] >= 1                       # 存在设计预期断面
        assert set(e) >= {"n_sections_changed", "n_at_expected", "n_upstream", "n_downstream"}


def test_inundation_stays_descriptive():
    rep = REP / "P24R2_04_geometry_hydrodynamic_comparison.md"
    _skip_unless(rep)
    txt = rep.read_text(encoding="utf-8")
    assert "不得表述为已验证范围" in txt or "描述性" in txt
