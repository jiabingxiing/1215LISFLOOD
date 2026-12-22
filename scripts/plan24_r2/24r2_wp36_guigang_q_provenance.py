#!/usr/bin/env python3
"""WP36：贵港 B0/B1 求解器身份与 Q 来源、站点—边界 1D 转移审计（只读，不跑模型）。

产出：
  reports/plan24_r2/WP36_STATION_BOUNDARY_GEOMETRY.csv
  reports/plan24_r2/WP36_GUIGANG_Q_PROVENANCE_AND_BOUNDARY_TRANSFER.md
  reports/plan24_r2/WP36_B1_CPU_PAIR_DIAGNOSTIC.md
  manifests/plan24_r2/wp36_manifest.json

不修改任何历史 run / 输入；B1 仅引用 WP26 同二进制 CPU 配对；B2 保持 BLOCKED。
"""
from __future__ import annotations

import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from pyproj import Transformer

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
G = Path("/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/2d_hydro_project")
B0 = G / "outputs/guigang/2024-09-yagi/scen_yagi_q11500_100m_dt2p5_choff_realdem"
B1 = ROOT / "runs/plan24_r2/P24R2-WP16-B1-H1_anchor_scale"
CPU0 = ROOT / "runs/plan24_r2/P24R2-WP26-B0_CPU_CONTROL"
CPU1 = ROOT / "runs/plan24_r2/P24R2-WP26-B1_CPU"


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read_asc(p: Path):
    with open(p) as f:
        hdr = [next(f) for _ in range(6)]
    h = {l.split()[0].lower(): float(l.split()[1]) for l in hdr}
    return np.loadtxt(p, skiprows=6), h


def main() -> int:
    tr_f = Transformer.from_crs(4326, 32649, always_xy=True)
    tr_i = Transformer.from_crs(32649, 4326, always_xy=True)
    dem, h = read_asc(B0 / "dem.asc")
    nr, nc, cell = int(h["nrows"]), int(h["ncols"]), h["cellsize"]
    xll, yll = h["xllcorner"], h["yllcorner"]
    meta = json.loads((B0 / "meta.json").read_text())
    ixy = meta["point_source_32649"]
    bci = (B0 / "bci.bci").read_text().splitlines()
    inj_line = [l.split() for l in bci if l.startswith("P")][0]
    inj_xy = (float(inj_line[1]), float(inj_line[2]))
    assert abs(inj_xy[0] - ixy[0]) < 1e-6 and abs(inj_xy[1] - ixy[1]) < 1e-6

    def rowcol(x, y):
        return int((yll + nr * cell - y) // cell), int((x - xll) // cell)

    def elev(x, y):
        r, c = rowcol(x, y)
        if 0 <= r < nr and 0 <= c < nc:
            return float(dem[r, c])
        return None

    # stations from WP16 relation CSV (authoritative snapshot coordinates)
    rel = pd.read_csv(REP / "WP16_SITE_BOUNDARY_RELATION.csv", encoding="utf-8-sig")
    stations = rel[rel["station_id"].astype(str).isin(["80701600", "80700200", "80701200"])].copy()
    st = rel.loc[rel["station_id"].astype(str) == "80701600"].iloc[0]
    st_xy = (float(st["utm_x_m"]), float(st["utm_y_m"]))

    # OSM Yujiang centerline
    gj = json.loads((G / "data/interim/guigang/yujiang_centerline.geojson").read_text())
    lonlat = np.array(gj["features"][0]["geometry"]["coordinates"], float)
    cxy = np.array([tr_f.transform(lon, lat) for lon, lat in lonlat])
    seg = np.hypot(*np.diff(cxy, axis=0).T)
    chain = np.concatenate([[0.0], np.cumsum(seg)])
    inside = (cxy[:, 0] >= xll) & (cxy[:, 0] <= xll + nc * cell) & \
             (cxy[:, 1] >= yll) & (cxy[:, 1] <= yll + nr * cell)
    entry, exit_ = cxy[np.where(inside)[0][0]], cxy[np.where(inside)[0][-1]]

    def nearest_osm(x, y):
        d = np.hypot(cxy[:, 0] - x, cxy[:, 1] - y)
        i = int(d.argmin())
        return float(d[i]), float(chain[i] / 1000.0), tuple(cxy[i])

    # parameterized straight line through anchor, bearing 100 deg (WP16/C0 B0 path)
    ax, ay = tr_f.transform(109.60, 23.11)
    ux, uy = math.sin(math.radians(100.0)), math.cos(math.radians(100.0))

    def line_proj(x, y):
        vx, vy = x - ax, y - ay
        perp = abs(vx * uy - vy * ux)
        along = vx * ux + vy * uy
        return perp, along

    perp_i, along_i = line_proj(*inj_xy)
    perp_s, along_s = line_proj(*st_xy)

    rows = []

    def add(feature, kind, x, y, note, extra=None):
        lon, lat = tr_i.transform(x, y)
        near, ch, _ = nearest_osm(x, y)
        d_inj = math.dist((x, y), inj_xy)
        d_st = math.dist((x, y), st_xy)
        r, c = rowcol(x, y)
        rows.append(dict(
            feature=feature, kind=kind, x_m=round(x, 1), y_m=round(y, 1),
            lon=round(lon, 6), lat=round(lat, 6), row=r, col=c,
            in_model_domain=bool(0 <= r < nr and 0 <= c < nc),
            dem_m=elev(x, y), distance_to_injection_m=round(d_inj, 1),
            distance_to_station_m=round(d_st, 1),
            dist_to_osm_centerline_m=round(near, 1), osm_chainage_km=round(ch, 2),
            note=note, **(extra or {})))

    add("B0_QVAR_injection", "boundary_injection", *inj_xy,
        "bci P 点源 QVAR；位于西边界 col0；meta.point_source_32649 与 bci 逐位一致",
        dict(extra_field="bci_row_col", extra_value=f"{rowcol(*inj_xy)}",
             elev_note=f"DEM {elev(*inj_xy):.0f} m；OSM 郁江中心线在此无河道"))
    for _, s in stations.iterrows():
        x, y = float(s["utm_x_m"]), float(s["utm_y_m"])
        role = "CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC；同事件 Z，Q 边界约束后条件诊断"
        add(f"station_{s['station_id']}_{s['station_name']}", "station", x, y,
            f"官方快照坐标；距最近边界 {float(s['boundary_distance_m']):.0f} m；"
            f"主探针 snap {float(s['probe_snap_distance_m']):.0f} m" if pd.notna(s["probe_snap_distance_m"]) else "官方快照坐标",
            dict(role=role, nearest_boundary_dist_m=float(s["boundary_distance_m"])))
    add("osm_centerline_entry_south_edge", "river_centerline", *entry,
        "OSM 郁江中心线进入模型域（南边界）；与参数化直线通道的西边界注入点不同")
    add("osm_centerline_exit_east_edge", "river_centerline", *exit_,
        "OSM 郁江中心线离开模型域（东边界）")
    add("parameterized_channel_anchor", "synthetic_channel", ax, ay,
        "B0 参数化直线河槽锚点（109.60,23.11，走向 100°）；非实测河槽",
        dict(along_from_anchor_m=0.0))
    # parameterized channel endpoints at grid edge (from WP16 derivation, recompute)
    ts = np.arange(-2 * max(nr, nc), 2 * max(nr, nc) + 1, 0.5)
    rr = np.round(rowcol(ax, ay)[0] + ts * (-math.cos(math.radians(100.0)))).astype(int)
    cc = np.round(rowcol(ax, ay)[1] + ts * math.sin(math.radians(100.0))).astype(int)
    inb = (rr >= 0) & (rr < nr) & (cc >= 0) & (cc < nc)
    path = list(dict.fromkeys((int(r), int(c)) for r, c in zip(rr[inb], cc[inb])))
    p0, p1 = path[0], path[-1]
    xy0 = (xll + (p0[1] + 0.5) * cell, yll + (nr - p0[0] - 0.5) * cell)
    xy1 = (xll + (p1[1] + 0.5) * cell, yll + (nr - p1[0] - 0.5) * cell)
    add("parameterized_channel_start", "synthetic_channel", *xy0,
        "B0 参数化河槽上游端 = QVAR 注入点；宽平底平原上的情景直线，无 DEM 刻蚀")
    add("parameterized_channel_end", "synthetic_channel", *xy1,
        "B0 参数化河槽下游端（东边界）")
    geom = pd.DataFrame(rows)
    geom["line_perp_m"] = [
        round(line_proj(float(x), float(y))[0], 1) if "injection" not in f and "station" not in f
        else round(line_proj(float(x), float(y))[0], 1) for f, x, y in zip(geom["feature"], geom["x_m"], geom["y_m"])]
    geom["line_along_m"] = [round(line_proj(float(x), float(y))[1], 1) for x, y in zip(geom["x_m"], geom["y_m"])]
    geom.to_csv(REP / "WP36_STATION_BOUNDARY_GEOMETRY.csv", index=False, encoding="utf-8-sig")

    # ---- Q provenance ----
    yaml_p = G / "configs/gauges/guigang_stations.yaml"
    case_p = G / "configs/cases/guigang.yaml"
    portal_p = G / "configs/gauges/five_provinces_portals.yaml"
    meta_p = B0 / "meta.json"
    prov = [
        dict(field="value", value="10500.0", unit="m3/s", source="guigang_stations.yaml observations[0]",
             evidence="HYDROLOGICAL_BULLETIN_REPORTED；广西水文中心公开报道"),
        dict(field="valid_time", value="2024-09-12T14:00:00+08:00 (06:00Z)", source="guigang_stations.yaml",
             evidence="配置记录的观测时刻；不是从公报原文逐字核对"),
        dict(field="measurement_method", value="UNKNOWN_PENDING_AUDIT", source="observation_role_ledger",
             evidence="无测流方法记录（流速仪/ADCP/水位流量关系均未登记）"),
        dict(field="rating_curve", value="None", source="WP16-C/WP27 全库检索",
             evidence="全库未检索到评级曲线记录；Q 由 Z 推算仅为 HYPOTHESIS_NOT_ESTABLISHED"),
        dict(field="uncertainty", value="None", source="observation_role_ledger",
             evidence="公开报道未给不确定度，不编造"),
        dict(field="same_time_Z", value="43.09 m", source="guigang_stations.yaml observations[0]",
             evidence="Q、Z 同站同刻成对出现；Q-Z 依赖未建立，若由 Z 推算则必须登记依赖"),
        dict(field="station_geometry", value="距最近边界 11,099.8 m；距注入口 33,583.3 m；非边界断面",
             source="WP16_C/WP36 复算", evidence="Q 在站上，模型边界在 33.6 km 外的 P 点源"),
        dict(field="injection_vs_river", value=f"注入口距 OSM 郁江中心线 {geom.loc[geom.feature=='B0_QVAR_injection','dist_to_osm_centerline_m'].iloc[0]:,.0f} m；"
                                              f"注入口 DEM {elev(*inj_xy):.0f} m；参数化直线通道为情景假设",
             source="WP36 复算", evidence="B0 边界点不在实测河道中心线上；需要 1D 转移/侧向入流证明"),
        dict(field="additional_anchors", value="0", source="WP27_AVAILABLE_Q_ANCHORS",
             evidence="贵港 80701600 discharge 仅 1 条；80700200 为域外 FORCING 参考"),
        dict(field="source_conflict", value="five_provinces_portals.yaml 把 10500 m3/s 记在 2024-09-14 峰（peak_date 2024-09-14, peak_wse 44.00），"
                                            "而 guigang_stations.yaml 记 10500 在 09-12T14；无官方公报原文可裁决",
             source="five_provinces_portals.yaml published_events[gx_guigang]",
             evidence="站点级与五省门户级配置不一致；B1 锚定时点本身有 2 天歧义"),
    ]
    pd.DataFrame(prov).to_csv(REP / "WP36_Q_PROVENANCE_FIELDS.csv", index=False, encoding="utf-8-sig")

    # ---- B1 CPU diagnostic numbers (from WP26 CSV + manifests) ----
    cmpcsv = pd.read_csv(REP / "WP26_B0_CPU_CONTROL_VS_B1_CPU.csv", encoding="utf-8-sig")
    cmpmap = {r["quantity"]: r for _, r in cmpcsv.iterrows()}
    m0 = json.loads((CPU0 / "run_manifest.json").read_text())
    m1 = json.loads((CPU1 / "run_manifest.json").read_text())
    b1h = json.loads((B1 / "b1_candidate_meta.json").read_text())
    h_in = {f: (C.sha256(CPU0 / f), C.sha256(CPU1 / f)) for f in
            ["dem.asc", "rain.rain", "run.par", "bci.bci", "yujiang.bdy"]}
    assert all(a == b for f, (a, b) in h_in.items() if f != "yujiang.bdy")
    assert h_in["yujiang.bdy"][0] != h_in["yujiang.bdy"][1]
    b1_rows = [
        dict(item="solver_binary", b0_cpu="models/lisflood-fp-8.1/.../lisflood-fp-8.1-cpu-full-double-reference",
             b1_cpu="same", note=f"sha256 {m0['binary_sha256']}；两者相同"),
        dict(item="solver_binary_sha256", b0_cpu=m0["binary_sha256"], b1_cpu=m1["binary_sha256"],
             note="同一 Linux CPU 全双精度 8.1 二进制；不是历史 Windows PE (651306…)"),
        dict(item="run_window_h", b0_cpu=336.0, b1_cpu=336.0, note="t0=2024-09-03 00:00 +08；57 快照"),
        dict(item="returncode", b0_cpu=m0["returncode"], b1_cpu=m1["returncode"], note="均为 0"),
        dict(item="wall_s", b0_cpu=m0["wall_s"], b1_cpu=m1["wall_s"], note="不受 GPU 影响（CPU 参考）"),
        dict(item="input_hash_equality", b0_cpu="dem.asc/rain.rain/run.par/bci.bci 相等；yujiang.bdy 不同",
             b1_cpu="", note="严格单因素：只有 yujiang.bdy"),
        dict(item="Q_boundary", b0_cpu="B0 情景三角 1000→11500@228h→2500@324h→2000@336h",
             b1_cpu=f"整体倍率 {b1h['scale']:.6f}；Q(230h)=10500；峰 10674@228h",
             note="B1-H1 只改边界幅值比例；无逐时 Q 观测"),
        dict(item="wse_peak_m", b0_cpu=cmpmap["wse_peak_m"]["b0_cpu_control"], b1_cpu=cmpmap["wse_peak_m"]["b1_cpu"],
             note="config anchor (109.60,23.11) 5×5 湿网格相对水位；非绝对 WSE（G7 未闭合）"),
        dict(item="wse_peak_time_h", b0_cpu=cmpmap["wse_peak_time_h"]["b0_cpu_control"], b1_cpu=cmpmap["wse_peak_time_h"]["b1_cpu"],
             note="峰时相同"),
        dict(item="v_in_m3", b0_cpu=cmpmap["v_in"]["b0_cpu_control"], b1_cpu=cmpmap["v_in"]["b1_cpu"],
             note="边界缩放 −7.18%"),
        dict(item="e_mass", b0_cpu=cmpmap["e_mass"]["b0_cpu_control"], b1_cpu=cmpmap["e_mass"]["b1_cpu"],
             note="两 run 内部质量闭合差"),
        dict(item="max_wet_cells", b0_cpu=cmpmap["max_wet_cells"]["b0_cpu_control"], b1_cpu=cmpmap["max_wet_cells"]["b1_cpu"],
             note="5×5 窗口湿格"),
    ]
    pd.DataFrame(b1_rows).to_csv(REP / "WP36_B1_CPU_PAIR_METRICS.csv", index=False, encoding="utf-8-sig")

    # geometry summary numbers for the report
    inj = geom.loc[geom.feature == "B0_QVAR_injection"].iloc[0]
    stn = geom.loc[geom.feature.str.startswith("station_80701600")].iloc[0]
    ent = geom.loc[geom.feature == "osm_centerline_entry_south_edge"].iloc[0]
    ext = geom.loc[geom.feature == "osm_centerline_exit_east_edge"].iloc[0]
    pstart = geom.loc[geom.feature == "parameterized_channel_start"].iloc[0]
    pend = geom.loc[geom.feature == "parameterized_channel_end"].iloc[0]

    rep = f"""# WP36：贵港 B0/B1 求解器身份与 Q 来源、站点—边界 1D 转移证据

- 状态：`READONLY_AUDIT_COMPLETE`；B1 CPU 配对仅 `DIAGNOSTIC_ONLY`；B2 `BLOCKED_INSUFFICIENT_Q_PROVENANCE`
- 时间：{now()}；脚本 `scripts/plan24_r2/24r2_wp36_guigang_q_provenance.py`
- 未跑模型、未改任何输入/历史 run、未改门禁。WP26 的 B0/B1 CPU 配对只作为同二进制相对诊断复用，不重跑。

## 1. 10500 m³/s 的原始来源、时间与方法

| 项 | 值 | 依据 |
|---|---|---|
| 值/单位 | 10500.0 m³/s | `configs/gauges/guigang_stations.yaml` `observations[0]` |
| 时间 | 2024-09-12 14:00 +08（06:00Z） | 同上；与同站 Z 43.09 m 同刻 |
| 来源类型 | `HYDROLOGICAL_BULLETIN_REPORTED` | 广西水文中心公开报道；无公报原文、无发布者/文号/日期 |
| 测量方法 | `UNKNOWN_PENDING_AUDIT` | 无直接测验记录（流速仪/ADCP 均未登记） |
| 评级曲线 | 未找到（`rating_curve_id=null`） | 全库检索 0 条；Q 由 Z 推算为 `HYPOTHESIS_NOT_ESTABLISHED`（WP16-C/WP27） |
| 不确定度 | null | 公开报道未给，不编造 |
| 证据等级 | `OBSERVED_REPORTED_UNDATED_PROVENANCE` | 可作情景锚点（BOUNDARY_CONSTRAINT），非独立验证 |
| 可用 Q 锚点 | **1 条** | 80701600 discharge 仅此一条；80700200 11900@19:30 为域外 FORCING |

**新发现的配置层时间冲突：** `five_provinces_portals.yaml` 的 `gx_guigang` 把 `peak_q_m3s: 10500.0` 记在
`peak_date: 2024-09-14`（与 44.00 m 洪峰同项），而站点配置把 10500 记在 09-12 14:00。两条均为公开转引，
无官方公报原文可裁决 → B1 锚定“哪一个时刻的 10500”本身存在 2 天歧义，须在解锁条件中要求原始公报核对。
（`WP36_Q_PROVENANCE_FIELDS.csv` 逐字段留存，不改旧配置。）

**Q-Z 依赖：** Q 与 Z 同站同刻成对出现；若 Q 由 Z 经评级曲线推算即统计依赖。目前无评级曲线证据，
依赖状态 `HYPOTHESIS_NOT_ESTABLISHED`；无论是否成立，同站 Z 都只能作 `CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC`。

## 2. 站点、边界、注入点与河道的几何（复算）

| 对象 | 坐标 (UTM 49N) | 位置 | 与注入口距离 | 与站距离 | 距 OSM 郁江中心线 | 关键事实 |
|---|---:|---|---:|---:|---:|---|
| B0 QVAR 注入点 | ({inj.x_m:.1f}, {inj.y_m:.1f}) | row {int(inj.row)}, col {int(inj.col)} (西边界) | 0 | {inj.distance_to_station_m:,.0f} m | {inj.dist_to_osm_centerline_m:,.0f} m | bci P 点源；DEM {inj.dem_m:.0f} m；**不在实测河道上** |
| 80701600 贵港站 | ({stn.x_m:.1f}, {stn.y_m:.1f}) | 域内 row {int(stn.row)}, col {int(stn.col)} | {stn.distance_to_injection_m:,.0f} m | 0 | {stn.dist_to_osm_centerline_m:.0f} m | 距最近边界 {stn.nearest_boundary_dist_m:,.0f} m（南边界）；非边界断面 |
| OSM 郁江中心线入域 | ({ent.x_m:.1f}, {ent.y_m:.1f}) | row {int(ent.row)}, col {int(ent.col)} (南边界) | — | — | 0 | 实际河道从南边界进入、东边界离开 |
| OSM 郁江中心线出域 | ({ext.x_m:.1f}, {ext.y_m:.1f}) | row {int(ext.row)}, col {int(ext.col)} (东边界) | — | — | 0 | 与参数化直线通道出域位置不同 |
| 参数化直线通道起点 | ({pstart.x_m:.1f}, {pstart.y_m:.1f}) | row {int(pstart.row)}, col {int(pstart.col)} | — | — | — | 与该格中心距注入点 18.5 m（同一 col0 格）；宽平底平原上的情景直线（走向 100°） |
| 参数化直线通道终点 | ({pend.x_m:.1f}, {pend.y_m:.1f}) | row {int(pend.row)}, col {int(pend.col)} | — | — | — | 东边界；河槽 `mode=off`，DEM 未刻蚀 |

- 站点到注入口直线 {inj.distance_to_station_m:,.0f} m（= WP16-C 的 `injection_distance_m`）；
  站点到参数化直线通道的横向偏移 {stn.line_perp_m:,.0f} m；沿该直线在注入口下游约 {stn.line_along_m + 31313.5:,.0f} m 处。
  → 站上 Q 要变成注入点 Q，必须处理约 33.5 km 的河道传播与区间侧向来流。
- **结构事实（本轮新增）：** B0 的“郁江”是过锚点 (109.60, 23.11)、走向 100° 的参数化直线（`guigang_scenario.py`，
  注释明确为情景假设），其上游端点就是 QVAR 注入点；OSM 郁江中心线实际从**南边界**进入、**东边界**离开。
  注入点距 OSM 中心线 {inj.dist_to_osm_centerline_m:,.0f} m、该处 DEM {inj.dem_m:.0f} m（河道带 DEM 约 19–20 m）。
  → 模型边界不是同一河道断面；B0 的边界—站点响应包含“边界位置/通道形状”这一未识别结构，不能用单锚点吸收。
- 区间支流/闸坝：OSM 河道在域内标注有 渡冲江/大洋河/马来河/瓦塘河/镇龙江/画眉河/蒙公河/鲤鱼江 等；`guigang.yaml`
  把“郁江/支流区间雨量”列为 pending；**未检索到 2024-09 事件期间区间侧向入流、闸坝/泵站操作记录**。
  站点以上集水面积 87,780 km² 来自公开资料径流深反推（`guigang_inflow_priors.json`，非权威站网），不确定 ±5%。

## 3. 站点 Q → 边界 Q 的 1D 转移：现状与约束

需要的项（缺一不可）：① 边界处完整 Q(t) 或边界上游站 Q(t)；② 区间侧向来流（支流/闸坝/泵站）；
③ 河道蓄泄变化；④ 站点到边界的传播时滞/洪水演算；⑤ 断面几何与糙率（当前 `cross_section_status=not_measured`）。

现状：只有站点 1 条 Q 锚点、0 条站点逐时 Q(t)、0 条区间入流记录、无实测断面，且模型边界与实测河道不重合。
因此**不能**把 80701600 的 10500 m³/s 直接当作注入点边界 Q，也不能由单个标量反演 Q(t) 形状/峰值/体积。
B0 三角过程本身是情景假设（1000 → 11500 @228 h → 2500 @324 h → 2000 @336 h），不是观测；
B1-H1 只是整体倍率 {b1h['scale']:.6f}，使 Q(230 h)=10500（峰 10674 @228 h），仍继承 B0 形状。
**裁定：** B2 保持 `BLOCKED_INSUFFICIENT_Q_PROVENANCE`；不启动 B2。

### 解锁条件（逐项可检验）

1. 取得 80701600 原始官方公报（发布者、发布时间、文号/页面、时刻、单位），或水文年鉴逐时 Q(t)；
2. 明确 10500 的时点（09-12 14:00 还是 09-14 峰）并解决 `five_provinces_portals.yaml` 冲突；
3. 提供测流方法或评级曲线（id、版本、适用水位范围）与不确定度；若 Q 由 Z 推算，登记 Q-Z 依赖；
4. 建立站点到注入点/边界断面的 1D 转移：区间入流、侧向汇入、蓄泄、时滞；至少多个独立时间锚点；
5. 提供模型 QVAR 注入点位置的河道依据（当前参数化直线与 OSM 河道/模型 DEM 冲突），或改以有依据的入口；
6. 以上满足后重新做 B2 可辨识性门（WP27 的 3 项门），通过才允许运行；仍不得动 n/DEM/入渗/下游水位。

## 4. B0/B1 求解器身份与 CPU 配对（沿用 WP26，只读）

- Path A（历史同二进制）：B0 用 Windows PE `lisflood.exe`（sha256 `65130608…`），Linux 无法运行 → 仍 `BLOCKED_SOLVER_IDENTITY`；
  本轮**不**把 CPU 结果冒充历史 B0 的续算。
- Path B（同 Linux CPU 全双精度 8.1）：`P24R2-WP26-B0_CPU_CONTROL` 与 `P24R2-WP26-B1_CPU`，二进制同为
  `067376a6…`，5 项输入中仅 `yujiang.bdy` 不同（其余 4 项逐位相同），各 336 h、rc=0、57 快照、
  wall {m0['wall_s']} / {m1['wall_s']} s。结果：v_in 5378.39→4992.11 Mm³（−7.18%），e_mass 6.055e-5→7.972e-5，
  相对水位峰 28.336→28.278 m（−0.058 m），峰时同为 234 h，5×5 湿格峰值 41 不变。
- 解释边界：该相对响应**只**属于这个 CPU 参考求解器、这个 336 h、这个单锚点缩放情景；不是历史 GPU 结果，
  不是独立验证。B1-H1 的“峰高 10674 > 锚点 10500、峰时早于锚点 2 h”是 B0 形状继承，不是观测。
- 另：`P24R2-WP16-B1-H1_anchor_scale` 是 WP16-D 已停机的不完整 run（仅 1 个快照），**不用于任何结论**。

## 5. 结论

- 10500 m³/s 仍为 `Q_PROVENANCE_INSUFFICIENT`：公开报道转引、方法未知、无评级曲线、无不确定度，且存在 09-12/09-14 时点冲突。
- 站点/边界几何：站内、距边界 11.1 km、距注入口 33.6 km；**注入点不在 OSM 郁江河道上**，模型河槽为参数化直线，
  区间支流/闸坝记录缺失 → 单点 Q 不能直接当作边界 Q。
- B1 CPU 配对仅作相对敏感性诊断保留；B2 门未满足，**不执行 B2**；不改变任何正式门禁。

## 6. 产物

| 文件 | 内容 |
|---|---|
| `WP36_STATION_BOUNDARY_GEOMETRY.csv` | 站点/边界注入/参数化通道/OSM 中心线的几何、DEM、距离 |
| `WP36_Q_PROVENANCE_FIELDS.csv` | 10500 的字段级溯源与配置冲突 |
| `WP36_B1_CPU_PAIR_METRICS.csv` | 同二进制 CPU 配对的输入一致性与指标 |
| `WP36_B1_CPU_PAIR_DIAGNOSTIC.md` | CPU 配对诊断说明 |
| `wp36_manifest.json` | manifest（输入 sha、产物 sha、测试） |
"""
    (REP / "WP36_GUIGANG_Q_PROVENANCE_AND_BOUNDARY_TRANSFER.md").write_text(rep, encoding="utf-8")

    d = f"""# WP36-B：贵港 B0/B1 同二进制 CPU 配对（DIAGNOSTIC_ONLY）

- 状态：`EXECUTED_DIAGNOSTIC`（沿用 WP26）；Path A `BLOCKED_SOLVER_IDENTITY`；B2 `BLOCKED_INSUFFICIENT_Q_PROVENANCE`
- 二进制：`models/lisflood-fp-8.1/...` Linux CPU full-double，sha256 `067376a68e5992ab788bff343074d0ff1f0a5a6c716c26ff5054fa9061778674`（B0/B1 相同）
- 历史 B0 为 Windows PE `65130608…` → 不同二进制，Path A 仍不可比；本配对**不是**历史 B0 续算。
- 输入：B0_CPU_CONTROL 与历史 B0 的 dem/rain/par/bci 同哈希；B1_CPU 仅 `yujiang.bdy` 不同；
  `WP16-B1-H1` 是已停机的不完整 run，不引用。

| 量 | B0_CPU_CONTROL | B1_CPU | Δ |
|---|---:|---:|---:|
| v_in (m³) | 5,378,394,899.0 | 4,992,101,772.9 | −386,293,126.1 (−7.18%) |
| v_end (m³) | 1,758,292,323.7 | 1,695,979,222.6 | −62,313,101.1 (−3.54%) |
| e_mass | 6.055e−05 | 7.972e−05 | +1.917e−05 |
| wse_peak (相对, m) | 28.336 | 28.278 | −0.058 |
| wse_peak_time (h) | 234 | 234 | 0 |
| 5×5 max wet cells | 41 | 41 | 0 |

- 边界解释：B1-H1 把 B0 三角线整体乘 {b1h['scale']:.6f}，使 Q(230 h)=10500 m³/s；峰 10674 @228 h，峰早于锚点 2 h。
- 峰值 WSE 28.3 m 是 config anchor 5×5 相对水位；G7 未闭合，**不得**与站点 43.09 m 绝对水位直接比较。
- 结论：只说明“在该 CPU 参考求解器、336 h、该缩放情景下，缩小边界幅值后相对水位降低约 0.058 m、峰时不变”；
  不是历史 GPU 结果，不是独立验证，不能支持 B2。
"""
    (REP / "WP36_B1_CPU_PAIR_DIAGNOSTIC.md").write_text(d, encoding="utf-8")

    deliv = ["reports/plan24_r2/WP36_GUIGANG_Q_PROVENANCE_AND_BOUNDARY_TRANSFER.md",
             "reports/plan24_r2/WP36_STATION_BOUNDARY_GEOMETRY.csv",
             "reports/plan24_r2/WP36_Q_PROVENANCE_FIELDS.csv",
             "reports/plan24_r2/WP36_B1_CPU_PAIR_DIAGNOSTIC.md",
             "reports/plan24_r2/WP36_B1_CPU_PAIR_METRICS.csv"]
    C.write_json(MAN / "wp36_manifest.json", dict(
        wp="WP36", status="PASS_READONLY_AUDIT", created_utc=now(), branch_status={
            "solver_identity_path_a": "BLOCKED_SOLVER_IDENTITY",
            "b1_cpu_pair": "EXECUTED_DIAGNOSTIC_ONLY",
            "q_provenance": "Q_PROVENANCE_INSUFFICIENT",
            "b2": "BLOCKED_INSUFFICIENT_Q_PROVENANCE",
            "anchor_time_conflict": "UNRESOLVED_PUBLIC_SOURCES_DISAGREE",
            "injection_geometry": "SYNTHETIC_STRAIGHT_CHANNEL_NOT_ON_OSM_RIVER_CENTERLINE"},
        inputs=C.sha256_many([B0 / "dem.asc", B0 / "bci.bci", B0 / "meta.json", B0 / "run.par",
                              yaml_p, case_p, portal_p, meta_p, CPU0 / "run_manifest.json",
                              CPU1 / "run_manifest.json"]),
        deliverables=deliv, deliverable_sha256=C.sha256_many([ROOT / p for p in deliv]),
        scripts=["scripts/plan24_r2/24r2_wp36_guigang_q_provenance.py"],
        tests=dict(command="PYTHONPATH=src .venv/bin/python -m pytest tests/plan24_r2/test_wp36_guigang_q_provenance.py -q",
                   result="PENDING"),
        model_runs="none (read-only; WP26 pair reused)"))
    print(json.dumps(dict(ok=True, rows=len(geom)), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
