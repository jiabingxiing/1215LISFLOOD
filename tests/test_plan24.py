"""PLAN24 P24-01 审计产物与安全约束测试（只读正式结果；只在 plan24 目录写）。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/processed/plan24"
REP = ROOT / "reports/plan24"
FIG = ROOT / "figures/plan24"


def test_outputs_exist():
    for p in [
        DATA / "cdr2_station_catalog.csv",
        DATA / "cdr2_station_match.csv",
        DATA / "cdr2_file_inventory.csv",
        DATA / "station_channel_assignment.csv",
        DATA / "station_buffer_components.csv",
        DATA / "station_cross_section_profiles.csv",
        DATA / "station_coordinate_sources.csv",
        DATA / "station_evidence_grades.csv",
        DATA / "station_cross_sections.gpkg",
        DATA / "station_network.gpkg",
        DATA / "e1_peak_comparison.csv",
        DATA / "e1_timestamp_evidence.csv",
        REP / "P24_01_CDR2_inventory.md",
        REP / "P24_01_station_geolocation.md",
        REP / "P24_01_E1_timestamp_audit.md",
        FIG / "station_geolocation_audit.png",
        FIG / "station_cross_section_comparison.png",
    ]:
        assert p.exists() and p.stat().st_size > 0, p


def test_cdr2_catalog_and_match():
    cat = pd.read_csv(DATA / "cdr2_station_catalog.csv", dtype={"code": str})
    assert len(cat) == 1196
    assert cat["code"].nunique() == 1196
    assert int(cat["is_reconstructed"].sum()) == 310
    assert "LGTD" not in cat.columns  # 不把官方属性字段混入 CDR2 目录
    m = pd.read_csv(DATA / "cdr2_station_match.csv", dtype=str).fillna("")
    exact = m[m["match_type"] == "exact_code"]
    assert set(exact["matched_cdr2_code"]) == {"80704000", "80702400"}
    assert bool((exact["accepted_as_match"] == "True").all())
    # 80704100/80703500 不能被附近候选顶替
    assert m[m["target_name"] == "宁明县城"]["matched_cdr2_code"].tolist() == ["80704000"]
    assert bool((m[m["target_name"].isin(["宁明县城", "那堪"])]["accepted_as_match"] == "False").all())
    assert bool((m[m["match_type"] == "nearby_candidate"]["accepted_as_match"] == "False").all())
    # 河名检索不能当测站匹配
    assert bool((m[m["match_type"] == "river_name_alias"]["accepted_as_match"] == "False").all())


def test_cdr2_json_findings():
    a = json.loads((DATA / "P24_01_cdr2_audit.json").read_text())
    assert a["zip"]["all_members_match_disk"] and a["zip"]["testzip_bad_member"] is None
    assert a["all_code_digits_not_8"] == 40
    assert a["n_all_gauges"] == 1196 and a["n_reconstructed_gauges"] == 310
    assert a["all_obs_total"] == 2326453
    assert a["csv"]["insitu_n_rows_total"] == a["reconstructed_N_total"] == 41610
    assert a["csv"]["reconstructed_n_rows_total"] == 133222
    assert a["csv"]["insitu_has_date_column"] is False
    # README 不一致必须在审计中显式登记
    assert "daily" in a["readme_vs_actual"]["readme"]
    assert a["readme_vs_actual"]["actual_03_columns"] == ["Index", "Q"]
    # 全 0 命中与合计
    assert a["station_match_counts"]["exact_code"] == 2


def test_station_geometry_core():
    b = json.loads((DATA / "P24_01_station_geolocation.json").read_text())
    st = {s["station_id"]: s for s in b["stations"]}
    # 坐标不被改动
    assert round(st["80704000"]["lon"], 6) == 107.2
    assert round(st["80704000"]["lat"], 6) == 22.116667
    assert round(st["80704100"]["lon"], 6) == 107.0719
    assert round(st["80704100"]["lat"], 6) == 22.1403
    # 距离与 upa
    assert abs(st["80704000"]["nearest_channel_dist_m"] - 422.6) < 0.2
    assert abs(st["80704000"]["nearest_centerline_dist_m"] - 460.0) < 0.2
    assert abs(st["80704100"]["nearest_channel_dist_m"] - 23.0) < 0.2
    assert abs(st["80704100"]["nearest_centerline_dist_m"] - 66.7) < 0.2
    assert abs(st["80703500"]["nearest_channel_dist_m"] - 151.3) < 0.2
    assert abs(st["80704000"]["nearest_centerline_upa_km2"] - 4280.5) < 0.5
    assert abs(st["80704100"]["nearest_centerline_upa_km2"] - 6088.1) < 0.5
    # 三站都不在河槽掩膜内
    assert all(s["cfg_channel_mask"] == 0 for s in st.values())
    # 那堪两坐标来源相差 1.85 km，必须登记
    src = pd.DataFrame(b["station_sources"])
    nk = src[src["station_id"] == "80703500"]
    assert nk["dist_from_config_m"].max() == pytest.approx(1845.9, abs=1.0)
    # 宁明 D8 距离/upa
    assert abs(st["80704000"]["d8_main_native"]["upa_km2"] - 4280.5) < 0.5


def test_station_buffers_and_d8_topology():
    b = json.loads((DATA / "P24_01_station_geolocation.json").read_text())
    buf = {(x["station_id"], x["radius_m"]): x for x in b["buffers"]}
    assert buf[("80704000", 500)]["n_components"] == 1
    assert buf[("80704000", 2000)]["n_components"] == 2
    assert buf[("80704000", 2000)]["tributary_dist_m"] is None
    assert buf[("80704000", 2000)]["detached_same_order_dist_m"] is not None
    assert buf[("80704100", 2000)]["n_components"] == 6
    ch = b["chainage"]
    assert abs(ch["nakan_to_ningming"]["station_chainage_km"] - 78.11) < 0.2
    assert ch["nakan_to_ningming"]["reached_target_cell"] is True
    assert abs(ch["ningming_to_xiancheng"]["station_chainage_km"] - 27.25) < 0.2
    assert ch["xiancheng_to_zuojiang"]["upa_at_join"] > 15000
    # 县城上游 3 km 汇流（派连河），那堪 4.9 km 汇流
    st = {s["station_id"]: s for s in b["stations"]}
    assert len(st["80704100"]["confluences_5km"]) == 1
    assert 2500 < st["80704100"]["confluences_5km"][0]["dist_m"] < 3500
    assert len(st["80703500"]["confluences_5km"]) == 1
    assert st["80704000"]["confluences_5km"] == []


def test_cross_sections_and_evidence_grades():
    p = pd.read_csv(DATA / "station_cross_section_profiles.csv")
    types = set(p["section_type"])
    assert {"station_perpendicular", "nearest_centerline", "ningming_west_leg",
            "ningming_east_leg"} <= types
    # 站址偏移 0 的 DEM = 站点 DEM；宁明断面有河槽在 -512.5~-425
    nm = p[(p["station_id"].astype(str) == "80704000") & (p["section_type"] == "station_perpendicular")]
    assert nm.loc[nm["offset_m"] == 0, "dem_m"].iloc[0] == 102.0
    ch = nm[nm["channel_mask"] > 0]
    assert ch["offset_m"].min() == -512.5 and ch["offset_m"].max() == -425.0
    g = pd.read_csv(DATA / "station_evidence_grades.csv")
    assert set(g["overall_grade"]) == {"A-", "B"}
    # 不接受任何 C 级模型拟合结论作为站点证据
    assert g.loc[g["station_id"].astype(str) == "80703500", "coord_evidence"].iloc[0] == "B"


def test_model_probe_and_s11_claim_audit():
    b = json.loads((DATA / "P24_01_station_geolocation.json").read_text())
    m = b["model_50m"]["model_50m"]
    assert m["probe_meta"]["center_cell"] == [746, 628]
    assert abs(m["probe_meta"]["snap_dist_m"] - 441.3) < 0.1
    rows = {(r["snapshot_t_h"], r["feature"]): r for r in m["rows"]}
    assert abs(rows[(135.0, "probe_window")]["max_wse_m"] - 97.409) < 0.002
    assert abs(rows[(135.0, "east_window")]["max_wse_m"] - 98.368) < 0.002
    d = m["wse_timeseries_diff"]
    assert d["n"] == 481
    assert abs(d["east_minus_probe_m"]["median"] - 0.494) < 0.002
    flux = {f["snapshot_t_h"]: f for f in m["flux"]}
    f135 = flux[135.0]
    assert f135["west_band_cross_section_Qx_m3s"] == pytest.approx(3054.7, abs=1.0)
    assert f135["east_band_cross_section_Qy_m3s"] == pytest.approx(3068.7, abs=1.0)
    # S11 的 304 被记录为横向 Qy 分量，而非沿河流量
    side = b["s11_side_channel_claim_audit"]
    assert side["west_leg_qy_row746_m3s"] == pytest.approx(301.3, abs=1.0)
    assert side["west_leg_qx_cross_section_m3s"] > 3000
    assert side["channel_mask_wet_connectivity_t135"]["same_component"] is True
    # 不修改 model 结果文件
    assert (ROOT / "runs/E2/50m-s11best-imerg/eval.json").exists()


def test_gpkg_layers_and_crs():
    import pyogrio
    cs = dict(pyogrio.list_layers(DATA / "station_cross_sections.gpkg"))
    assert {"stations", "cross_sections", "model_probes", "station_to_centerline"} <= set(cs)
    net = dict(pyogrio.list_layers(DATA / "station_network.gpkg"))
    assert {"buffers", "channel_components", "d8_trace", "d8_confluences"} <= set(net)
    g = gpd.read_file(DATA / "station_cross_sections.gpkg", layer="station_to_centerline")
    assert str(g.crs) == "EPSG:32648"
    st = gpd.read_file(DATA / "station_cross_sections.gpkg", layer="stations")
    assert set(st["station_id"]) == {"80704000", "80704100", "80703500"}


def test_timestamp_audit():
    c = json.loads((DATA / "P24_01_E1_timestamp_audit.json").read_text())
    assert c["ningming"]["z_peak"]["time"] == "2026-08-24 23:00:00"
    assert c["ningming"]["z_peak"]["Z"] == 124.59
    assert c["n_stations"] == 68
    assert c["time_conversion"]["serial_2300_to_datetime"] == "2026-08-24 23:00:00"
    assert c["time_conversion"]["serial_0040_to_datetime"].startswith("2026-08-25 00:40")
    assert c["time_conversion"]["serial_2300_cst_to_utc"] == "2026-08-24 15:00:00"
    assert ("00:40" in c["public"][0]["content"] or "00时40分" in c["public"][0]["content"])
    # PLAN 23:00 与公开 00:40 的冲突必须明确登记且未自动修正
    assert c["peak_time_conflict"]["plan_time_cst"] == "2026-08-24 23:00"
    assert c["peak_time_conflict"]["public_time_cst"] == "2026-08-25 00:40"
    assert c["review_status"] == "open_conflict_recorded_not_resolved"
    assert c["modified_excel"] is False
    assert c["gf3"]["sar_metadata_has_acquisition_time"] is False
    # E1 不含县城/那堪
    ev = pd.read_csv(DATA / "e1_timestamp_evidence.csv")
    assert any("无 80704100" in d for d in (ev["finding"].astype(str) + " " + ev["detail"].astype(str)))


def test_reports_mention_key_findings():
    a = (REP / "P24_01_CDR2_inventory.md").read_text()
    b = (REP / "P24_01_station_geolocation.md").read_text()
    c = (REP / "P24_01_E1_timestamp_audit.md").read_text()
    assert "80704000" in a and "80702400" in a and "Index,Q" in a
    assert "不自动修正" in c or "没有自动修正" in c
    assert "00:40" in c and "23:00" in c and "GF-3" in c
    assert "441.3" in b and "304" in b and "不自动修正" in c
    assert "00704000" not in b
    # 报告不得出现未完成占位符
    for txt in (a, b, c):
        assert "TODO" not in txt and "??" not in txt


def test_no_formal_config_changed():
    import subprocess
    out = subprocess.run(["git", "status", "--porcelain", "config", "runs/E2/50m-s11best-imerg",
                          "data/processed/terrain", "data/processed/channel"],
                         cwd=ROOT, capture_output=True, text=True).stdout
    # 正式目录不应出现本任务修改（忽略既有 untracked 之外的改动）
    assert " M config/" not in out
    assert " M runs/E2/50m-s11best-imerg" not in out


def test_manifest_hashes_and_script():
    for name, script in [("P24_01_cdr2_audit.manifest.json", "24_01_cdr2_inventory.py"),
                         ("P24_01_station_geolocation.manifest.json", "24_02_station_geolocation.py"),
                         ("P24_01_E1_timestamp_audit.manifest.json", "24_03_timestamp_audit.py"),
                         ("P24_01_reports.manifest.json", "24_04_write_reports.py")]:
        m = json.loads((DATA / name).read_text())
        assert m["script"].endswith(script)
        assert len(m["script_sha256"]) == 64
        for inp in m["inputs"]:
            assert Path(inp["path"]).exists(), inp["path"]
        for outp in m["outputs"]:
            assert Path(outp["path"]).exists() and outp["sha256"], outp["path"]
