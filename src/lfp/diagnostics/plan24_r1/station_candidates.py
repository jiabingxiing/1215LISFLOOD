"""P24R1-01/C：HOO 候选登记表（几何 + 证据等级 + 用途/限制）。

设计原则（PLAN24-R1 §3）：

* 站址（官方坐标）、站房所在格、测验断面、代表河段是**不同实体**，分开保存；
* 候选几何由 P24-01 证据生成，不由模型指标（RMSE/CSI）选择；
* 全部候选并列输出，原 HOO-A 保留为基准，不认为其代表真实测验断面；
* 80703500 的 config/E2 与旧 SHP 坐标冲突（1845.9 m）原样保留，不修改正式配置。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

from .section_geometry import Grid, TangentField, corridor_run_bounds


# --------------------------------------------------------------------------
# 几何记录
# --------------------------------------------------------------------------
@dataclass
class Geometry:
    geometry_id: str
    station_id: str
    kind: str                     # official_window | section | station_anchor
    role: str                     # baseline | mainstream_candidate | upstream | downstream | coordinate_conflict
    row: int | None = None
    col: int | None = None
    x: float | None = None
    y: float | None = None
    half_width: float | None = None
    tangent_x: float | None = None
    tangent_y: float | None = None
    tangent_method: str = ""
    band_lo: float | None = None
    band_hi: float | None = None
    width_m: float | None = None
    corridor_run: dict | None = None
    evidence_coordinate: str = ""
    evidence_section: str = ""
    coordinate_source: str = ""
    note: str = ""
    usable: bool = True
    exclusion_reason: str = ""
    extra: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        d = dict(self.__dict__)
        d.pop("extra", None)
        d["corridor_run"] = (None if self.corridor_run is None
                             else {k: v for k, v in self.corridor_run.items()
                                   if k not in ("runs",)})
        return d


SECTION_STATISTICS = {
    # HOO 类 → (统计量, 说明)
    "HOO-B": ("h_max_band", "主流代表带湿格最大水深（同旧算子形式，位置移到候选主流带）"),
    "HOO-C": ("wse_median", "断面有效主槽湿格中位数 WSE（稳健）"),
    "HOO-D": ("wse_wmean", "断面有效主槽格网按断面有效长度加权平均 WSE"),
}


# --------------------------------------------------------------------------
# 基础几何
# --------------------------------------------------------------------------
def cell_center(grid: Grid, row: int, col: int) -> tuple[float, float]:
    return (float(grid.col_center_x(col)), float(grid.row_center_y(row)))


def xy_to_cell(grid: Grid, x: float, y: float) -> tuple[int, int]:
    rows, cols = grid.cell_of(x, y)
    return int(rows), int(cols)


def window_geometry(station_id: str, row: int, col: int, grid: Grid, *,
                    geometry_id: str, role: str, evidence_coordinate: str,
                    note: str = "", coordinate_source: str = "config/sites.yaml") -> Geometry:
    x, y = cell_center(grid, row, col)
    return Geometry(
        geometry_id=geometry_id, station_id=station_id, kind="official_window",
        role=role, row=int(row), col=int(col), x=x, y=y,
        evidence_coordinate=evidence_coordinate, evidence_section="UNKNOWN (窗口不是断面)",
        coordinate_source=coordinate_source, note=note,
    )


def anchor_geometry(station_id: str, x: float, y: float, grid: Grid, *,
                    geometry_id: str, evidence_coordinate: str,
                    coordinate_source: str) -> Geometry:
    row, col = xy_to_cell(grid, x, y)
    return Geometry(
        geometry_id=geometry_id, station_id=station_id, kind="station_anchor",
        role="coordinate_only", row=row, col=col, x=float(x), y=float(y),
        evidence_coordinate=evidence_coordinate, evidence_section="N/A",
        coordinate_source=coordinate_source,
        note="官方站址/站房坐标；岸上格网，不得直接把该格 DEM+h 当作河流水位",
        usable=False, exclusion_reason="station_anchor_on_bank_not_channel",
    )


def resolve_section(station_id: str, row: int, col: int, grid: Grid,
                    tf: TangentField, corridor50: np.ndarray,
                    width12: np.ndarray, width_tr,
                    *, geometry_id: str, role: str,
                    evidence_coordinate: str, evidence_section: str,
                    coordinate_source: str, note: str = "",
                    band_margin_m: float = 200.0,
                    min_half_width_m: float = 300.0,
                    max_half_width_m: float = 1200.0,
                    width_factor: float = 6.0,
                    frac_threshold: float = 0.25) -> Geometry:
    """由 50m 候选格解析断面：局部切线/法向、半宽、走廊主槽带。

    切线 = 最近 12.5m 中心线格的 MERIT D8 下游单位向量（不取固定东西/南北）；
    半宽 = clip(6·W_GRWL, 300, 1200) m（W 取最近中心线格宽度）；
    主槽带 = 走廊段 ± band_margin（限在半宽内）。
    """
    cx, cy = cell_center(grid, row, col)
    near = tf.nearest(cx, cy)
    tx, ty = near["tangent_x"], near["tangent_y"]
    w = float(width12[near["cl_row"], near["cl_col"]])
    hw = float(np.clip(width_factor * w, min_half_width_m, max_half_width_m))
    cr = corridor_run_bounds(grid, corridor50, cx, cy, tx, ty, hw,
                             step=2.5, frac_threshold=frac_threshold,
                             margin_m=band_margin_m)
    if cr.get("found"):
        lo = max(cr["clipped_start_m"], -hw)
        hi = min(cr["clipped_end_m"], hw)
        run = cr["run"]
        band = (lo, hi)
        # 带太窄（<2·W）时扩到 4·W，保证完整截获主槽（确定性规则，不做优化）
        if (hi - lo) < 2.0 * w:
            half_band = max(2.0 * w, 0.5 * (hi - lo))
            c0 = 0.5 * (lo + hi)
            band = (max(-hw, c0 - half_band), min(hw, c0 + half_band))
    else:
        band = (-min(3.0 * w, hw), min(3.0 * w, hw))
        run = None
    return Geometry(
        geometry_id=geometry_id, station_id=station_id, kind="section",
        role=role, row=int(row), col=int(col), x=cx, y=cy,
        half_width=hw, tangent_x=float(tx), tangent_y=float(ty),
        tangent_method="nearest_12.5m_centerline_D8_direction",
        band_lo=float(band[0]), band_hi=float(band[1]), width_m=w,
        corridor_run=run,
        evidence_coordinate=evidence_coordinate, evidence_section=evidence_section,
        coordinate_source=coordinate_source, note=note,
        extra=dict(nearest_12_5_row=near["cl_row"], nearest_12_5_col=near["cl_col"],
                   nearest_12_5_dist_m=near["dist_m"], tangent_mean_150m=None,
                   half_width_rule="clip(6*W, 300, 1200)"),
    )


def updown_cells(tf: TangentField, row12: int, col12: int, dist_m: float,
                 max_len_m: float | None = None) -> dict:
    """沿 D8 中心线上下游各走 dist_m，返回上游/下游的 50m 格与 12.5m 格。"""
    max_len_m = max(dist_m, max_len_m or dist_m)
    out = {}
    for key, downstream in (("downstream", True), ("upstream", False)):
        pts = tf.chain(row12, col12, step_m=50.0, max_len_m=max_len_m,
                       downstream=downstream)
        if len(pts) < 2:
            out[key] = None
            continue
        # 取累计里程最接近 dist_m 的点
        cum = np.asarray([p[4] for p in pts])
        j = int(np.argmin(np.abs(cum - dist_m)))
        p = pts[j]
        out[key] = dict(row12=int(p[0]), col12=int(p[1]), x=float(p[2]), y=float(p[3]),
                        cum_m=float(p[4]))
    return out


def geometry_key(station_id: str, name: str) -> str:
    return f"{station_id}_{name}"


# --------------------------------------------------------------------------
# 由配置生成全部几何
# --------------------------------------------------------------------------
def build_geometries(cfg: dict, grid: Grid, tf: TangentField,
                     corridor50: np.ndarray, width12: np.ndarray, width_tr,
                     probe_meta: dict | None = None,
                     updown_m: float = 1000.0) -> list[Geometry]:
    """返回所有几何（窗口/断面/站址）。

    cfg: hoo_candidates.yaml；probe_meta: stage_probes.json 的 stations 映射
    （提供官方 5×5 窗口中心格与站址原始格）。
    """
    geoms: list[Geometry] = []
    probe_meta = probe_meta or {}
    station_cells = {
        "80704000": dict(center=(746, 628), raw=(755, 628)),
        "80704100": dict(center=(707, 364), raw=(706, 363)),
    }
    for sid, c in station_cells.items():
        p = probe_meta.get(sid, {})
        center = tuple(p.get("center_cell", c["center"]))
        raw = tuple(p.get("raw_cell", c["raw"]))
        geoms.append(window_geometry(
            sid, int(center[0]), int(center[1]), grid,
            geometry_id=geometry_key(sid, "HOO_A_OFFICIAL_WINDOW"),
            role="baseline",
            evidence_coordinate=cfg["stations"][sid]["coordinate_evidence"],
            note="原 S11 探针 5×5 窗口（中心=最近中心线格），HOO-A 基准复现，不改写"))
        geoms.append(anchor_geometry(
            sid, grid.col_center_x(raw[1]), grid.row_center_y(raw[0]), grid,
            geometry_id=geometry_key(sid, "STATION_POINT"),
            evidence_coordinate=cfg["stations"][sid]["coordinate_evidence"],
            coordinate_source=cfg["stations"][sid]["coordinate_source"]))

    # 80703500：官方坐标窗口 + 旧 SHP 坐标窗口 + 站址
    for label, lon, lat, role in (
            ("HOO_A_OFFICIAL_WINDOW_CONFIG", 107.6, 22.08333, "baseline"),
            ("HOO_A_WINDOW_LEGACY_SHP", 107.6, 22.1, "coordinate_conflict")):
        from pyproj import Transformer
        x, y = Transformer.from_crs("EPSG:4326", "EPSG:32648", always_xy=True).transform(lon, lat)
        r, c = xy_to_cell(grid, x, y)
        geoms.append(window_geometry(
            "80703500", r, c, grid,
            geometry_id=geometry_key("80703500", label), role=role,
            evidence_coordinate="B (config/E2 与旧 shp 差 1845.9 m)",
            note="那堪坐标冲突候选，两套坐标并列，不修改正式配置",
            coordinate_source="config/sites.yaml" if "CONFIG" in label
            else "旧 shp 宁明县水位站点信息.shp"))

    # 断面（候选主流/测验断面）
    section_specs = [
        # station, name, center cell, role, source coord, note, updown?
        ("80704000", "WEST_LEG", (746, 628), "mainstream_candidate_west_leg",
         "P24-01: 西腿主槽 (upa 4280.5, W108m)", True,
         "站址 441 m 外；同一河曲西腿（现有探针所在）"),
        ("80704000", "EAST_LEG", (746, 680), "mainstream_candidate_east_leg",
         "P24-01: 东腿主槽带 (W142m)", True,
         "同一河曲东腿，D8 同链里程约 5 km；不是支汊"),
        ("80704100", "NEAREST_SECTION", (707, 364), "mainstream_candidate",
         "P24-01: 站址距河槽约 23 m，最近中心线 12.5 m", True,
         "县城站官方坐标为 A- 级；断面仍为 UNKNOWN"),
        ("80703500", "CONFIG_SECTION", (812, 1455), "mainstream_candidate_config",
         "config/E2 坐标最近中心线（188.8 m）", True,
         "那堪配置坐标对应的主流断面；坐标本身 B 级"),
    ]
    for sid, name, cell, role, src, updown, note in section_specs:
        g = resolve_section(
            sid, cell[0], cell[1], grid, tf, corridor50, width12, width_tr,
            geometry_id=geometry_key(sid, name), role=role,
            evidence_coordinate=cfg["stations"][sid]["coordinate_evidence"],
            evidence_section="UNKNOWN (实际测验断面未确认) / 主流识别 B-INFERRED",
            coordinate_source=cfg["stations"][sid]["coordinate_source"],
            note=note)
        geoms.append(g)
        if updown:
            ud = updown_cells(tf, g.extra["nearest_12_5_row"],
                              g.extra["nearest_12_5_col"], updown_m)
            for key, role2, nm in (("upstream", "upstream_candidate", f"{name}_UPSTREAM_1KM"),
                                   ("downstream", "downstream_candidate", f"{name}_DOWNSTREAM_1KM")):
                p = ud.get(key)
                if not p:
                    continue
                # 上下游点→50m 格
                r, c = xy_to_cell(grid, p["x"], p["y"])
                geoms.append(resolve_section(
                    sid, r, c, grid, tf, corridor50, width12, width_tr,
                    geometry_id=geometry_key(sid, nm), role=role2,
                    evidence_coordinate=cfg["stations"][sid]["coordinate_evidence"],
                    evidence_section="B-INFERRED (D8 上下游 1 km)",
                    coordinate_source=f"D8 chain {name}",
                    note=f"{name} 沿 D8 向下游/上游 {updown_m:.0f} m 候选点"))

    # 80703500 旧 SHP 坐标的最近中心线断面（坐标冲突，保留为候选；距离过远则标记不可用）
    from pyproj import Transformer
    x, y = Transformer.from_crs("EPSG:4326", "EPSG:32648", always_xy=True).transform(107.6, 22.1)
    near = tf.nearest(x, y)
    if near["dist_m"] <= 300.0:
        r, c = near["cl_row"] // 4, near["cl_col"] // 4
        geoms.append(resolve_section(
            "80703500", r, c, grid, tf, corridor50, width12, width_tr,
            geometry_id=geometry_key("80703500", "LEGACY_SHP_SECTION"),
            role="coordinate_conflict",
            evidence_coordinate="B (旧 shp 坐标)",
            evidence_section="UNKNOWN; 坐标冲突候选",
            coordinate_source="旧 shp 宁明县水位站点信息.shp",
            note="旧 SHP 坐标最近中心线断面；与 config 差 1845.9 m"))
    else:
        geoms.append(Geometry(
            geometry_id=geometry_key("80703500", "LEGACY_SHP_SECTION"),
            station_id="80703500", kind="section", role="coordinate_conflict",
            x=float(x), y=float(y), evidence_coordinate="B (旧 shp 坐标)",
            evidence_section="UNKNOWN", coordinate_source="旧 shp",
            note=("旧 SHP 坐标距最近中心线 %.1f m，>300 m，不能作为同一河道断面，"
                  "仅保留坐标候选记录" % near["dist_m"]),
            usable=False, exclusion_reason="legacy_coordinate_too_far_from_centerline"))
    return geoms


def geometry_rows(geoms: list[Geometry]) -> list[dict]:
    rows = []
    for g in geoms:
        rows.append(dict(
            geometry_id=g.geometry_id, station_id=g.station_id, kind=g.kind,
            role=g.role, row=g.row, col=g.col, center_x=g.x, center_y=g.y,
            half_width_m=g.half_width, tangent_x=g.tangent_x, tangent_y=g.tangent_y,
            tangent_method=g.tangent_method, band_lo_m=g.band_lo, band_hi_m=g.band_hi,
            width_m=g.width_m,
            corridor_run_start_m=(None if g.corridor_run is None
                                  else g.corridor_run.get("start_offset_m")),
            corridor_run_end_m=(None if g.corridor_run is None
                                else g.corridor_run.get("end_offset_m")),
            evidence_coordinate=g.evidence_coordinate,
            evidence_section=g.evidence_section,
            coordinate_source=g.coordinate_source, note=g.note,
            usable=g.usable, exclusion_reason=g.exclusion_reason,
            nearest_12_5_row=g.extra.get("nearest_12_5_row"),
            nearest_12_5_col=g.extra.get("nearest_12_5_col"),
            nearest_12_5_dist_m=g.extra.get("nearest_12_5_dist_m"),
        ))
    return rows


def candidate_register(geoms: list[Geometry]) -> list[dict]:
    """算子级候选表：窗口→HOO-A；断面→HOO-B/C/D（统计量不同，几何相同）。"""
    rows: list[dict] = []
    for g in geoms:
        if g.kind == "official_window":
            rows.append(dict(
                candidate_id=f"{g.geometry_id}__HOO-A", geometry_id=g.geometry_id,
                station_id=g.station_id, hoo_class="HOO-A",
                statistic="h_max_window5x5", role=g.role,
                uses_section_statistic=False,
                evidence_coordinate=g.evidence_coordinate,
                evidence_section=g.evidence_section,
                note=g.note + "；HOO-A 基准复现，不代表真实测验断面",
            ))
        elif g.kind == "section" and g.usable:
            for hoo in ("HOO-B", "HOO-C", "HOO-D"):
                stat, desc = SECTION_STATISTICS[hoo]
                rows.append(dict(
                    candidate_id=f"{g.geometry_id}__{hoo}", geometry_id=g.geometry_id,
                    station_id=g.station_id, hoo_class=hoo, statistic=stat,
                    role=g.role, uses_section_statistic=True,
                    evidence_coordinate=g.evidence_coordinate,
                    evidence_section=g.evidence_section,
                    note=desc + "；" + g.note,
                ))
        # station_anchor 不是候选观测算子，只登记几何
    return rows
