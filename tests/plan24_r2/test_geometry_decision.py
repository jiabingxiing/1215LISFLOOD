"""PLAN24-R2 §P24R2-05 回归测试：几何决策与冻结（冻结哈希、决策一致性、Pareto 完整性）。

只依赖入库 manifest/CSV/报告轻量产物；WP05 未运行时跳过。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

FREEZE = C.MAN / "geometry_freeze.json"
DMAN = C.MAN / "P24R2_05_geometry_decision_manifest.json"
PARETO = C.REP / "geometry_pareto_table.csv"
GATE = 1e-3


def _man() -> dict:
    if not FREEZE.exists():
        pytest.skip(f"缺少 {FREEZE}（P24R2-05 未运行）")
    return json.loads(FREEZE.read_text())


def _skip_unless(*paths: Path):
    for p in paths:
        if not p.exists():
            pytest.skip(f"缺少 {p}")


def test_freeze_manifest_complete_and_consistent():
    m = _man()
    fz = m["frozen_geometry"]
    assert fz["candidate"] == "C0"
    assert fz["dem"] == "runs/E2/50m-s11best-imerg/dem.asc"
    m3 = json.loads((C.MAN / "P24R2_03_geometry_manifest.json").read_text())
    c0 = next(r for r in m3["ledger"] if r["candidate"] == "C0")
    assert fz["dem_sha256"] == c0["sha256_dem"]
    assert fz["builder_outputs_bitwise_equal_C0"] is True
    assert fz["note"].startswith("只读复用")


def test_decision_rules_apply_plan_verbatim():
    m = _man()
    d = m["decision"]
    assert d["kept"] == "C0"
    assert set(d["rejected"]) == {"C2", "C2a"}
    assert d["rules"]["rule2_tradeoff_reject_C2"] is True          # C2 站点间权衡
    assert d["rules"]["rule1_no_consistent_multimetric_gain_C2a"] is True
    assert d["rules"]["rule5_formal_emass_above_gate"] is True
    assert d["reasons"] and all("规则" in r for r in d["reasons"])
    assert "C3" in d["C3_note"]


def test_formal_state_unchanged():
    m = _man()
    fs = m["formal_state"]
    assert fs == dict(S11="FAIL", S12="LOCKED", allow_e1_execution=False,
                      all_candidates="DIAGNOSTIC_ONLY")


def test_pareto_table_complete_and_gates_fail():
    _skip_unless(PARETO)
    p = pd.read_csv(PARETO, dtype={"candidate": str, "binary": str, "run_id": str})
    assert len(p) == 6                                              # C0/C2/C2a × prod/fixAB
    assert set(p.candidate) == {"C0", "C2", "C2a"}
    assert not p.emass_gate_pass.any()                              # 正式 E_mass 全部未达 1e-3
    assert (p.emass > GATE).all()
    # C2 相对 C0 的站点权衡在表内可复算
    b = p[(p.candidate == "C0") & (p.binary == "prod")].iloc[0]
    c2 = p[(p.candidate == "C2") & (p.binary == "prod")].iloc[0]
    assert c2["80704000_宁明_rmse_rise_m"] < b["80704000_宁明_rmse_rise_m"]      # 宁明改善
    assert c2["80704100_宁明县城_rmse_rise_m"] > b["80704100_宁明县城_rmse_rise_m"]  # 县城恶化


def test_report_states_decision_and_freeze():
    rep = C.REP / "P24R2_05_geometry_decision.md"
    _skip_unless(rep)
    txt = rep.read_text(encoding="utf-8")
    assert "`PASS`" in txt
    assert "S11 **FAIL**" in txt and "S12 **LOCKED**" in txt
    assert "channel_protection_mask_50m_C0.tif" in txt
    assert "允许进入 P24R2-06" in txt


def test_audit_basis_links_wp03_wp04():
    m = _man()
    ab = m["audit_basis"]
    m4 = json.loads((C.MAN / "P24R2_04_geometry_hydro_manifest.json").read_text())
    assert ab["wp04_status"] == m4["status"] == "PASS"
    assert ab["wp04_manifest_sha256"] == C.sha256(C.MAN / "P24R2_04_geometry_hydro_manifest.json")
    assert ab["numeric_envelope_max_abs_dh_m"] > 0
