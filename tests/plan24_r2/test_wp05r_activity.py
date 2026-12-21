"""WP05R 回归测试：95 格活动归因与断面 A/P/R/K/V 曲线（只读产物，不跑求解器）。

覆盖：活动分类定义与计数、95 格/93 站点一致性、K=A·R^(2/3)/n、A/K/V 单调与非负、
C0↔C2a 差异符号一致性、峰时差有符号/绝对值字段、来源审计时间换算。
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

ATT = C.REP / "WP05R_C2A_ACTIVE_CELL_ATTRIBUTION.csv"
CUR = C.REP / "WP05R_CROSS_SECTION_RATING_CURVES.parquet"
STG = C.REP / "WP05R_SECTION_STAGE_METRICS.csv"
PROV = C.REP / "WP05R_RUN_PROVENANCE.csv"
PT = C.REP / "WP05R_PEAK_TIMING_SIGN_AUDIT.csv"
MAN = C.MAN / "P24R2_WP05R_geometry_activity.json"


def _need(*paths: Path):
    for p in paths:
        if not p.exists():
            pytest.skip(f"缺少 {p}")


def test_attribution_inventory():
    _need(ATT)
    a = pd.read_csv(ATT)
    assert len(a) == 95
    assert a.cell_id.nunique() == 95
    assert (a.dz > 0).all(), "C2a 改动应全部为抬升"
    assert a.dz.min() == pytest.approx(0.02, abs=1e-3)
    assert a.dz.max() == pytest.approx(34.29, abs=1e-2)
    assert a.site_id.nunique() == 93
    assert a.reach_id.nunique() == 17
    assert set(a["class_C0"]) <= {"always_dry", "occasional_wet", "flood_peak_active",
                                  "main_channel_persistent_active"}
    assert a.q_exceeds_depth_C0.sum() == 36


def test_activity_classes_consistent_with_fraction():
    _need(ATT)
    a = pd.read_csv(ATT)
    for lab in ("C0", "C2a"):
        wf = a[f"wet_fraction_{lab}"]
        cls = a[f"class_{lab}"]
        assert (cls[wf == 0] == "always_dry").all()
        assert (cls[(wf > 0) & (wf < 0.25)] == "occasional_wet").all()
        assert (cls[(wf >= 0.25) & (wf < 0.9)] == "flood_peak_active").all()
        assert (cls[wf >= 0.9] == "main_channel_persistent_active").all()
    assert int((a["class_C0"] == "always_dry").sum()) == 29
    assert int((a["class_C0"] == "main_channel_persistent_active").sum()) == 34
    assert int((a["class_C2a"] == "always_dry").sum()) == 36


def test_active_cells_have_flux_and_depth():
    _need(ATT)
    a = pd.read_csv(ATT)
    act = a[a["class_C0"] != "always_dry"]
    assert len(act) == 66
    assert (act["max_depth_m_C0"] > 0.05).all()
    assert act["max_abs_qn_m3s_C0"].max() > 100
    assert act["max_speed_mps_C0"].max() > 1.0
    # 活动格抬升幅度相对水深小
    assert (act.dz / act["max_depth_m_C0"]).median() < 0.25
    dry = a[a["class_C0"] == "always_dry"]
    # 始终干燥格的残余通量只来自极浅水膜（<0.05 m），量级远小于活动格
    assert dry["max_depth_m_C0"].max() < 0.05
    assert dry["max_abs_qn_m3s_C0"].max() < 1.0
    assert act["max_abs_qn_m3s_C0"].median() > 10 * dry["max_abs_qn_m3s_C0"].max()


def test_rating_curves_identity_and_monotonicity():
    _need(CUR)
    c = pd.read_parquet(CUR)
    assert len(c) > 10000
    for g in ("C0", "C2a"):
        assert (c[f"A_{g}"] >= 0).all()
        assert (c[f"P_{g}"] >= 0).all()
        assert (c[f"K_{g}"] >= 0).all()
        ok = c[f"R_{g}"] > 0
        n = c.loc[ok, f"n_used_{g}"]
        K = c.loc[ok, f"A_{g}"] * c.loc[ok, f"R_{g}"] ** (2 / 3) / n
        assert np.allclose(K, c.loc[ok, f"K_{g}"], rtol=1e-6, atol=1e-6)
        assert c[f"K_{g}"].notna().any()
    # 同一断面：过水面积/储水随 η 单调不减；K 在漫滩扩展时可能因湿周跳增而回落（物理允许）
    sub = c[(c.section_kind == "official_reach_section") & (c.label == "k068")].sort_values("eta")
    assert (np.diff(sub.A_C0.to_numpy()) >= -1e-6).all()
    assert (np.diff(sub.V_C0.to_numpy()) >= -1e-6).all()
    assert (sub.K_C0.to_numpy() > 0).all()


def test_curve_difference_direction():
    _need(CUR)
    c = pd.read_parquet(CUR)
    # 抬升 → 过水面积不增（含 NaN 的仅个别断面，按非 NaN 判）
    assert (c.dA.dropna() <= 1e-6).all()
    assert (c.dV.dropna() <= 1e-6).all()
    # K 不保证单调于 z：A 减少但 P 也可能减少（湿周缩短），少数水位下 K 可小幅上升
    pos = c[c.dK > 1e-6]
    assert (pos.dP < 0).all(), "K 上升应伴随湿周缩短"
    assert (pos.relK.max() < 0.10)
    assert len(pos) < 0.05 * c.dK.notna().sum()
    assert (c.dK.dropna() <= 1e-6).mean() > 0.95
    # 官方断面只有 k=68 有非零差异
    off = c[c.section_kind == "official_reach_section"]
    nz = off[off.dK.abs() > 1e-9].label.dropna().unique()
    assert set(nz) <= {"k068"}


def test_stage_metrics_three_levels():
    _need(STG)
    s = pd.read_csv(STG)
    assert set(s.stage) == {"pre", "peak", "rec"}
    off = s[s.section_kind == "official_reach_section"]
    assert off.section_k.nunique() == 109
    k68 = off[off.section_k == 68]
    assert len(k68) == 3
    assert (k68.relK_m3s.abs() > 1e-3).all()
    assert (k68.relK_m3s < 0).all(), "抬升应降低输水能力"
    site = s[s.section_kind == "changed_cell_site"]
    mx = site.groupby("site_id").relK_m3s.apply(lambda v: v.abs().max())
    assert int((mx > 0.05).sum()) == 7
    assert int((mx > 0.10).sum()) == 1


def test_peak_timing_signed_and_abs():
    _need(PT)
    t = pd.read_csv(PT)
    assert len(t) == 12
    assert (t.peak_timing_abs_h == t.peak_timing_signed_h.abs()).all()
    c0 = t[t.run_id == "P24R2-C0-E2-BASE"].set_index("station_id")
    c2a = t[t.run_id == "P24R2-C2A-E2-GEOM"].set_index("station_id")
    assert c0.loc[80704100, "peak_timing_signed_h"] == pytest.approx(8.05)
    assert c2a.loc[80704100, "peak_timing_signed_h"] == pytest.approx(7.98)
    # 反号指候选−基准差值，不是峰时差本身
    fix_c0 = t[t.run_id == "P24R2-C0-E2-BASE-FIXAB"].set_index("station_id")
    fix_c2a = t[t.run_id == "P24R2-C2A-E2-GEOM-FIXAB"].set_index("station_id")
    assert (c2a.loc[80704100, "peak_timing_signed_h"] - c0.loc[80704100, "peak_timing_signed_h"]) < 0
    assert (fix_c2a.loc[80704100, "peak_timing_signed_h"] - fix_c0.loc[80704100, "peak_timing_signed_h"]) > 0


def test_provenance_timeline_consistent():
    _need(PROV)
    p = pd.read_csv(PROV)
    assert len(p) == 8
    full = p[p.run_id.str.contains("E2") | p.run_id.str.contains("GEOM")]
    assert (full.returncode == 0).all()
    assert (full.n_wd == 481).all()
    assert full.dem_sha256.nunique() == 3
    # UTC 换算 = 本地 − 8h
    for _, r in p.iterrows():
        local = pd.Timestamp(r.started_naive_local)
        utc = pd.Timestamp(r.started_utc_if_local_CST.replace("Z", "+00:00")).tz_localize(None)
        assert utc == local - pd.Timedelta(hours=8)
    m = json.loads((C.MAN / "P24R2_WP05_geometry_comparison.json").read_text())
    wp05 = pd.Timestamp(m["created_utc"])
    for rid in ["P24R2-C0-E2-BASE", "P24R2-C2A-E2-GEOM", "P24R2-WP05-C2A-REP6H"]:
        utc = pd.Timestamp(p[p.run_id == rid].started_utc_if_local_CST.iloc[0].replace("Z", "+00:00"))
        assert utc < wp05, f"{rid} 应早于 WP05 manifest"
