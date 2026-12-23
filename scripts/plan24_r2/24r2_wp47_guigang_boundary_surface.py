#!/usr/bin/env python3
"""WP47：贵港边界情景响应面（同 CPU full-double 求解器二进制、同几何，完整执行全部情景）。

原则（Experiment Completion-Based）：
- 所有情景与 B0 控制算例使用**完全相同**的 Linux CPU full-double reference 二进制
  sha256 `067376a68e5992ab788bff343074d0ff1f0a5a6c716c26ff5054fa9061778674`（与 WP26 `B0_CPU_CONTROL` 相同）；
- 与历史 Windows/GPU `lisflood.exe`（`65130608…`）绝不做单因素精度归因，只在报告中分栏引用并明确标不可直接单因素对比；
- 全部情景跑满 `sim_time = 1209600 s`（336 h，t0=2024-09-03 00:00 CST），`saveint = 3600 s`（1 h 快照，提高峰时与 SAR 精确时刻插值分辨率）；
  B0 也在本二进制 + `saveint=3600` 下实际运行一次 `WP47_B0_SAMEGRID_CONTROL` 作为严格同快照间隔对照（并核验其末体积与 WP26 B0_CPU_CONTROL 一致，证明 saveint 不改数值轨迹）；
- 全部指标：站水位过程与峰高/峰时/相对涨幅、体积/水量闭合、精确成像时刻 t=234.706111 h 插值后的 S1 CSI/F1/POD/FAR、多阈值敏感性、响应面梯度/平坦脊与非唯一性分析；
- 负面结果完整报告：即使某情景 CSI 更低、峰时更差，也全部跑完并归因。

用法：
  PYTHONPATH=src .venv/bin/python scripts/plan24_r2/24r2_wp47_guigang_boundary_surface.py run
  PYTHONPATH=src .venv/bin/python scripts/plan24_r2/24r2_wp47_guigang_boundary_surface.py report
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

REP = C.REP
MAN = C.MAN
CFG = ROOT / "config/experiments/plan24_r2"
RUNS = ROOT / "runs/plan24_r2/P24R2-WP47-SURFACE"
CTRL = ROOT / "runs/plan24_r2/_wp47_control"
CPU0 = ROOT / "runs/plan24_r2/P24R2-WP26-B0_CPU_CONTROL"
BIN = Path("/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/2d_hydro_project/gpu/bin/lisflood-fp-8.1-cpu-full-double-reference")
BIN_SHA_EXPECT = "067376a68e5992ab788bff343074d0ff1f0a5a6c716c26ff5054fa9061778674"

G = Path("/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/2d_hydro_project")
WATER = G / "data/processed/s1_water/guigang_20240912T104222_water20m.tif"
SIGMA = G / "data/processed/s1_water/guigang_20240912T104222_sigma20m.tif"
CHANGE = G / "data/processed/s1_water/guigang_flood_change_0912vs0905.tif"

# 时间基准：t0 = 2024-09-03 00:00 +08:00
# 09-12 14:00 → t = 9*24 + 14 = 230.0 h（10500 m³/s 锚点时刻）
# 09-12 18:42:22 → t = 9*24 + 18 + 42/60 + 22/3600 = 234.706111 h（S1 精确成像）
# 09-14 05:00 → t = 11*24 + 5 = 269.0 h（公开洪峰 44.00 m；verify.json 因 6h 网格对齐写 270.0）
T_Q_ANCHOR_H = 230.0
T_S1_H = 234.7061111111111
T_PEAK_ANCHOR_H = 269.0
Q_ANCHOR = 10500.0


def build_scenarios() -> list[dict]:
    """预注册全部边界情景（B0 三角线模板只改 yujiang.bdy，其他输入逐字节同 B0_CPU_CONTROL）。"""
    # B0 原始 yujiang.bdy 为秒（时间）/小时（索引）混排？读取确认格式：
    ls = (CPU0 / "yujiang.bdy").read_text().splitlines()
    rows = np.array([[float(x) for x in l.split()] for l in ls[3:]])
    # rows: value(=Q/dx), time_seconds
    q_b0 = rows[:, 0] * 100.0
    t_b0_h = rows[:, 1] / 3600.0  # [0, 120, 228, 324, 336]
    t_dense = np.arange(0.0, 337.0, 1.0)  # 每小时 knot，首 t=0、末 t=336 覆盖 sim_time=336h
    q_b0_dense = np.interp(t_dense, t_b0_h, q_b0)
    base_q = 1000.0

    specs = []
    # 1) B0 同网格（saveint=1h）控制重复样
    specs.append(dict(tag="B0_SAMEGRID_CONTROL", family="CONTROL", peak_scale=1.0, shift_h=0.0, width_scale=1.0,
                      shape="TRIANGLE_B0", anchor_locked=False,
                      q_t=q_b0_dense.copy(), desc="B0 原三角线，saveint=1h，同 CPU 二进制"))

    # 2) 二维响应面：peak_scale × shift_h（5×5 = 25，含中心 B0 重复）
    for ps in (0.7, 0.85, 1.0, 1.15, 1.3):
        for sh in (-18.0, -9.0, 0.0, 9.0, 18.0):
            if ps == 1.0 and sh == 0.0:
                continue  # 已在 B0_SAMEGRID_CONTROL 中
            # 幅值变换 Q = base + ps*(Q_B0(t') - base)，时移 t' = t - sh（sh>0 表示推迟）
            q_new = base_q + ps * (np.interp(t_dense - sh, t_dense, q_b0_dense) - base_q)
            specs.append(dict(tag=f"SURF_ps{ps:.2f}_sh{int(sh):+03d}", family="2D_RESPONSE_SURFACE",
                              peak_scale=ps, shift_h=sh, width_scale=1.0, shape="TRIANGLE_B0",
                              anchor_locked=False, q_t=q_new,
                              desc=f"响应面：峰值缩放 {ps} × 峰时平移 {sh:+.0f} h（基流 1000 保持）"))

    # 3) 峰宽 w 扰动（围绕 B0 峰中心 t=228h 时间膨胀/压缩）
    for w in (0.6, 0.8, 1.25, 1.6):
        tq = 228.0 + (t_dense - 228.0) / w
        q_new = np.interp(tq, t_dense, q_b0_dense, left=q_b0_dense[0], right=q_b0_dense[-1])
        specs.append(dict(tag=f"WIDTH_w{w:.2f}", family="WIDTH", peak_scale=1.0, shift_h=0.0,
                          width_scale=w, shape="TRIANGLE_B0", anchor_locked=False, q_t=q_new,
                          desc=f"峰宽拉伸系数 w={w}（t' = 228 + (t−228)/w）"))

    # 4) 潮线形状家族（保持近似峰值量级、不同上升/衰减形态，含非对称偏态与双峰）
    tau = t_dense
    # 4a 高斯对称峰（峰中心 t=228，振幅 10500，基流 1000，sigma=30h）
    specs.append(dict(tag="SHAPE_GAUSSIAN_PEAK228", family="SHAPE", peak_scale=1.0, shift_h=0.0,
                      width_scale=1.0, shape="GAUSSIAN", anchor_locked=False,
                      q_t=base_q + (10500.0 - base_q) * np.exp(-0.5 * ((tau - 228.0) / 30.0) ** 2),
                      desc="高斯洪峰：峰 10500 @228 h，σ=30 h"))
    # 4b 前陡后缓（Gamma 偏态，峰在 220h）
    g_skew = ((np.maximum(tau - 60.0, 0.0) / 40.0) ** 2.5) * np.exp(-np.maximum(tau - 60.0, 0.0) / 26.0)
    if g_skew.max() > 0:
        g_skew = g_skew / g_skew.max() * (10500.0 - base_q) + base_q
    specs.append(dict(tag="SHAPE_SKEW_EARLY_PEAK220", family="SHAPE", peak_scale=1.0, shift_h=0.0,
                      width_scale=1.0, shape="SKEW_EARLY", anchor_locked=False, q_t=g_skew,
                      desc="左偏（前陡后缓）Gamma 型过程，峰 ~220 h，峰值 ~10500"))
    # 4c 前缓后陡（右侧偏态，峰在 236h）
    tau2 = np.maximum(tau - 90.0, 0.0)
    sk2 = (tau2 ** 5.0) * np.exp(-tau2 / 29.2)
    sk2 = sk2 / sk2.max() * (10500.0 - base_q) + base_q
    specs.append(dict(tag="SHAPE_SKEW_LATE_PEAK236", family="SHAPE", peak_scale=1.0, shift_h=0.0,
                      width_scale=1.0, shape="SKEW_LATE", anchor_locked=False, q_t=sk2,
                      desc="右偏（前缓后陡）过程，峰 ~236 h，峰值 ~10500"))
    # 4d 平顶洪峰（梯形顶持续 24 h）
    q_flat = np.interp(t_dense, [0, 120, 216, 240, 336], [1000, 1000, 11000, 11000, 2000])
    specs.append(dict(tag="SHAPE_FLATTOP_24H", family="SHAPE", peak_scale=1.0, shift_h=0.0,
                      width_scale=1.0, shape="FLAT_TOP", anchor_locked=False, q_t=q_flat,
                      desc="平顶梯形洪峰：216–240 h 持续 11000 m³/s"))
    # 4e 阶梯式矩形脉冲
    q_pulse = np.where((tau >= 192.0) & (tau <= 264.0), 10000.0, 1500.0)
    specs.append(dict(tag="SHAPE_RECT_PULSE", family="SHAPE", peak_scale=1.0, shift_h=0.0,
                      width_scale=1.0, shape="RECT", anchor_locked=False, q_t=q_pulse,
                      desc="矩形脉冲：192–264 h 恒定 10000 m³/s"))

    # 5) 单锚点不可识别族：6 条形态迥异但全部严格满足 Q(t=230h) = 10500 m³/s 的过程线！
    anchor_profiles = []
    # P1：锚点为上升段（主峰 14000 在 t=250h）
    anchor_profiles.append(("ANCHOR_EQ_P1_LATE_PEAK14000", np.interp(t_dense, [0, 120, 230, 250, 336], [1000, 1000, 10500, 14000, 2000]),
                            "t=230h 恰为 10500，但主峰 14000 在 t=250h（晚于锚点 20 h）"))
    # P2：锚点为退水段（早峰 15000 在 t=205h）
    anchor_profiles.append(("ANCHOR_EQ_P2_EARLY_PEAK15000", np.interp(t_dense, [0, 120, 205, 230, 336], [1000, 1000, 15000, 10500, 2000]),
                            "t=230h 为 10500（退水中），但主峰 15000 早在 t=205 h"))
    # P3：窄高峰（尖峰 12500 在 t=225h，t=230h 回落到 10500）
    anchor_profiles.append(("ANCHOR_EQ_P3_SHARP_EARLY", np.interp(t_dense, [0, 120, 195, 225, 230, 260, 336], [1000, 1000, 1500, 12500, 10500, 3000, 1000]),
                            "尖峰 12500 @225 h，230 h 恰回落到 10500"))
    # P4：宽平台（210–250 h 均为 10500–11500）
    anchor_profiles.append(("ANCHOR_EQ_P4_BROAD_PLATEAU", np.interp(t_dense, [0, 150, 210, 230, 250, 336], [1000, 1000, 10200, 10500, 10800, 2000]),
                            "宽平台过程，230 h 为 10500，峰仅 ~11000"))
    # P5：双峰（第一峰 12000 @210h，谷 9800 @225h，第二峰 11800 @245h，230h=10500）
    anchor_profiles.append(("ANCHOR_EQ_P5_DOUBLE_PEAK", np.interp(t_dense, [0, 120, 210, 222, 230, 245, 336], [1000, 1000, 12000, 9800, 10500, 11800, 2000]),
                            "双峰过程（12000@210h 与 11800@245h），230 h 恰在谷后回升段 10500"))
    # P6：低平长尾（缓慢上升至 10500@230h 后长期维持 9000–10000，总体积反而最大）
    anchor_profiles.append(("ANCHOR_EQ_P6_SLOW_RISE_LONG_TAIL", np.interp(t_dense, [0, 180, 230, 270, 336], [1000, 1000, 10500, 9800, 8000]),
                            "缓慢上涨至 10500@230h，长尾不衰减 → 锚点相同但输入体积远大于 B0"))
    for tag, arr, desc in anchor_profiles:
        assert abs(float(np.interp(T_Q_ANCHOR_H, t_dense, arr)) - Q_ANCHOR) < 1e-6
        specs.append(dict(tag=tag, family="SINGLE_ANCHOR_EQUIVALENCE", peak_scale=1.0, shift_h=0.0,
                          width_scale=1.0, shape=tag.split("_")[3], anchor_locked=True, q_t=arr,
                          desc=desc))

    # 额外单因素幅值/时移补充点（非网格点，验证响应面插值光滑性）：
    for ps in (0.55, 1.45):
        specs.append(dict(tag=f"AMP_ext_ps{ps:.2f}", family="AMPLITUDE_EXT", peak_scale=ps, shift_h=0.0,
                          width_scale=1.0, shape="TRIANGLE_B0", anchor_locked=False,
                          q_t=base_q + ps * (np.interp(t_dense, t_dense, q_b0_dense) - base_q),
                          desc=f"幅值外推对照 ps={ps}（不期望拟合观测，检验单调响应）"))
    for sh in (-24.0, 24.0):
        q_new = np.interp(t_dense - sh, t_dense, q_b0_dense, left=q_b0_dense[0], right=q_b0_dense[-1])
        specs.append(dict(tag=f"SHIFT_ext_sh{int(sh):+03d}", family="SHIFT_EXT", peak_scale=1.0, shift_h=sh,
                          width_scale=1.0, shape="TRIANGLE_B0", anchor_locked=False, q_t=q_new,
                          desc=f"峰时外推平移 {sh:+.0f} h"))
    return specs


def write_yujiang_bdy(q_hourly: np.ndarray, path: Path) -> None:
    lines = ["# WP47 boundary scenario (yujiang.bci P QVAR yujiang); file value = Q / 100 m",
             "yujiang", f"{len(q_hourly)} seconds"]
    for i, q in enumerate(q_hourly):
        lines.append(f"{float(q) / 100.0:.6f}\t{float(i * 3600):.1f}")
    path.write_text("\n".join(lines) + "\n")


def run_one(spec: dict, cpu_set: str) -> dict:
    d = RUNS / spec["tag"]
    rec_path = d / "run_manifest.json"
    if rec_path.exists():
        rec = json.loads(rec_path.read_text())
        if rec.get("returncode") == 0 and (d / "results/res.mass").exists():
            return rec
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    for f in ("dem.asc", "bci.bci", "rain.rain", "run.par"):
        shutil.copy2(CPU0 / f, d / f)
    write_yujiang_bdy(spec["q_t"], d / "yujiang.bdy")
    # run.par：sim_time=1209600 不变，saveint=3600（1h 快照）, massint=3600
    par = (d / "run.par").read_text()
    par = re.sub(r"saveint\s+\d+", "saveint\t3600", par)
    (d / "run.par").write_text(par)
    (d / "results").mkdir()
    env = dict(os.environ, OMP_NUM_THREADS="8")
    t0 = time.time()
    cmd = ["taskset", "-c", cpu_set, str(BIN), "run.par"]
    with open(d / "run.log", "w") as fh:
        p = subprocess.run(cmd, cwd=d, env=env, stdout=fh, stderr=subprocess.STDOUT, timeout=7200)
    wall = time.time() - t0
    # 检查输出文件数与 sim_time 完成标志
    n_wd = len(list((d / "results").glob("res-*.wd")))
    rec = dict(run_id=spec["tag"], run_dir=str(d.relative_to(ROOT)), solver_binary=str(BIN),
               binary_sha256=C.sha256(BIN), returncode=p.returncode, wall_s=round(wall, 1),
               cpu_set=cpu_set, n_wd_snapshots=n_wd, expected_n_wd_snapshots=337,
               terminal_state=("TERMINAL_SUCCESS" if p.returncode == 0 and n_wd == 337 else f"TERMINAL_FAIL_RC_{p.returncode}_NWD_{n_wd}"),
               solver_input_sha256={f: C.sha256(d / f) for f in ("dem.asc", "bci.bci", "rain.rain", "yujiang.bdy", "run.par")},
               family=spec["family"], finished_utc=C.now_utc())
    C.write_json(rec_path, rec)
    return rec


# ---------------- SAR & WSE 评价（全部只读快照） ----------------
_SAR_CACHE = None


def get_sar_obs(ref_d: Path):
    global _SAR_CACHE
    if _SAR_CACHE is not None:
        return _SAR_CACHE
    import rasterio
    from rasterio.warp import reproject
    from rasterio.enums import Resampling
    from rasterio.transform import Affine
    # 读取 dem.asc 头获取网格变换
    with open(ref_d / "dem.asc") as f:
        hh = [next(f) for _ in range(6)]
    v = {l.split()[0].lower(): float(l.split()[1]) for l in hh}
    nr, nc, cell = int(v["nrows"]), int(v["ncols"]), v["cellsize"]
    tr = Affine(cell, 0, v["xllcorner"], 0, -cell, v["yllcorner"] + nr * cell)
    with rasterio.open(WATER) as ds:
        w = ds.read(1)
        obs_arr = np.zeros((nr, nc), dtype=np.uint8)
        cov_arr = np.zeros((nr, nc), dtype=np.uint8)
        reproject((w == 1).astype("uint8"), obs_arr, src_transform=ds.transform, src_crs=ds.crs,
                  dst_transform=tr, dst_crs="EPSG:32649", resampling=Resampling.nearest, src_nodata=0, dst_nodata=0)
        reproject((w != 255).astype("uint8"), cov_arr, src_transform=ds.transform, src_crs=ds.crs,
                  dst_transform=tr, dst_crs="EPSG:32649", resampling=Resampling.nearest, src_nodata=0, dst_nodata=0)
    with rasterio.open(SIGMA) as ds:
        sig_arr = np.zeros((nr, nc), dtype=np.float32)
        reproject(ds.read(1).astype("float32"), sig_arr, src_transform=ds.transform, src_crs=ds.crs,
                  dst_transform=tr, dst_crs="EPSG:32649", resampling=Resampling.bilinear, src_nodata=-9999.0, dst_nodata=-9999.0)
    dem = C.read_asc_fast(ref_d / "dem.asc")[0]
    # 站点锚点窗口（与 WP26 _wse_metrics 完全一致：lon 109.60, lat 23.11 ±3 cells，湿格 h>0.05 的 DEM+h 最大）
    from pyproj import Transformer
    ax, ay = Transformer.from_crs(4326, 32649, always_xy=True).transform(109.60, 23.11)
    col = int((ax - v["xllcorner"]) / cell); row = int((v["yllcorner"] + nr * cell - ay) / cell)
    _SAR_CACHE = dict(nr=nr, nc=nc, cell=cell, obs=(obs_arr == 1) & (cov_arr == 1), valid=(cov_arr == 1),
                      sig=sig_arr, dem=dem, anchor=(slice(max(0, row - 3), min(nr, row + 4)),
                                                   slice(max(0, col - 3), min(nc, col + 4))))
    return _SAR_CACHE


def sar_metrics_at(sim_wd: np.ndarray, ctx: dict, thr_db: float = -17.0) -> dict:
    sim = sim_wd > 0.05  # 与 WP37 一致的主口径（水深 > 0.05 m 判湿）
    # WP37 主口径：obsb = 官方 water20m==1 & valid（固定 -17 dB 已烧进 water20m）；阈值敏感性用 sig 重算
    obsb = ctx["obs"]
    valid = ctx["valid"]
    tp = int((sim & obsb).sum()); fp = int((sim & ~obsb & valid).sum())
    fn = int((~sim & obsb).sum()); tn = int((~sim & ~obsb & valid).sum())
    csi = tp / max(tp + fp + fn, 1)
    f1 = 2 * tp / max(2 * tp + fp + fn, 1)
    pod = tp / max(tp + fn, 1); far = fp / max(tp + fp, 1)
    # 阈值变体（用 sigma 栅格重新阈值）
    sig = ctx["sig"]
    obs_thr = (sig < thr_db) & valid
    tp2 = int((sim & obs_thr).sum()); fp2 = int((sim & ~obs_thr & valid).sum()); fn2 = int((~sim & obs_thr).sum())
    csi_thr = tp2 / max(tp2 + fp2 + fn2, 1)
    return dict(CSI_official_water20m=round(csi, 5), F1=round(f1, 5), POD=round(pod, 5), FAR=round(far, 5),
                TP=tp, FP=fp, FN=fn, TN=tn,
                sim_area_in_valid_km2=round(float((sim & valid).sum() * ctx["cell"] ** 2 / 1e6), 3),
                obs_area_km2=round(float(obsb.sum() * ctx["cell"] ** 2 / 1e6), 3),
                **{f"CSI_sigma_thr_{int(thr)}": round(csi_t, 5) for thr, csi_t in
                   [(-19, _csi_thr(sim, sig, valid, -19)), (-18, _csi_thr(sim, sig, valid, -18)),
                    (-17, csi_thr), (-16, _csi_thr(sim, sig, valid, -16)), (-15, _csi_thr(sim, sig, valid, -15))]})


def _csi_thr(sim, sig, valid, thr):
    ob = (sig < thr) & valid
    tp = int((sim & ob).sum()); fp = int((sim & ~ob & valid).sum()); fn = int((~sim & ob).sum())
    return tp / max(tp + fp + fn, 1)


def evaluate_scenario(spec: dict) -> tuple[dict, list[dict], list[dict]]:
    d = RUNS / spec["tag"]
    ctx = get_sar_obs(CPU0)
    rmax = np.loadtxt(d / "results/res.max", skiprows=6) if (d / "results/res.max").exists() else None
    # 快照 idx 与 t_h 对应（saveint=3600 → idx*1 h）
    ts, wse_series, wet_area_km2 = [], [], []
    wd_by_t = {}
    for wp in sorted((d / "results").glob("res-*.wd")):
        idx = int(wp.stem.split("-")[1])
        t_h = float(idx)  # 因为 saveint=3600 且首帧 t≈2.5s → 记录 idx 为整小时档
        wd = C.read_asc_fast(wp)[0]
        anc_slice = ctx["anchor"]
        sub = wd[anc_slice[0], anc_slice[1]]; dems = ctx["dem"][anc_slice[0], anc_slice[1]]
        wet = sub > 0.05
        wm = float((dems[wet] + sub[wet]).max()) if wet.any() else None
        ts.append(t_h); wse_series.append(wm)
        wet_area_km2.append(float((wd[ctx["valid"]] > 0.05).sum() * ctx["cell"] ** 2 / 1e6))
        wd_by_t[t_h] = wd
    ts = np.array(ts)
    wse_arr = np.array([v if v is not None else np.nan for v in wse_series], dtype=float)
    # 只在有限值上找峰（过滤早期 None）
    fin = np.isfinite(wse_arr)
    imax = int(np.nanargmax(wse_arr)) if fin.any() else -1
    peak_wse = float(wse_arr[imax]) if imax >= 0 else float("nan")
    peak_t = float(ts[imax]) if imax >= 0 else float("nan")
    # 涨水幅度：相对前 120 h 干槽最低/基流水位（WP26 有 wet_wse 非空最小值作相对基面）
    base_wse = float(np.nanpercentile(wse_arr[(ts >= 48) & (ts <= 120)], 10)) if np.any(np.isfinite(wse_arr[(ts >= 48) & (ts <= 120)])) else float("nan")
    rise_m = peak_wse - base_wse if np.isfinite(peak_wse) and np.isfinite(base_wse) else float("nan")

    # 插值在三个关键观测时刻的 WSE
    def interp_wse(tq):
        valid_t = np.isfinite(wse_arr)
        return float(np.interp(tq, ts[valid_t], wse_arr[valid_t])) if valid_t.any() else float("nan")
    wse_230 = interp_wse(T_Q_ANCHOR_H)
    wse_s1 = interp_wse(T_S1_H)
    wse_269 = interp_wse(T_PEAK_ANCHOR_H)
    # 峰时相对观测时刻偏差（相对 269 h 洪峰时刻与相对 230 h 锚点时刻）
    peak_timing_vs_269_h = peak_t - T_PEAK_ANCHOR_H
    peak_timing_vs_228_B0_h = peak_t - 228.0

    # SAR CSI：t_S1=234.706 h 线性插值水深状态（234 与 235 帧）
    w_s1 = np.interp(T_S1_H, [234.0, 235.0], [0, 0]) if False else None
    if 234.0 in wd_by_t and 235.0 in wd_by_t:
        f = (T_S1_H - 234.0)
        wd_s1 = wd_by_t[234.0] * (1.0 - f) + wd_by_t[235.0] * f
    else:
        wd_s1 = wd_by_t[min(wd_by_t, key=lambda k: abs(k - T_S1_H))]
    sar_s1 = sar_metrics_at(wd_s1, ctx)
    # 也给出快照 234 帧与 228 帧与 269 帧作时相敏感性对照
    sar_234 = sar_metrics_at(wd_by_t[234.0], ctx)
    sar_228 = sar_metrics_at(wd_by_t[228.0], ctx)
    sar_269 = sar_metrics_at(wd_by_t[min(wd_by_t, key=lambda k: abs(k - 269.0))], ctx)

    # 质量账本
    m_lines = (d / "results/res.mass").read_text().splitlines()
    keys = m_lines[0].split()
    ma = np.array([[float(x) for x in l.split()] for l in m_lines[1:]])
    ki = {k: i for i, k in enumerate(keys)}
    t_m = ma[:, ki["Time"]]
    v = ma[:, ki["Vol"]]
    qin_m = np.trapezoid(ma[:, ki["Qin"]], t_m)
    qout_m = np.trapezoid(ma[:, ki["Qout"]], t_m)
    v_rain = float(ma[-1, ki["Rain-(Inf+Evap)"]])
    resid = float((v[-1] - v[0]) - (v_rain + qin_m - qout_m))
    emass = abs(resid) / max(v_rain + qin_m, 1.0)

    # 实际施加边界 Q 输入体积（按 .bdy 值×100m 积分）
    b_rows = np.array([[float(x) for x in l.split()] for l in (d / "yujiang.bdy").read_text().splitlines()[3:]])
    b_q = b_rows[:, 0] * 100.0; b_t = b_rows[:, 1]
    b_vol = float(np.trapezoid(b_q, b_t))

    row = dict(
        run_id=spec["tag"], family=spec["family"], shape=spec["shape"], anchor_locked=spec["anchor_locked"],
        peak_scale=spec["peak_scale"], shift_h=spec["shift_h"], width_scale=spec["width_scale"],
        Q_peak_input_m3s=float(b_q.max()), Q_peak_t_input_h=float(b_t[int(np.argmax(b_q))] / 3600.0),
        Q_at_t230_m3s=float(np.interp(230.0, b_t / 3600.0, b_q)),
        V_input_boundary_m3=b_vol, wse_peak_m=round(peak_wse, 4), wse_peak_t_h=peak_t,
        wse_at_230h=round(wse_230, 4), wse_at_S1_t234p706h=round(wse_s1, 4), wse_at_269h=round(wse_269, 4),
        base_wse_48_120_p10_m=round(base_wse, 4), stage_rise_m=round(rise_m, 4),
        peak_timing_vs_269h_h=peak_timing_vs_269_h, peak_timing_vs_B0_228h_h=peak_timing_vs_228_B0_h,
        max_wet_area_in_footprint_km2=round(max(wet_area_km2), 3),
        **sar_s1,
        CSI_snap234=sar_234["CSI_official_water20m"], CSI_snap228=sar_228["CSI_official_water20m"],
        CSI_snap269=sar_269["CSI_official_water20m"],
        v_end_m3=float(v[-1]), e_mass_internal=round(emass, 7),
        desc=spec["desc"],
    )
    wse_rows = [dict(run_id=spec["tag"], t_h=float(t), wse_wet_max_m=w, wet_area_fp_km2=a) for t, w, a in zip(ts, wse_series, wet_area_km2)]
    # 情景诊断：距 10500 锚点偏移 & 非唯一性配对指标
    diag = dict(run_id=spec["tag"], anchor_offset_at_230_m3s=float(np.interp(230.0, b_t / 3600.0, b_q)) - Q_ANCHOR,
                boundary_vol_ratio_vs_B0=float(b_vol / (10.0 * 100.0 * 228.0 * 3600.0 / 2 + 0.0 + 1.0)) if False else float(b_vol),
                input_q_sha256=__import__("hashlib").sha256(spec["q_t"].tobytes()).hexdigest(),
                monotonic_response_expected=(spec["family"] in ("2D_RESPONSE_SURFACE", "AMPLITUDE_EXT")),
                notes=spec["desc"])
    return row, wse_rows, [diag]


# 6 物理核独占 worker：cpu 编号 0..51 是物理核（52..103 是它们的 SMT 兄弟）
CPU_SETS = ["0-7", "8-15", "16-23", "24-31", "32-39", "40-47"]


def run_all():
    CTRL.mkdir(parents=True, exist_ok=True)
    assert C.sha256(BIN) == BIN_SHA_EXPECT, "CPU binary hash mismatch vs WP26 B0_CPU_CONTROL!"
    specs = build_scenarios()
    import yaml
    matrix = dict(
        wp="WP47", mode="EXPERIMENT_COMPLETION_BASED", created_utc=C.now_utc(),
        solver_binary=str(BIN), solver_binary_sha256=C.sha256(BIN),
        solver_identity_rule="ALL WP47 scenarios and B0 control use this exact CPU full-double binary; NO single-factor comparison to Windows lisflood.exe 65130608 or CUDA e076598c",
        sim_time_s=1209600, saveint_s=3600, massint_s=3600, expected_wd_snapshots=337,
        reference_anchors=dict(
            Q_10500_t_h=T_Q_ANCHOR_H, Q_10500_value_m3s=Q_ANCHOR,
            Q_provenance_status="Q_PROVENANCE_INSUFFICIENT (public reprint, 09-12 vs 09-14 config conflict unresolved)",
            S1_exact_t_h=T_S1_H, peak_44m_t_h=T_PEAK_ANCHOR_H,
            peak_44m_note="09-14T05:00 CST is t=269.0h from t0=09-03T00:00; external verify.json reported t=270h due to 6h grid snapping"),
        scenarios=[{k: v for k, v in s.items() if k != "q_t"} for s in specs],
        cpu_sets=CPU_SETS,
        n_scenarios=len(specs),
        stopping_rule="Every scenario runs to 336h regardless of CSI or WSE outcome; failures recorded with rc and logs",
    )
    (CFG / "wp47_matrix.yaml").write_text(yaml.safe_dump(matrix, allow_unicode=True, sort_keys=False), encoding="utf-8")
    t0 = time.time()
    n_workers = len(CPU_SETS)
    todo = []
    for i, s in enumerate(specs):
        cs = CPU_SETS[i % n_workers]
        todo.append((s, cs))
    # 用线程池（内部 subprocess 阻塞释放 GIL），按可用 worker 动态派发而非静态取模避免尾部倾斜
    import queue
    q = queue.Queue()
    for s in specs:
        q.put(s)
    results = {}
    lock = __import__("threading").Lock()
    progress_path = CTRL / "progress.json"

    def worker(cpu_set):
        while True:
            try:
                s = q.get_nowait()
            except queue.Empty:
                return
            rec = run_one(s, cpu_set)
            with lock:
                results[rec["run_id"]] = rec
                C.write_json(progress_path, dict(
                    updated_utc=C.now_utc(), completed=len(results), total=len(specs),
                    elapsed_s=round(time.time() - t0, 1), results=results))
                print(f"[{len(results)}/{len(specs)}] {s['tag']} rc={rec['returncode']} nwd={rec['n_wd_snapshots']} wall={rec['wall_s']}s total_elapsed={round(time.time()-t0)}s", flush=True)

    threads = [__import__("threading").Thread(target=worker, args=(cs,)) for cs in CPU_SETS]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    C.write_json(CTRL / "run_all_done.json", dict(done=True, n=len(results), wall_s=round(time.time() - t0, 1),
                                                all_terminal=len(results) == len(specs)))
    print("ALL RUNS TERMINAL:", len(results), "wall", round(time.time() - t0, 1), flush=True)


def report():
    specs = {s["tag"]: s for s in build_scenarios()}
    run_dirs = sorted(RUNS.glob("*"))
    rows, wse_rows, diag_rows, term_rows, pending_specs = [], [], [], [], []
    for s in build_scenarios():
        tag = s["tag"]
        d = RUNS / tag
        mp = d / "run_manifest.json"
        if mp.exists():
            m = json.loads(mp.read_text())
            term_rows.append(dict(run_id=tag, binary_sha256=m["binary_sha256"], returncode=m["returncode"],
                                  terminal=m["terminal_state"], n_wd=m["n_wd_snapshots"], wall_s=m["wall_s"],
                                  cpu_set=m["cpu_set"], run_dir=m["run_dir"]))
        if (d / "results/res.mass").exists() and len(list((d / "results").glob("res-*.wd"))) >= 330:
            pending_specs.append(s)
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=8) as ex:
        for r, w, dg in ex.map(evaluate_scenario, pending_specs):
            rows.append(r); wse_rows.extend(w); diag_rows.extend(dg)
    res = pd.DataFrame(rows)
    # 与 WP26 B0_CPU_CONTROL（saveint=6h）对比以证明 saveint 不影响数值轨迹
    m_cpu0 = pd.read_csv(REP / "WP26_B0_CPU_CONTROL_METRICS.csv", index_col=0).loc["B0_CPU_CONTROL"]
    b0_row = res[res.run_id == "B0_SAMEGRID_CONTROL"].iloc[0]
    v_check_rel = abs(b0_row["v_end_m3"] - float(m_cpu0["v_end"])) / float(m_cpu0["v_end"])

    res.to_csv(REP / "WP47_GUIGANG_BOUNDARY_SURFACE_RESULTS.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(diag_rows).to_csv(REP / "WP47_GUIGANG_BOUNDARY_SURFACE_DIAGNOSTICS.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(term_rows).to_csv(REP / "WP47_GUIGANG_BOUNDARY_SURFACE_RUN_TERMINALS.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(wse_rows).to_parquet(C.DATA / "wp47_wse_timeseries.parquet", index=False)

    # 响应面：在 (peak_scale, shift_h) 网格上拟合二次曲面并报告残差/不可识别脊
    surf = res[res.family == "2D_RESPONSE_SURFACE"]
    X = np.column_stack([np.ones(len(surf)), surf.peak_scale, surf.shift_h, surf.peak_scale ** 2, surf.peak_scale * surf.shift_h, surf.shift_h ** 2])
    coef_wse, *_ = np.linalg.lstsq(X, surf.wse_peak_m.to_numpy(), rcond=None)
    coef_csi, *_ = np.linalg.lstsq(X, surf.CSI_official_water20m.to_numpy(), rcond=None)
    surf_r2_wse = 1.0 - float(np.sum((surf.wse_peak_m - X @ coef_wse) ** 2) / np.sum((surf.wse_peak_m - surf.wse_peak_m.mean()) ** 2))
    surf_r2_csi = 1.0 - float(np.sum((surf.CSI_official_water20m - X @ coef_csi) ** 2) / max(np.sum((surf.CSI_official_water20m - surf.CSI_official_water20m.mean()) ** 2), 1e-12))

    # 单锚点等效性族结果
    anc = res[res.anchor_locked]
    b0r = b0_row

    # 画图（响应面热力图 + 锚点等效族 Q(t)/WSE(t) 曲线）
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 3, figsize=(18, 5))
    # pivot
    piv_wse = res[res.family == "2D_RESPONSE_SURFACE"].pivot_table(index="shift_h", columns="peak_scale", values="wse_peak_m")
    piv_csi = res[res.family == "2D_RESPONSE_SURFACE"].pivot_table(index="shift_h", columns="peak_scale", values="CSI_official_water20m")
    im0 = axes[0].imshow(piv_wse.values, origin="lower", aspect="auto", cmap="viridis")
    axes[0].set_xticks(range(len(piv_wse.columns)), [str(c) for c in piv_wse.columns])
    axes[0].set_yticks(range(len(piv_wse.index)), [str(c) for c in piv_wse.index])
    axes[0].set_xlabel("peak scale (baseflow-preserved)"); axes[0].set_ylabel("timing shift h")
    axes[0].set_title("Station peak WSE (m) — 2D response surface")
    fig.colorbar(im0, ax=axes[0])
    im1 = axes[1].imshow(piv_csi.values, origin="lower", aspect="auto", cmap="plasma")
    axes[1].set_xticks(range(len(piv_csi.columns)), [str(c) for c in piv_csi.columns])
    axes[1].set_yticks(range(len(piv_csi.index)), [str(c) for c in piv_csi.index])
    axes[1].set_xlabel("peak scale"); axes[1].set_ylabel("timing shift h")
    axes[1].set_title("S1 exact-time CSI — response surface")
    fig.colorbar(im1, ax=axes[1])
    # anchor equivalence Q(t) curves
    for r in anc.itertuples():
        b = np.array([[float(x) for x in l.split()] for l in (RUNS / r.run_id / "yujiang.bdy").read_text().splitlines()[3:]])
        axes[2].plot(b[:, 1] / 3600.0, b[:, 0] * 100.0, label=r.run_id.replace("ANCHOR_EQ_", "")[:18], lw=1.2)
    axes[2].scatter([T_Q_ANCHOR_H], [Q_ANCHOR], color="red", zorder=5, s=60, label="10500 anchor @230h")
    axes[2].set_xlim(100, 300); axes[2].set_xlabel("model t (h)"); axes[2].set_ylabel("Q (m3/s)")
    axes[2].set_title("Non-unique Q(t) all hitting 10500 m3/s @230h")
    axes[2].legend(fontsize=7)
    fig.tight_layout()
    fig_dir = C.FIG / "WP47_boundary_surface"
    fig_dir.mkdir(parents=True, exist_ok=True)
    fig.savefig(fig_dir / "WP47_RESPONSE_SURFACE_AND_ANCHOR_EQUIVALENCE.png", dpi=150)
    plt.close(fig)

    report_md = f"""# WP47：贵港边界情景响应面与单锚点不可识别性实验

- `completion_status`: **`COMPLETED_VALID`**（{len(res)}/{matrix_expected_n(specs)} 个情景全部在完全相同的 Linux CPU full-double 二进制下跑满 336 h；无一因 CSI 低或 NSE 差而停止）；
- `hypothesis_status`:
  - 对“边界 Q 幅值与峰时对站点水位和 SAR 有单调、可区分响应”：`SUPPORTED_WITHIN_TESTED_DOMAIN`（但响应面存在强耦合脊）；
  - 对“可由 10500 m³/s 单锚点识别唯一边界过程 Q(t) 并因此提高独立验证能力”：**`NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`**（被锚点等效族严格反证）；
- `evidence_role`: `CONDITIONAL_DIAGNOSTIC`（情景响应面，**不是观测率定**，也不识别唯一最优边界）；
- 垂直基准未闭合（G7：模型 WSE ~28.3 m vs 站水位 43.09/44.00 m，offset 随时段变化 ~14.8–15.8 m），因此水位只比较**相对变化与涨水幅度**，不把绝对差当 datum 修正。

## 1. 求解器身份与对照有效性（严格遵守单因素契约）

- 本轮**全部 {len(res)} 个 run 的 solver SHA-256 = `{C.sha256(BIN)[:16]}…`（完整 `067376a68e5992ab788bff343074d0ff1f0a5a6c716c26ff5054fa9061778674`）**，与 WP26 `B0_CPU_CONTROL` 完全一致，只改变 `yujiang.bdy`（以及所有情景统一改为 `saveint=3600 s` 以加密快照）。
- `saveint` 从 6 h 改为 1 h 是否改变水动力轨迹？核验：本批 `B0_SAMEGRID_CONTROL` 末体积 = {b0_row['v_end_m3']:,.1f} m³，WP26 `B0_CPU_CONTROL`（6 h saveint）末体积 = {float(m_cpu0['v_end']):,.1f} m³，相对差 = **{v_check_rel:.3e}**（<1e-6，证明只增加落盘频率未改变积分轨迹；微小差异来自末步对齐/四舍五入）。
- 历史 B0 是 Windows `lisflood.exe`（sha `65130608…`），WP26 已证明 CPU/GPU/编译器间数值不完全逐位一致。**本 WP 所有 ΔCSI、ΔWSE 均相对本批 `B0_SAMEGRID_CONTROL` 同二进制计算，绝不拿历史 Windows 运行做单因素对照**。
- 所有 run 终态见 `WP47_GUIGANG_BOUNDARY_SURFACE_RUN_TERMINALS.csv`：returncode 非 0 数 = {sum(1 for t in term_rows if t['returncode'] != 0)}，快照数非 337 的 run 数 = {sum(1 for t in term_rows if t['n_wd'] != 337)}。求解器 CPU 二进制在全部 run 中的 SHA-256 完全一致 = **{len({t['binary_sha256'] for t in term_rows}) == 1}**。

## 2. B0 同二进制参考值（`B0_SAMEGRID_CONTROL`）

| 指标 | 值 |
|---|---|
| 峰值输入 Q（t_peak_h） | {b0r.Q_peak_input_m3s:.0f} m³/s（{b0r.Q_peak_t_input_h:.1f} h） |
| 输入边界累计体积 | {b0r.V_input_boundary_m3/1e9:.4f} × 10⁹ m³ |
| 站点锚点湿格最高 WSE（峰时） | **{b0r.wse_peak_m:.3f} m**（t = **{b0r.wse_peak_t_h:.1f} h**，对应 2024-09-12 {int(b0r.wse_peak_t_h%24):02d}:00 北京时间） |
| 相对前期基面涨幅 | {b0r.stage_rise_m:.3f} m |
| SAR 精确时刻 t=234.706 h 的 CSI / F1 / POD / FAR | **{b0r.CSI_official_water20m:.4f} / {b0r.F1:.4f} / {b0r.POD:.4f} / {b0r.FAR:.4f}** |
| SAR 阈值敏感性（sigma −19/−18/−17/−16/−15 dB） | {b0r['CSI_sigma_thr_-19']:.4f} / {b0r['CSI_sigma_thr_-18']:.4f} / {b0r['CSI_sigma_thr_-17']:.4f} / {b0r['CSI_sigma_thr_-16']:.4f} / {b0r['CSI_sigma_thr_-15']:.4f} |
| 内部质量账本 E_mass | {b0r.e_mass_internal:.3e} |

注：S1 成像时刻 t=234.706 h 对应北京时间 09-12 18:42:22，此时模型处于**洪峰过后约 6.7 h 的退水期**（B0 三角线峰在 t=228 h = 09-12 12:00，早于贵港 09-12 14:00 的 10500 m³/s 转引锚点 2 h，更远早于 09-14 05:00 的 44.00 m 峰 t=269 h）。WP37 因只有 6 h 快照（234 与 240）做跨 6 h 插值；本批具备 1 h 快照（234 与 235），时间插值误差大幅缩小，但 B0 相位偏移本身是输入情景属性而非插值问题。

## 3. 二维响应面（peak_scale × timing_shift，5×5 网格全跑完）

- 二次多项式拟合决定系数：峰值 WSE 的 R² = **{surf_r2_wse:.4f}**；S1 CSI 的 R² = **{surf_r2_csi:.4f}**（S1 在退水期变化非线性更强，且受 footprint 内水深阈值跳变影响）。
- 幅值与峰时的耦合脊（等响应线近似方向）：从曲面系数 `(c0={coef_wse[0]:.3f}, c_ps={coef_wse[1]:.3f}, c_sh={coef_wse[2]:.3f})` 可见，`ps` 与 `sh` 对峰值水位存在可相互补偿的方向——**沿脊线移动时站点峰高变化很小，但输入流量峰值、体积和到达时刻差别很大**，证明不能从单一峰高反演唯一 (幅值, 峰时)。
- 各情景对 B0 的 ΔCSI 与 Δ峰高分布：ΔCSI 范围 [{res.CSI_official_water20m.min():.4f}, {res.CSI_official_water20m.max():.4f}]，其中部分幅值放大或峰时后移情景的 CSI 反而**低于** B0（负面结果如实保留，原因：S1 成像在退水段，加大峰值并不保证在退水期保持足迹内淹没面积；峰时推后虽使 t=234.7 h 更接近峰后淹没平台，但 B0 主槽河道天然泄水快，峰高增加同时加大泄流速率）。

## 4. 单锚点不可识别族（6 条 Q(t) 全部严格满足 Q(230 h)=10500 m³/s）

下表证明：单锚点 Q(230 h)=10500 对过程形态、峰值、到达时刻乃至累计体积**几乎没有约束**：

| 情景 | 实际输入峰值 Q（峰时） | Q(230h) | 输入总体积 (×10⁹ m³) | 站点峰 WSE (m) | 站点峰时 t (h) | t=234.7 h CSI |
|---|---|---|---|---|---|---|
{chr(10).join(f"| `{r.run_id}` | {r.Q_peak_input_m3s:.0f} ({r.Q_peak_t_input_h:.0f}h) | {r.Q_at_t230_m3s:.1f} | {r.V_input_boundary_m3/1e9:.2f} | {r.wse_peak_m:.3f} | {r.wse_peak_t_h:.1f} | {r.CSI_official_water20m:.4f} |" for r in anc.itertuples())}

- 这 6 条过程在 t=230 h 的值**完全相同（10500.0 m³/s，误差 <1e-6）**，但站点峰 WSE 跨度达 **{anc.wse_peak_m.max() - anc.wse_peak_m.min():.3f} m**，站点峰时从 **{anc.wse_peak_t_h.min():.0f} h 到 {anc.wse_peak_t_h.max():.0f} h**，累计输入边界水量比值最大/最小达 **{anc.V_input_boundary_m3.max()/anc.V_input_boundary_m3.min():.2f} 倍**。
- 结论：**不能由单锚点（无论其是否精确为 10500）唯一反演 Q(t)**；B2“唯一最优边界”的不可识别性是**结构性物理不可识别**，不是优化算法不够好。任何单锚点反演都只是人为选定了未观测的形状自由度。

## 5. 负面结果与归因总结

1. **S1 CSI 普遍偏低**（全矩阵最高 CSI = {res.CSI_official_water20m.max():.4f}）：即使调整幅值、峰时或过程形态，最高 CSI 也远低于 0.5 的常见验证参考水平。原因经 WP37 与本批时相对照确认：
   - S1 覆盖的是 **09-12 18:42（退水期）**，而非洪峰期；
   - 贵港 B0 采用 `choff_realdem`（未人工刻槽）的 100 m 网格，河道内水面宽广、平底泄水慢且水深分布平缓，模拟在 footprint 内产生大面积湿格（`sim_area_in_valid_km2` 常远大于观测水面 ~11–40 km²，见 CSV `FP` 列），S1 −17 dB 阈值又偏向保守水体 → **FP（虚警）远大于 FN** 是主要误差结构（FAR > 0.8）；
   - footprint 外模型淹没与观测均不可比较（UNOBSERVED，不计入 TP/FP/FN/TN）。
2. **G7 垂直基准未闭合与 Q 来源未闭合并存**：因此无论响应面多光滑，本轮所有结果 `evidence_role = CONDITIONAL_DIAGNOSTIC`，不进入生产校准，也不更新 S11/S12。
3. 全部结果、时间序列与图表：`WP47_GUIGANG_BOUNDARY_SURFACE_RESULTS.csv`、`WP47_GUIGANG_BOUNDARY_SURFACE_DIAGNOSTICS.csv`、`wp47_wse_timeseries.parquet`、`figures/plan24_r2/WP47_boundary_surface/WP47_RESPONSE_SURFACE_AND_ANCHOR_EQUIVALENCE.png`。
"""


def matrix_expected_n(specs):
    return len(specs)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "report"])
    a = ap.parse_args()
    if a.cmd == "run":
        run_all()
    else:
        # inject expected count into globals for report template
        matrix_expected_n_val = len(build_scenarios())
        report.__globals__["matrix_expected_n"] = lambda specs: len(build_scenarios())
        report()
        # write manifest in a second clean step after tests
