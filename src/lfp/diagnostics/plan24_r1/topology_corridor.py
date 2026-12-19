"""P24R1-07/08/09 河曲颈部拓扑约束走廊：标签化、捷径边、collision、烧槽账本。

核心思想：不再对每条中心线独立 buffer 后 union，而是
1. 给每个 12.5 m 走廊格分配最近的 D8-reach segment 标签（segment = reach_id*100000 + chainage//50）；
2. 只有拓扑相邻的 segment（同一 reach 相邻 chainage bin，或 D8 汇流上下游）之间的
   4-邻域共享边才是合法的水力连接；
3. 非相邻 segment 标签在 4-邻域栅格上接触 → 记为 shortcut edge，移除边界两侧的
   走廊格（中心线格不动），直到 ROI 内 shortcut 为 0；
4. 两条非相邻腿在同一栅格格上都有走廊时记为 cell_collision；50 m 聚合时同一
   粗格含两个非相邻 segment 的通道子格 → 记 unrepresentable。

所有函数只读写数组，不碰正式 DEM；写盘由 scripts/plan24_r1/24r1_*.py 负责。
"""
from __future__ import annotations

import numpy as np
from scipy.ndimage import label as cc_label
from scipy.spatial import cKDTree

ST4 = np.array([[0, 1, 0], [1, 1, 1], [0, 1, 0]])


# --------------------------------------------------------------------------
# 标签分配
# --------------------------------------------------------------------------
def assign_corridor_labels(corridor: np.ndarray, sites_xy: np.ndarray,
                           sites_segment: np.ndarray, k: int = 8,
                           corridor_xy: np.ndarray | None = None) -> dict:
    """把每个走廊格分配给最近 segment；同时取第二近的不同 segment（collision 用）。

    corridor_xy: 走廊格中心坐标 (N,2)，顺序与 np.where(corridor) 一致；缺省时用
    行列索引（仅供小规模单元测试）。
    返回 dict: label (int64[H,W], 0=非走廊), dist_near (float32, 0=非走廊),
    second_label, second_dist (非相邻第二标签不存在时为 0/inf)。
    """
    cor = np.asarray(corridor, bool)
    rr, cc = np.where(cor)
    tree = cKDTree(sites_xy)
    kk = min(k, len(sites_xy))
    query = np.c_[rr, cc] if corridor_xy is None else np.asarray(corridor_xy)
    dist, idx = tree.query(query, k=kk)
    if kk == 1:
        dist = dist[:, None]
        idx = idx[:, None]
    labels = sites_segment[idx]
    near = labels[:, 0]
    second = np.full(len(rr), np.inf, dtype=np.float64)
    second_lab = np.zeros(len(rr), dtype=np.int64)
    for j in range(1, kk):
        new = (labels[:, j] != near) & (second == np.inf)
        second[new] = dist[new, j]
        second_lab[new] = labels[new, j]
    out = dict(
        label=np.zeros(cor.shape, dtype=np.int64),
        dist_near=np.zeros(cor.shape, dtype=np.float32),
        second_label=np.zeros(cor.shape, dtype=np.int64),
        second_dist=np.full(cor.shape, np.inf, dtype=np.float32),
    )
    out["label"][rr, cc] = near
    out["dist_near"][rr, cc] = dist[:, 0].astype(np.float32)
    out["second_label"][rr, cc] = second_lab
    out["second_dist"][rr, cc] = second.astype(np.float32)
    return out


def nonzero_mask(a: np.ndarray) -> np.ndarray:
    return a != 0


# --------------------------------------------------------------------------
# 4-邻域边 / 捷径
# --------------------------------------------------------------------------
def four_neighbor_edges(label: np.ndarray, mask: np.ndarray | None = None):
    """返回 mask 内所有 4-邻域共享边上标签不同的边：[(r, c, r2, c2, la, lb)]。"""
    lab = np.asarray(label)
    m = np.ones(lab.shape, bool) if mask is None else np.asarray(mask, bool)
    edges = []
    # 东边
    a, b = lab[:, :-1], lab[:, 1:]
    mm = m[:, :-1] & m[:, 1:]
    for r, c in np.argwhere(mm & (a > 0) & (b > 0) & (a != b)):
        edges.append((int(r), int(c), int(r), int(c + 1), int(a[r, c]), int(b[r, c])))
    # 南边
    a, b = lab[:-1, :], lab[1:, :]
    mm = m[:-1, :] & m[1:, :]
    for r, c in np.argwhere(mm & (a > 0) & (b > 0) & (a != b)):
        edges.append((int(r), int(c), int(r + 1), int(c), int(a[r, c]), int(b[r, c])))
    return edges


def is_adjacent(la: int, lb: int, adj: set) -> bool:
    return la == lb or (int(la), int(lb)) in adj or (int(lb), int(la)) in adj


def shortcut_edges(label: np.ndarray, mask: np.ndarray, adj: set,
                   roi: tuple | None = None) -> list:
    """非相邻标签之间的 4-邻域共享边；roi=(r0,r1,c0,c1) 限定统计范围。"""
    out = []
    for e in four_neighbor_edges(label, mask):
        if is_adjacent(e[4], e[5], adj):
            continue
        if roi is not None:
            r0, r1, c0, c1 = roi
            if not (r0 <= e[0] <= r1 and c0 <= e[1] <= c1):
                continue
        out.append(e)
    return out


def count_shortcuts(label: np.ndarray, mask: np.ndarray, adj: set) -> int:
    return len(shortcut_edges(label, mask, adj))


# --------------------------------------------------------------------------
# 间隙移除（保持中心线格）
# --------------------------------------------------------------------------
def remove_shortcut_gaps(label: np.ndarray, corridor: np.ndarray,
                         centerline: np.ndarray, adj: set,
                         max_iter: int = 20) -> dict:
    """迭代移除非相邻标签 4-邻域边界两侧的走廊格（中心线格保留）。

    这是“在 Voronoi/标签边界留一格宽 gap”的栅格实现：只删走廊格，不新增、
    不移动中心线、不合并标签。返回 dict(mask, removed, iterations,
    remaining_edges, centerline_lost)。
    """
    lab = np.asarray(label)
    mask = np.asarray(corridor, bool).copy()
    cl = np.asarray(centerline, bool)
    removed = 0
    it = 0
    for it in range(max_iter):
        kill = set()
        for (r, c, r2, c2, la, lb) in four_neighbor_edges(lab, mask):
            if is_adjacent(la, lb, adj):
                continue
            for (rr, cc) in ((r, c), (r2, c2)):
                if mask[rr, cc] and not cl[rr, cc] and lab[rr, cc] in (la, lb):
                    kill.add((rr, cc))
        if not kill:
            break
        for (rr, cc) in kill:
            mask[rr, cc] = False
        removed += len(kill)
    remaining = shortcut_edges(lab, mask, adj)
    return dict(mask=mask, removed=int(removed), iterations=it + 1,
                remaining_edges=remaining,
                centerline_lost=int((cl & ~mask).sum()))


# --------------------------------------------------------------------------
# collision
# --------------------------------------------------------------------------
def cell_collision(label_grid: dict, mask: np.ndarray, widths: np.ndarray,
                   adj: set, threshold_m: float = 0.0) -> np.ndarray:
    """12.5 m cell collision：走廊格内两个非相邻 segment 都在各自半宽内。

    label_grid 为 assign_corridor_labels 输出；widths 为每个 corridor cell 的
    最近 segment 宽度（由 sites_width 最近邻取）。threshold_m 可放宽半宽判定。
    """
    lab = label_grid["label"]
    near = lab
    sec = label_grid["second_label"]
    dn = label_grid["dist_near"]
    ds = label_grid["second_dist"]
    m = np.asarray(mask, bool) & (near > 0) & (sec > 0)
    nonadj = np.zeros(m.shape, bool)
    rr, cc = np.where(m)
    nonadj[rr, cc] = [not is_adjacent(int(near[r, c]), int(sec[r, c]), adj)
                      for r, c in zip(rr, cc)]
    out = (m & nonadj & (dn <= (widths / 2.0 + threshold_m))
           & (ds <= (widths / 2.0 + threshold_m)))
    return out


# --------------------------------------------------------------------------
# 连通性
# --------------------------------------------------------------------------
def components_4(mask: np.ndarray) -> tuple[np.ndarray, int]:
    return cc_label(np.asarray(mask, bool), structure=ST4)


def centerline_preserved(centerline: np.ndarray, mask: np.ndarray) -> dict:
    cl = np.asarray(centerline, bool)
    return dict(total=int(cl.sum()), lost=int((cl & ~np.asarray(mask, bool)).sum()),
                preserved=bool((cl & ~np.asarray(mask, bool)).sum() == 0))


# --------------------------------------------------------------------------
# 50 m 聚合
# --------------------------------------------------------------------------
def aggregate_50m(mask12: np.ndarray, bed12: np.ndarray, dem12: np.ndarray,
                  f: int = 4, channel_fraction: float = 0.25,
                  variant: str = "partitioned") -> dict:
    """把 12.5 m 候选掩膜/烧槽床面聚合到 50 m（总形状必须可整除 f）。

    variant:
      mean            16 子格床面均值（无河槽特判）
      min_baseline    任一子格是候选河槽 → 取候选子格内最小床面（当前正式 builder
                      的 has_c=any + bed_cmin=min；仅作负面对照）
      partitioned     候选占比>=channel_fraction → 候选子格最小床面；否则 16 子格均值
    """
    ny = dem12.shape[0] // f
    nx = dem12.shape[1] // f
    sl = (slice(0, ny * f), slice(0, nx * f))
    m = np.asarray(mask12, bool)[sl].reshape(ny, f, nx, f)
    b = np.asarray(bed12, float)[sl].reshape(ny, f, nx, f)
    d = np.asarray(dem12, float)[sl].reshape(ny, f, nx, f)
    frac = m.mean(axis=(1, 3))
    mean_bed = b.mean(axis=(1, 3))
    min_cand = np.where(m, b, np.inf).min(axis=(1, 3))
    min_cand = np.where(np.isfinite(min_cand), min_cand, mean_bed)
    has_c = m.any(axis=(1, 3))
    if variant == "mean":
        bed = mean_bed
    elif variant == "min_baseline":
        bed = np.where(has_c, min_cand, mean_bed)
    elif variant == "partitioned":
        ch = frac >= channel_fraction
        bed = np.where(ch, min_cand, mean_bed)
    else:
        raise ValueError(f"unknown variant {variant}")
    dem50 = d.mean(axis=(1, 3))
    return dict(bed=bed.astype(np.float32), dem_mean=dem50.astype(np.float32),
                channel_fraction=frac.astype(np.float32),
                channel=frac >= channel_fraction,
                has_corridor=has_c,
                burn_volume_m3=float((dem50 - bed).sum() * 2500.0),
                mask_area_km2=float((frac >= channel_fraction).sum() * 2500.0 / 1e6))


def burn_bed_12(dem_smooth: np.ndarray, dem_channel: np.ndarray,
                mask: np.ndarray, dscale: float) -> np.ndarray:
    """候选烧槽床面：只在 mask 内下切 (dem_smooth - dem_channel)*dscale。"""
    burn = np.clip((np.asarray(dem_smooth, float) - np.asarray(dem_channel, float))
                   * float(dscale), 0.0, None)
    return np.where(np.asarray(mask, bool), dem_smooth - burn,
                    dem_smooth).astype(np.float32)


def burn_volume_by_reach(label: np.ndarray, dem_smooth: np.ndarray,
                         bed12: np.ndarray, mask: np.ndarray, res: float = 12.5) -> dict:
    """逐 reach 的烧槽体积（m³）与面积（km²）。"""
    sel = np.asarray(mask, bool)
    d = float(res) ** 2
    reach = np.asarray(label, np.int64) // 100000
    vol = {}
    for rid in np.unique(reach[sel]):
        m = sel & (reach == rid)
        v = float(((np.asarray(dem_smooth) - np.asarray(bed12))[m]).sum() * d)
        vol[int(rid)] = dict(volume_m3=v, area_km2=float(m.sum() * d / 1e6),
                             n_cells=int(m.sum()))
    return vol


def burn_volume_total(dem_smooth: np.ndarray, bed12: np.ndarray,
                      mask: np.ndarray, res: float = 12.5) -> float:
    sel = np.asarray(mask, bool)
    return float(((np.asarray(dem_smooth) - np.asarray(bed12))[sel]).sum()
                 * float(res) ** 2)


# --------------------------------------------------------------------------
# 邻接集合（拓扑感知）
# --------------------------------------------------------------------------
def build_adjacency(sites: dict, reaches: dict, xy: np.ndarray,
                    same_reach_chainage_m: float = 100.0,
                    confluence_dist_m: float = 250.0,
                    segment_bin_m: float = 50.0) -> dict:
    """构造 segment 邻接集合。

    允许邻接：
    * 同一 reach 内 chainage 相差 <= same_reach_chainage_m（默认为 50 m bin 的两倍，
      即相邻 bin 与其下一 bin；不能把同 reach 内绕一圈的远链程段判为相邻）；
    * D8 拓扑上相连（上下游或同级支流）的两个 reach，且 segment 代表点平面距离
      <= confluence_dist_m（真实汇流/汇合附近才允许接触）。
    返回 dict(adj=set[(a,b)], reach_pairs=set[(ra,rb)], n_adj=len/2)。
    """
    seg = np.asarray(sites["segment_id"], np.int64)
    reach = np.asarray(sites["reach_id"], np.int64)
    ch = np.asarray(sites["chainage"], float)
    info = {}
    for sg in np.unique(seg):
        m = seg == sg
        info[int(sg)] = dict(reach=int(reach[m][0]), ch=float(ch[m].mean()),
                             x=float(np.mean(xy[m, 0])), y=float(np.mean(xy[m, 1])))
    by_reach = {}
    for sg, v in info.items():
        by_reach.setdefault(v["reach"], []).append(sg)
    adj = set()
    for rid, ss in by_reach.items():
        ss = sorted(ss, key=lambda s: info[s]["ch"])
        for i in range(len(ss)):
            for j in range(i + 1, len(ss)):
                if abs(info[ss[i]]["ch"] - info[ss[j]]["ch"]) <= same_reach_chainage_m:
                    adj.add((ss[i], ss[j]))
                    adj.add((ss[j], ss[i]))
                else:
                    break
    down = reaches.get("downreach", {})
    sib = {}
    for up, dn in down.items():
        sib.setdefault(int(dn), set()).add(int(up))
    reach_pairs = set()
    for dn, ups in sib.items():
        for a in ups:
            for b in ups:
                if a != b:
                    reach_pairs.add(tuple(sorted((a, b))))
    for up, dn in down.items():
        reach_pairs.add(tuple(sorted((int(up), int(dn)))))
    for a, b in reach_pairs:
        if a not in by_reach or b not in by_reach:
            continue
        for sa in by_reach[a]:
            for sb in by_reach[b]:
                d = float(np.hypot(info[sa]["x"] - info[sb]["x"],
                                   info[sa]["y"] - info[sb]["y"]))
                if d <= confluence_dist_m:
                    adj.add((sa, sb))
                    adj.add((sb, sa))
    return dict(adj=adj, reach_pairs=reach_pairs, n_adj=len(adj) // 2,
                seg_info=info)
