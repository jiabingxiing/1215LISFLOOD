#!/usr/bin/env python3
"""S9：生成真实事件算例（E1/E2）。边界角色按 S8 的 `upa` 拓扑判定。

用法：
  python scripts/09_case.py --event E2 --res 50 --tag base --source imerg
  python scripts/09_case.py --event E2 --res 50 --tag base --source era5

相对旧版的关键修正
------------------
1. **上游注入口**：旧版把注入口放在「边界站附近河道格」，但未区分「边界站」与
   「真正的域边界入流点」。本版按 `config/boundary.yaml`：
     - E2 裁剪到那堪上游 ~1 km → 那堪即上游入流点（用实测 Q，不外推）
     - E1 裁剪到宁明上游 ~1 km → 宁明即上游入流点（用实测 Q）
     - 西边界（左江/龙州）始终保留为第二入流，Q 用 80702200 实测
2. **`FREE -1`**：旧版写裸 `FREE`，缺坡度参数。
3. **`inlet_width_m`**：旧版用「掩膜行连续长度」当注入宽度，但那反映的是河道宽度
   而非注入断面宽度；QVAR 的 `PS_value = Q/dx`，单一格注入时 dx = res。
4. **侧边界**：南/东（除入流段）闭合，不写 `FREE`（旧版无侧边界处理）。
5. **降雨按源区分**：`--source {imerg,era5}`，两源分别出算例（用户要求的驱动不确定性带）。
   并按裁剪后的实际域重算面平均，**不用全域面平均**（PLAN §11.7）。
6. **初始场非干格**：48 h 稳态预热由 S8 流程提供；本脚本生成 `start.wd` 时
   用「设计断面深度 × 0.5」，并在 manifest 登记 method。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
import yaml
from pyproj import Transformer
from rasterio.windows import Window

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from lfp.boundary import east_inflow_q, initial_depth_from_design, load_cfg
from lfp.losses import green_ampt, scs_net_rain
from lfp.case import validate_par, write_bdy, write_par
from lfp.io import write_asc, write_json

ROOT = Path(__file__).resolve().parents[1]
TZ = "Asia/Shanghai"


def decimate(a: np.ndarray, f: int, how: str = "mean") -> np.ndarray:
    if f == 1:
        return a
    ny, nx = a.shape[0] // f, a.shape[1] // f
    a = a[: ny * f, : nx * f]
    b = a.reshape(ny, f, nx, f)
    return {"mean": b.mean, "max": b.max, "min": b.min}.get(
        how, lambda axis: b[:, 0, :, 0])(axis=(1, 3))


def station_series(ev: str, sid: str, start: pd.Timestamp, end: pd.Timestamp,
                   col: str = "Q") -> np.ndarray:
    df = pd.read_csv(ROOT / f"data/processed/hydro/{ev}_hydro_long.csv",
                     dtype={"station_id": str}, parse_dates=["time"])
    s = df[df.station_id == sid].set_index("time").sort_index()
    idx = pd.date_range(start, end, freq="h", tz=TZ)
    v = s[col].reindex(idx).interpolate(limit=6).ffill().bfill()
    return v.to_numpy(dtype=float)


def read_rain_source(ev: str, source: str, kind: str, n_hours: int) -> np.ndarray:
    fn = ROOT / f"data/processed/forcing/{ev}_{source}_{kind}.rain"
    assert fn.exists(), f"缺少 {fn}"
    lines = fn.read_text().splitlines()
    n = int(lines[1].split()[0])
    vals = np.array([float(l.split()[0]) for l in lines[2:2 + n]])
    assert len(vals) >= n_hours, f"{fn} 只有 {len(vals)} h，需要 {n_hours}"
    return vals[:n_hours]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--event", choices=["E1", "E2"], required=True)
    ap.add_argument("--res", type=float, default=50.0)
    ap.add_argument("--tag", default="base")
    ap.add_argument("--source", default="imerg", choices=["imerg", "era5"])
    ap.add_argument("--rain", default="net_scs", choices=["rain_total", "net_scs", "net_ga"])
    ap.add_argument("--alpha", type=float, default=1.0, help="明江上游外推指数（仅在需要时）")
    ap.add_argument("--sim-days", type=float, default=None)
    ap.add_argument("--no-write", action="store_true", help="只检查不落盘")
    args = ap.parse_args()
    ev, res, tag = args.event, args.res, args.tag
    f = int(round(res / 12.5))

    grid = yaml.safe_load(open(ROOT / "config/grid.yaml", encoding="utf-8"))
    sites = yaml.safe_load(open(ROOT / "config/sites.yaml", encoding="utf-8"))
    bcfg = load_cfg(ROOT)
    nodata = float(grid["nodata_elevation"])

    # ---------- 读源栅格 ----------
    def load(p, how="mean"):
        with rasterio.open(ROOT / p) as ds:
            return decimate(ds.read(1), f, how), ds.transform, ds.crs
    dem, tr12, crs = load("data/processed/channel/dem_channel_12.5.tif")
    man, _, _ = load("data/processed/roughness/manning_12.5.tif", "max")
    ch = decimate(rasterio.open(ROOT / "data/processed/channel/channel_mask_12.5.tif").read(1).astype(float), f, "max") > 0.5
    depth = decimate(rasterio.open(ROOT / "data/processed/channel/depth_12.5.tif").read(1), f, "mean")
    width = decimate(rasterio.open(ROOT / "data/processed/channel/width_12.5.tif").read(1), f, "mean")
    upa_12_full = rasterio.open(ROOT / "data/processed/channel/upa_12.5.tif").read(1)
    upa = decimate(upa_12_full, f, "mean")
    tr = rasterio.transform.from_origin(tr12.c, tr12.f, res, res)

    # ---------- 事件窗口 ----------
    evcfg = yaml.safe_load(open(ROOT / "config/events.yaml", encoding="utf-8"))
    if ev == "E2":
        ev_start = pd.Timestamp("2026-07-03 00:00", tz=TZ)
        ev_end = pd.Timestamp("2026-07-10 23:00", tz=TZ)
    else:
        ev_start = pd.Timestamp("2026-08-20 00:00", tz=TZ)
        ev_end = pd.Timestamp("2026-08-27 00:00", tz=TZ)   # PLAN §6：E1 = 8/20 00:00 ~ 8/27 00:00
    spin_h = 48
    start = ev_start - pd.Timedelta(hours=spin_h)
    n_hours = int((ev_end - start).total_seconds() // 3600) + 1
    if args.sim_days:
        n_hours = min(n_hours, int(args.sim_days * 24) + 1)

    bdy_sid = sites["events"][ev]["boundary"]
    val_primary = sites["events"][ev]["validation_primary"]

    # ---------- 域裁剪：上游收到边界站上游 ~1–2 km ----------
    cl_full = rasterio.open(ROOT / "data/processed/channel/centerline_12.5.tif").read(1).astype(bool)
    st = sites["stations"][bdy_sid]
    tf = Transformer.from_crs(4326, 32648, always_xy=True)
    bx, by = tf.transform(st["lon"], st["lat"])
    bc12 = int((bx - tr12.c) / tr12.a)
    br12 = int((tr12.f - by) / abs(tr12.e))
    # 用该站在 12.5 m 网格的中心线格作为裁剪基准
    from lfp.channel import nearest_centerline_cell
    _, r12, c12, _, _ = nearest_centerline_cell(cl_full, tr12, st["lon"], st["lat"])
    trim_km = 1.5
    c_cut12 = c12 + int(round(trim_km * 1000 / abs(tr12.a)))
    c_cut = min(c_cut12 // f, dem.shape[1] - 1)
    win = Window(0, 0, c_cut, dem.shape[1])
    dem = dem[:, :c_cut]; man = man[:, :c_cut]; ch = ch[:, :c_cut]
    depth = depth[:, :c_cut]; width = width[:, :c_cut]; upa = upa[:, :c_cut]
    ny, nx = dem.shape

    # ---------- 上/下游与侧边界（按 upa 与边界配置） ----------
    t = Transformer.from_crs(32648, 4326, always_xy=True)

    def cell_xy(r, c):
        return tr.c + (c + 0.5) * res, tr.f - (r + 0.5) * res

    bci_lines = []
    bdy_series = {}
    manifest_extra = {}

    # (1) 主上游入流：裁剪后东边界上、与边界站 upa 最接近的那条通道段。
    #     不能取「upa 最大的段」：E1 裁剪到宁明后，东边界上同时有左江(upa 26789)
    #     与明江(upa 4276)；取最大会把左江误当明江入流，还会漏掉真正的明江来水。
    east_col = nx - 1
    cand = [(r, float(upa[r, east_col])) for r in range(ny) if ch[r, east_col]]
    assert cand, "裁剪后上游边界上没有通道格"
    st_upa = float(upa_12_full[r12, c12])          # 边界站在 12.5 m 网格上的 upa
    rows_c = sorted(cand)
    segs2, cur = [], [rows_c[0][0]]
    for r, _ in rows_c[1:]:
        if r - cur[-1] > 2:
            segs2.append(cur); cur = [r]
        else:
            cur.append(r)
    segs2.append(cur)
    u_by_row = dict(cand)
    seg_info = []
    for g in segs2:
        u_med = float(np.median([u_by_row[r] for r in g]))
        seg_info.append(dict(rows=[int(g[0]), int(g[-1])],
                             upa_median=round(u_med, 1),
                             dist=abs(u_med - st_upa)))
    best = min(seg_info, key=lambda d: d["dist"])
    r_in = int((best["rows"][0] + best["rows"][1]) // 2)
    c_in = east_col
    manifest_extra["upstream_segments"] = seg_info
    manifest_extra["boundary_station_upa_km2"] = round(st_upa, 1)
    manifest_extra["upstream_selected_rows"] = best["rows"]
    x_in, y_in = cell_xy(r_in, c_in)
    q_up = station_series(ev, bdy_sid, start, ev_end)
    times_s = np.arange(len(q_up)) * 3600.0
    bdy_series["upstream"] = (q_up / res, times_s)        # QVAR: value = Q/dx
    bci_lines.append(f"P {x_in:.2f} {y_in:.2f} QVAR upstream")
    manifest_extra["upstream"] = dict(
        station=bdy_sid, name=st.get("name"), cell=[int(r_in), int(c_in)],
        xy=[round(x_in, 2), round(y_in, 2)], upa_km2=round(float(upa[r_in, c_in]), 1),
        q_max=round(float(q_up.max()), 1), kind="QVAR(measured)",
        qvar_note="PS_value = Q/dx")

    # (2) 左江入流（西边界，龙州 80702200）——仅当域包含西边界
    role_west = bcfg["borders"]["west"]
    west_present = bool(ch[:, 0].any())
    if west_present:
        cand = [(r, upa[r, 0]) for r in range(ny) if ch[r, 0]]
        r_w, u_w = max(cand, key=lambda t2: t2[1])
        x_w, y_w = cell_xy(r_w, 0)
        q_w = station_series(ev, role_west["station"], start, ev_end)
        bdy_series["zuojiang"] = (q_w / res, times_s)
        bci_lines.append(f"P {x_w:.2f} {y_w:.2f} QVAR zuojiang")
        manifest_extra["zuojiang"] = dict(
            station=role_west["station"], name=role_west["station_name"],
            cell=[int(r_w), 0], xy=[round(x_w, 2), round(y_w, 2)],
            upa_km2=round(float(u_w), 1), q_max=round(float(q_w.max()), 1),
            kind="QVAR(measured)")
    else:
        manifest_extra["zuojiang"] = dict(present=False, note="裁剪后域不含西边界")

    # (3) 下游出流：识别主河在【裁剪后域】的出口边。
    #     优先北边界（左江干流，upa 27545）；若裁剪（如 E1 收到宁明）把主河切到
    #     东边界，则出口落在东边界（左江 upa 26789）——必须按实际 upa 判定，
    #     不能假定「出口永远在北边」。
    min_upa_out = float(bcfg.get("border_outlet_min_upa_km2", 20000.0))
    out_segs = []
    # 北边界（横跨列）
    if ch[0, :].any():
        cols = [c for c in range(nx) if ch[0, c]]
        segs, cur = [], [cols[0]]
        for c in cols[1:]:
            if c - cur[-1] > 2:
                segs.append((cur[0], cur[-1])); cur = [c]
            else:
                cur.append(c)
        segs.append((cur[0], cur[-1]))
        for a, b in segs:
            u = float(np.max(upa[0, a:b + 1]))
            if u >= min_upa_out:
                out_segs.append(("north", a, b, u))
                bci_lines.append(
                    f"N {tr.c + a * res:.2f} {tr.c + (b + 1) * res:.2f} FREE -1")
    # 东边界（纵跨行）：仅当它是被裁剪切开的边（邻域 upa 高）才可能是出口
    if ch[:, nx - 1].any():
        rows_ = [r for r in range(ny) if ch[r, nx - 1]]
        segs, cur = [], [rows_[0]]
        for r in rows_[1:]:
            if r - cur[-1] > 2:
                segs.append((cur[0], cur[-1])); cur = [r]
            else:
                cur.append(r)
        segs.append((cur[0], cur[-1]))
        for a, b in segs:
            u = float(np.max(upa[a:b + 1, nx - 1]))
            if u >= min_upa_out:
                out_segs.append(("east", a, b, u))
                bci_lines.append(
                    f"E {tr.f - (b + 1) * res:.2f} {tr.f - a * res:.2f} FREE -1")
    manifest_extra["outlets"] = [
        dict(edge=e, span=[int(a), int(b)], upa_km2=round(u, 1)) for e, a, b, u in out_segs]
    if not out_segs:
        raise RuntimeError(
            f"{ev}: 北/东边界没有 upa>={min_upa_out} 的出流段 -> 域内无出流口。"
            "这通常意味着裁剪把主河切断了（例如 E1 裁剪列把左江 upa 26789 切成"
            "两段，出口落到被裁掉的边界上）。必须在裁剪/出口设计上解决，"
            "不得静默生成无出口算例。")

    # (4) 侧边界：南/东（除上游入流段）不写 BC
    manifest_extra["side_borders"] = dict(
        south="closed(dry)", east_except_inflow="closed(dry)",
        note="PLAN §12.3 禁止四边全 FREE")

    # ---------- 初始场（非干格） ----------
    h0, init_stats = initial_depth_from_design(depth, ch, frac=0.5, h_min=0.5)
    assert init_stats["n_wet"] > 0, "初始场全干，违反 PLAN §12.4"

    # ---------- 降雨：按【裁剪后实际域】重算面平均（PLAN §11.7）----------
    # 关键：IMERG 逐格点场覆盖整个 AOI（0.75°×0.5°），而模型域在 S9 会向上游收缩。
    # 直接用全域面平均会把域外（那堪以东）的降雨摊到域内，造成系统性偏差。
    # 这里按裁剪后域的经纬度范围重新挑选 IMERG 格点并加权重算。
    # 先用【总降雨】做域内重算，再施加损失模型；不能直接对 net_*.rain 重算面平均
    # （那等于对"已扣损的降雨"再做加权，物理上无意义，且会与 full-AOI 不一致）。
    rain_total_series = read_rain_source(ev, args.source, "rain_total", n_hours)
    rain_note = "file area-mean over full AOI（未重算）"
    grid_h = ROOT / f"data/processed/forcing/{ev}_{args.source}_grid_hourly_mm_h.npy"
    if args.source == "imerg" and grid_h.exists():
        meta = json.loads((ROOT / f"data/interim/imerg/{ev}_aoi_meta.json").read_text())
        lat_c = np.linspace(*meta["lat_range"], meta["nlat"])
        lon_c = np.linspace(*meta["lon_range"], meta["nlon"])
        # 裁剪后域的经纬度范围（用域四角反算，取外包）
        xs = [tr.c, tr.c + nx * res]
        ys = [tr.f, tr.f - ny * res]
        lons, lats = [], []
        for x in xs:
            for y in ys:
                lo, la = t.transform(x, y)
                lons.append(lo); lats.append(la)
        lon0, lon1 = min(lons), max(lons)
        lat0, lat1 = min(lats), max(lats)
        mi = (lat_c >= lat0 - 0.05) & (lat_c <= lat1 + 0.05)
        mj = (lon_c >= lon0 - 0.05) & (lon_c <= lon1 + 0.05)
        assert mi.any() and mj.any(), "裁剪域内没有 IMERG 格点"
        gh = np.load(grid_h)[:, mi, :][:, :, mj]          # (nt, nlat_sub, nlon_sub)
        w = np.cos(np.deg2rad(lat_c[mi]))[:, None]
        w = np.broadcast_to(w, gh.shape[1:]); w = w / w.sum()
        sub_mean = np.einsum("tij,ij->t", gh.astype(np.float64), w)
        rain_total_series = sub_mean[:n_hours]
        rain_note = (f"recomputed over trimmed domain: {int(mi.sum())}x{int(mj.sum())} "
                     f"IMERG cells, lon {lon0:.3f}-{lon1:.3f}, lat {lat0:.3f}-{lat1:.3f}")
        domain_rain = dict(n_lat=int(mi.sum()), n_lon=int(mj.sum()),
                           lon_range=[round(lon0, 3), round(lon1, 3)],
                           lat_range=[round(lat0, 3), round(lat1, 3)],
                           full_aoi_total_mm=round(float(
                               np.load(grid_h).astype(np.float64).mean(axis=(1, 2)).sum()), 1))
        manifest_extra["rain_domain"] = domain_rain
    elif args.source == "era5":
        rain_note = ("ERA5 为 12 点面平均，采样点均在 AOI 内；裁剪域与 AOI 的差异"
                     "未对 ERA5 重采样（点集不含经纬度权重信息），已在报告登记")
    # 施加损失模型（在域内总降雨之上）
    if args.rain == "rain_total":
        rain_series = rain_total_series
    elif args.rain == "net_scs":
        rain_series = scs_net_rain(rain_total_series, cn=65.0)
    else:
        rain_series = green_ampt(rain_total_series)
    # 模型实际施加量：文件末点追加为 (t=N, 值=末时刻值) 后，按线性插值在
    # [0,N] 上积分 = 0.5*v0 + v1 + ... + v_{N-2} + 1.5*v_{N-1}
    # （即各小时梯形平均；与逐时求和相差 0.5*(v_last - v0)）。
    def _applied(v):
        v = np.asarray(v, dtype=float)
        return 0.5 * v[0] + float(v[1:-1].sum()) + 1.5 * float(v[-1])
    manifest_extra["rain"] = dict(
        source=args.source, kind=args.rain, n_hours=n_hours,
        total_mm=round(float(np.sum(rain_total_series)), 1),
        net_mm=round(float(np.sum(rain_series)), 1),
        applied_net_mm=round(_applied(rain_series), 2),
        applied_note="线性插值在 [0,N] 上的积分；模型实际施加量（末点重复）",
        max_mm_h=round(float(np.max(rain_total_series)), 2), note=rain_note)

    # ---------- stagefile ----------
    sec = sites["events"][ev].get("validation_secondary") or []
    if isinstance(sec, str):
        sec = [sec]
    stages = [val_primary] + list(sec)
    stage_lines = []
    for sid in dict.fromkeys(stages):
        v = sites["stations"][sid]
        sx, sy = tf.transform(v["lon"], v["lat"])
        if tr.c <= sx <= tr.c + nx * res and tr.f - ny * res <= sy <= tr.f:
            stage_lines.append(f"{sx:.2f} {sy:.2f}")

    # ---------- 落盘 ----------
    d = ROOT / f"runs/{ev}/{res:g}m-{tag}-{args.source}"
    if (d / "res.mass").exists() and not args.no_write:
        print("已有 res.mass，拒绝覆盖：", d)
        return 2
    d.mkdir(parents=True, exist_ok=True)
    yll = tr.f - ny * res

    write_asc(d / "dem.asc", dem, tr.c, yll, res, nodata=nodata, precision=2)
    write_asc(d / "manning.asc", man, tr.c, yll, res, nodata=nodata, precision=3)
    write_asc(d / "start.wd", h0, tr.c, yll, res, nodata=nodata, precision=3)
    write_bdy(d / "model.bdy", bdy_series)
    (d / "model.bci").write_text("\n".join(bci_lines) + "\n", encoding="ascii")
    # 末端约定（S10 实测）：CUDA acc 降雨只在 [t0, t_last] 施加，t_last 之后为 0，
    # 故在 t = n_hours 追加末端点（值=末时刻值），保证最后一小时仍有雨。
    with open(d / "net_rain.rain", "w", encoding="ascii") as fh:
        fh.write(f"# net rainfall mm/h, source={args.source}, kind={args.rain}, {ev}\n")
        fh.write(f"{len(rain_series) + 1} hours\n")
        for i, v in enumerate(rain_series):
            fh.write(f"{v:.4f}\t{i}\n")
        fh.write(f"{rain_series[-1]:.4f}\t{len(rain_series)}\n")
    if stage_lines:
        (d / "stage.stage").write_text(
            f"{len(stage_lines)}\n" + "\n".join(stage_lines) + "\n", encoding="ascii")

    p = {
        "resroot": "res", "dirroot": ".",
        "DEMfile": "dem.asc", "manningfile": "manning.asc",
        "startfile": "start.wd", "bcifile": "model.bci", "bdyfile": "model.bdy",
        "rainfall": "net_rain.rain",
        "sim_time": str(int(n_hours * 3600)),
        "initial_tstep": "5", "cfl": "0.7",
        "depththresh": "1e-3", "massint": "60", "saveint": "1800",
        "maxint": str(int(n_hours * 3600)), "nodata_elevation": str(nodata),
        "drain_nodata": None,   # read_empty_param: 必须裸写
        "ascii_out": None,
        "output_precision": "3", "acceleration": None, "cuda": None,
    }
    if stage_lines:
        p["stagefile"] = "stage.stage"
    # 布尔开关用 None 表示「写裸关键字」（pars.cpp 用 read_empty_param 读，
    # 带值会解析失败或行为未定义）。as cii_out / drain_nodata / acceleration / cuda
    # 全是 read_empty_param 型开关，必须保持 None。
    write_par(d / "run.par", p)
    unknown = validate_par((d / "run.par").read_text())
    if unknown:
        raise RuntimeError(f"未识别 par 关键字: {unknown}")

    write_json(d / "manifest.json", {
        "event": ev, "resolution_m": res, "tag": tag, "rain_source": args.source,
        "grid": {"ny": int(ny), "nx": int(nx), "trim_to_col": int(c_cut)},
        "sim_start": str(start), "event_start": str(ev_start), "event_end": str(ev_end),
        "n_hours": n_hours, "spinup_hours": spin_h,
        "boundary_station": bdy_sid, "validation_primary": val_primary,
        "initial_condition": init_stats,
        "bci": bci_lines,
        **manifest_extra,
        "params": p,
    })
    print(f"{d}\n  grid {ny}x{nx} @ {res} m, trim col {c_cut}, sim {n_hours} h")
    print(f"  upstream: st {bdy_sid} cell {(r_in, c_in)} upa {upa[r_in, c_in]:.0f} "
          f"Qmax {q_up.max():.0f}")
    print(f"  outlets: {manifest_extra['outlets']}")
    print(f"  rain {args.source}/{args.rain}: {rain_series.sum():.1f} mm")
    print(f"  init: {init_stats['n_wet']} wet cells, h_med {init_stats['h_median']:.2f} m")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
