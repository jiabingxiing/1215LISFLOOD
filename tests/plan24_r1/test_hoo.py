"""P24R1-01 HOO 观测算子单元测试（PLAN24-R1 §3 全部 10 项 + 加强项）。

只用合成的网格/流量场与已生成的 plan24_r1 输出；不改正式输入。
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

from lfp.diagnostics.plan24_r1.observation_operator import (  # noqa: E402
    add_constant_offset, clean_timeseries, compare_series, robust_wet_stats,
    timing_quantile_widths, window_stats,
)
from lfp.diagnostics.plan24_r1.section_flux import (  # noqa: E402
    ambiguity_flags, flux_components, section_flux,
)
from lfp.diagnostics.plan24_r1.section_geometry import (  # noqa: E402
    Grid, build_transect,
)
from lfp.diagnostics.plan24_r1.stage_anomaly import snapshot_times  # noqa: E402

DATA = ROOT / "data/processed/plan24_r1"
REP = ROOT / "reports/plan24_r1"
FIG = ROOT / "figures/plan24_r1"
E2 = ROOT / "runs/E2/50m-s11best-imerg"


def _grid(n=60, m=60, dx=50.0):
    return Grid(n, m, 0.0, 0.0, dx)


def _uniform_flow(grid, qx_val=1.0, qy_north=0.0):
    """构造单位宽流量场：Qx 为 (ny, nx+1)，Qy 为 (ny+1, nx)。

    qy_north 是向北分量；数组里 Qy 正=南，所以写入 -qy_north。
    """
    qx = np.full((grid.nrows, grid.ncols + 1), qx_val, float)
    qy = np.full((grid.nrows + 1, grid.ncols), -float(qy_north), float)
    return qx, qy


def _section(grid, cx, cy, tx, ty, hw=100.0):
    return build_transect(grid, cx, cy, tx, ty, hw, step=2.5)


# --------------------------------------------------------------------------
# 1. 直线河道：Q_n 等于已知输入流量
# --------------------------------------------------------------------------
def test_straight_channel_flux_equals_known_flow():
    g = _grid()
    qx, qy = _uniform_flow(g, 1.0, 0.0)
    tr = _section(g, 25 * 50 + 25.0, 30 * 50 + 25.0, 1.0, 0.0, hw=100.0)
    q = section_flux(qx, qy, g, tr)
    # 81 个采样点 × 2.5 m = 202.5 m，单位宽 1 m²/s → 202.5 m³/s
    assert q == pytest.approx(202.5, rel=1e-9)
    comp = flux_components(qx, qy, g, tr)
    assert comp["Q_x_component_m3s"] == pytest.approx(202.5, rel=1e-9)
    assert comp["Q_y_component_m3s"] == pytest.approx(0.0, abs=1e-9)
    # 不能把 Qx、Qy 两个方向分量直接相加当总流量（这里恰好 Qy=0）
    assert comp["Q_n_m3s"] == pytest.approx(comp["Q_x_component_m3s"]
                                            + comp["Q_y_component_m3s"], rel=1e-9)


# --------------------------------------------------------------------------
# 2. 45° 斜向河道：法向流量不依赖全局 Qx/Qy 单方向
# --------------------------------------------------------------------------
def test_oblique_channel_uses_local_normal():
    g = _grid()
    ang = np.radians(45.0)
    # 单位宽流量沿 45° 河道方向 (cos, sin)，单位 m²/s
    qx, qy = _uniform_flow(g, qx_val=np.cos(ang), qy_north=np.sin(ang))
    tr = _section(g, 30 * 50 + 25.0, 30 * 50 + 25.0,
                  np.cos(ang), np.sin(ang), hw=100.0)
    q = section_flux(qx, qy, g, tr)
    assert q == pytest.approx(202.5 * 1.0, rel=1e-6)
    comp = flux_components(qx, qy, g, tr)
    # 两个方向分量都非零，且单独相加会高估
    assert abs(comp["Q_x_component_m3s"]) > 1
    assert abs(comp["Q_y_component_m3s"]) > 1
    assert comp["Q_n_m3s"] == pytest.approx(
        comp["Q_x_component_m3s"] + comp["Q_y_component_m3s"], rel=1e-10)
    # 若错误地只用 Qx（固定东西向）会得到 √2 倍
    wrong = section_flux(qx, qy, g, _section(
        g, 30 * 50 + 25.0, 30 * 50 + 25.0, 1.0, 0.0, hw=100.0))
    assert abs(wrong - q) > 10.0


# --------------------------------------------------------------------------
# 3. 弯道断面：局部法线旋转后流量符号正确
# --------------------------------------------------------------------------
@pytest.mark.parametrize("deg", [0.0, 30.0, 90.0, 135.0, 270.0])
def test_bend_local_normal_sign(deg):
    g = _grid()
    ang = np.radians(deg)
    qx, qy = _uniform_flow(g, qx_val=np.cos(ang), qy_north=np.sin(ang))
    tr = _section(g, 30 * 50 + 25.0, 30 * 50 + 25.0,
                  np.cos(ang), np.sin(ang), hw=100.0)
    assert section_flux(qx, qy, g, tr) == pytest.approx(202.5, rel=1e-6)


# --------------------------------------------------------------------------
# 4. 断面反向：Q_n 只改变符号
# --------------------------------------------------------------------------
@pytest.mark.parametrize("ang_deg", [0.0, 45.0, 123.0])
def test_reversed_section_flips_sign_only(ang_deg):
    g = _grid()
    ang = np.radians(ang_deg)
    qx, qy = _uniform_flow(g, qx_val=np.cos(ang), qy_north=np.sin(ang))
    fwd = _section(g, 30 * 50 + 25.0, 30 * 50 + 25.0, np.cos(ang), np.sin(ang))
    rev = _section(g, 30 * 50 + 25.0, 30 * 50 + 25.0, -np.cos(ang), -np.sin(ang))
    qf = section_flux(qx, qy, g, fwd)
    qr = section_flux(qx, qy, g, rev)
    assert qf == pytest.approx(-qr, rel=1e-9)
    assert abs(qf) == pytest.approx(abs(qr), rel=1e-9)


# --------------------------------------------------------------------------
# 5. 双河道：ambiguous / multiple_channel 标志
# --------------------------------------------------------------------------
def test_two_channels_trigger_ambiguity_flag():
    g = _grid(n=80, m=80)
    corridor = np.zeros((g.nrows, g.ncols), float)
    # 两条南北向走廊带，断面的法向沿南北（切线向东），会切到两条带
    corridor[20:25, :] = 1.0
    corridor[55:60, :] = 1.0
    cy = 40 * 50 + 25.0
    cx = 40 * 50 + 25.0
    tr = _section(g, cx, cy, 1.0, 0.0, hw=1000.0)
    flags = ambiguity_flags(tr, corridor, g)
    assert flags["multiple_channel"] is True
    assert flags["no_channel"] is False
    assert flags["ambiguous"] is True
    assert flags["n_channel_runs"] >= 2
    # 单条走廊时不应标 ambiguous
    corridor1 = np.zeros_like(corridor)
    corridor1[20:25, :] = 1.0
    f1 = ambiguity_flags(tr, corridor1, g)
    assert f1["multiple_channel"] is False
    assert f1["n_channel_runs"] == 1


# --------------------------------------------------------------------------
# 6. NoData / 干格不参与 WSE 稳健统计
# --------------------------------------------------------------------------
def test_nodata_and_dry_excluded_from_wet_stats():
    h = np.array([[0.0, 0.01, 2.0, -9999.0],
                  [1.0, 3.0, np.nan, 0.05]], float)
    dem = np.full((2, 4), 100.0)
    cells = [(0, 0), (0, 1), (0, 2), (0, 3), (1, 0), (1, 1), (1, 2), (1, 3)]
    st = robust_wet_stats(h, dem, cells)
    assert st["n_cells"] == 8
    assert st["n_wet"] == 3                    # 2.0, 1.0, 3.0
    assert st["n_dry"] == 3                    # 0.0, 0.01, 0.05（≤阈值均算干）
    assert st["n_nodata"] == 2                 # -9999, NaN
    assert st["h_median"] == pytest.approx(2.0)
    assert st["h_max"] == pytest.approx(3.0)
    # WSE = DEM + h，NoData 不污染
    assert st["wse_median"] == pytest.approx(102.0)
    assert st["wse_max"] == pytest.approx(103.0)
    # 窗口统计：湿格最大水深，-9999/干格不计
    wst = window_stats(h, dem, 0, 1, k=3)
    assert wst["n_nodata"] >= 1
    assert wst["value_h"] == pytest.approx(3.0)
    assert wst["center_h"] == pytest.approx(0.01)


# --------------------------------------------------------------------------
# 7. 岸上站址不能自动当作观测水位
# --------------------------------------------------------------------------
def test_bank_station_anchor_not_an_observation_candidate():
    # 合成：站址格 DEM=100、h=0（干地），附近河道格 h=3
    h = np.zeros((5, 5))
    h[2, 2] = 3.0
    dem = np.full((5, 5), 100.0)
    st = window_stats(h, dem, 0, 0, k=5)
    assert st["n_wet"] == 1
    # 站址中心的 DEM+h 不能当作河流水位：中心格干
    assert st["center_h"] == pytest.approx(0.0)
    # 已生成的候选层：站址是 anchor，不是 hoo_candidates
    import geopandas as gpd
    g = gpd.read_file(DATA / "hoo_candidates.gpkg", layer="candidate_geometries")
    anchors = g[g.kind == "station_anchor"]
    assert len(anchors) >= 2
    assert (~anchors["usable"].astype(bool)).all()
    cand = pd.read_csv(DATA / "station_decision_register.csv")
    dd = cand.loc[cand.station_id.astype(str) == "80704000",
                  "diagnostic_candidates"].iloc[0]
    assert "EAST_LEG" in dd and "WEST_LEG" in dd and "HOO_A_OFFICIAL_WINDOW" in dd
    q = gpd.read_file(DATA / "hoo_candidates.gpkg", layer="hoo_candidates")
    assert not any("STATION_POINT" in s for s in q["candidate_id"].astype(str))


# --------------------------------------------------------------------------
# 8. 加常数垂向偏移后，相对水位异常不变
# --------------------------------------------------------------------------
def test_constant_vertical_offset_changes_nothing_in_anomaly():
    t = np.arange(0, 100, 0.5)
    y = 5.0 + 2.0 * np.exp(-((t - 50) ** 2) / 400)
    obs = 110.0 + 1.5 * np.exp(-((t - 52) ** 2) / 400)
    base = 48.0
    r1 = compare_series(t, y, t, obs, base_time_h=base)
    r2 = compare_series(t, add_constant_offset(y, -100.0),
                        t, add_constant_offset(obs, -100.0), base_time_h=base)
    r3 = compare_series(t, add_constant_offset(y, 37.5),
                        t, add_constant_offset(obs, -12.5), base_time_h=base)
    for r in (r2, r3):
        for key in ("nse_rise", "rmse_m", "bias_m", "peak_timing_h",
                    "sim_rise_m", "obs_rise_m"):
            assert r[key] == pytest.approx(r1[key], abs=1e-9), key
    # 不同偏移的组合也不改变两个序列各自的涨水形状
    assert r1["n"] == r2["n"]


# --------------------------------------------------------------------------
# 9. 重复时间戳、缺测、非均匀时间间隔
# --------------------------------------------------------------------------
def test_clean_timeseries_duplicates_missing_nonuniform():
    t = np.array([0.0, 1.0, 1.0, 2.0, 4.0, 3.0, 5.0])
    y = np.array([1.0, 2.0, 4.0, np.nan, 6.0, 5.0, 7.0])
    tc, yc = clean_timeseries(t, y)
    assert np.all(np.diff(tc) > 0)
    assert tc.tolist() == [0.0, 1.0, 3.0, 4.0, 5.0]
    # 重复时间 1.0 取均值 (2+4)/2；t=2 缺测丢弃
    assert yc.tolist() == [1.0, 3.0, 5.0, 6.0, 7.0]
    # 非均匀间隔下 compare_series 仍可匹配（在 6h 容差内插值）
    r = compare_series(np.array([0.0, 0.25, 3.0, 10.0]), np.array([0.0, 0.5, 2.0, 2.0]),
                       np.array([0.5, 2.5, 8.0]), np.array([0.2, 1.0, 1.5]), base_time_h=0.0)
    assert r["status"] == "evaluated"
    assert r["n"] == 3
    # 模拟只有 0~10 h，t=20 h 的观测应丢弃
    r2 = compare_series(np.array([0.0, 5.0]), np.array([0.0, 1.0]),
                        np.array([0.0, 20.0]), np.array([0.0, 1.0]), base_time_h=0.0)
    assert r2["n"] == 1


# --------------------------------------------------------------------------
# 10. 候选排序不能以 RMSE 改变证据等级或正式身份
# --------------------------------------------------------------------------
def test_candidate_ranking_not_by_rmse():
    metrics = pd.read_csv(DATA / "hoo_candidate_metrics.csv")
    assert len(metrics) == 40
    assert metrics["nse_rise"].notna().all()
    # 最差候选（旧 SHP 窗口，NSE≈-0.19）仍然保留并被报告
    worst = metrics.nsmallest(1, "nse_rise").iloc[0]
    assert "LEGACY_SHP" in str(worst["geometry_id"])
    # 证据等级与坐标身份未因指标改变：HOO-A 坐标仍为官方源
    import geopandas as gpd
    g = gpd.read_file(DATA / "hoo_candidates.gpkg", layer="candidate_geometries")
    for sid in ("80704000", "80704100", "80703500"):
        a = g[(g.station_id == sid) & (g.geometry_id.str.contains("HOO_A_OFFICIAL"))]
        assert len(a) == 1
        assert "config/sites.yaml" in str(a.iloc[0]["coordinate_source"])
    # 候选配置明确禁止 RMSE 选择
    import yaml
    cfg = yaml.safe_load((ROOT / "config/experiments/plan24_r1/hoo_candidates.yaml").read_text())
    assert cfg["candidate_policy"]["selection_uses_rmse"] is False
    assert cfg["candidate_policy"]["all_candidates_reported"] is True
    # 决策登记：所有候选并列、未升级任何候选为正式断面
    dec = pd.read_csv(DATA / "station_decision_register.csv", dtype={"station_id": str})
    assert (dec["official_coordinate_modified"] == False).all()  # noqa: E712
    assert dec["decision"].str.contains("不把任何候选升级为正式断面").all()


# --------------------------------------------------------------------------
# 11-14 加强项：时间轴、通量带、HOO 几何要素、报告完整性
# --------------------------------------------------------------------------
def test_snapshot_times_match_run_log():
    t = snapshot_times(E2)
    assert len(t) == 481
    assert t[0] == pytest.approx(1.8 / 3600, abs=1e-6)
    assert t[-1] == pytest.approx(240.0, abs=5e-3)
    assert np.all(np.diff(t) > 0)


def test_flux_band_saturation_and_known_values():
    val = pd.read_csv(REP / "P24R1_01_HOO_method_validation.csv")
    v = val.set_index("geometry_id")
    assert v.loc["80704000_WEST_LEG", "Q_n_m3s"] == pytest.approx(3054.8, abs=1.0)
    assert v.loc["80704000_EAST_LEG", "Q_n_m3s"] == pytest.approx(3068.4, abs=1.0)
    assert v.loc["80704100_NEAREST_SECTION", "Q_n_m3s"] == pytest.approx(2519.3, abs=2.0)
    assert v.loc["80703500_CONFIG_SECTION", "Q_n_m3s"] == pytest.approx(1340.5, abs=1.0)
    # 断面之间通量应守恒（同一河段）
    assert abs(v.loc["80704000_WEST_LEG", "Q_n_m3s"]
               - v.loc["80704000_EAST_LEG", "Q_n_m3s"]) < 30
    f = pd.read_parquet(DATA / "hoo_section_flux.parquet")
    assert f["n_samples"].min() > 50
    assert (f["Q_n_m3s"] >= -1.0).all()
    assert f.groupby("geometry_id").size().eq(481).all()


def test_hoo_geometry_entities_and_rules():
    import geopandas as gpd
    g = gpd.read_file(DATA / "hoo_candidates.gpkg", layer="candidate_geometries")
    # 80704000：东/西腿 + 各自上下游 + 官方窗口 + 站址 均在
    sub = g[g.station_id.astype(str) == "80704000"]
    ids = " ".join(sub["geometry_id"].astype(str))
    for key in ("WEST_LEG", "EAST_LEG", "UPSTREAM_1KM", "DOWNSTREAM_1KM",
                "HOO_A_OFFICIAL_WINDOW", "STATION_POINT"):
        assert key in ids, key
    assert len(sub[sub.kind == "section"]) == 6
    # 81703500 冲突坐标保留：config 窗口与旧 shp 窗口都在；旧 shp 断面不可用
    nk = g[g.station_id.astype(str) == "80703500"]
    assert (nk["kind"] == "official_window").sum() == 2
    leg = nk[nk.geometry_id.str.contains("LEGACY_SHP_SECTION")]
    assert len(leg) == 1 and not bool(leg.iloc[0]["usable"])
    # 切线来自中心线 D8，不是固定东西
    sec = g[(g.kind == "section") & g.usable]
    assert (sec["tangent_method"] == "nearest_12.5m_centerline_D8_direction").all()
    # 断面半宽规则 clip(6W, 300, 1200)
    for _, r in sec.iterrows():
        assert 300 - 1e-6 <= r["half_width_m"] <= 1200 + 1e-6
    # 断面带覆盖主槽中心
    assert ((sec["band_lo_m"] < 0) & (sec["band_hi_m"] > 0)).all()


def test_reports_and_manifests_present_and_no_placeholders():
    for p in (REP / "P24R1_01_HOO_method.md",
              REP / "P24R1_01_HOO_results.md",
              REP / "P24R1_01_station_decision_register.csv",
              DATA / "hoo_station_timeseries.parquet",
              DATA / "hoo_section_flux.parquet",
              FIG / "hoo_station_map.png",
              FIG / "hoo_cross_section_profiles.png",
              FIG / "hoo_stage_timeseries_overlay.png",
              FIG / "hoo_stage_difference_heatmap.png",
              FIG / "hoo_section_normal_flux.png"):
        assert p.exists() and p.stat().st_size > 0, p
    txt = (REP / "P24R1_01_HOO_results.md").read_text()
    assert "不使用 RMSE 选择候选" in txt
    assert "Q 来源" in txt and "不独立" in txt
    assert "80703500" in txt and "1.85" in txt
    for bad in ("TODO", "TBD", "??"):
        assert bad not in txt
    for name, script in (("P24R1_01_candidates_manifest.json", "24r1_01_build_hoo_candidates.py"),
                         ("P24R1_02_timeseries_manifest.json", "24r1_02_extract_hoo_timeseries.py"),
                         ("P24R1_03_comparison_manifest.json", "24r1_03_compare_hoo_candidates.py")):
        m = json.loads((REP / "manifests" / name).read_text())
        assert m["script"].endswith(script)
        assert m["script_sha256"] != "unknown"
        assert m["gate_isolation"]["formal_s11_gate_modified"] is False
        assert m["gate_isolation"]["formal_s12_unlocked"] is False
        assert m["gate_isolation"]["e1_used_for_parameter_tuning"] is False
        for outp in m["outputs"]:
            assert Path(outp["path"]).exists(), outp["path"]


def test_baseline_reproduction_ok():
    repro = pd.read_csv(DATA / "hoo_candidate_metrics.csv")
    ev = json.loads((E2 / "eval.json").read_text())
    for sid in ("80704000", "80704100"):
        row = repro[(repro.station_id.astype(str) == sid)
                    & (repro.candidate_id.str.endswith("__HOO-A"))
                    & (repro.candidate_id.str.contains("HOO_A_OFFICIAL"))]
        assert len(row) == 1
        row = row.iloc[0]
        base = ev["stations"][sid]
        assert row["n_matched"] == base["n_matched"]
        assert abs(row["nse_rise"] - base["nse_rise"]) < 5e-3
        assert abs(row["rmse_m"] - base["rmse_rise_m"]) < 5e-3


def test_spread_and_all_candidates_present():
    m = pd.read_csv(DATA / "hoo_candidate_metrics.csv")
    for sid, n_exp in (("80704000", 19), ("80704100", 10), ("80703500", 11)):
        assert (m.station_id.astype(str) == sid).sum() == n_exp, sid
    for hc in ("HOO-A", "HOO-B", "HOO-C", "HOO-D"):
        assert hc in set(m["hoo_class"])
    sp = pd.read_csv(DATA / "hoo_candidate_spread.csv")
    assert sp["n_candidates"].notna().any()
    # 80704000 的 HOO-C 断面间 NSE 散布应被明确报告
    row = sp[(sp.station_id.astype(str) == "80704000") & (sp.hoo_class == "HOO-C")]
    assert len(row) == 1 and row.iloc[0]["n_candidates"] == 6
