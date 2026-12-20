"""PLAN24-R2：宁明—县城重点河段的沿程量、河段槽蓄与河道—漫滩交换（只读运行输出）。

- 河道路径：沿 50 m 中心线格做 8 邻域最短路（BFS），累计路径长作为沿程链程 `s`（上游宁明 → 下游县城）。
- 沿程断面：按固定间距布法向断面，断面带 = 走廊占比 ≥0.25 的主槽连续段 ±150 m（P24-R1 同一规则），
  `Q_n = Σ(qx·tx − qy·ty)·dl`（qx 东正、qy 数组南正，单位 m²/s；结果 m³/s，顺河道路径方向为正）。
- 河段走廊掩膜 `M`：距路径 ≤ `corr_dist_m` 的河槽格（所有算例用同一 C0 掩膜，保证控制体一致）；
  槽蓄 `S = Σ_M h·dx²`；边界面上净 outward 体积率（m³/s）分侧面（河道—漫滩交换）与端面（轴向）。
- 数组布局（无 ghost ring）：Qx (ny, nx+1)，`qx[r, j]` = 第 r 行、列 j−1/j 之间的面；Qy (ny+1, nx)，`qy[r, c]` = 第 r 行格的北面。
"""
from __future__ import annotations

import hashlib
from collections import deque
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.ndimage import label as cc_label
from scipy.spatial import cKDTree

from . import common as C
from lfp.diagnostics.plan24_r1.channel_graph import MERIT_DIR
from lfp.diagnostics.plan24_r1.section_flux import section_flux
from lfp.diagnostics.plan24_r1.section_geometry import (
    build_transect, main_run, runs_from_wet, sample_cell_centered,
)

ST8 = np.ones((3, 3), int)


# ---------------------------------------------------------------- 路径
def nearest_cell(mask: np.ndarray, rc: tuple[int, int]) -> tuple[int, int]:
    if mask[rc]:
        return rc
    rr, cc = np.nonzero(mask)
    k = int(np.argmin((rr - rc[0]) ** 2 + (cc - rc[1]) ** 2))
    return int(rr[k]), int(cc[k])


def centerline_path(cl50: np.ndarray, start: tuple[int, int], end: tuple[int, int]) -> list[tuple[int, int]]:
    """cl50 上的 8 邻域最短路（格数最少；对角步长 √2·dx 在链程中计入）。"""
    s, e = nearest_cell(cl50, start), nearest_cell(cl50, end)
    prev = {s: None}
    dq = deque([s])
    while dq:
        cur = dq.popleft()
        if cur == e:
            break
        r, c = cur
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                n = (r + dr, c + dc)
                if n in prev or not (0 <= n[0] < cl50.shape[0] and 0 <= n[1] < cl50.shape[1]) or not cl50[n]:
                    continue
                prev[n] = cur
                dq.append(n)
    if e not in prev:
        raise RuntimeError("中心线不连通：两站之间找不到路径")
    path, cur = [], e
    while cur is not None:
        path.append(cur)
        cur = prev[cur]
    return path[::-1]


def path_points(grid, path: list[tuple[int, int]], spacing_m: float, smooth: int = 3):
    """沿路径每隔 spacing_m 取一点；切线 = 平滑后的路径方向（地图坐标，北正）。返回 (pts, length_m, dense)。"""
    x = grid.col_center_x(np.asarray([c for _, c in path], float))
    y = grid.row_center_y(np.asarray([r for r, _ in path], float))
    d = np.r_[0.0, np.cumsum(np.hypot(np.diff(x), np.diff(y)))]
    L = float(d[-1])
    n = int(L // spacing_m) + 1
    s = np.linspace(0.0, L, n)
    px, py = np.interp(s, d, x), np.interp(s, d, y)
    tx, ty = np.gradient(px), np.gradient(py)
    if smooth > 1:
        k = np.ones(2 * smooth + 1) / (2 * smooth + 1)
        tx = np.convolve(np.pad(tx, smooth, mode="edge"), k, mode="valid")
        ty = np.convolve(np.pad(ty, smooth, mode="edge"), k, mode="valid")
    nn = np.hypot(tx, ty)
    dense = dict(x=x, y=y, s=d, tree=cKDTree(np.c_[x, y]))
    pts = []
    for k_ in range(n):
        r, c = grid.cell_of(px[k_], py[k_])
        pts.append(dict(k=k_, s_m=float(s[k_]), x=float(px[k_]), y=float(py[k_]), tx=float(tx[k_] / nn[k_]),
                        ty=float(ty[k_] / nn[k_]), row=int(r), col=int(c)))
    return pts, L, dense


def along_coordinate(grid, dense: dict, rr, cc) -> np.ndarray:
    """格中心 → 最近路径点的链程 s（m）。"""
    d, idx = dense["tree"].query(np.c_[grid.col_center_x(np.asarray(cc, float)), grid.row_center_y(np.asarray(rr, float))])
    return dense["s"][idx]


def d8_path(start_xy, end_xy, dir_tif: str | None = None, max_steps: int = 20000):
    """沿 MERIT D8 从 start（上游）顺流行进到 end 所在像元；返回 UTM 折线 (N,2) 与信息。"""
    import rasterio
    from rasterio.warp import transform as rtransform
    from lfp.channel import D8_OFFSETS
    from lfp.diagnostics.plan24_r1.channel_graph import MERIT_DIR, native_to_utm
    with rasterio.open(dir_tif or MERIT_DIR) as ds:
        dirn, ntr = ds.read(1), ds.transform
        lon, lat = rtransform("EPSG:32648", "EPSG:4326", [start_xy[0], end_xy[0]], [start_xy[1], end_xy[1]])
        (r0, c0), (r1, c1) = ds.index(lon[0], lat[0]), ds.index(lon[1], lat[1])
    r, c, rows, cols, how = r0, c0, [r0], [c0], "max_steps"
    for _ in range(max_steps):
        code = int(dirn[r, c])
        if code not in D8_OFFSETS:
            how = "invalid_code"
            break
        dr, dc = D8_OFFSETS[code]
        r, c = r + dr, c + dc
        rows.append(r)
        cols.append(c)
        if abs(r - r1) <= 1 and abs(c - c1) <= 1:
            how = "reached"
            break
    X, Y = native_to_utm(ntr, np.asarray(rows), np.asarray(cols))
    xy = np.c_[X, Y]
    return xy, dict(how=how, n_steps=len(rows), start_native=[int(r0), int(c0)], end_native=[int(r1), int(c1)],
                    end_xy=[float(X[-1]), float(Y[-1])], length_m=float(np.hypot(*np.diff(xy, axis=0).T).sum()),
                    source="MERIT D8 原生像元顺流行进（起点=宁明窗口中心格，终点=县城窗口中心格）")


def smooth_path(xy: np.ndarray, step_m: float = 12.5, smooth_m: float = 300.0):
    """折线按弧长精细重采样并做 ±smooth_m 滑动平均；返回 (s, x, y, tx, ty)，切线指向行进（下游）方向。"""
    d = np.r_[0.0, np.cumsum(np.hypot(*np.diff(xy, axis=0).T))]
    s = np.arange(0.0, d[-1] + step_m * 0.5, step_m)
    x, y = np.interp(s, d, xy[:, 0]), np.interp(s, d, xy[:, 1])
    w = max(1, int(round(smooth_m / step_m)))
    k = np.ones(2 * w + 1) / (2 * w + 1)
    xs = np.convolve(np.pad(x, w, mode="edge"), k, mode="valid")
    ys = np.convolve(np.pad(y, w, mode="edge"), k, mode="valid")
    tx, ty = np.gradient(xs), np.gradient(ys)
    nn = np.hypot(tx, ty)
    return s, xs, ys, tx / nn, ty / nn


def define_reach(grid, corridor50: np.ndarray, start_xy, end_xy, spacing_m: float = 250.0, corr_dist_m: float = 200.0,
                 half_width: float = 400.0, margin: float = 150.0, smooth_m: float = 300.0) -> dict:
    """宁明→县城重点河段：D8 顺流路径、沿程断面、走廊控制体 M（所有算例同一掩膜）。

    M = 走廊占比 ≥0.25 的河槽格中距路径 ≤ corr_dist_m 且链程在 [0, L] 内者；端面格 = 距两端 ≤2 格。
    """
    xy, info = d8_path(start_xy, end_xy)
    if info["how"] != "reached":
        raise RuntimeError(f"D8 顺流行进未到达下游站：{info}")
    fs, fx, fy, ftx, fty = smooth_path(xy, 12.5, smooth_m)
    L = float(fs[-1])
    n = int(L // spacing_m) + 1
    s = np.linspace(0.0, L, n)
    k = np.rint(s / 12.5).astype(int)
    pts = [dict(k=i, s_m=float(s[i]), x=float(fx[k[i]]), y=float(fy[k[i]]), tx=float(ftx[k[i]]), ty=float(fty[k[i]])) for i in range(n)]
    dense = dict(x=fx, y=fy, s=fs, tree=cKDTree(np.c_[fx, fy]))
    secs = build_sections(grid, pts, corridor50, half_width=half_width, margin=margin)
    channel = corridor50 >= 0.25
    rr, cc = np.nonzero(channel)
    dist, idx = dense["tree"].query(np.c_[grid.col_center_x(cc.astype(float)), grid.row_center_y(rr.astype(float))])
    sc = np.full(channel.shape, np.nan)
    sc[rr, cc] = fs[idx]
    dx = grid.dx
    M = np.zeros(channel.shape, bool)
    M[rr, cc] = (dist <= corr_dist_m) & (sc[rr, cc] >= 0) & (sc[rr, cc] <= L)
    end = M & ((sc <= 2 * dx) | (sc >= L - 2 * dx))
    masks = dict(M=M, side=M & ~end, end=end, side_bm=boundary_masks(M & ~end), end_bm=boundary_masks(end))
    return dict(path_xy=xy, path_info=info, length_m=L, spacing_m=spacing_m, pts=pts, secs=secs, dense=dense, masks=masks,
                n_sections=sum(x is not None for x in secs), n_sections_multiple=sum(bool(x and x["multiple"]) for x in secs),
                control_volume=dict(n_cells=int(M.sum()), area_km2=round(float(M.sum() * dx * dx / 1e6), 3), n_end_cells=int(end.sum()),
                                    corr_dist_m=corr_dist_m, rule="走廊占比≥0.25 的河槽格 ∩ 距 D8 路径 ≤ corr_dist_m"))


def face_table(faces) -> dict:
    """P24R2-03 `shortcut_faces_50m.csv` → 穿面通量计算所需的索引（C0 清单，所有算例共用）。"""
    import pandas as pd
    f = faces if isinstance(faces, pd.DataFrame) else pd.read_csv(faces)
    f = f[f.candidate == "C0"].reset_index(drop=True)
    is_e = (f.face == "E").to_numpy()
    same = (f.label_a // 100000 == f.label_b // 100000).to_numpy()
    down_ab = same & ((f.label_b % 100000) > (f.label_a % 100000)).to_numpy()
    return dict(n=len(f), is_e=is_e, row=f.row.to_numpy(int), col=f.col.to_numpy(int), same_reach=same, down_ab=down_ab,
                skip=(f.kind == "skip_bin_same_reach").to_numpy() & same, nonadj=(f.kind == "non_adjacent").to_numpy() | ~same,
                roi=f.roi.to_numpy(bool))


def face_fluxes(qx, qy, ft: dict, dx: float) -> dict:
    """非相邻接触面上的穿面流量（m³/s）：up=逆链程方向（非物理）、skip_down=跳 bin 面顺链程方向（歧义）、cross=跨 reach。"""
    n = ft["n"]
    q = np.empty(n)
    e, r, c = ft["is_e"], ft["row"], ft["col"]
    q[e] = qx[r[e], c[e] + 1]
    q[~e] = qy[r[~e] + 1, c[~e]]
    q = np.where(ft["down_ab"], q, -q) * dx            # 同 reach：顺链程为正；跨 reach：符号无定向含义
    out = {}
    for tag, sel in (("all", np.ones(n, bool)), ("roi", ft["roi"])):
        same, skip = ft["same_reach"] & sel, ft["skip"] & sel
        cross = (~ft["same_reach"]) & sel
        out[tag] = dict(up=float(np.maximum(-q[same], 0).sum()), same_reach_abs=float(np.abs(q[same]).sum()),
                        skip_down=float(np.maximum(q[skip], 0).sum()), cross_abs=float(np.abs(q[cross]).sum()) if cross.any() else 0.0)
    return out


# ---------------------------------------------------------------- 断面
def section_geom(grid, x: float, y: float, tx: float, ty: float, corridor50: np.ndarray,
                 half_width: float = 400.0, margin: float = 150.0) -> dict | None:
    """法向断面 + 主槽带（P24-R1 规则）。断面上无河槽 → None。"""
    tr = build_transect(grid, x, y, tx, ty, half_width, 2.5)
    cf = sample_cell_centered(corridor50, grid, tr["x"], tr["y"])
    wet = np.isfinite(cf) & (cf >= 0.25) & tr["inside"]
    runs = runs_from_wet(tr["offsets"], wet, max_gap_m=5.0)
    main = main_run(runs)
    if main is None:
        return None
    lo = max(main["start_offset_m"] - margin, -half_width)
    hi = min(main["end_offset_m"] + margin, half_width)
    return dict(transect=tr, mask=(tr["inside"] & (tr["offsets"] >= lo) & (tr["offsets"] <= hi)), band=(lo, hi), main_run=main,
                n_runs=len(runs), multiple=bool(any(r is not main and r["length_m"] >= 0.5 * main["length_m"] for r in runs)))


def build_sections(grid, pts: list[dict], corridor50: np.ndarray, **kw) -> list[dict | None]:
    return [section_geom(grid, p["x"], p["y"], p["tx"], p["ty"], corridor50, **kw) for p in pts]


# ---------------------------------------------------------------- 走廊控制体
def corridor_mask(grid, dense: dict, channel: np.ndarray, dist_m: float) -> np.ndarray:
    """距路径 ≤ dist_m 的河槽格。"""
    rr, cc = np.nonzero(channel)
    d, _ = dense["tree"].query(np.c_[grid.col_center_x(cc.astype(float)), grid.row_center_y(rr.astype(float))])
    out = np.zeros(channel.shape, bool)
    out[rr, cc] = d <= dist_m
    return out


def _shift(M: np.ndarray, dr: int, dc: int) -> np.ndarray:
    """M 的邻居指示：out[r,c] = M[r+dr, c+dc]（域外为 False）。"""
    ny, nx = M.shape
    r0, r1 = max(-dr, 0), min(ny - dr, ny)
    c0, c1 = max(-dc, 0), min(nx - dc, nx)
    out = np.zeros_like(M)
    out[r0:r1, c0:c1] = M[r0 + dr:r1 + dr, c0 + dc:c1 + dc]
    return out


def boundary_masks(M: np.ndarray) -> dict:
    """M 的西/东/北/南边界面所在格（该方向邻居不在 M）。"""
    return dict(w=M & ~_shift(M, 0, -1), e=M & ~_shift(M, 0, 1), n=M & ~_shift(M, -1, 0), s=M & ~_shift(M, 1, 0))


def face_outflow(qx, qy, bm: dict, dx: float) -> dict:
    """穿过 {bm} 各边界面的净 outward 体积率（m³/s）。qx 东正；qy 数组南正（北面正值=流入）。"""
    west = float((qx[:, :-1] * bm["w"]).sum())
    east = float((qx[:, 1:] * bm["e"]).sum())
    north = float((qy[:-1, :] * bm["n"]).sum())
    south = float((qy[1:, :] * bm["s"]).sum())
    return dict(west=-west * dx, east=east * dx, north=-north * dx, south=south * dx,
                total=(east - west - north + south) * dx)


def storage(wd, M: np.ndarray, dx: float) -> float:
    return float(np.where(np.isfinite(wd), wd, 0.0)[M].sum() * dx * dx)


def isolated_water(wd, channel: np.ndarray, thr: float = 0.1, dx: float = 50.0) -> dict:
    """湿格（h>thr）8 邻域连通分量中不含任何河槽格的分量 = 局部孤立水体。"""
    wet = wd > thr
    lab, n = cc_label(wet, structure=ST8)
    if n == 0:
        return dict(n_components=0, n_isolated=0, isolated_area_km2=0.0, isolated_max_depth_m=0.0)
    ids = np.unique(lab[channel & wet])
    iso = (lab > 0) & ~np.isin(lab, ids)
    return dict(n_components=int(n), n_isolated=int(n - len(ids)), isolated_cells=int(iso.sum()),
                isolated_area_km2=float(iso.sum() * dx * dx / 1e6),
                isolated_max_depth_m=float(wd[iso].max()) if iso.any() else 0.0)


def oscillation(h, min_amplitude_m: float = 0.01) -> int:
    """过程的一阶差分符号翻转次数（只计 |Δh|>阈值的单调段）——描述性数值振荡指标。"""
    h = np.asarray(h, float)
    dh = np.diff(h[np.isfinite(h)])
    sg = np.sign(dh[np.abs(dh) > min_amplitude_m])
    return int((np.diff(sg) != 0).sum()) if len(sg) > 1 else 0


# ---------------------------------------------------------------- 河段定义（缓存：JSON + GPKG 矢量）
REACH_DIR = C.ROOT / "data/derived/plan24_r2/reach"
STATIONS = ("80704000", "80704100")          # 上游宁明 → 下游县城


def build_reach_definition(force: bool = False, **kw) -> dict:
    """宁明→县城重点河段：D8 顺流路径、沿程法向断面、走廊控制体、非相邻接触面清单。

    断面位置与法向写入 `reach_sections.gpkg`（path / sections / section_points 三层）与 `reach_definition.json`。
    返回 dict(rch=内存几何, json=可序列化摘要, definition_sha256, grid, channel, faces)。
    """
    import json
    import geopandas as gpd
    import rasterio
    from shapely.geometry import LineString, Point
    from lfp.diagnostics.plan24_r1.section_geometry import corridor_fraction_50m, grid_from_asc
    REACH_DIR.mkdir(parents=True, exist_ok=True)
    jf, gp = REACH_DIR / "reach_definition.json", REACH_DIR / "reach_sections.gpkg"
    faces_csv = C.ROOT / "data/derived/plan24_r2/geometry/shortcut_faces_50m.csv"
    grid = grid_from_asc(C.C0 / "dem.asc")
    with rasterio.open(C.ROOT / "data/processed/channel/corridor_12.5.tif") as ds:
        corridor50 = corridor_fraction_50m(ds.read(1) > 0, (grid.nrows, grid.ncols))
    g = gpd.read_file(C.ROOT / "data/processed/plan24_r1/hoo_candidates.gpkg", layer="candidate_geometries")
    w = g[(g.kind == "official_window") & (g.role == "baseline")].set_index("station_id")
    ends = [(float(w.loc[s, "center_x"]), float(w.loc[s, "center_y"])) for s in STATIONS]
    rch = define_reach(grid, corridor50, ends[0], ends[1], **kw)
    src = {str(p.relative_to(C.ROOT)) if p.is_relative_to(C.ROOT) else str(p): C.sha256(p)
           for p in (C.C0 / "dem.asc", C.ROOT / "data/processed/channel/corridor_12.5.tif",
                     C.ROOT / "data/processed/plan24_r1/hoo_candidates.gpkg", faces_csv, Path(kw.get("dir_tif") or MERIT_DIR))}
    sec = [dict(k=p["k"], s_m=p["s_m"], x=p["x"], y=p["y"], tx=p["tx"], ty=p["ty"],
                band_lo_m=(None if sc is None else sc["band"][0]), band_hi_m=(None if sc is None else sc["band"][1]),
                n_samples=(None if sc is None else int(sc["mask"].sum())), n_runs=(None if sc is None else sc["n_runs"]),
                multiple=(None if sc is None else sc["multiple"]))
           for p, sc in zip(rch["pts"], rch["secs"])]
    summary = dict(created_utc=C.now_utc(), endpoints=dict(upstream=STATIONS[0], downstream=STATIONS[1], xy=ends),
                   path=rch["path_info"], length_m=rch["length_m"], spacing_m=rch["spacing_m"], half_width_m=kw.get("half_width", 400.0),
                   margin_m=kw.get("margin", 150.0), smooth_m=kw.get("smooth_m", 300.0), n_sections=rch["n_sections"],
                   n_sections_multiple=rch["n_sections_multiple"], control_volume=rch["control_volume"], sections=sec,
                   Qn_definition="Q_n = Σ(qx·tx − qy·ty)·dl，断面带 = 走廊占比≥0.25 的主槽连续段 ± margin；tx/ty 指向下游（顺链程为正）",
                   source_sha256=src, reach_py_sha256=C.sha256(Path(__file__)))
    dsha = hashlib.sha256(json.dumps(summary, sort_keys=True, ensure_ascii=False, default=C._json_default).encode()).hexdigest()
    old = json.loads(jf.read_text()) if jf.exists() else {}
    if force or old.get("definition_sha256") != dsha or not gp.exists():
        C.write_json(jf, dict(definition_sha256=dsha, **summary))
        pts = rch["pts"]
        lines, pnts = [], []
        for p, sc in zip(pts, rch["secs"]):
            nx, ny = -p["ty"], p["tx"]
            lo, hi = (sc["band"] if sc else (np.nan, np.nan))
            lines.append(dict(k=p["k"], s_m=p["s_m"], band_lo_m=lo, band_hi_m=hi, n_runs=(sc["n_runs"] if sc else 0),
                              multiple=bool(sc and sc["multiple"]), geometry=LineString([(p["x"] + nx * lo, p["y"] + ny * lo), (p["x"] + nx * hi, p["y"] + ny * hi)])
                              if sc else Point(p["x"], p["y"]).buffer(0)))
            pnts.append(dict(k=p["k"], s_m=p["s_m"], tangent_x=p["tx"], tangent_y=p["ty"], geometry=Point(p["x"], p["y"])))
        gpd.GeoDataFrame(dict(geometry=[LineString(rch["path_xy"])]), crs="EPSG:32648").to_file(gp, layer="path", driver="GPKG")
        gpd.GeoDataFrame(lines, crs="EPSG:32648").to_file(gp, layer="sections", driver="GPKG")
        gpd.GeoDataFrame(pnts, crs="EPSG:32648").to_file(gp, layer="section_points", driver="GPKG")
    return dict(rch=rch, json=dict(definition_sha256=dsha, **summary), definition_sha256=dsha, grid=grid, channel=corridor50 >= 0.25,
                faces=face_table(faces_csv))


# ---------------------------------------------------------------- 逐帧提取（多进程；fork 继承上下文）
_CTX: dict | None = None


def init_context(run_dir, grid, dem, pts, secs, masks, channel, dx: float, faces: dict | None = None) -> None:
    """masks = dict(side_bm/end_bm=边界面掩膜, M=控制体)；faces = `face_table()`。"""
    global _CTX
    _CTX = dict(run_dir=Path(run_dir), grid=grid, dem=dem, pts=pts, secs=secs, masks=masks, channel=channel, dx=dx, faces=faces)


def frame_task(i: int) -> dict:
    ctx = _CTX
    g, grid, dem, dx = ctx["run_dir"], ctx["grid"], ctx["dem"], ctx["dx"]
    wd, _ = C.read_asc_fast(g / f"res-{i:04d}.wd")
    qx, _ = C.read_asc_fast(g / f"res-{i:04d}.Qx")
    qy, _ = C.read_asc_fast(g / f"res-{i:04d}.Qy")
    wd = np.where(np.isfinite(wd), wd, 0.0)
    sec = []
    for p, s in zip(ctx["pts"], ctx["secs"]):
        if s is None:
            sec.append((np.nan,) * 5)
            continue
        tr, m = s["transect"], s["mask"]
        qn = float(section_flux(qx, qy, grid, tr, m))
        h = sample_cell_centered(wd, grid, tr["x"], tr["y"])
        z = sample_cell_centered(dem, grid, tr["x"], tr["y"])
        w = m & np.isfinite(h) & (h > 0.05)
        sec.append((qn, float((h[w] * tr["step"]).sum()) if w.any() else 0.0,           # 过水面积 m²
                    float(np.nanmax(h[m])) if m.any() else np.nan,                      # 最大水深
                    float(np.nanmax((z + h)[w])) if w.any() else np.nan,                # 断面最高水位
                    float(w.sum() * tr["step"])))                                       # 湿周宽 m
    return dict(i=i, sec=sec, S=storage(wd, ctx["masks"]["M"], dx),
                side=face_outflow(qx, qy, ctx["masks"]["side_bm"], dx), end=face_outflow(qx, qy, ctx["masks"]["end_bm"], dx),
                iso=isolated_water(wd, ctx["channel"], dx=dx),
                faces=face_fluxes(qx, qy, ctx["faces"], dx) if ctx.get("faces") else None)


def extract(run_dir: Path, pts, secs, masks, grid, dem, channel, dx: float, times_h: np.ndarray, n_proc: int = 12,
            faces: dict | None = None) -> dict:
    init_context(run_dir, grid, dem, pts, secs, masks, channel, dx, faces)
    import multiprocessing as mp
    with mp.get_context("fork").Pool(n_proc) as pool:
        res = pool.map(frame_task, range(len(times_h)), chunksize=4)
    res.sort(key=lambda r: r["i"])
    a = np.array([r["sec"] for r in res], float)        # (n_t, n_s, 5)
    led = dict(t_h=times_h, S_Mm3=np.array([r["S"] for r in res]) / 1e6,
               E_side_out_m3s=np.array([r["side"]["total"] for r in res]), E_end_out_m3s=np.array([r["end"]["total"] for r in res]),
               iso_components=[r["iso"]["n_isolated"] for r in res], iso_area_km2=[r["iso"]["isolated_area_km2"] for r in res],
               iso_max_depth_m=[r["iso"]["isolated_max_depth_m"] for r in res])
    for edge in ("west", "east", "north", "south"):
        led[f"E_side_{edge}_out_m3s"] = np.array([r["side"][edge] for r in res])
    if res[0]["faces"] is not None:
        for scope in ("all", "roi"):
            for key in ("up", "same_reach_abs", "skip_down", "cross_abs"):
                led[f"face_{scope}_{key}_m3s"] = np.array([r["faces"][scope][key] for r in res])
    ledger = pd.DataFrame(led)
    series = []
    for p, k in zip(pts, range(len(pts))):
        series.append(pd.DataFrame(dict(k=p["k"], s_m=p["s_m"], t_h=times_h, Q_n=a[:, k, 0], A_wet=a[:, k, 1], h_max=a[:, k, 2],
                                        WSE=a[:, k, 3], wet_width=a[:, k, 4])))
    return dict(ledger=ledger, series=series, along=a)
