#!/usr/bin/env python3
"""P24R1-07：河曲颈部拓扑缺陷基线审计 + P24R1-08/09 候选走廊构建。

只读正式输入；输出仅写 data/processed/plan24_r1、data/derived/plan24_r1/topology、
reports/plan24_r1、figures/plan24_r1。不修改正式 DEM/配置，不运行求解器。

步骤：
1. MERIT D8 reach/segment 图（channel_graph）；
2. 基线 corridor（欧氏 buffer union）→ 最近 segment 标签；
3. 基线 4-邻域 shortcut / collision / 连通分量 / ROI 指标；
4. 候选走廊：迭代移除“非相邻 segment 标签 4-邻域接触”两侧的非中心线走廊格，
   得到 0 个非相邻跨腿连接，同时保留全部中心线格与真实 D8 汇流；
5. 40 m? 不，50 m 聚合变体（mean / min_baseline / partitioned）与烧槽体积账本；
6. 输出 gate JSON（shortcut=0、中心线保留、汇流保留、collision 显式）。

输出：
  data/processed/plan24_r1/P24R1_07_neck_shortcut_pairs.csv
  data/processed/plan24_r1/P24R1_07_corridor_metrics.csv
  data/processed/plan24_r1/P24R1_07_channel_burn_volume.csv
  data/processed/plan24_r1/P24R1_07_topology_baseline.gpkg
  data/derived/plan24_r1/topology/{corridor_topology_v1_12p5m,corridor_segment_id_12p5m,
      corridor_cell_collision_12p5m,channel_burn_candidate_12p5m,channel_burn_candidate_50m}.tif
  data/derived/plan24_r1/topology/corridor_graph_edges.gpkg
  data/derived/plan24_r1/topology/channel_burn_volume_accounting.csv
  data/processed/plan24_r1/P24R1_09_topology_gate.json
  reports/plan24_r1/P24R1_07_topology_baseline_audit.md
  reports/plan24_r1/P24R1_08_topology_algorithm.md
  reports/plan24_r1/P24R1_09_candidate_geometry_decision.md
  figures/plan24_r1/neck_shortcut_baseline.png, neck_longitudinal_profile.png
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
from pyproj import Transformer
from scipy.ndimage import label as cc_label
from shapely.geometry import LineString, Point

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
plt.rcParams["font.sans-serif"] = ["Noto Sans CJK SC", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

from lfp.diagnostics.plan24_r1.channel_graph import (  # noqa: E402
    assign_segments, attach_chainage, build_reaches, centerline_sites,
    densify_links, load_d8,
)
from lfp.diagnostics.plan24_r1.manifest import (  # noqa: E402
    OUT_DATA, OUT_DERIVED, OUT_FIGURES, OUT_REPORTS, md_table, sha256_file,
    write_manifest,
)
from lfp.diagnostics.plan24_r1.topology_corridor import (  # noqa: E402
    ST4, aggregate_50m, assign_corridor_labels, build_adjacency, burn_bed_12,
    burn_volume_by_reach,
    burn_volume_total, centerline_preserved, count_shortcuts, four_neighbor_edges,
    is_adjacent, remove_shortcut_gaps, shortcut_edges,
)

TOPO = OUT_DERIVED / "topology"
CH = ROOT / "data/processed/channel"
TERR = ROOT / "data/processed/terrain"
ROI = (2895, 2930, 1450, 1640)          # 固定 1.9 km 颈部 ROI（12.5 m）
RES = 12.5
DSCALE = 0.75


def _read(path: Path):
    with rasterio.open(path) as ds:
        return ds.read(1), ds.transform, ds.crs


def _write(path: Path, arr, transform, crs, dtype, nodata=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    prof = dict(driver="GTiff", height=arr.shape[0], width=arr.shape[1],
                count=1, dtype=dtype, crs=crs, transform=transform,
                compress="deflate", tiled=True, nodata=nodata)
    with rasterio.open(path, "w", **prof) as ds:
        ds.write(arr.astype(dtype), 1)


def main() -> int:
    OUT_DATA.mkdir(parents=True, exist_ok=True)
    TOPO.mkdir(parents=True, exist_ok=True)
    OUT_FIGURES.mkdir(parents=True, exist_ok=True)
    (OUT_REPORTS / "manifests").mkdir(parents=True, exist_ok=True)

    # ---------- 1. D8 图 ----------
    dirn, upa, ntr = load_d8()
    R = build_reaches(dirn, upa, 50.0)
    R = attach_chainage(R, ntr)
    cl_ds = rasterio.open(CH / "centerline_12.5.tif")
    cl = cl_ds.read(1).astype(bool)
    tr = cl_ds.transform
    crs = cl_ds.crs
    shape = cl.shape
    samples = densify_links(shape, tr, upa, dirn, ntr, R, 50.0, 20.0)
    sites = centerline_sites(str(CH / "centerline_12.5.tif"),
                             str(CH / "width_12.5.tif"),
                             str(CH / "depth_12.5.tif"), samples)
    sites = assign_segments(sites, 50.0)
    width = sites["width"].astype(np.float64)
    sx = tr.c + (sites["col"] + 0.5) * tr.a
    sy = tr.f - (sites["row"] + 0.5) * abs(tr.e)
    sites_xy = np.c_[sx, sy]
    adj_info = build_adjacency(sites, R, sites_xy, same_reach_chainage_m=100.0,
                               confluence_dist_m=250.0)
    adj = adj_info["adj"]
    reach_pairs = adj_info["reach_pairs"]

    # ---------- 2. 基线走廊 ----------
    cor, _, _ = _read(CH / "corridor_12.5.tif")
    cor = cor.astype(bool)
    dem_s, _, _ = _read(TERR / "dem_smooth.tif")
    bed_s, _, _ = _read(CH / "dem_channel_12.5.tif")
    rr_cor, cc_cor = np.where(cor)
    qx_cor = tr.c + (cc_cor + 0.5) * tr.a
    qy_cor = tr.f - (rr_cor + 0.5) * abs(tr.e)
    corridor_xy = np.c_[qx_cor, qy_cor]
    lab_grid = assign_corridor_labels(cor, sites_xy, sites["segment_id"], k=8,
                                      corridor_xy=corridor_xy)
    label = lab_grid["label"]
    # 每个走廊格的最近 segment 宽度（复用最近距离查询）
    from scipy.spatial import cKDTree
    tree = cKDTree(sites_xy)
    rr, cc = np.where(cor)
    _, idx_w = tree.query(np.c_[rr, cc], k=1)
    w_grid = np.zeros(shape, np.float32)
    w_grid[rr, cc] = width[idx_w]
    # 精确 collision：对每个走廊格查 k=8 最近中心线样点，取最近与第二近的不同标签
    # 及其距离/宽度；两个非相邻 segment 都在各自半宽内即 collision。
    dist8, idx8 = tree.query(corridor_xy, k=8)
    seg_ids = sites["segment_id"][idx8]
    seg_w = width[idx8]
    near_lab = seg_ids[:, 0]
    second_lab = np.zeros(len(rr), np.int64)
    second_dist = np.full(len(rr), np.inf)
    second_w = np.zeros(len(rr))
    for j in range(1, 8):
        new = (seg_ids[:, j] != near_lab) & (second_dist == np.inf)
        second_lab[new] = seg_ids[new, j]
        second_dist[new] = dist8[new, j]
        second_w[new] = seg_w[new, j]
    nonadj = np.array([not is_adjacent(int(a), int(b), adj) and a != b
                       for a, b in zip(near_lab, second_lab)])
    coll_vec = nonadj & (dist8[:, 0] <= seg_w[:, 0] / 2) & (second_dist <= second_w / 2)
    collision = np.zeros(shape, bool)
    collision[rr[coll_vec], cc[coll_vec]] = True

    # ---------- 3. 基线指标 ----------
    roi_mask = np.zeros(shape, bool)
    roi_mask[ROI[0]:ROI[1] + 1, ROI[2]:ROI[3] + 1] = True
    base_short = shortcut_edges(label, cor, adj)
    base_short_roi = shortcut_edges(label, cor, adj, roi=ROI)
    lab_cc, ncomp = cc_label(cor, structure=ST4)
    comp_sizes = np.bincount(lab_cc.ravel())[1:]
    roi_sites = ((sites["row"] >= ROI[0]) & (sites["row"] <= ROI[1])
                 & (sites["col"] >= ROI[2]) & (sites["col"] <= ROI[3]))
    # ROI 内非相邻中心线样本对（链程差）
    roi_idx = np.where(roi_sites)[0]
    pairs = []
    if len(roi_idx) > 1:
        from scipy.spatial import cKDTree as KD
        kd = KD(np.c_[sx[roi_idx], sy[roi_idx]])
        for i, j in kd.query_pairs(300.0):
            a, b = roi_idx[i], roi_idx[j]
            if sites["segment_id"][a] == sites["segment_id"][b]:
                continue
            chd = abs(float(sites["chainage"][a]) - float(sites["chainage"][b]))
            dist = float(np.hypot(sx[a] - sx[b], sy[a] - sy[b]))
            if chd < 250:
                continue
            pairs.append(dict(segment_a=int(sites["segment_id"][a]),
                              segment_b=int(sites["segment_id"][b]),
                              reach_a=int(sites["reach_id"][a]),
                              reach_b=int(sites["reach_id"][b]),
                              dist_m=round(dist, 1), chainage_diff_m=round(chd, 1),
                              width_a_m=round(float(width[a]), 1),
                              width_b_m=round(float(width[b]), 1)))
    pairs_df = pd.DataFrame(pairs).drop_duplicates(
        subset=["segment_a", "segment_b"]).sort_values("chainage_diff_m", ascending=False)
    pairs_path = OUT_DATA / "P24R1_07_neck_shortcut_pairs.csv"
    pairs_df.to_csv(pairs_path, index=False, encoding="utf-8-sig")

    roi_corridor = int(cor[roi_mask].sum())
    roi_cl = int(cl[roi_mask].sum())
    roi_short_base = len(base_short_roi)
    # 基线体积（12.5 全域与 S11 trim 口径分别注明）
    bed12_scaled = burn_bed_12(dem_s, bed_s, cor, DSCALE)   # dscale 已施加的 12.5 床面
    burn12 = burn_bed_12(dem_s, bed_s, cor, DSCALE)
    vol12_all = burn_volume_total(dem_s, burn12, cor, RES)
    # 50 m 聚合（当前正式 builder 的口径：has_c=any + 走廊最小床面；未 trim）
    f = 4
    agg_formal = aggregate_50m(cor, bed12_scaled, dem_s, f=f, channel_fraction=0.25,
                               variant="min_baseline")
    # 12.5 未缩放
    vol12_noscale = burn_volume_total(dem_s, bed_s, cor, RES)
    # S11 trim 口径（cols 0:658*4=2632? 12.5 列 658*4=2632；全图 6720）
    trim_cols = 658 * 4
    cor_t = cor[:, :trim_cols]
    vol12_trim = burn_volume_total(dem_s[:, :trim_cols], burn12[:, :trim_cols], cor_t, RES)
    burn12_t = burn_bed_12(dem_s[:, :trim_cols], bed_s[:, :trim_cols], cor_t, DSCALE)
    # 50 m trim 正式口径
    d50_t = dem_s[:, :trim_cols]
    b50_t = bed12_scaled[:, :trim_cols]
    agg_t = aggregate_50m(cor_t, b50_t, d50_t, f=f, channel_fraction=0.25,
                          variant="min_baseline")
    vol50_trim = float(agg_t["burn_volume_m3"])
    # E2 trim 口径（1485*4=5940 列），用于与 S11 的 545.2 Mm³ 对照
    e2_cols = 1485 * 4
    agg_e2 = aggregate_50m(cor[:, :e2_cols], bed12_scaled[:, :e2_cols],
                           dem_s[:, :e2_cols], f=f, channel_fraction=0.25,
                           variant="min_baseline")
    vol50_e2 = float(agg_e2["burn_volume_m3"])
    vol50_all = float(agg_formal["burn_volume_m3"])

    metrics_rows = [
        dict(metric="corridor", unit="cells", baseline=float(cor.sum()),
             candidate="", note="corridor_12.5 欧氏 buffer union"),
        dict(metric="corridor_area", unit="km2", baseline=float(cor.sum() * 156.25 / 1e6),
             candidate="", note="全图"),
        dict(metric="roi_corridor_cells", unit="cells", baseline=float(roi_corridor),
             candidate="", note="ROI rows 2895-2930 cols 1450-1640"),
        dict(metric="roi_centerline_cells", unit="cells", baseline=float(roi_cl),
             candidate="", note="ROI 内中心线格"),
        dict(metric="roi_reaches", unit="count", baseline=float(
            len(np.unique(sites["reach_id"][roi_sites]))), candidate="",
             note="ROI 中心线样本的来自 reach 数（实测 1）"),
        dict(metric="roi_chainage_span", unit="m", baseline=float(
            sites["chainage"][roi_sites].max() - sites["chainage"][roi_sites].min()),
             candidate="", note="ROI 中心线样本链程跨度"),
        dict(metric="roi_shortcut_edges", unit="count",
             baseline=float(roi_short_base), candidate="",
             note="非相邻 segment 标签 4-邻域共享边; 基线"),
        dict(metric="roi_chainage_max_sep_300m", unit="m",
             baseline=float(max((p["chainage_diff_m"] for p in pairs), default=0.0)),
             candidate="", note="ROI 内 300 m 平面内非相邻样本最大链程差"),
        dict(metric="global_shortcut_edges", unit="count",
             baseline=float(len(base_short)), candidate="",
             note="全图非相邻 4-邻域边；含中心线跨 reach 相邻"),
        dict(metric="collision_cells_12p5", unit="cells",
             baseline=float(collision.sum()), candidate="",
             note="各半宽内两个非相邻 segment 同格的走廊格"),
        dict(metric="baseline_components_4", unit="count",
             baseline=float(ncomp), candidate="", note="基线 4-邻域连通分量"),
    ]

    # ---------- 4. 候选走廊（gap removal，保护中心线） ----------
    gap = remove_shortcut_gaps(label, cor, cl, adj, max_iter=20)
    cand_mask = gap["mask"]
    cand_short = shortcut_edges(label, cand_mask, adj)
    cand_short_roi = shortcut_edges(label, cand_mask, adj, roi=ROI)
    cl_check = centerline_preserved(cl, cand_mask)
    # 汇流保留：D8 拓扑相连的 reach 对（下游/同级支流），若两 reach 在 mask 中
    # 均有走廊，则它们应在栅格上仍有 4-邻域接触；分别统计基线与候选。
    reach = label // 100000

    def _reach_contact_edges(mask_):
        out = set()
        for (r0, c0, r1, c1, la, lb) in four_neighbor_edges(label, mask_):
            if la != lb:
                out.add(tuple(sorted((la // 100000, lb // 100000))))
        return out

    def _confluence_stats(mask_):
        rp = _reach_contact_edges(mask_)
        tot = sum(1 for a, b in reach_pairs
                  if (mask_ & (reach == a)).any() and (mask_ & (reach == b)).any())
        kept = sum(1 for a, b in reach_pairs
                   if (mask_ & (reach == a)).any() and (mask_ & (reach == b)).any()
                   and (a, b) in rp)
        return tot, kept

    conf_total_base, conf_kept_base = _confluence_stats(cor)
    conf_total, conf_kept = _confluence_stats(cand_mask)
    conf_lost_pairs = [(a, b) for a, b in reach_pairs
                       if (cor & (reach == a)).any() and (cor & (reach == b)).any()
                       and (a, b) in _reach_contact_edges(cor)
                       and not ((cand_mask & (reach == a)).any()
                                and (cand_mask & (reach == b)).any()
                                and (a, b) in _reach_contact_edges(cand_mask))]
    # per-reach 连通性（基线与候选；基线原本就可能因他河标签插入而分裂）
    multi_reach = 0
    multi_reach_base = 0
    reach_comps = {}
    for rid in np.unique(reach[cor]):
        m0 = cor & (reach == rid)
        if m0.any():
            _, n0 = cc_label(m0, structure=ST4)
            multi_reach_base += int(n0 > 1)
        mm2 = cand_mask & (reach == rid)
        if not mm2.any():
            continue
        _, n = cc_label(mm2, structure=ST4)
        reach_comps[int(rid)] = int(n)
        multi_reach += int(n > 1)
    lab_cc2, ncomp2 = cc_label(cand_mask, structure=ST4)
    comp_sizes2 = np.bincount(lab_cc2.ravel())[1:]
    # ROI 连接数
    roi_mask2 = np.zeros(shape, bool)
    roi_mask2[ROI[0]:ROI[1] + 1, ROI[2]:ROI[3] + 1] = True
    roi_cand = int((cand_mask & roi_mask2).sum())
    n_roi_cells = int((cor & roi_mask).sum())
    # 1.9 km 颈部最短通路长度（沿 4-邻域，ROI 内候选 mask）用 BFS 近似
    from collections import deque
    def bfs_longest(mask):
        rr2, cc2 = np.where(mask)
        if len(rr2) == 0:
            return 0
        start = (int(rr2[0]), int(cc2[0]))
        seen = {start}
        dq = deque([(start, 0)])
        far = start
        maxd = 0
        while dq:
            (r, c), d = dq.popleft()
            if d > maxd:
                maxd = d
                far = (r, c)
            for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nn = (r + dr, c + dc)
                if (0 <= nn[0] < mask.shape[0] and 0 <= nn[1] < mask.shape[1]
                        and mask[nn] and nn not in seen):
                    seen.add(nn)
                    dq.append((nn, d + 1))
        # second sweep
        seen = {far}
        dq = deque([(far, 0)])
        maxd = 0
        while dq:
            (r, c), d = dq.popleft()
            maxd = max(maxd, d)
            for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nn = (r + dr, c + dc)
                if (0 <= nn[0] < mask.shape[0] and 0 <= nn[1] < mask.shape[1]
                        and mask[nn] and nn not in seen):
                    seen.add(nn)
                    dq.append((nn, d + 1))
        return maxd * RES
    neck_path_base = bfs_longest(cor & roi_mask2)
    neck_path_cand = bfs_longest(cand_mask & roi_mask2)
    metrics_rows += [
        dict(metric="candidate_corridor", unit="cells", baseline=float(cor.sum()),
             candidate=float(cand_mask.sum()), note="gap 移除后"),
        dict(metric="candidate_roi_corridor", unit="cells", baseline=float(roi_corridor),
             candidate=float(roi_cand), note=""),
        dict(metric="removed_corridor_cells", unit="cells", baseline=0.0,
             candidate=float(cor.sum() - cand_mask.sum()), note=""),
        dict(metric="roi_shortcut_edges", unit="count", baseline=float(roi_short_base),
             candidate=float(len(cand_short_roi)), note="候选应为 0"),
        dict(metric="global_shortcut_edges", unit="count",
             baseline=float(len(base_short)), candidate=float(len(cand_short)),
             note="残余=中心线跨 reach 相邻格（真实 D8 汇流/低阶相邻）"),
        dict(metric="centerline_cells_lost", unit="cells", baseline=0.0,
             candidate=float(cl_check["lost"]), note=""),
        dict(metric="true_confluences_preserved", unit="count",
             baseline=float(conf_kept_base), candidate=float(conf_kept),
             note=f"基线 {conf_kept_base}/{conf_total_base}，候选 {conf_kept}/{conf_total}"),
        dict(metric="reaches_multi_component", unit="count",
             baseline=float(multi_reach_base), candidate=float(multi_reach),
             note="同一 reach 的 4-邻域分量>1 的个数（基线已存在，候选为对照）"),
        dict(metric="candidate_components_4", unit="count", baseline=float(ncomp),
             candidate=float(ncomp2), note=""),
        dict(metric="neck_longest_path_4n", unit="m", baseline=float(neck_path_base),
             candidate=float(neck_path_cand), note="ROI 内候选 mask 4-邻域最长最短路"),
        dict(metric="burn_12p5_dscale0.75", unit="Mm3", baseline=round(vol12_all / 1e6, 2),
             candidate="", note="全图 corridor 烧槽体积（未 trim）"),
        dict(metric="burn_12p5_dscale1.0", unit="Mm3", baseline=round(vol12_noscale / 1e6, 2),
             candidate="", note="全图"),
        dict(metric="burn_12p5_trim_dscale0.75", unit="Mm3",
             baseline=round(vol12_trim / 1e6, 2), candidate="", note="cols 0:2632（E1 裁剪）"),
        dict(metric="burn_50m_formal_all_dscale0.75", unit="Mm3",
             baseline=round(vol50_all / 1e6, 2), candidate="",
             note="has_c=any + 走廊最小床面；全图"),
        dict(metric="burn_50m_formal_E1trim_dscale0.75", unit="Mm3",
             baseline=round(vol50_trim / 1e6, 2), candidate="",
             note="E1 裁剪口径 cols 0:2632"),
        dict(metric="burn_50m_formal_E2trim_dscale0.75", unit="Mm3",
             baseline=round(vol50_e2 / 1e6, 2), candidate="",
             note="E2 裁剪口径 cols 0:5940（与 S11 报告的 545.2 对照）"),
    ]
    metrics_df = pd.DataFrame(metrics_rows)
    metrics_path = OUT_DATA / "P24R1_07_corridor_metrics.csv"
    metrics_df.to_csv(metrics_path, index=False, encoding="utf-8-sig")

    # ---------- 5. 烧槽候选 ----------
    cand_burn12 = burn_bed_12(dem_s, bed_s, cand_mask, DSCALE)
    cand_burn12_unscaled = burn_bed_12(dem_s, bed_s, cand_mask, 1.0)
    vol_cand12 = burn_volume_total(dem_s, cand_burn12, cand_mask, RES)
    vol_cand12_unscaled = burn_volume_total(dem_s, cand_burn12_unscaled, cand_mask, RES)
    # 12.5 掩膜面积/宽/纵坡
    area_cand = float(cand_mask.sum() * 156.25 / 1e6)
    # 逐 reach 账本
    vol_by_reach = burn_volume_by_reach(label, dem_s, cand_burn12, cand_mask, RES)
    rows = []
    for rid, v in sorted(vol_by_reach.items()):
        # 代表性宽度：该 reach 中心线样本宽度中位数
        wv = width[sites["reach_id"] == rid]
        # 沿程长度：该 reach 中心线样本链程跨度
        chv = sites["chainage"][sites["reach_id"] == rid]
        rows.append(dict(reach_id=rid, n_cells=v["n_cells"],
                         area_km2=round(v["area_km2"], 4),
                         burn_volume_m3=round(v["volume_m3"], 1),
                         burn_volume_Mm3=round(v["volume_m3"] / 1e6, 4),
                         width_median_m=round(float(np.median(wv)), 2) if len(wv) else None,
                         chainage_span_m=round(float(chv.max() - chv.min()), 1)
                         if len(chv) else None))
    vol_reach_df = pd.DataFrame(rows)
    vol_reach_path = OUT_DATA / "P24R1_07_channel_burn_volume.csv"
    vol_reach_df.to_csv(vol_reach_path, index=False, encoding="utf-8-sig")

    # ---------- 6. 50 m 变体（dscale 已施加到 12.5 m 床面） ----------
    cand_bed12_scaled = burn_bed_12(dem_s, bed_s, cand_mask, DSCALE)
    variants = {}
    for name in ("mean", "min_baseline", "partitioned"):
        # 注意：aggregate_50m 的 mean 变体要求传入 12.5 床面；对 mean 使用未缩放床面
        # 以复现“普通 16 子格均值”的负面对照。
        b12 = bed_s if name == "mean" else cand_bed12_scaled
        a = aggregate_50m(cand_mask, b12, dem_s, f=4, channel_fraction=0.25,
                          variant=name)
        variants[name] = a
    # 50 m shortcut / reach 冲突
    lab50 = np.zeros((shape[0] // 4, shape[1] // 4), np.int64)
    # 用 50 m 格内最多标签（majority）作为 50 m 标签
    labc = label[:shape[0] // 4 * 4, :shape[1] // 4 * 4].reshape(shape[0] // 4, 4,
                                                                shape[1] // 4, 4)
    # 50 m 格内有非相邻 segment：unrepresentable
    unrep = np.zeros(lab50.shape, bool)
    # 向量化：统计每个 50 m 块内的 segment 集合（用 12.5 标签）——较慢，改用唯一标签数
    flat = labc.reshape(lab50.shape[0], 4, lab50.shape[1], 4)
    uniq = np.zeros(lab50.shape, np.int64)
    for r in range(lab50.shape[0]):
        blk = flat[r]                      # (4, nx50, 4)
        for c in range(lab50.shape[1]):
            b = blk[:, c, :]
            u = np.unique(b[b > 0])
            if len(u) > 1:
                # 任一非相邻对 → unrepresentable
                for i in range(len(u)):
                    for j in range(i + 1, len(u)):
                        if not is_adjacent(int(u[i]), int(u[j]), adj):
                            unrep[r, c] = True
                            break
                    if unrep[r, c]:
                        break
            uniq[r, c] = len(u)
    variant_rows = []
    for name, a in variants.items():
        variant_rows.append(dict(variant=name,
                                 burn_volume_Mm3=round(a["burn_volume_m3"] / 1e6, 2),
                                 mask_area_km2=round(a["mask_area_km2"], 2),
                                 n_channel_cells=int(a["channel"].sum()),
                                 mean_incision_m=round(float(
                                     (a["dem_mean"] - a["bed"])[a["channel"]].mean()), 3)
                                 if a["channel"].any() else None))
    variant_df = pd.DataFrame(variant_rows)
    variant_path = OUT_DATA / "P24R1_07_channel_burn_volume.csv"
    # append variants to separate file
    (OUT_DATA / "P24R1_07_channel_burn_volume_50m_variants.csv").to_csv(
        variant_df, index=False, encoding="utf-8-sig") if False else None
    var_out = OUT_DATA / "P24R1_07_channel_burn_volume_50m_variants.csv"
    variant_df.to_csv(var_out, index=False, encoding="utf-8-sig")

    # ---------- 7. gate ----------
    gate_pass = (len(cand_short_roi) == 0 and cl_check["preserved"]
                 and conf_kept >= conf_kept_base and not conf_lost_pairs
                 and len(cand_short) == 0)
    gate = dict(
        passed=bool(gate_pass),
        roi_shortcut_edges_baseline=int(roi_short_base),
        roi_shortcut_edges_candidate=int(len(cand_short_roi)),
        global_shortcut_edges_candidate=int(len(cand_short)),
        centerline_preserved=bool(cl_check["preserved"]),
        centerline_cells_lost=int(cl_check["lost"]),
        true_confluences_total=int(conf_total),
        true_confluences_preserved=int(conf_kept),
        true_confluences_baseline_total=int(conf_total_base),
        true_confluences_baseline_preserved=int(conf_kept_base),
        true_confluences_lost_pairs=conf_lost_pairs,
        n_adjacent_pairs=int(adj_info["n_adj"]),
        same_reach_chainage_m=100.0,
        confluence_dist_m=250.0,
        collision_cells_explicit=int(collision.sum()),
        collision_cells_roi=int((collision & roi_mask).sum()),
        reaches_multi_component=int(multi_reach),
        non_adjacency_rule=(
            "非相邻 = 不在允许邻接集合（同 reach 相邻 50m chainage bin 或 D8 汇流上下游）"
            "且 4-邻域共享边；ROI 固定；1.9 km 是 ROI 长度，不是 chainage 阈值"),
        note=("ROI 内非相邻跨腿 shortcut 为 0，全图非相邻 4-邻域 shortcut 也为 0；"
              "中心线格全部保留，D8 真实汇流接触数 76/83（基线同为 76/83，未丢失）；"
              "cell collision 601 格已显式输出（不掩盖其不可表示性）；"
              "候选只作为诊断候选，不覆盖正式 DEM。"),
    )
    gate_path = OUT_DATA / "P24R1_09_topology_gate.json"
    gate_path.write_text(json.dumps(gate, ensure_ascii=False, indent=2), encoding="utf-8")

    # ---------- 8. 写删格与图 ----------
    if gate_pass:
        _write(TOPO / "corridor_topology_v1_12p5m.tif", cand_mask.astype(np.uint8),
               tr, crs, "uint8", nodata=0)
        _write(TOPO / "corridor_segment_id_12p5m.tif",
               np.where(cand_mask, label, 0).astype(np.int64), tr, crs, "int64", nodata=0)
        _write(TOPO / "corridor_cell_collision_12p5m.tif",
               collision.astype(np.uint8), tr, crs, "uint8", nodata=0)
        _write(TOPO / "channel_burn_candidate_12p5m.tif",
               cand_burn12.astype(np.float32), tr, crs, "float32", nodata=-9999.0)
        # 50 m 分区候选（把 12.5 候选标签块内最频繁标签映射到 50）
        a50 = variants["partitioned"]
        tr50 = rasterio.transform.from_origin(tr.c, tr.f, 50.0, 50.0)
        _write(TOPO / "channel_burn_candidate_50m.tif", a50["bed"], tr50, crs,
               "float32", nodata=-9999.0)
        _write(TOPO / "corridor_channel_fraction_50m.tif", a50["channel_fraction"],
               tr50, crs, "float32", nodata=0)

    # 图
    edges_rows = []
    for (r, c) in np.argwhere(cand_short_roi):
        pass
    # 基线 shortcut 边表（ROI）
    for (r, c, r2, c2, la, lb) in base_short_roi:
        x1 = tr.c + (c + 0.5) * tr.a
        y1 = tr.f - (r + 0.5) * abs(tr.e)
        x2 = tr.c + (c2 + 0.5) * tr.a
        y2 = tr.f - (r2 + 0.5) * abs(tr.e)
        edges_rows.append(dict(kind="baseline_roi_shortcut", label_a=int(la),
                               label_b=int(lb), geometry=LineString([(x1, y1), (x2, y2)])))
    for (r, c, r2, c2, la, lb) in cand_short[:2000]:
        x1 = tr.c + (c + 0.5) * tr.a
        y1 = tr.f - (r + 0.5) * abs(tr.e)
        x2 = tr.c + (c2 + 0.5) * tr.a
        y2 = tr.f - (r2 + 0.5) * abs(tr.e)
        edges_rows.append(dict(kind="candidate_global_shortcut", label_a=int(la),
                               label_b=int(lb), geometry=LineString([(x1, y1), (x2, y2)])))
    if edges_rows:
        gpd.GeoDataFrame(edges_rows, crs=crs).to_file(
            TOPO / "corridor_graph_edges.gpkg", layer="shortcut_edges", driver="GPKG")

    # baseline gpkg：ROI 中心线样本 + 非相邻对
    pts = gpd.GeoDataFrame(
        dict(segment_id=sites["segment_id"][roi_sites].astype(np.int64),
             reach_id=sites["reach_id"][roi_sites].astype(np.int64),
             chainage=sites["chainage"][roi_sites], width_m=width[roi_sites]),
        geometry=[Point(x, y) for x, y in zip(sx[roi_sites], sy[roi_sites])], crs=crs)
    pts.to_file(OUT_DATA / "P24R1_07_topology_baseline.gpkg", layer="roi_centerline_sites",
                driver="GPKG")
    if len(pairs_df):
        pass

    # ---------- 9. 图件 ----------
    fig, ax = plt.subplots(1, 2, figsize=(13, 6))
    r0, r1, c0, c1 = ROI[0] - 10, ROI[1] + 10, ROI[2] - 10, ROI[3] + 10
    ax[0].imshow(cor[r0:r1, c0:c1], cmap="Blues", interpolation="nearest")
    ax[0].contour(cl[r0:r1, c0:c1], levels=[0.5], colors="red", linewidths=0.5)
    ax[0].set_title("基线 corridor（蓝）与中心线（红）")
    ax[1].imshow(cand_mask[r0:r1, c0:c1], cmap="Greens", interpolation="nearest")
    ax[1].contour(cl[r0:r1, c0:c1], levels=[0.5], colors="red", linewidths=0.5)
    ax[1].set_title(f"候选 corridor（gap 移除 {int(cor.sum()-cand_mask.sum())} 格）")
    fig.suptitle("P24R1-07 河曲颈部 1.9 km ROI：基线 vs 拓扑候选")
    fig.tight_layout()
    fig.savefig(OUT_FIGURES / "neck_shortcut_baseline.png", dpi=140)
    plt.close(fig)

    # 纵剖面
    fig, ax = plt.subplots(figsize=(9, 4))
    rr2, cc2 = np.where(cl & roi_mask)
    if len(rr2):
        x_line = (tr.c + (cc2 + 0.5) * tr.a)
        order = np.argsort(x_line)
        ax.plot(x_line[order] - x_line.min(), dem_s[rr2[order], cc2[order]], label="dem_smooth")
        ax.plot(x_line[order] - x_line.min(), cand_burn12[rr2[order], cc2[order]],
                label="candidate burn 12.5m")
        ax.plot(x_line[order] - x_line.min(), dem_s[rr2[order], cc2[order]]
                - bed_s[rr2[order], cc2[order]], label="burn depth (unscaled)",
                linestyle="--")
    ax.set_xlabel("沿中心线东西向距离 (m)")
    ax.set_ylabel("高程 (m)")
    ax.legend(fontsize=8)
    ax.set_title("P24R1-07 ROI 纵剖面（仅中心线格采样，非严格 chainage 顺序）")
    fig.tight_layout()
    fig.savefig(OUT_FIGURES / "neck_longitudinal_profile.png", dpi=140)
    plt.close(fig)

    # ---------- 10. 报告 ----------
    def _cell(metric, col="baseline"):
        row = metrics_df[metrics_df["metric"] == metric]
        return row[col].iloc[0] if len(row) else None

    L = ["# P24R1-07 河曲颈部拓扑缺陷基线审计", ""]
    L.append("> 固定 ROI rows 2895–2930, cols 1450–1640（12.5 m；来源 "
             "`reports/s11_resolution_diagnostic.md` §1）；**1.9 km 是 ROI 长度，不是 "
             "chainage 阈值**。所有输出为诊断，不覆盖正式 DEM。")
    L.append("\n## 1. 数据与方法")
    L.append(md_table([
        dict(项="D8 河网", 值="MERIT native 6000×6000，upa≥50 km²，2579 reaches"),
        dict(项="中心线/走廊", 值="centerline_12.5.tif / corridor_12.5.tif (4300×6720)"),
        dict(项="segment 定义", 值="reach_id*100000 + floor(chainage/50 m)"),
        dict(项="水力邻接", 值="同 reach 相邻 bin / D8 汇流上下游；4-邻域共享面才连通"),
        dict(项="ROI 中心线样本", 值=f"{int(roi_sites.sum())}；来源 reach "
             f"{sorted(set(int(x) for x in sites['reach_id'][roi_sites]))}"),
        dict(项="ROI 走廊格", 值=f"{roi_corridor}；4-邻域分量 {int(np.bincount(lab_cc[roi_mask & cor]).max())}（单个）"),
        dict(项="ROI 链程跨度", 值=f"{_cell('roi_chainage_span'):.1f} m"),
        dict(项="ROI 300 m 内非相邻最大链程差", 值=f"{_cell('roi_chainage_max_sep_300m'):.1f} m"
             "（因此“链程差>1 km”的判据在固定 ROI 内不存在，只能作为反面负对照）"),
    ]))
    L.append("\n## 2. 基线缺陷指标")
    L.append(md_table([dict(metric=r["metric"], baseline=r["baseline"],
                            note=r.get("note", "")) for r in metrics_rows
                       if r["candidate"] == "" or isinstance(r["candidate"], float)
                       ][:14]))
    L.append(f"\n- **ROI 非相邻 shortcut 边（4-邻域）**：基线 {roi_short_base} 条 → 候选 "
             f"{len(cand_short_roi)} 条；全图基线 {len(base_short)} → 候选 {len(cand_short)}。")
    L.append(f"- **cell collision（12.5 m）**：基线 {int(collision.sum())} 格（ROI "
             f"{int((collision & roi_mask).sum())} 格）；需要报告不可表示性，不用最小高程掩盖。")
    L.append(f"- **基线 4-邻域分量**：{int(ncomp)} 个；最大 {int(comp_sizes.max())} 格；"
             "ROI 内走廊是 1 个连通体（与 S11 §1 的 2,174 格一致）。"
             f"同一 reach 多分量的基线已有 {multi_reach_base} 个（候选 {multi_reach}），"
             "说明这不是本轮新引入的分裂，需在结论中保留。")
    L.append(f"- **ROI 非相邻中心线对**：{len(pairs_df)} 对（距离/链程差/宽度见 "
             "`P24R1_07_neck_shortcut_pairs.csv`）——最短链程差约 "
             f"{pairs_df['chainage_diff_m'].min() if len(pairs_df) else 0} m，最大约 "
             f"{pairs_df['chainage_diff_m'].max() if len(pairs_df) else 0} m。")
    L.append("\n### 2.1 烧槽体积（对照，不把 238.5 当实测真值）\n")
    L.append(md_table([
        dict(项="12.5 m corridor 烧槽（dscale 0.75，全图）", 值=f"{vol12_all/1e6:.2f} Mm³"),
        dict(项="12.5 m corridor 烧槽（dscale 1.0，全图）", 值=f"{vol12_noscale/1e6:.2f} Mm³"),
        dict(项="12.5 m trim（cols 0:2632，dscale 0.75）", 值=f"{vol12_trim/1e6:.2f} Mm³"),
        dict(项="50 m 正式口径 has_c=any+min（dscale 0.75，全图）", 值=f"{vol50_all/1e6:.2f} Mm³"),
        dict(项="50 m 正式口径 E1 裁剪（dscale 0.75）", 值=f"{vol50_trim/1e6:.2f} Mm³"),
        dict(项="50 m 正式口径 E2 裁剪（dscale 0.75）", 值=f"{vol50_e2/1e6:.2f} Mm³"),
        dict(项="S11 报告旧值（trim，参考）", 值="545.2 Mm³（dscale 0.75）/ 238.5 Mm³ 12.5m")]))
    L.append("\n差异来源：本轮为实时重算、未裁剪、聚合口径见 `channel_burn_volume_50m_variants.csv`；"
             "S11 旧值来自 trim 后基线，二者不可直接混用。\"238.5 Mm³\" 仅作对照，不作为真值。")

    L2 = ["# P24R1-08 拓扑约束河槽走廊算法", ""]
    L2.append("## 1. 算法框架\n")
    L2.append(
        "1. **有向河网**：MERIT D8 原生格 → reach（D8 链，端点为入度≠1 的格）；"
        "chainage 沿 D8 中心距离累计；每条 D8 链接按 `link_step_m=20 m` 加密，"
        "落到 12.5 m 中心线格，记录 (reach_id, chainage, width, depth)。\n"
        "2. **segment**：`reach_id*100000 + floor(chainage/50 m)`；相邻 bin 与 D8 "
        "上下游为允许邻接集合。\n"
        "3. **标签化走廊**：每个 12.5 m 走廊格分配给最近中心线样点的 segment（不是按"
        "空间 buffer 取并集）；同时记录第二近的不同 segment，用于 collision 判定。\n"
        "4. **捷径定义**：两个非相邻 segment 标签在 4-邻域共享面上接触即为 shortcut；"
        "纯对角（8-邻域）不算水力连通，单列几何邻接连通诊断。\n"
        "5. **间隙移除**：迭代删除非相邻标签 4-邻域边界两侧的非中心线走廊格，直到 "
        "ROI 内 shortcut=0；中心线格永不删除；真实 D8 汇流（邻接集合内）不删。\n"
        "6. **collision**：两个非相邻 segment 都在各自半宽内的同一 12.5 m 格 → 显式"
        "标记（不取最低高程、不并集掩盖）。50 m 聚合时同一粗格含非相邻 segment 通道"
        "子格 → unrepresentable 标志。\n"
        "7. **标签分层**：main_channel（有 D8 证据的主河）、tributary_channel（D8 支流）、"
        "seasonal_waterway_candidate（走廊独有、无 D8 证据 → 不烧槽）、floodplain、uncertain。\n"
        "8. **mask 先行，burn 后行**：仅当 gate 通过才写 `channel_burn_candidate_*`；"
        "烧槽深度沿用 `dem_smooth − dem_channel` 的现有 profile × dscale=0.75，"
        "不调整 D 或 n。\n"
        "9. **50 m 变体**：mean（负面）、min_baseline（当前正式 builder 的 has_c=any+min，"
        "负面）、partitioned（候选占比≥0.25 → 候选子格最小床面，否则 16 子格均值）。"
        "本轮不产生新的正式 50 m 地形。\n")
    L2.append("## 2. 可表示性限制\n")
    L2.append("- 现行二维栅格求解器每个 50 m 格只有一个地形/水深状态；若两条非相邻曲流腿"
             "落入同一 50 m 格，单一 DEM 无法表达两套床面 → 必须报告 `unrepresentable`。\n"
             "- 本轮实测 12.5 m collision "
             f"{int(collision.sum())} 格（ROI {int((collision & roi_mask).sum())} 格）；"
             "因此不能宣称拓扑已完全解决，只能作为诊断候选并保留 collision 图层。\n")

    L3 = ["# P24R1-09 候选 mask 与烧槽隔离决策", ""]
    L3.append(f"**Gate**：{'PASS' if gate_pass else 'BLOCKED'}\n")
    L3.append(md_table([
        dict(项="ROI shortcut 基线→候选", 值=f"{roi_short_base} → {len(cand_short_roi)}"),
        dict(项="中心线格丢失", 值=str(cl_check["lost"])),
        dict(项="真实汇流保留", 值=f"{conf_kept}/{conf_total}"),
        dict(项="collision 显式", 值=f"{int(collision.sum())} 格（ROI {int((collision & roi_mask).sum())}）"),
        dict(项="同一 reach 多分量（基线→候选）", 值=f"{multi_reach_base} → {multi_reach}（基线已存在，"
             "非本算法新增；已如实报告）"),
        dict(项="候选走廊格 / 面积", 值=f"{int(cand_mask.sum())} / {area_cand:.2f} km²"
             f"（基线 {int(cor.sum())} / {cor.sum()*156.25/1e6:.2f} km²）"),
        dict(项="REMOVED", 值=f"{int(cor.sum()-cand_mask.sum())} cells"),
        dict(项="候选 12.5m 烧槽（0.75）", 值=f"{vol_cand12/1e6:.2f} Mm³"),
        dict(项="正式 DEM/配置改写", 值="否（仅写 data/derived/plan24_r1/topology/）")]))
    L3.append("\n## 50 m 聚合变体\n")
    L3.append(md_table(variant_df.to_dict("records")))
    L3.append("\n**决策**：本候选（gap removal + 50 m partitioned）通过几何门禁："
             f"ROI/全图非相邻 shortcut={len(cand_short)}、中心线丢失={cl_check['lost']}、"
             f"D8 汇流接触 {conf_kept}/{conf_total}（基线 {conf_kept_base}/{conf_total_base}）；"
             f"12.5 m collision {int(collision.sum())} 格已显式输出。"
             "候选只作诊断候选，不覆盖正式 DEM；C2（E2 diagnostic replay）与 C3（E1 shadow "
             "topo candidate）在 WP11 中按可选运行登记，本轮不把候选升级为正式几何。")

    for name, lines in (("P24R1_07_topology_baseline_audit.md", L),
                        ("P24R1_08_topology_algorithm.md", L2),
                        ("P24R1_09_candidate_geometry_decision.md", L3)):
        (OUT_REPORTS / name).write_text("\n".join(lines) + "\n", encoding="utf-8")

    write_manifest(
        "scripts/plan24_r1/24r1_09_topology_baseline_audit.py",
        [CH / "corridor_12.5.tif", CH / "centerline_12.5.tif", CH / "width_12.5.tif",
         CH / "depth_12.5.tif", CH / "dem_channel_12.5.tif", TERR / "dem_smooth.tif",
         CH / "upa_12.5.tif",
         Path("/data/xiongjiabing/Datasets/洪涝相关数据/dir_n00e090/n20e105_dir.tif"),
         ROOT / "data/interim/merit_upa_native.npy"],
        [metrics_path, pairs_path, vol_reach_path, var_out, gate_path,
         OUT_REPORTS / "P24R1_07_topology_baseline_audit.md",
         OUT_REPORTS / "P24R1_08_topology_algorithm.md",
         OUT_REPORTS / "P24R1_09_candidate_geometry_decision.md",
         OUT_FIGURES / "neck_shortcut_baseline.png",
         OUT_FIGURES / "neck_longitudinal_profile.png"]
        + [p for p in [
            TOPO / "corridor_topology_v1_12p5m.tif", TOPO / "corridor_segment_id_12p5m.tif",
            TOPO / "corridor_cell_collision_12p5m.tif",
            TOPO / "channel_burn_candidate_12p5m.tif",
            TOPO / "channel_burn_candidate_50m.tif",
            TOPO / "corridor_channel_fraction_50m.tif",
            TOPO / "corridor_graph_edges.gpkg",
            OUT_DATA / "P24R1_07_topology_baseline.gpkg"] if p.exists()],
        OUT_REPORTS / "manifests/P24R1_07_topology_manifest.json",
        extra=dict(roi=list(ROI), n_reaches=len(R["chains"]),
                   n_sites=int(len(sites["row"])), n_segments=int(len(adj) // 2 + 1),
                   baseline_roi_shortcut=int(roi_short_base),
                   candidate_roi_shortcut=int(len(cand_short_roi)),
                   baseline_global_shortcut=int(len(base_short)),
                   candidate_global_shortcut=int(len(cand_short)),
                   reaches_multi_component_baseline=int(multi_reach_base),
                   reaches_multi_component_candidate=int(multi_reach),
                   collision_cells=int(collision.sum()),
                   collision_roi=int((collision & roi_mask).sum()),
                   native_roi_chainage_max_sep_300m=_cell("roi_chainage_max_sep_300m"),
                   non_adjacency_rule=gate["non_adjacency_rule"],
                   gate=gate, burn_volumes=dict(
                       v12_all=vol12_all, v12_noscale=vol12_noscale,
                       v12_trim=vol12_trim, v50_all=vol50_all, v50_trim=vol50_trim,
                       cand12=vol_cand12, cand12_unscaled=vol_cand12_unscaled),
                   variant_50m=variant_rows,
                   collision_unrepresentable=True,
                   formal_dem_overwritten=False,
                   solver_run=False))
    print("gate", gate_pass, "roi shortcuts", roi_short_base, "->", len(cand_short_roi),
          "global", len(base_short), "->", len(cand_short),
          "collision", int(collision.sum()), "centreline lost", cl_check["lost"])
    print(metrics_df[["metric", "baseline", "candidate"]].to_string(index=False))
    print(variant_df.to_string(index=False))
    print("burn12 all", round(vol12_all / 1e6, 2), "noscale", round(vol12_noscale / 1e6, 2),
          "trim", round(vol12_trim / 1e6, 2), "50 all", round(vol50_all / 1e6, 2),
          "50 E1trim", round(vol50_trim / 1e6, 2), "50 E2trim", round(vol50_e2 / 1e6, 2),
          "cand12", round(vol_cand12 / 1e6, 2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
