"""P24R1-07/08 河道拓扑图：MERIT D8 原生河网 -> reach / segment 有向图。

设计要点（与 PLAN24-R1 §5 P24R1-07/08 一致）
------------------------------------------------
* reach：D8 原生格链；端点为入度 != 1 的格（junction）或其下游为 junction。
  ``reach_id`` = 该 reach 内最小原生格线性 id（row*6000+col），唯一且可重建。
* 方向：每条 reach 末端格的下游方向给出下一条 reach（junction 保留多个上游）。
* chainage：沿 D8 相邻原生格中心的平面距离累加；原生经纬度经 WGS84->UTM 48N
  投影（与 ``src/lfp/channel.py:d8_centerline`` 同口径）。
* 中心线站点：把正式 12.5 m ``centerline_12.5.tif`` 的每个格映射到 D8 加密
  样点，得到 (reach_id, chainage, native cell id, width, depth)。加密规则
  （link_step_m=20、最多 30 步、窗口）与 ``d8_centerline`` 完全一致。
* 本模块只读正式输入，不写盘（写盘由 ``scripts/plan24_r1/24r1_*.py`` 负责）。
"""
from __future__ import annotations

import numpy as np
import rasterio
from pyproj import Transformer
from scipy.spatial import cKDTree

from lfp.channel import D8_OFFSETS

MERIT_DIR = "/data/xiongjiabing/Datasets/洪涝相关数据/dir_n00e090/n20e105_dir.tif"
MERIT_UPA = "data/interim/merit_upa_native.npy"


# --------------------------------------------------------------------------
# D8 输入
# --------------------------------------------------------------------------
def load_d8(native_dir_path: str = MERIT_DIR, upa_npy_path: str = MERIT_UPA,
            dirn: np.ndarray | None = None, upa_native: np.ndarray | None = None):
    """读取（或接收）MERIT D8 方向与 upa 原生数组；返回 (dirn, upa, transform)。"""
    with rasterio.open(native_dir_path) as ds:
        native_transform = ds.transform
        if dirn is None:
            dirn = ds.read(1)
    if upa_native is None:
        upa_native = np.load(upa_npy_path)
    return dirn, upa_native, native_transform


def _offsets(code: np.ndarray):
    dr = np.zeros(code.shape, dtype=np.int64)
    dc = np.zeros(code.shape, dtype=np.int64)
    valid = np.zeros(code.shape, dtype=bool)
    for c, (a, b) in D8_OFFSETS.items():
        m = code == c
        dr[m] = a
        dc[m] = b
        valid |= m
    return dr, dc, valid


# --------------------------------------------------------------------------
# reach 链
# --------------------------------------------------------------------------
def build_reaches(dirn: np.ndarray, upa: np.ndarray, min_upa: float = 50.0) -> dict:
    """把 D8 河网拆成 reach 链。

    返回 dict：
      chan       : bool (nrow,ncol)，upa>=min_upa
      reach_id   : int32 (nrow,ncol)，0=非河道；值为 reach 内最小原生线性 id
      chainage   : float32 (nrow,ncol)，链程 m（自 reach 上游端 0）
      chains     : {reach_id: int32 节点索引数组}，数组为原生格线性 id
      downreach  : {reach_id: 下游 reach_id}
      indeg      : int16 (nrow,ncol)，D8 入度（通道内）
      nrow, ncol : 原生网格尺寸
    """
    chan = upa >= min_upa
    nrow, ncol = chan.shape
    rr, cc = np.where(chan)
    node_lin = rr.astype(np.int64) * ncol + cc.astype(np.int64)
    # 线性 id -> 节点下标（-1 表示非通道）
    node_of_lin = np.full(nrow * ncol, -1, dtype=np.int32)
    node_of_lin[node_lin] = np.arange(len(rr), dtype=np.int32)
    code = dirn[rr, cc]
    dr, dc, valid = _offsets(code)
    r2 = np.clip(rr + dr, 0, nrow - 1)
    c2 = np.clip(cc + dc, 0, ncol - 1)
    down = np.full(len(rr), -1, dtype=np.int32)
    cand = node_of_lin[r2 * ncol + c2]
    ok = valid & (cand >= 0) & ((r2 != rr) | (c2 != cc))
    down[ok] = cand[ok]
    indeg = np.zeros(len(rr), dtype=np.int16)
    np.add.at(indeg, down[down >= 0], 1)

    visited = np.zeros(len(rr), dtype=bool)
    chains: dict[int, np.ndarray] = {}
    starts = np.where(indeg != 1)[0]

    def walk(start_node: int):
        cells = []
        cur = start_node
        while True:
            if visited[cur]:
                break
            visited[cur] = True
            cells.append(cur)
            nxt = down[cur]
            if nxt < 0 or indeg[nxt] != 1:
                break
            cur = int(nxt)
        return cells

    def register(cells):
        if not cells:
            return
        arr = np.asarray(cells, dtype=np.int64)
        rid = int(node_lin[arr].min())
        chains[rid] = arr.astype(np.int32)
        return rid

    for s in starts:
        if visited[s]:
            continue
        cells = walk(int(s))
        if not cells:
            continue
        arr = np.asarray(cells, dtype=np.int64)
        rid = int(node_lin[arr].min())
        chains[rid] = arr.astype(np.int32)

    # 残余（一般只在有向环出现时触发；本轮未出现）
    rest = np.where(~visited)[0]
    for s in rest:
        if visited[s]:
            continue
        cells = walk(int(s))
        if not cells:
            continue
        arr = np.asarray(cells, dtype=np.int64)
        rid = int(node_lin[arr].min())
        chains[rid] = arr.astype(np.int32)

    reach_id = np.zeros((nrow, ncol), dtype=np.int32)
    for rid, arr in chains.items():
        reach_id[rr[arr], cc[arr]] = rid

    # 下游 reach
    downreach: dict[int, int] = {}
    for rid, arr in chains.items():
        d = down[arr[-1]]
        if d >= 0:
            rid2 = int(reach_id[rr[d], cc[d]])
            if rid2 and rid2 != rid:
                downreach[rid] = rid2

    # chainage 由 attach_chainage 在拿到原生 transform 后填充
    return {
        "chan": chan, "reach_id": reach_id, "chains": chains,
        "downreach": downreach, "indeg": indeg, "node_of_lin": node_of_lin,
        "nodes_r": rr, "nodes_c": cc, "node_down": down,
        "chainage": np.zeros((nrow, ncol), dtype=np.float32),
    }


def native_to_utm(native_transform, rows, cols):
    towgs = Transformer.from_crs("EPSG:4326", "EPSG:32648", always_xy=True)
    lon = native_transform.c + (cols + 0.5) * native_transform.a
    lat = native_transform.f + (rows + 0.5) * native_transform.e
    return towgs.transform(lon, lat)


def attach_chainage(reaches: dict, native_transform) -> dict:
    """给 build_reaches 结果补上 chainage（依赖原生 transform）。"""
    rr = reaches["nodes_r"]
    cc = reaches["nodes_c"]
    X, Y = native_to_utm(native_transform, rr, cc)
    nrow, ncol = reaches["chan"].shape
    chainage = np.zeros((nrow, ncol), dtype=np.float32)
    for arr in reaches["chains"].values():
        x = X[arr]
        y = Y[arr]
        seg = np.hypot(np.diff(x), np.diff(y))
        s = np.concatenate([[0.0], np.cumsum(seg)])
        chainage[rr[arr], cc[arr]] = s.astype(np.float32)
    reaches["chainage"] = chainage
    return reaches


# --------------------------------------------------------------------------
# 加密样点（与 d8_centerline 一致）
# --------------------------------------------------------------------------
def densify_links(shape, transform, upa_native, dirn, native_transform,
                  reaches: dict, min_upa: float = 50.0,
                  link_step_m: float = 20.0) -> dict:
    """复现 ``channel.d8_centerline`` 的落格与加密，并附 reach/chainage 标签。

    返回 dict（每个数组长度为样点数）：
      target_row/target_col : 目标 12.5 m 网格索引
      native_row/native_col : 来源原生通道格
      offset_m              : 沿 D8 链接的距离（0..link length）
      reach_id              : 来源原生格 reach
      chainage              : reach 上游端到样点的链程（m）
      link_id               : 来源原生格线性 id
    """
    towgs = Transformer.from_crs("EPSG:4326", "EPSG:32648", always_xy=True)
    src_x0, src_y0 = native_transform.c, native_transform.f
    sx, sy = abs(native_transform.a), abs(native_transform.e)
    lon0, lat0, lon1, lat1 = _grid_lonlat_bounds(shape, transform)
    nc0 = max(int((lon0 - src_x0) / sx) - 2, 0)
    nc1 = min(int((lon1 - src_x0) / sx) + 3, dirn.shape[1])
    nr0 = max(int((src_y0 - lat1) / sy) - 2, 0)
    nr1 = min(int((src_y0 - lat0) / sy) + 3, dirn.shape[0])
    rr, cc = np.where(upa_native[nr0:nr1, nc0:nc1] >= min_upa)
    rrc, ccc = rr + nr0, cc + nc0
    X, Y = native_to_utm(native_transform, rrc, ccc)
    gc = np.floor((X - transform.c) / abs(transform.a)).astype(int)
    gr = np.floor((transform.f - Y) / abs(transform.e)).astype(int)
    ok = (gc >= 0) & (gc < shape[1]) & (gr >= 0) & (gr < shape[0])
    rrc, ccc, X, Y, gr, gc = rrc[ok], ccc[ok], X[ok], Y[ok], gr[ok], gc[ok]
    code = dirn[rrc, ccc]
    dr, dc, _ = _offsets(code)
    X2, Y2 = native_to_utm(native_transform, rrc + dr, ccc + dc)
    ve, vn = X2 - X, Y2 - Y
    length = np.hypot(ve, vn)
    nstep = np.clip(np.ceil(length / link_step_m), 1, 30).astype(int)
    lin = rrc.astype(np.int64) * dirn.shape[1] + ccc.astype(np.int64)
    reach_src = reaches["reach_id"][rrc, ccc]
    base_chain = reaches["chainage"][rrc, ccc]

    tr = [gr]
    tc = [gc]
    tnr = [rrc]
    tnc = [ccc]
    toff = [np.zeros(len(rrc), dtype=np.float32)]
    tlin = [lin]
    treach = [reach_src]
    tchain = [base_chain.astype(np.float32)]
    for s in range(1, 31):
        sel = nstep >= s
        if not sel.any():
            continue
        t = (s / nstep[sel]).astype(np.float32)
        Xs = X[sel] + ve[sel] * t
        Ys = Y[sel] + vn[sel] * t
        cccx = np.floor((Xs - transform.c) / abs(transform.a)).astype(int)
        rrry = np.floor((transform.f - Ys) / abs(transform.e)).astype(int)
        o = (cccx >= 0) & (cccx < shape[1]) & (rrry >= 0) & (rrry < shape[0])
        tr.append(rrry[o])
        tc.append(cccx[o])
        tnr.append(rrc[sel][o])
        tnc.append(ccc[sel][o])
        toff.append((t * length[sel])[o])
        tlin.append(lin[sel][o])
        treach.append(reach_src[sel][o])
        tchain.append((base_chain[sel] + t * length[sel])[o])
    out = {
        "target_row": np.concatenate(tr),
        "target_col": np.concatenate(tc),
        "native_row": np.concatenate(tnr),
        "native_col": np.concatenate(tnc),
        "offset_m": np.concatenate(toff),
        "link_id": np.concatenate(tlin),
        "reach_id": np.concatenate(treach),
        "chainage": np.concatenate(tchain),
    }
    return out


def _grid_lonlat_bounds(shape, transform):
    inv = Transformer.from_crs("EPSG:32648", "EPSG:4326", always_xy=True)
    xmin = transform.c
    ymax = transform.f
    xmax = xmin + shape[1] * abs(transform.a)
    ymin = ymax - shape[0] * abs(transform.e)
    lons, lats = [], []
    for x, y in [(xmin, ymin), (xmax, ymin), (xmax, ymax), (xmin, ymax)]:
        lo, la = inv.transform(x, y)
        lons.append(lo)
        lats.append(la)
    return min(lons), min(lats), max(lons), max(lats)


# --------------------------------------------------------------------------
# 站点表
# --------------------------------------------------------------------------
def centerline_sites(centerline_path: str, width_path: str, depth_path: str,
                     samples: dict) -> dict:
    """将正式中心线格映射到最近加密样点，返回站点表。

    返回 dict：row, col, reach_id, chainage, width, depth, native_row,
    native_col, sample_dist. 行数 = 中心线格数。
    """
    with rasterio.open(centerline_path) as ds:
        cl = ds.read(1).astype(bool)
        tr = ds.transform
    with rasterio.open(width_path) as ds:
        width = ds.read(1)
    with rasterio.open(depth_path) as ds:
        depth = ds.read(1)
    rows, cols = np.where(cl)
    # 加密样点已在目标像素坐标；给每个中心线格找最近样点
    sx = tr.c + (samples["target_col"] + 0.5) * tr.a
    sy = tr.f + (samples["target_row"] + 0.5) * tr.e
    qx = tr.c + (cols + 0.5) * tr.a
    qy = tr.f + (rows + 0.5) * tr.e
    tree = cKDTree(np.c_[sx, sy])
    dist, idx = tree.query(np.c_[qx, qy], k=1)
    out = {
        "row": rows.astype(np.int32),
        "col": cols.astype(np.int32),
        "reach_id": samples["reach_id"][idx].astype(np.int64),
        "chainage": samples["chainage"][idx].astype(np.float64),
        "width": width[rows, cols].astype(np.float32),
        "depth": depth[rows, cols].astype(np.float32),
        "native_row": samples["native_row"][idx].astype(np.int32),
        "native_col": samples["native_col"][idx].astype(np.int32),
        "sample_dist": dist.astype(np.float32),
    }
    return out


# --------------------------------------------------------------------------
# segment 图
# --------------------------------------------------------------------------
def assign_segments(sites: dict, segment_bin_m: float = 50.0) -> dict:
    """给站点分配 segment：reach_id*100000 + floor(chainage/bin)。"""
    seg = sites["reach_id"].astype(np.int64) * 100000 + (
        np.floor(sites["chainage"] / segment_bin_m).astype(np.int64))
    sites["segment_id"] = seg
    sites["bin"] = np.floor(sites["chainage"] / segment_bin_m).astype(np.int64)
    return sites


def segment_adjacency(sites: dict, reaches: dict, segment_bin_m: float = 50.0) -> set:
    """返回允许相邻的 segment label 对集合（同 reach 连续 bin + 汇流边）。"""
    adj: set[tuple[int, int]] = set()
    bins_by_reach: dict[int, set[int]] = {}
    for rid, b in zip(sites["reach_id"], sites["bin"]):
        bins_by_reach.setdefault(int(rid), set()).add(int(b))
    for rid, bs in bins_by_reach.items():
        for b in bs:
            adj.add((rid * 100000 + b, rid * 100000 + b + 1))
            adj.add((rid * 100000 + b + 1, rid * 100000 + b))
            # 同一 bin 内当然相邻
    # 汇流边：上游 reach 的末 bin -> 下游 reach 的 0 bin（上下两向都加入）
    for up, down in reaches.get("downreach", {}).items():
        bu = bins_by_reach.get(int(up), set())
        bd = bins_by_reach.get(int(down), set())
        if not bu or not bd:
            continue
        last = max(bu)
        first = min(bd)
        a = int(up) * 100000 + last
        b = int(down) * 100000 + first
        adj.add((a, b))
        adj.add((b, a))
    return adj


def pair_nonadjacent(seg_a: int, seg_b: int, adj: set) -> bool:
    """两个 segment 是否非相邻（不是同一或连续/汇流 segment）。"""
    if seg_a == seg_b:
        return False
    return (int(seg_a), int(seg_b)) not in adj
