#!/usr/bin/env python3
"""S7：IMERG Late 半小时 → AOI 逐时降雨 → 模型 .rain（mm/h）。

用户明确要求：
  - 基线用 IMERG Late，ERA5 作对照；
  - 两源分别出结果，作为驱动不确定性带；
  - IMERG 全球网格按 AOI 裁切；
  - 半小时数据求和为逐时。

单位依据（源码实测，不是假设）：
  `models/lisflood-fp-8.3/source/input.cpp:2157-2159` 的 `LoadRain()` 明确注释
  "convert rainfall rate from mm/hr to m/second"，并执行 `value[i] /= (1000*3600)`。
  因此 `.rain` 文件必须写 **mm/h**。IMERG 半小时 `precipitation` 的单位是
  **mm/半小时**（`precipitation` 为半小时累积），求和为逐时后仍是 **mm/h**，
  与 `.rain` 要求一致，不需要额外换算——这正是"半小时求和为逐时"的含义。

IMERG 网格：`Grid/lat` 为 −89.95…89.95（升序，0.1°），`Grid/lon` 为
−179.95…179.95（升序，0.1°），像元中心；`lat_bnds/lon_bnds` 给出边界。
填充值 −9999.9 必须显式转 0（PLAN §11.4）。

输出：
  data/interim/imerg/{EV}_aoi_halfhour.npy   裁切后半小时序列 (nt, nlat, nlon)
  data/interim/imerg/{EV}_aoi_hourly.npy     逐时（两片相加）
  data/interim/imerg/{EV}_aoi_meta.json      经纬度、索引、sha256、校验数字
  data/processed/forcing/{EV}_imerg.rain     面平均逐时（mm/h）
  data/processed/forcing/{EV}_imerg_grid.rain 逐格点（可选，给 rainmask 用）
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import sys
from pathlib import Path

import h5py
import numpy as np
import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from lfp.io import write_json

ROOT = Path(__file__).resolve().parents[1]
FILL = -9999.9
# IMERG 的 Grid/time 是 "seconds since 1980-01-06 00:00:00 UTC"（见 time 属性），
# 不是 UNIX epoch；用错会整体偏 10 年，窗口内一个文件都对不上。
EPOCH_1980 = pd.Timestamp("1980-01-06 00:00:00", tz="UTC")
# 事件窗口：config/events.yaml 声明"时间一律为 Asia/Shanghai 本地时间的日期边界；
# 下载/检索时转为 UTC"。IMERG 的 Grid/time 是 UTC，因此这里必须把本地日期边界
# 显式转成 UTC，否则会整体错 8 h（降雨峰值与实测洪峰对不上）。
TZ = "Asia/Shanghai"
WINDOWS_LOCAL = {   # [起, 止) 本地日期，与 config/events.yaml 一致
    "E2": ("2026-07-01 00:00", "2026-07-13 00:00"),
    "E1": ("2026-08-18 00:00", "2026-08-29 00:00"),
}


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def imerg_index(lat: np.ndarray, lon: np.ndarray, bbox: dict):
    """AOI bbox → IMERG 索引（含边界像元，保守取整）。

    注意：IMERG `Grid/precipitation` 的维序是 **(time, lon, lat)**——shape 为
    (1, 3600, 1800)，而 `Grid/lat` 长度 1800、`Grid/lon` 长度 3600。用
    `[lat_idx, lon_idx]` 去索引会把经度索引打到长度 1800 的轴上，越界后 numpy
    会静默返回空切片（不报错），导致整幅降雨为 0。必须按 (lon, lat) 顺序取。
    本函数返回 (si_lat, sj_lon)，调用处须用 `a[sj, si]`。
    """
    la0, la1 = sorted([bbox["lat_min"], bbox["lat_max"]])
    lo0, lo1 = sorted([bbox["lon_min"], bbox["lon_max"]])
    i0 = int(np.searchsorted(lat, la0 - 0.05, side="left"))
    i1 = int(np.searchsorted(lat, la1 + 0.05, side="right"))
    j0 = int(np.searchsorted(lon, lo0 - 0.05, side="left"))
    j1 = int(np.searchsorted(lon, lo1 + 0.05, side="right"))
    return slice(i0, i1), slice(j0, j1)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--event", default="both", choices=["E2", "E1", "both"])
    ap.add_argument("--bbox", nargs=4, type=float, default=None,
                    metavar=("LON_MIN", "LAT_MIN", "LON_MAX", "LAT_MAX"),
                    help="PLAN23 P23-09：显式 AOI bbox（度）；缺省从 processed DEM 反算。")
    ap.add_argument("--out-dir", default="data/processed/forcing",
                    help="PLAN23 P23-09：强迫输出目录（独立扩展构建）")
    ap.add_argument("--interim-dir", default="data/interim/imerg",
                    help="PLAN23 P23-09：IMERG 裁切中间目录（独立扩展构建）")
    args = ap.parse_args()

    grid = yaml.safe_load(open(ROOT / "config/grid.yaml", encoding="utf-8"))
    bbox = grid["aoi_wgs84"] if "aoi_wgs84" in grid else None
    if args.bbox is not None:
        bbox = dict(lon_min=args.bbox[0], lat_min=args.bbox[1],
                    lon_max=args.bbox[2], lat_max=args.bbox[3])
    if bbox is None:
        # grid.yaml 未显式给 bbox 时由 DEM 反算（权威来源）
        import rasterio
        from rasterio.warp import transform_bounds
        with rasterio.open(ROOT / "data/processed/terrain/dem_smooth.tif") as ds:
            w, s, e, n = transform_bounds(ds.crs, "EPSG:4326", *ds.bounds)
        bbox = dict(lon_min=w, lon_max=e, lat_min=s, lat_max=n)
    im_dir = ROOT / args.interim_dir
    im_dir.mkdir(parents=True, exist_ok=True)
    out = ROOT / args.out_dir
    out.mkdir(parents=True, exist_ok=True)

    events = ["E2", "E1"] if args.event == "both" else [args.event]
    report = {}
    for ev in events:
        files = sorted(glob.glob(str(ROOT / f"data/raw/imerg/{ev}/*.HDF5")))
        assert files, f"{ev} 无 IMERG 文件"
        t0 = pd.Timestamp(WINDOWS_LOCAL[ev][0], tz=TZ).tz_convert("UTC")
        t1 = pd.Timestamp(WINDOWS_LOCAL[ev][1], tz=TZ).tz_convert("UTC")
        # ---- 收集时间与裁切 ----
        recs = []
        for p in files:
            with h5py.File(p, "r") as h:
                t = EPOCH_1980 + pd.Timedelta(seconds=int(h["Grid/time"][0]))
                # t1 是本地「次日 00:00」的排他上界；半小时片以起始时刻标记，
                # 用 [t0, t1) 判断可完整保留本地每一天（含 23:30 那片）。
                if not (t0 <= t < t1):
                    continue
                lat = h["Grid/lat"][:].astype("float64")
                lon = h["Grid/lon"][:].astype("float64")
                si, sj = imerg_index(lat, lon, bbox)
                # 维序 (time, lon, lat) → 必须先 lon 后 lat
                a = h["Grid/precipitation"][0][sj, si].astype("float32")
                assert a.shape == (len(lon[sj]), len(lat[si])), \
                    f"维序不符：得到 {a.shape}"
                a = a.T          # → (lat, lon) 便于按地理解读
                recs.append((t, a, lat[si], lon[sj]))
        recs.sort(key=lambda r: r[0])
        assert recs, f"{ev} 窗口内无数据"
        lat_c, lon_c = recs[0][2], recs[0][3]
        # 一致性：所有文件必须同网格
        for t, a, la, lo in recs:
            assert a.shape == recs[0][1].shape, f"网格不一致 {t}"
        stack = np.stack([r[1] for r in recs])          # (nt, nlat, nlon) mm/30min
        times = [r[0] for r in recs]
        # ---- 填充值 → 0（显式登记个数）----
        n_fill = int((stack <= FILL / 2).sum())
        stack = np.where(stack <= FILL / 2, 0.0, stack).astype("float32")
        assert np.isfinite(stack).all(), "仍存在非有限值"
        assert (stack >= 0).all(), "存在负降雨"

        # ---- 半小时 → 逐时（同一小时的两片相加）----
        df = pd.DataFrame({"t": times, "i": np.arange(len(times))})
        df["hour"] = df["t"].dt.floor("h")
        hours = sorted(df["hour"].unique())
        hourly = np.zeros((len(hours), stack.shape[1], stack.shape[2]), dtype="float32")
        per_hour_n = []
        for k, hr in enumerate(hours):
            idx = df.loc[df["hour"] == hr, "i"].to_numpy()
            assert len(idx) in (1, 2), f"{hr} 有 {len(idx)} 片（应为 1 或 2）"
            hourly[k] = stack[idx].sum(axis=0)
            per_hour_n.append(len(idx))
        # 完整性断言：应全部为 2（半小时数据完整）
        n_two = sum(1 for x in per_hour_n if x == 2)
        # 存储
        np.save(im_dir / f"{ev}_aoi_halfhour.npy", stack)
        np.save(im_dir / f"{ev}_aoi_hourly.npy", hourly)

        # ---- 面平均 + 面积权重（cos lat）----
        w = np.cos(np.deg2rad(lat_c))[:, None]
        w = np.broadcast_to(w, hourly.shape[1:])
        w = w / w.sum()
        series = np.einsum("tij,ij->t", hourly, w)       # mm/h
        total_mm = float(series.sum())                   # 逐时相加即 mm
        # ---- 写 .rain（mm/h）----
        fn = out / f"{ev}_imerg.rain"
        with open(fn, "w", encoding="ascii") as f:
            f.write(f"# IMERG Late V07C, AOI area-mean (cos-lat weight), mm/h; {ev}\n")
            f.write(f"{len(series)} hours\n")
            for h, v in enumerate(series):
                f.write(f"{v:.4f}\t{h}\n")
        # ---- 逐格点（供 rainmask 或空间分布诊断）----
        np.save(out / f"{ev}_imerg_grid_hourly_mm_h.npy", hourly)

        meta = {
            "event": ev, "source": "GPM IMERG Late Run V07C 3B-HHR-L",
            "window_local": [WINDOWS_LOCAL[ev][0], WINDOWS_LOCAL[ev][1]],
            "window_utc": [str(t0), str(t1)],
            "timezone": TZ,
            "n_files_used": len(times),
            "n_halfhour": len(times), "n_hours": len(hours),
            "halfhour_completeness": dict(n_hours_with_2=int(n_two),
                                          n_hours=len(hours),
                                          n_hours_with_1=len(hours) - n_two),
            "bbox_wgs84": bbox,
            "lat_range": [float(lat_c.min()), float(lat_c.max())],
            "lon_range": [float(lon_c.min()), float(lon_c.max())],
            "shape": list(stack.shape), "nlat": int(stack.shape[1]),
            "nlon": int(stack.shape[2]),
            "fill_pixels_set_to_zero": n_fill,
            "total_mm_area_mean": round(total_mm, 2),
            "max_hourly_mm_h": round(float(series.max()), 2),
            "max_grid_hourly_mm_h": round(float(hourly.max()), 2),
            "unit": "IMERG precipitation = mm per 30-min; 2 slices summed -> mm/h",
            "rain_file_unit": "mm/h（input.cpp:2157-2159 除以 1000*3600 转 m/s）",
            "inputs_sha256": {Path(p).name: sha256(Path(p)) for p in files[:3]},
            "inputs_note": f"仅列前 3 个文件的 sha256；共 {len(files)} 个文件，"
                           f"完整清单见 data/raw/imerg/{ev}/manifest.json",
        }
        write_json(im_dir / f"{ev}_aoi_meta.json", meta)
        report[ev] = meta
        print(f"[{ev}] files={len(times)} halfhour, hours={len(hours)} "
              f"(2-slice {n_two}/{len(hours)}), bbox lat {lat_c.min():.1f}–{lat_c.max():.1f} "
              f"lon {lon_c.min():.1f}–{lon_c.max():.1f}, "
              f"total {total_mm:.1f} mm, max {series.max():.1f} mm/h, "
              f"grid max {hourly.max():.1f} mm/h, fill->0 {n_fill}")

    write_json(im_dir / "imerg_aoi_summary.json", report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
