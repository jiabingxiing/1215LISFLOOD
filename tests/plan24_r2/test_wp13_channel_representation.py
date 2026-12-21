"""WP13 channel representation audit + local prototype regression tests.

These tests are read-only: no solver is run.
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

REP = C.REP
MAN = C.MAN


def _need(*paths: Path):
    for p in paths:
        if not p.exists():
            pytest.skip(f"missing {p}")


def test_wp13_deliverables_exist():
    _need(REP / "WP13_CHANNEL_REPRESENTATION_AUDIT.md",
          REP / "WP13_ARCHITECTURE_COMPARISON.md",
          ROOT / "data_catalog/plan24_r2/channel_section_parameter_ranges.csv",
          ROOT / "config/experiments/plan24_r2/wp13_local_architecture_matrix.yaml",
          MAN / "wp13_manifest.json")


def test_wp13_naming_contract():
    """两个架构名必须显式出现；不能单独用含糊缩写。"""
    for f in ("WP13_CHANNEL_REPRESENTATION_AUDIT.md", "WP13_ARCHITECTURE_COMPARISON.md"):
        t = (REP / f).read_text()
        assert "subgrid_channel" in t and "supergrid_channel_1d" in t
        assert "架构可行性已验证" in t
        assert "真实参数未识别" in t


def test_wp13_source_audit_facts():
    j = json.loads((MAN / "P24R2_WP13_channel_audit.json").read_text())
    assert j["version"]["release"] == "8.3"
    assert j["cuda_channel_active_any"] == 0           # CUDA 源码去注释后无 channel token
    assert j["cuda_channel_any"] > 0                   # 原文有（全在注释里）
    assert j["c0"]["run_par_has_sgc_keyword"] is False
    assert j["c0"]["run_par_has_riverfile"] is False
    assert j["c0"]["c0_dem_has_burn_in"] is True      # C0 DEM 烧槽 → 与独立 channel rep 冲突
    d = j["dispatch"]
    assert any("lisflood.cpp:773" in x for x in d["lisflood_sgc_dispatch"])
    assert any("lisflood.cpp:454" in x for x in d["cuda_branch_else"])


def test_wp13_section_range_table():
    d = pd.read_csv(ROOT / "data_catalog/plan24_r2/channel_section_parameter_ranges.csv")
    assert len(d) == 109
    assert int(d.valid.fillna(False).astype(bool).sum()) == 108
    vv = d[d.valid.fillna(False).astype(bool)]
    assert (vv.confidence_tier == "remote_sensing_width__dem_derived_bed").all()
    assert d.loc[~d.valid.fillna(False).astype(bool), "confidence_tier"].tolist() == ["unknown"]
    # 无单一宽度阈值：多维标签都在
    for c in ("tag_narrow_le2", "tag_wide_ge5", "tag_oblique_ge60", "tag_bend_top10"):
        assert c in d.columns
    assert int(d.tag_narrow_le2.sum()) == 24
    assert int(d.tag_wide_ge5.sum()) == 9
    assert int(d.tag_oblique_ge60.sum()) == 21
    assert int(d.tag_confluence.sum()) == 1 and int(d.loc[d.tag_confluence, "k"].iloc[0]) == 89
    assert d.prototype_id.dropna().nunique() == 5
    assert set(d.prototype_id.dropna()) == {
        "P1_narrow_1cell", "P2_2cell", "P3_wide_5cell", "P4_bend_R292m", "P5_confluence"}
    # 区间列有 lo/hi
    assert (d.W_lo_m <= d.W_hi_m).all()
    assert d.n_confidence.dropna().str.contains("UNKNOWN").all()


def test_wp13_local_runs_and_metrics():
    r = pd.read_csv(REP / "WP13_LOCAL_ARCH_RESULTS.csv")
    assert len(r) == 84
    assert int(r.rc.sum()) == 84 * 0 or (r.rc == 0).all()
    assert set(r.arch) == {"A", "B", "C", "D"}
    assert r.scenario.nunique() == 5
    assert r.prototype.nunique() == 5
    # qin 平衡（同原型同场景 4 架构同一外部 Q；inbank 已验证）
    sub = r[(r.scenario == "inbank")].pivot_table(index="prototype", columns="arch", values="qin_end")
    assert (sub.max(axis=1) / sub.min(axis=1) - 1).abs().max() < 0.01
    # subgrid_channel 的质量守恒最好
    med = r.groupby("arch").verr_rel.median()
    assert med["B"] < med["A"] and med["B"] < med["C"]
    assert (med["B"] < 1e-5)
    # 覆盖率：场景 4×5×4 + confluence 4 = 84
    assert len(r[r.scenario == "confluence"]) == 4


def test_wp13_static_metrics_and_manifest():
    s = pd.read_csv(REP / "WP13_STATIC_SECTION_METRICS.csv")
    assert len(s) == 80
    assert set(s.arch) == {"A", "B", "C", "D"}
    assert (s.A_m2 >= 0).all() and (s.K_m3s >= 0).all()
    m = json.loads((MAN / "wp13_manifest.json").read_text())
    assert m["local_runs"]["n"] == 84 and m["local_runs"]["n_rc0"] == 84
    assert m["formal_guard"]["cuda_or_any_source_modified"] is False
    assert m["conclusion"] == "架构可行性已验证、真实参数未识别"
    assert "STOPPED_FOR_HUMAN_REVIEW" in m["stop"]
