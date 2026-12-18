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
from lfp.metrics import read_asc_plain
from lfp.boundary import (east_inflow_q, initial_depth_flat_wse,
                          initial_depth_from_design, load_cfg)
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


def read_rain_source(ev: str, source: str, kind: str, n_hours: int,
                     forcing_dir: str = "data/processed/forcing") -> np.ndarray:
    fn = ROOT / forcing_dir / f"{ev}_{source}_{kind}.rain"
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
    ap.add_argument("--kc", type=float, default=None, help="河槽糙率乘子（0.8–1.2），缺省读 config")
    ap.add_argument("--kf", type=float, default=None, help="漫滩糙率乘子（0.8–1.2），缺省读 config")
    ap.add_argument("--saveint", type=float, default=1800.0,
                    help="快照间隔 s；率定可设很大（如 1e9）以不写 .wd 快照")
    ap.add_argument("--qoutput", action="store_true", help="写 .Qx/.Qy（边界通量核算）")
    ap.add_argument("--elevoff", action="store_true", help="不写 .elev 快照（省空间）")
    ap.add_argument("--sim-days", type=float, default=None)
    ap.add_argument("--no-write", action="store_true", help="只检查不落盘")
    ap.add_argument("--nc", type=float, default=None,
                    help="河槽 Manning n（PLAN §15：0.030/0.035/0.040/0.050）；缺省读 config")
    ap.add_argument("--dscale", type=float, default=1.0,
                    help="满槽深 D 整体缩放（PLAN §15：0.75/1.0/1.25）")
    ap.add_argument("--start-wd", default=None,
                    help="外部初始水深文件（PLAN §12.4 稳态预热末态 start_steady.wd）；"
                         "缺省用平水面初场")
    ap.add_argument("--corridor-tif", default=None,
                    help="PLAN22 实验：覆盖 12.5 m 走廊掩膜（GeoTIFF，bool 0/1）")
    ap.add_argument("--bed-tif", default=None,
                    help="PLAN22 实验：覆盖 12.5 m 烧槽后床面（GeoTIFF，float32）")
    ap.add_argument("--out-dir", default=None,
                    help="PLAN22 实验：显式指定 run 目录（相对仓库根或绝对路径）")
    ap.add_argument("--plan22-exp", default=None, help="PLAN22 experiment_id（如 E04-A）")
    ap.add_argument("--plan22-variant", default=None, help="PLAN22 variant_id")
    ap.add_argument("--terrain-dir", default="data/processed/terrain",
                    help="PLAN23 P23-09：独立扩展构建的 terrain 目录")
    ap.add_argument("--channel-dir", default="data/processed/channel",
                    help="PLAN23 P23-09：独立扩展构建的 channel 目录")
    ap.add_argument("--roughness-dir", default="data/processed/roughness",
                    help="PLAN23 P23-09：独立扩展构建的 roughness 目录")
    ap.add_argument("--forcing-dir", default="data/processed/forcing",
                    help="PLAN23 P23-09：独立扩展构建的 forcing 目录")
    ap.add_argument("--imerg-interim-dir", default="data/interim/imerg",
                    help="PLAN23 P23-09：独立扩展构建的 IMERG 中间目录")
    ap.add_argument("--diagnostic-only", action="store_true",
                    help="PLAN22：标记 diagnostic_only（质量门未通过时的结构试验）")
    ap.add_argument("--unique-change", default=None,
                    help="PLAN22：唯一改变因素（写入 manifest）")
    ap.add_argument("--bed-agg", default="baseline",
                    choices=["baseline", "corridor_mean"],
                    help="PLAN22 E04-C：50 m 河槽床面聚合方式（baseline=走廊最小床面；"
                         "corridor_mean=走廊内 12.5 m 子格均值）")
    ap.add_argument("--corfrac-threshold", type=float, default=0.25,
                    help="PLAN22 E04-C：50 m 河槽格判定走廊占比阈值")
    args = ap.parse_args()
    ev, res, tag = args.event, args.res, args.tag
    f = int(round(res / 12.5))
    terrain_dir = Path(args.terrain_dir)
    channel_dir = Path(args.channel_dir)
    roughness_dir = Path(args.roughness_dir)
    forcing_dir = Path(args.forcing_dir)
    imerg_interim_dir = Path(args.imerg_interim_dir)

    grid = yaml.safe_load(open(ROOT / "config/grid.yaml", encoding="utf-8"))
    sites = yaml.safe_load(open(ROOT / "config/sites.yaml", encoding="utf-8"))
    bcfg = load_cfg(ROOT)
    nodata = float(grid["nodata_elevation"])

    # ---------- 读源栅格 ----------
    def load(p, how="mean"):
        with rasterio.open(ROOT / p) as ds:
            return decimate(ds.read(1), f, how), ds.transform, ds.crs
    dem, tr12, crs = load(channel_dir / "dem_channel_12.5.tif")
    # 糙率聚合（S11 预检修正）：**不能**对 12.5 m 的 n 取 max —— 实测那会把
    # 51.6% 的河槽格赋成漫滩 n（max 会挑到同一 4×4 块里的林地/建成区）。
    # 正确做法：在 12.5 m 上按分区施加 k_c/k_f，再按「河槽占比 ≥ 0.5 → 河槽 n，
    # 否则漫滩面积均值」聚合到目标网格。
    rcfg = yaml.safe_load(open(ROOT / "config/roughness.yaml", encoding="utf-8"))
    kc = args.kc if args.kc is not None else float(rcfg.get("multipliers", {}).get("k_c", 1.0))
    kf = args.kf if args.kf is not None else float(rcfg.get("multipliers", {}).get("k_f", 1.0))
    assert 0.8 <= kc <= 1.2 and 0.8 <= kf <= 1.2, "PLAN §10.3：k_c/k_f 只允许 0.8–1.2"
    # 烧槽走廊（12.5 m）→ 目标网格。**河槽/糙率/边界都按走廊判定**，不按
    # channel_mask（upa≥50 的 MERIT 河网掩膜，90 m 重采样后比 GRWL 走廊窄）。
    # S11 实测：按 channel_mask 的 `chfrac>=0.5` 判定，主河槽只有 62% 格拿到河槽 n，
    # 沿程平均 n=0.0529（而非 0.035），且 4 邻域下河槽不连通（1739 个碎片），
    # 洪水波传播比观测慢 ~1.5 倍（宁明峰现晚 12 h、县城晚 30 h）。
    # 按走廊（corfrac>=0.25）判定：主河槽 100% 拿到河槽 n（平均 0.035），
    # 4 邻域连通（9 个分量）。
    dem0_12 = rasterio.open(ROOT / terrain_dir / "dem_smooth.tif").read(1)
    bed12 = rasterio.open(ROOT / channel_dir / "dem_channel_12.5.tif").read(1)
    cor12 = rasterio.open(ROOT / channel_dir / "corridor_12.5.tif").read(1).astype(bool)
    geom_override = {}
    if args.corridor_tif:
        _p = Path(args.corridor_tif)
        if not _p.is_absolute():
            _p = ROOT / _p
        with rasterio.open(_p) as _ds:
            _c = _ds.read(1).astype(bool)
        assert _c.shape == cor12.shape, f"corridor-tif 形状 {_c.shape} != {cor12.shape}"
        cor12 = _c
        geom_override["corridor_tif"] = str(_p.relative_to(ROOT))
    if args.bed_tif:
        _p = Path(args.bed_tif)
        if not _p.is_absolute():
            _p = ROOT / _p
        with rasterio.open(_p) as _ds:
            _b = _ds.read(1).astype(np.float32)
        assert _b.shape == bed12.shape, f"bed-tif 形状 {_b.shape} != {bed12.shape}"
        bed12 = _b
        geom_override["bed_tif"] = str(_p.relative_to(ROOT))
    burn12 = np.where(cor12, dem0_12 - bed12, 0.0).astype(np.float32)
    if args.dscale != 1.0:
        # PLAN §15：满槽深 D 整体缩放。只缩放**烧槽下切量**（burn），不缩放
        # 未烧槽的天然 DEM；只降低不抬高（clip≥0）。bed-tif 提供的是未缩放的
        # 几何床面，这里统一施加 dscale，保证 E04-A 逐位复现基线。
        burn12 = np.clip(burn12 * float(args.dscale), 0.0, None).astype(np.float32)
        bed12 = (dem0_12 - burn12).astype(np.float32)
    burn = decimate(burn12, f, "mean")
    corfrac = decimate(cor12.astype(float), f, "mean")
    # 河床聚合（S11 预检修正）：50 m 网格对 12.5 m 取 16 子格**均值**会把河岸混进
    # 河床——实测宁明站 50 m 床面 88.53 m，而 S3 烧槽床面 85.35 m（+3.2 m）、
    # 在妙 +8 m。河槽变浅 → 输水能力下降 → 洪水波变慢（宁明峰现晚 10 h、
    # 县城晚 27 h）、漫滩壅高。**河槽格改用「走廊内 12.5 m 子格最小值」**
    # （保留深槽），漫滩格仍用均值。
    ny12, nx12 = bed12.shape[0] // f, bed12.shape[1] // f
    _c = cor12[:ny12 * f, :nx12 * f].reshape(ny12, f, nx12, f)
    _b = bed12[:ny12 * f, :nx12 * f].reshape(ny12, f, nx12, f)
    dem_mean50 = dem.copy()
    if args.bed_agg == "corridor_mean":
        # PLAN22 E04-C：河槽格判定 corfrac>=阈值；河槽床面取走廊内 12.5 m 子格均值
        # （不再取走廊最小床面），漫滩格仍取 16 子格均值。
        has_c = corfrac >= float(args.corfrac_threshold)
        _nsub = np.maximum(_c.sum(axis=(1, 3)), 1)
        bed_cmean = np.where(_c, _b, 0.0).sum(axis=(1, 3)) / _nsub
        bed_cmin = bed_cmean
        dem = np.where(has_c, bed_cmean, dem).astype(np.float32)
        _bed_agg_note = dict(
            method="PLAN22 E04-C：corfrac>=阈值 → 河槽格，床面取走廊内 12.5 m 子格均值；否则 16 子格均值",
            channel_fraction_threshold=float(args.corfrac_threshold),
            mean_50m_note="corridor_mean 变体，仅 PLAN22 结构试验使用")
    else:
        has_c = _c.any(axis=(1, 3))          # 只要 16 子格里有任一走廊格就算河槽格
        bed_cmin = np.where(_c, _b, np.inf).min(axis=(1, 3))
        bed_cmin = np.where(np.isfinite(bed_cmin), bed_cmin, dem)
    # 关键：**不能**用 corfrac>=0.25 判定「是否取深槽」。明江在县城以北很窄，
    # 50 m 格走廊占比常 <0.25，用 0.25 会退回未烧槽 DEM（81–88 m），把 12.5 m
    # 烧槽深槽（73.5 m）丢掉 → 明江被 8 m 门槛堵死（S11 corr5 实测：明江 t=144h
    # 只在 (9,619) 有 0.5 m 水，北边界 621–622 全干）。改为「有任一走廊子格即取
    # 走廊内最小床面」，保留烧槽深槽。
    dem = np.where(has_c, bed_cmin, dem).astype(np.float32)
    if args.bed_agg != "corridor_mean":
        _bed_agg_note = dict(
            method="50 m 格内有任一走廊（12.5 m）子格 → 取走廊内最小床面（保留烧槽深槽）；否则取 16 子格均值",
            why="均值聚合把河岸混入河床：宁明 50m 床面 88.53 vs S3 烧槽床面 85.35（+3.2 m）、"
                "在妙 +8 m；河槽变浅使洪水波传播偏慢、漫滩壅高",
            station_bed_50m={"宁明": [round(float(dem[746, 628]), 2),
                                    round(float(dem_mean50[746, 628]), 2)],
                             "县城": [round(float(dem[707, 364]), 2),
                                    round(float(dem_mean50[707, 364]), 2)]},
            mean_50m_note="mean 版本仅作对照，不用于模型")
    # 糙率/初场用走廊判定（ch_rough）；**边界段识别仍用 channel_mask**
    # （ch = chfrac>=0.5）：upa 是 12.5 m 逐格值，走廊边缘的 upa 很低，用走廊
    # 做边界会把「那堪上游」误选成 upa 921 的支流段（S11 实测），而正确段
    # rows 815–816 的 upa=3087。
    # 边界段识别用**走廊**掩膜（corfrac>=0.25）：channel_mask 的 `chfrac>=0.5`
    # 在边界行会漏掉窄河道——实测明江出口实际在 50 m 列 621，但 chfrac>=0.5 在
    # row 0 只认出 622–623，FREE 接不上湿河道（S11 实测：明江被挡住，县城壅到 17 m）。
    # 走廊掩膜能捕获窄河段（row 0 得 621–622），且与糙率分区同源。
    ch = corfrac >= 0.25
    ch_rough = ch
    n_fp12 = rasterio.open(ROOT / roughness_dir / "manning_floodplain_12.5.tif").read(1)
    fp_valid = (n_fp12 > 0).astype(float)
    fp_sum = decimate(np.where(n_fp12 > 0, n_fp12, 0.0), f, "mean")
    fp_cnt = decimate(fp_valid, f, "mean")
    fp_mean = np.where(fp_cnt > 1e-6, fp_sum / np.maximum(fp_cnt, 1e-6),
                       float(rcfg.get("default_n", 0.05)))
    ch_n = float(args.nc) if args.nc is not None else float(rcfg.get("channel_n", 0.035))
    assert 0.020 <= ch_n <= 0.050, "PLAN §15：n_c 只允许 0.030–0.050（0.020–0.030 仅作越界诊断）"
    man = np.where(ch_rough, ch_n * kc, fp_mean * kf).astype(np.float32)
    man_note = dict(
        method="12.5m 走廊（烧槽）占比≥0.25 → 河槽 n；否则漫滩面积均值；k_c/k_f 在 12.5m 施加",
        channel_fraction_threshold=0.25, k_c=kc, k_f=kf,
        channel_n=ch_n, channel_cells=int(ch_rough.sum()),
        manning_mean_channel=round(float(man[ch_rough].mean()), 4),
        manning_mean_floodplain=round(float(man[~ch_rough].mean()), 4),
        why="对 12.5m n 取 max 会把 51.6% 河槽格赋成漫滩 n；按 channel_mask 的 "
            "chfrac>=0.5 判定则只有 62% 主河槽拿到河槽 n（平均 0.0529），"
            "且 4 邻域不连通（S11 实测）")
    depth = decimate(rasterio.open(ROOT / channel_dir / "depth_12.5.tif").read(1), f, "mean")
    width = decimate(rasterio.open(ROOT / channel_dir / "width_12.5.tif").read(1), f, "mean")
    upa_12_full = rasterio.open(ROOT / channel_dir / "upa_12.5.tif").read(1)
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
    cl_full = rasterio.open(ROOT / channel_dir / "centerline_12.5.tif").read(1).astype(bool)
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
    burn = burn[:, :c_cut]; corfrac = corfrac[:, :c_cut]
    ny, nx = dem.shape

    # ---------- 上/下游与侧边界（按 upa 与边界配置） ----------
    t = Transformer.from_crs(32648, 4326, always_xy=True)

    def cell_xy(r, c):
        return tr.c + (c + 0.5) * res, tr.f - (r + 0.5) * res

    bci_lines = []
    bdy_series = {}
    manifest_extra = {}
    manifest_extra["bed_aggregation"] = _bed_agg_note
    manifest_extra["calibration_params"] = dict(
        n_c=ch_n, k_c=kc, k_f=kf, dscale=float(args.dscale),
        rain_kind=args.rain, source=args.source)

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
        u_max = float(np.max([u_by_row[r] for r in g]))
        seg_info.append(dict(rows=[int(g[0]), int(g[-1])],
                             upa_median=round(u_med, 1),
                             upa_max=round(u_max, 1),
                             dist=abs(u_max - st_upa)))
    # 按**段内最大 upa** 与边界站 upa 的接近度选段（中位数对段长敏感：
    # 走廊掩膜下明江段变成 rows 813–817、中位 upa 772，会误选 rows 966–967）。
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
    # 出口段判定阈值。**不能只取 upa≥20000 的主干流**：config/boundary.yaml §north
    # 明确写「cols 2487–2493（upa 6254）为明江汇入处，同属出流」。实测（corr 算例）
    # 该段（50 m 列 621–622）没设 FREE，明江被北边界挡住 → 县城水位壅到 17 m
    # （观测涨水仅 7.3 m）、峰现晚 27 h、NSE_rise=−0.58。所以：北边界**所有**
    # 有河槽的段都应是出流（明江汇入左江后同属出流），不再按 upa 过滤；
    # 东边界仍按 upa 过滤（那里还有支流/入流段，不能全开）。
    min_upa_out = float(bcfg.get("border_outlet_min_upa_km2", 20000.0))
    min_upa_north = float(bcfg.get("border_outlet_min_upa_north_km2", 3000.0))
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
            if u >= min_upa_north:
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

    # ---------- 初始场（非干格，平水面）----------
    # S8 写的「S3 设计断面深度 × 50%」若按格乘 burn（= dem0−bed）实现，会让横断面
    # 水面**倒置**（槽心低、岸边高）：smoke 实测第一步就出现 38 m 涌高与 8.5e6 m³
    # 虚假体积，E_mass 超限。修正：在最近中心线格上定参考水面
    # WSE_ref = bed_cl + frac·D，再 h = clip(WSE_ref − bed, 0, D)（走廊内，漫滩干）
    # → 横断面水面水平，且坑洼不超设计水深。frac 仍取 S8 的 0.5（半满槽）。
    # **初始场必须与【模型实际河床】一致（50 m 走廊最小值床面）**：S11 corr4 实测
    # 若仍用 12.5 m 河床算 h0，50 m 模型上水面不平，启动阶段多出 6.4 Mm³ 水体，
    # E_mass 从 0.00029 恶化到 0.0052（超 1e-3 门槛）。改为在 50 m 网格上：
    # 最近中心线格取 WSE_ref = bed50_cl + 0.5·D，h = clip(WSE_ref − bed50, 0, D)。
    from scipy.ndimage import distance_transform_edt
    cl12 = rasterio.open(ROOT / channel_dir / "centerline_12.5.tif").read(1).astype(bool)
    cl50 = decimate(cl12.astype(np.float32), f, "mean")[:, :c_cut] > 0
    _, ind50 = distance_transform_edt(~cl50, return_indices=True)
    Dprop50 = depth[ind50[0], ind50[1]]
    bed_cl50 = dem[ind50[0], ind50[1]]
    wse_ref50 = (bed_cl50 + 0.5 * Dprop50).astype(np.float32)
    h0 = np.clip(wse_ref50 - dem, 0.0, Dprop50).astype(np.float32)
    h0 = np.where(ch, h0, 0.0)
    h0 = np.where(np.isfinite(h0), h0, 0.0).astype(np.float32)
    ic_source = "flat_wse_half_bankfull"
    if args.start_wd:
        # PLAN §12.4：用事件起点前 48 h 恒定低流量跑到水位漂移 < 0.01 m/日 的末态
        # 作为 startfile。S11 实测 48 h 真实（被钳制）低流量**未达稳态**：县城
        # 24 h 7.53 m → 120 h 8.56 m，基准偏低约 1–4 m，使「涨水」被高估
        # （11.7 vs 观测 7.86 m）并推迟峰现。稳态预热由 scripts/09b_spinup.py 提供。
        sw, _ = read_asc_plain(args.start_wd)
        assert sw.shape == dem.shape, f"start-wd 形状 {sw.shape} != {dem.shape}"
        h0 = np.where(np.isfinite(sw), sw, 0.0).astype(np.float32)
        ic_source = f"steady_spinup:{Path(args.start_wd).name}"
    wet0 = h0 > 0.05
    init_stats = dict(
        n_wet=int(wet0.sum()), n_dry=int((~wet0).sum()),
        h_min=float(h0[wet0].min()) if wet0.any() else 0.0,
        h_median=float(np.median(h0[wet0])) if wet0.any() else 0.0,
        h_max=float(h0[wet0].max()) if wet0.any() else 0.0,
        frac=0.5,
        method=("平水面初场（50 m）：最近中心线格 WSE_ref = bed50_cl + 0.5·D，"
                "h = clip(WSE_ref − bed50, 0, D)，走廊内，漫滩干")
               if ic_source == "flat_wse_half_bankfull" else
               "稳态预热末态（PLAN §12.4）：scripts/09b_spinup.py 恒定低流量"
               "跑到漂移 < 0.01 m/日 的 res-*.wd",
        source=ic_source)
    assert init_stats["n_wet"] > 0, "初始场全干，违反 PLAN §12.4"

    # ---------- 降雨：按【裁剪后实际域】重算面平均（PLAN §11.7）----------
    # 关键：IMERG 逐格点场覆盖整个 AOI（0.75°×0.5°），而模型域在 S9 会向上游收缩。
    # 直接用全域面平均会把域外（那堪以东）的降雨摊到域内，造成系统性偏差。
    # 这里按裁剪后域的经纬度范围重新挑选 IMERG 格点并加权重算。
    # 先用【总降雨】做域内重算，再施加损失模型；不能直接对 net_*.rain 重算面平均
    # （那等于对"已扣损的降雨"再做加权，物理上无意义，且会与 full-AOI 不一致）。
    rain_total_series = read_rain_source(ev, args.source, "rain_total", n_hours,
                                         str(forcing_dir))
    rain_note = "file area-mean over full AOI（未重算）"
    grid_h = ROOT / forcing_dir / f"{ev}_{args.source}_grid_hourly_mm_h.npy"
    if args.source == "imerg" and grid_h.exists():
        meta = json.loads((ROOT / imerg_interim_dir / f"{ev}_aoi_meta.json").read_text())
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

    # ---------- stagefile：站点探针（S11 预检修正）----------
    # 旧版直接用站址原始经纬度投影点写 stagefile。实测宁明 80704000 原始点距河槽
    # 460 m（S3 `centerline_dist_m`），落在干滩上 → res.stage 恒为 0.0000。
    # 修正（PLAN §16.3）：以「站最近中心线格」为中心取 ±2 格窗口，把窗口内每个格
    # 都写成探针，后处理按「窗口内湿格最大水深」取值，**不取干格、不取远邻域**。
    # 同时保留原始锚点探针作诊断对照（不作评分依据）。
    sec = sites["events"][ev].get("validation_secondary") or []
    if isinstance(sec, str):
        sec = [sec]
    stages = [val_primary] + list(sec)
    cl_full12 = rasterio.open(ROOT / channel_dir / "centerline_12.5.tif").read(1).astype(bool)
    probe_meta = []
    stage_lines = []
    probes = []
    for sid in dict.fromkeys(stages):
        v = sites["stations"][sid]
        sx, sy = tf.transform(v["lon"], v["lat"])
        if not (tr.c <= sx <= tr.c + nx * res and tr.f - ny * res <= sy <= tr.f):
            continue
        _, r12, c12, _, _ = nearest_centerline_cell(cl_full12, tr12, v["lon"], v["lat"])
        r0, c0 = r12 // f, c12 // f
        snap_d = float(np.hypot((tr.c + (c0 + 0.5) * res) - sx,
                                (tr.f - (r0 + 0.5) * res) - sy))
        rc0 = min(max(int((tr.f - sy) / res), 0), ny - 1)
        cc0 = min(max(int((sx - tr.c) / res), 0), nx - 1)
        idxs = []
        for dr in range(-2, 3):
            for dc in range(-2, 3):
                rr, cc = r0 + dr, c0 + dc
                if 0 <= rr < ny and 0 <= cc < nx:
                    idxs.append(len(probes))
                    probes.append(dict(kind="window", station=sid, row=int(rr), col=int(cc)))
                    stage_lines.append(f"{tr.c + (cc + 0.5) * res:.2f} "
                                       f"{tr.f - (rr + 0.5) * res:.2f}")
        raw_idx = len(probes)
        probes.append(dict(kind="raw_anchor", station=sid, row=rc0, col=cc0))
        stage_lines.append(f"{sx:.2f} {sy:.2f}")
        probe_meta.append(dict(
            station=sid, name=v.get("name"), raw_xy=[round(sx, 2), round(sy, 2)],
            raw_cell=[rc0, cc0],
            center_cell=[int(r0), int(c0)], center_xy=[
                round(tr.c + (c0 + 0.5) * res, 2), round(tr.f - (r0 + 0.5) * res, 2)],
            snap_dist_m=round(snap_d, 1), window="±2 cells (5×5)",
            window_probe_indices=idxs, raw_probe_index=raw_idx,
            center_dem_m=round(float(dem[r0, c0]), 2)))
    manifest_extra["probes"] = dict(
        stations=probe_meta,
        note="窗口探针=站最近中心线格±2 格（5×5）；raw_anchor 仅诊断，不评分；"
             "取值=窗口内湿格(h>0.05m)最大水深（PLAN §16.3）")

    # ---------- 落盘 ----------
    if args.out_dir:
        d = Path(args.out_dir)
        if not d.is_absolute():
            d = ROOT / d
    else:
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
        write_json(d / "stage_probes.json", {
            "probes": probes, "stations": probe_meta,
            "note": "窗口探针=站最近中心线格±2 格（5×5）；raw_anchor 仅诊断，不评分；"
                    "取值=窗口内湿格(h>0.05m)最大水深（PLAN §16.3）"})

    # 初始步长：CUDA acc 的第一步用 `initial_tstep` 作为 max_dt（dt_field 初始为 0，
    # 首步不检查 CFL）；若 h0 较大而 initial_tstep 过大，第一步不守恒（smoke 实测
    # initial_tstep=5、h0 最大 5.8 m 时第一步多出 8.5e6 m³、E_mass 超限）。
    # 这里按 CFL 从初始最大水深反算安全首步，并留 10% 余量。
    cfl = 0.7
    hmax0 = float(np.nanmax(h0))
    dt0 = 0.9 * cfl * res / np.sqrt(9.81 * max(hmax0, 1e-3))
    dt0 = float(np.clip(round(dt0, 2), 0.1, 5.0))
    p = {
        "resroot": "res", "dirroot": ".",
        "DEMfile": "dem.asc", "manningfile": "manning.asc",
        "startfile": "start.wd", "bcifile": "model.bci", "bdyfile": "model.bdy",
        "rainfall": "net_rain.rain",
        "sim_time": str(int(n_hours * 3600)),
        "initial_tstep": f"{dt0:g}", "cfl": f"{cfl:g}",
        "depththresh": "1e-3", "massint": "60",
        "saveint": f"{args.saveint:g}",
        "maxint": str(int(n_hours * 3600)), "nodata_elevation": str(nodata),
        "drain_nodata": None,   # read_empty_param: 必须裸写
        "ascii_out": None,
        "output_precision": "3", "acceleration": None, "cuda": None,
    }
    if stage_lines:
        p["stagefile"] = "stage.stage"
    if args.qoutput:
        p["qoutput"] = None
    if args.elevoff:
        p["elevoff"] = None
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
        "manning_aggregation": man_note,
        "plan23_extension": {
            "terrain_dir": str(terrain_dir), "channel_dir": str(channel_dir),
            "roughness_dir": str(roughness_dir), "forcing_dir": str(forcing_dir),
            "imerg_interim_dir": str(imerg_interim_dir),
            "extent": {"ny": int(ny), "nx": int(nx), "res": res,
                       "xll": float(tr.c), "yll": float(tr.f - ny * res),
                       "top": float(tr.f)},
        },
        **manifest_extra,
        "plan22": {
            "experiment_id": args.plan22_exp,
            "variant_id": args.plan22_variant,
            "diagnostic_only": bool(args.diagnostic_only),
            "unique_change": args.unique_change,
            "geometry_override": geom_override,
        } if (args.plan22_exp or args.diagnostic_only) else None,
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
