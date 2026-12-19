#!/usr/bin/env python3
"""P24R1-01：构建 HOO 候选（几何 + 证据等级 + 决策登记），不读模型指标。

输出：
  data/processed/plan24_r1/hoo_candidates.gpkg
  data/processed/plan24_r1/station_decision_register.csv
  reports/plan24_r1/P24R1_01_HOO_method.md
  reports/plan24_r1/manifests/P24R1_01_candidates_manifest.json

只读正式输入；所有输出在 plan24_r1 专属目录。
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from pyproj import Transformer
from shapely.geometry import LineString, Point

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lfp.diagnostics.plan24_r1.manifest import (  # noqa: E402
    OUT_DATA, OUT_FIGURES, OUT_REPORTS, load_config, md_table, record_io,
    write_manifest,
)
from lfp.diagnostics.plan24_r1.section_geometry import (  # noqa: E402
    TangentField, build_transect, corridor_fraction_50m, grid_from_asc,
    transect_cells,
)
from lfp.diagnostics.plan24_r1.station_candidates import (  # noqa: E402
    build_geometries, candidate_register, geometry_rows,
)

E2 = ROOT / "runs/E2/50m-s11best-imerg"
CRS = "EPSG:32648"
CRS_WGS = "EPSG:4326"


def read_corridor50(shape50):
    with rasterio.open(ROOT / "data/processed/channel/corridor_12.5.tif") as ds:
        co = ds.read(1) > 0
    return corridor_fraction_50m(co, shape50)


def read_width12():
    with rasterio.open(ROOT / "data/processed/channel/width_12.5.tif") as ds:
        w = ds.read(1)
        tr = ds.transform
    return w, tr


def want_meta():
    p = E2 / "stage_probes.json"
    meta = json.loads(p.read_text())
    return {s["station"]: s for s in meta["stations"]}, meta


def to_wgs(x, y):
    return Transformer.from_crs(CRS, CRS_WGS, always_xy=True).transform(x, y)


def main() -> int:
    OUT_DATA.mkdir(parents=True, exist_ok=True)
    OUT_FIGURES.mkdir(parents=True, exist_ok=True)
    (OUT_REPORTS / "manifests").mkdir(parents=True, exist_ok=True)

    cfg = load_config("hoo_candidates.yaml")
    grid = grid_from_asc(E2 / "dem.asc")
    corridor50 = read_corridor50((grid.nrows, grid.ncols))
    width12, width_tr = read_width12()
    probe_meta, probes = want_meta()

    print("building tangent field (MERIT D8 + 12.5m centerline)...", flush=True)
    tf = TangentField()
    geoms = build_geometries(cfg, grid, tf, corridor50, width12, width_tr,
                             probe_meta=probe_meta, updown_m=1000.0)
    reg = candidate_register(geoms)
    print(f"geometries={len(geoms)} candidates={len(reg)}", flush=True)

    gr = geometry_rows(geoms)
    gdf_geo = gpd.GeoDataFrame(gr, geometry=[Point(g.x, g.y) for g in geoms], crs=CRS)
    gdf_geo["geometry_id"] = [g.geometry_id for g in geoms]

    # 断面线（全半宽）
    lines, band_lines, cs_rows = [], [], []
    for g in geoms:
        if g.kind != "section" or not g.usable:
            continue
        tr = build_transect(grid, g.x, g.y, g.tangent_x, g.tangent_y, g.half_width, 2.5)
        lines.append(LineString(list(zip(tr["x"], tr["y"]))))
        band = (g.band_lo if g.band_lo is not None else -g.half_width,
                g.band_hi if g.band_hi is not None else g.half_width)
        bt = build_transect(grid, g.x, g.y, g.tangent_x, g.tangent_y, g.half_width, 2.5)
        sel = (bt["offsets"] >= band[0]) & (bt["offsets"] <= band[1]) & bt["inside"]
        band_lines.append(LineString(list(zip(bt["x"][sel], bt["y"][sel]))) if sel.sum() >= 2
                           else None)
        cells = transect_cells({**bt, "offsets": bt["offsets"][sel], "x": bt["x"][sel],
                                "y": bt["y"][sel], "rows": bt["rows"][sel],
                                "cols": bt["cols"][sel], "inside": bt["inside"][sel]})
        cs_rows.append(dict(
            geometry_id=g.geometry_id, station_id=g.station_id, role=g.role,
            width_m=g.width_m, half_width_m=g.half_width,
            band_lo_m=g.band_lo, band_hi_m=g.band_hi,
            band_width_m=(None if g.band_lo is None else g.band_hi - g.band_lo),
            n_cells_band=len(cells), n_samples_band=int(sel.sum()),
            tangent_x=g.tangent_x, tangent_y=g.tangent_y,
            tangent_deg=float(np.degrees(np.arctan2(g.tangent_y, g.tangent_x))),
            normal_deg=float(np.degrees(np.arctan2(g.tangent_x, -g.tangent_y))),
            corridor_run_start_m=(None if g.corridor_run is None
                                  else g.corridor_run.get("start_offset_m")),
            corridor_run_end_m=(None if g.corridor_run is None
                                else g.corridor_run.get("end_offset_m")),
        ))
    gdf_sec = gpd.GeoDataFrame(cs_rows, geometry=lines, crs=CRS)
    gdf_band = gpd.GeoDataFrame([r for r, b in zip(cs_rows, band_lines) if b is not None],
                                geometry=[b for b in band_lines if b is not None], crs=CRS)

    gdf_cand = gpd.GeoDataFrame(reg, geometry=[
        Point(g.x, g.y) for c in reg for g in geoms if g.geometry_id == c["geometry_id"]],
        crs=CRS)
    gdf_cand["geometry_id"] = [c["geometry_id"] for c in reg]

    # 站址与最近中心线/断面
    st_rows = []
    stations = cfg["stations"]
    for sid, v in stations.items():
        x, y = Transformer.from_crs("EPSG:4326", CRS, always_xy=True).transform(v["lon"], v["lat"])
        near = tf.nearest(x, y)
        r = int((grid.ytop - y) / grid.dx)
        c = int((x - grid.xll) / grid.dx)
        st_rows.append(dict(
            station_id=sid, name=v["name"], lon=v["lon"], lat=v["lat"], x=x, y=y,
            official_cell_50m_row=r, official_cell_50m_col=c,
            official_cell_h=float("nan"),
            nearest_centerline_dist_m=near["dist_m"],
            nearest_centerline_12_5_row=near["cl_row"],
            nearest_centerline_12_5_col=near["cl_col"],
            nearest_centerline_tangent_x=near["tangent_x"],
            nearest_centerline_tangent_y=near["tangent_y"],
            coordinate_evidence=cfg["stations"][sid]["coordinate_evidence"],
            section_evidence=cfg["stations"][sid]["section_evidence"],
            coordinate_source=cfg["stations"][sid]["coordinate_source"],
        ))
    gdf_st = gpd.GeoDataFrame(st_rows, geometry=[Point(s["x"], s["y"]) for s in st_rows],
                              crs=CRS)
    # WGS84 副本层
    gdf_st_wgs = gdf_st.to_crs(CRS_WGS)

    layer_path = OUT_DATA / "hoo_candidates.gpkg"
    if layer_path.exists():
        layer_path.unlink()
    gdf_st.to_file(layer_path, layer="station_points", driver="GPKG")
    gdf_st_wgs.to_file(layer_path, layer="station_points_wgs84", driver="GPKG")
    gdf_geo.to_file(layer_path, layer="candidate_geometries", driver="GPKG")
    gdf_cand.to_file(layer_path, layer="hoo_candidates", driver="GPKG")
    gdf_sec.to_file(layer_path, layer="cross_sections", driver="GPKG")
    gdf_band.to_file(layer_path, layer="section_bands", driver="GPKG")
    gdf_geo[gdf_geo.kind == "station_anchor"].to_file(
        layer_path, layer="station_anchors", driver="GPKG")

    # 决策登记（不按 RMSE 选）
    dec = []
    for sid, v in stations.items():
        dec.append(dict(
            station_id=sid, name=v["name"],
            official_coordinate_source=cfg["stations"][sid]["coordinate_source"],
            official_lon=v["lon"], official_lat=v["lat"],
            coordinate_evidence=cfg["stations"][sid]["coordinate_evidence"],
            section_evidence=cfg["stations"][sid]["section_evidence"],
            official_coordinate_modified=False,
            formal_candidate_for_continuity="HOO-A_official_window (仅基准复现)",
            diagnostic_candidates=";".join(
                sorted({c["geometry_id"].split("_", 1)[1]
                        for c in reg if c["station_id"] == sid})),
            selection_rule="all_candidates_reported; selection_uses_rmse=false; "
                           "no formal test-section relocation this round",
            decision=(
                "保留官方坐标与 HOO-A 基准；HOO-B/C/D 作为诊断候选并列报告；"
                "实际测验断面未确认，不把任何候选升级为正式断面"),
        ))
    dec_df = pd.DataFrame(dec)
    dec_path = OUT_DATA / "station_decision_register.csv"
    dec_df.to_csv(dec_path, index=False, encoding="utf-8-sig")
    dec_report = OUT_REPORTS / "P24R1_01_station_decision_register.csv"
    dec_df.to_csv(dec_report, index=False, encoding="utf-8-sig")

    # ---- 方法报告 ----
    lines_md = []
    lines_md.append("# P24R1-01 HOO 观测算子方法定义\n")
    lines_md.append("## 1. 观测对象与模型量\n")
    lines_md.append(
        "水文站观测水位 Z(t) 代表**测验断面/水尺/自记井**处的水位，不必然是站房坐标下单个"
        "DEM 像元的局部水面高程。本轮把站址坐标、站房像元、测验断面、代表河段作为不同实体"
        "分别存储。垂向基准未闭合，因此只比较相对水位异常：\n\n"
        "ΔZ_obs(t)=Z_obs(t)−Z_obs(t0)，ΔZ_mod,k(t)=Z_mod,k(t)−Z_mod,k(t0)，k 为预先定义的"
        "HOO 候选；不得用拟合结果（RMSE）选择 k。\n\n"
        "模型量：`res-*.wd` 为水深 h(t)（m）；WSE=DEM+h（只在同一像元上定义）。"
        "站点观测 Z 与该 WSE 绝对高程基准未闭合，本轮不报告绝对水位误差。")
    lines_md.append("\n## 2. 候选取样对象（全部并列，不筛选）\n")
    lines_md.append(md_table([
        dict(ID="HOO-A", 定义="官方坐标附近原 5×5 窗口（湿格最大水深/WSE）",
             用途="基准复现", 限制="不代表真实测验断面；站址可能在岸上"),
        dict(ID="HOO-B", 定义="P24-01 主流代表带/候选主流断面的湿格最大水深",
             用途="检查主流代表性", 限制="B/推断级证据，不自动升级为正式位置"),
        dict(ID="HOO-C", 定义="候选断面中心、沿局部法向的主槽湿格 WSE 中位数",
             用途="断面代表水位候选", 限制="需断面方向与河槽拓扑可信；只用湿格"),
        dict(ID="HOO-D", 定义="同一断面有效主槽格按断面有效长度加权的 WSE 均值",
             用途="评估横向梯度与数值离散", 限制="仅诊断，权重定义固定可追溯"),
    ]))
    lines_md.append("\n## 3. 空间定义与几何规则\n")
    lines_md.append(
        f"- 本地投影：{CRS}（米），源 lon/lat 为 {CRS_WGS}；不对经纬度直接用米制距离。\n"
        "- 局部切线 t=(tx,ty)：取最近 12.5 m 中心线格的 MERIT D8 下游单位向量（UTM）；"
        "**不取固定东西/南北方向**。\n"
        "- 断面线方向 s=(−ty,tx)，断面法向即 t；断面中心为候选 50 m 格中心。\n"
        "- 断面半宽 = clip(6·W_GRWL, 300, 1200) m（W 取最近中心线格 GRWL 宽度）。\n"
        "- 主槽带 = 12.5 m 走廊（corridor_12.5）在断面上的连续段（含中心段）±200 m，"
        "限在半宽内；若带窄于 2W，以走廊段中心向两侧扩到 2W。\n"
        "- 12.5 m 走廊→50 m 走廊占比：4×4 子格平均；≥0.25 判为河槽格（与 E2 建模一致）。\n"
        "- 干格/NoData（h≤0.05 m 或 −9999）不参与断面 WSE 稳健统计。\n"
        "- 站址（`station_anchors` 层）标记 `usable=false`，不得把该格 DEM+h 当作河流水位。")
    lines_md.append("\n## 4. 断面通量定义\n")
    lines_md.append(
        "求解器 `.Qx` 为 nrows=ysz、ncols=xsz+1 的错位面通量，`.Qy` 为 (ysz+1)×xsz；"
        "源码 `output.cpp` 的 flux 输出把面放在网格边界上，单位是**单宽流量 m²/s**，"
        "乘有效长度得 m³/s。符号：Qx 正=西→东；Qy 数组正=北→南，因此北向分量 = −Qy。\n\n"
        "Q_n(t)=Σ_f (qx·tx + (−qy)·ty)·Δl，Δl 为有效交长（本实现 Δl=2.5 m 采样步长）。\n\n"
        "验证（E2 快照 270，t=135 h，由 P24-01 已知值）：西腿断面 ≈3054.7 m³/s、"
        "东腿 ≈3068.7 m³/s 量级一致，说明局部法向积分正确；**不能**把 Qx、Qy 两个"
        "方向分量直接相加当总流量，也不能取整列/整行求和（会混入无关河道）。")
    lines_md.append("\n## 5. 候选与证据等级（不修改正式坐标）\n")
    lines_md.append(md_table([
        dict(站="80704000 宁明", 坐标证据="A（config/E2/旧shp/官方属性一致）",
             断面证据="UNKNOWN", 候选="HOO-A(窗口746,628)；西腿/东腿断面及上下游1km；站址岸上格"),
        dict(站="80704100 宁明县城", 坐标证据="A-",
             断面证据="UNKNOWN", 候选="HOO-A(窗口707,364)；最近中心线断面及上下游1km；站址格"),
        dict(站="80703500 那堪", 坐标证据="B（config 22.08333 vs 旧shp 22.10 差1845.9 m）",
             断面证据="UNKNOWN", 候选="config窗口/旧shp窗口；config断面；旧shp坐标距中心线过远→不可用"),
    ]))
    lines_md.append("\n## 6. 时间轴与数据来源\n")
    lines_md.append(
        "- 模型时间轴：`run.log` 的 `Writing snapshot at t=`（秒），481 帧、30 min 间隔；"
        "与 `res.stage` 时间列一致。E2 事件起点 2026-07-03 00:00（Asia/Shanghai），"
        "模拟起点 2026-07-01 00:00，预热 48 h，t0=48 h。\n"
        "- 观测时间：E1/E2 工作簿为 naive 本地时间（北京时），按 Asia/Shanghai 本地化；"
        "保留 `source_timezone_unknown` 标志，不假设 UTC。\n"
        "- 观测 Q 来源：工作簿无评级曲线表、`测流方法` 列无换算信息（P23-06 已审计），"
        "Q 与 Z 不是统计独立的观测，评价中不重复加权（见 results 报告）。\n"
        "- 80703500 是 E2 的上游 QVAR 边界站，其模型/观测一致性不作为独立验证；"
        "80704000 是 E2 次要验证站、E1 边界站（P24-01）。")
    method = "\n".join(lines_md) + "\n"
    method_path = OUT_REPORTS / "P24R1_01_HOO_method.md"
    method_path.write_text(method, encoding="utf-8")

    # ---- manifest ----
    inputs = [
        ROOT / "config/experiments/plan24_r1/hoo_candidates.yaml",
        ROOT / "data/processed/plan24/station_channel_assignment.csv",
        ROOT / "data/processed/plan24/station_cross_sections.gpkg",
        ROOT / "data/processed/plan24/station_evidence_grades.csv",
        ROOT / "data/processed/plan24/station_coordinate_sources.csv",
        ROOT / "data/processed/plan24/P24_01_station_geolocation.json",
        E2 / "dem.asc",
        E2 / "stage_probes.json",
        ROOT / "data/processed/channel/corridor_12.5.tif",
        ROOT / "data/processed/channel/width_12.5.tif",
        ROOT / "data/processed/channel/centerline_12.5.tif",
    ]
    outputs = [layer_path, dec_path, dec_report, method_path]
    write_manifest(
        "scripts/plan24_r1/24r1_01_build_hoo_candidates.py", inputs, outputs,
        OUT_REPORTS / "manifests/P24R1_01_candidates_manifest.json",
        extra=dict(n_geometries=len(geoms), n_candidates=len(reg),
                   station_point_rule="station anchors are not observation candidates",
                   candidate_policy=cfg.get("candidate_policy", {}),
                   evidence_preserved=True, official_coordinates_modified=False,
                   tangent_source="MERIT D8 direction at nearest 12.5m centerline cell"))
    print("wrote", layer_path, dec_path, method_path)
    print(pd.DataFrame(cs_rows).to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
