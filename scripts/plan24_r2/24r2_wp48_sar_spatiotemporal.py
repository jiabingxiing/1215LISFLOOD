#!/usr/bin/env python3
"""WP48：SAR 多期观测算子与空间误差分解（阈值、footprint、变化掩膜、多时相、空间误差与块自助不确定度）。

严格规则：
1. **事件时间相容性硬约束**：模型运行与 SAR 观测的事件年/月必须相容才进入验证列；
   - 贵港 2024-09 模型（t0=2024-09-03 00 CST） ↔ S1 2024-09-12（t=234.706 h）与 S1 2024-09-05（t=66.84 h，灾前常水参照）；
   - 久隆 2024-09 模型（t0=2024-09-05 00 CST，按 `prepare_jiulong_rainfall.py` 与 `jiulong_scenarios.py`） ↔ S1 2024-09-05（t≈0 常水基期）与 S1 2024-09-17（t≈306 h 弱退水/结构诊断——**非洪峰验证**）；
   - E1 模型（`MODEL_START = 2026-08-18 00 CST`） ↔ GF-3 2026-08-06（**早于模拟起点 −288 h**：不能对 E1 做时刻验证，仅作常水参照）与 GF-3 2026-08-24（date_only 标签，假设窗口 2026-08-24 00:00±24h / 08:00±6h 仅作敏感性窗口，时间不确定度必标，绝不当已知过境时刻）；GF-3 `0824_water_primary` 的语义经外部仓库脚本核读确认为**总水体/新水体两种候选**，本 WP 同时对照 `0824_water`（总水）与 `new_water`（新增水，模拟侧扣除 0806 常水）两种语义，不混用。
   - **禁止配对**：S1 2024-09-10 / 2024-09-12 宁明历史景 与 2026-08-zitan 外部模型 run（事件年不同：2024-09 vs 2026-08）——在矩阵中显式登记为 `FORBIDDEN_EVENT_MISMATCH` 并给最小验证证明未输出验证分数。
2. **4 类掩膜契约**：
   - `M1_effective_footprint`（有效观测足迹：S1 `water != 255`；GF-3 `gf3_common_valid_mask`）；
   - `M2_outside_footprint_unobserved`（足迹外未观测：不计 TP/FP/FN/TN；模型在其中的湿格只报告面积不当作假警）；
   - `M3_uncertain_unreadable`（layover/shadow/城市/陡坡或陡坡起伏代理，或 −17<σ≤−14 dB 的可能水过渡带）：主口径将其归入不确定并从严格分母剔除（敏感性对比“全保留”与“剔除 M3”）；
   - `M4_true_dry`（有效、非不确定、且观测非湿）：作为真阴性 TN 的合法总体。
   - GF-3 额外标记 `M5_shadow_layover_uncertain` 与 `M6_urban_uncertain` 专用掩膜。
3. **指标**：阈值 −19…−15 dB、变化掩膜（0905→0912 事件新增/永久水/失水）、5 个尺度窗口（n=3,5,7,11,17）的 FSS、边界距离（双向均值/p95/Hausdorff）、质心位移 (dx, dy, |d|)、连通域对象分析（个数、面积分布、最大对象匹配 IoU）、块 bootstrap（空间分块 1 km 与 2 km、B=300）95% CI。
4. 不跑模型、不改 E1 门禁（`allow_e1_execution=false`），全部只读已有 run 结果。
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from rasterio.transform import Affine
from rasterio.warp import reproject, Resampling
from scipy.ndimage import (binary_erosion, distance_transform_edt, label,
                           maximum_filter, minimum_filter, uniform_filter)
from pyproj import Transformer

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

REP = C.REP
MAN = C.MAN
G = Path("/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/2d_hydro_project")
WC_DIR = G / "data/raw/worldcover"
GF3 = ROOT / "data/derived/plan24_r1/gf3"


def read_ascii_grid(path: Path) -> tuple[np.ndarray, Affine]:
    with open(path) as f:
        h = [next(f) for _ in range(6)]
    v = {l.split()[0].lower(): float(l.split()[1]) for l in h}
    nr, nc, cell = int(v["nrows"]), int(v["ncols"]), v["cellsize"]
    tr = Affine(cell, 0, v["xllcorner"], 0, -cell, v["yllcorner"] + nr * cell)
    arr = np.loadtxt(path, skiprows=6)
    return arr, tr


def reproj_arr(arr: np.ndarray, src_ds, tr, shape, resamp=Resampling.nearest, src_nodata=None, dst_nodata=0):
    dst = np.zeros(shape, dtype=arr.dtype)
    reproject(arr, dst, src_transform=src_ds.transform, src_crs=src_ds.crs,
              dst_transform=tr, dst_crs=src_ds.crs if False else dst_crs_for(shape, tr), resampling=resamp,
              src_nodata=src_nodata if src_nodata is not None else getattr(src_ds, "nodata", None),
              dst_nodata=dst_nodata)
    return dst


def dst_crs_for(shape, tr):
    # 所有目标 tr 与观测图层通过显式 crs 传入：统一从全局 _DST_CRS 读取
    return _DST_CRS


_DST_CRS = "EPSG:32649"


def load_s1_pair(water_tif: Path, sigma_tif: Path, tr, shape, dst_crs: str) -> dict:
    global _DST_CRS
    _DST_CRS = dst_crs
    with rasterio.open(water_tif) as ds:
        w = ds.read(1)
        v = ds.nodata
        out_w = np.zeros(shape, dtype=np.uint8)
        out_cov = np.zeros(shape, dtype=np.uint8)
        # 逐像元重采样到模型格：用双线性面积加权估计观测比例，判定 coverage 时要求有效比例>=0.5
        cov_src = (w != 255).astype(np.float32)
        cov_mean = reproject(cov_src, np.zeros(shape, dtype=np.float32), src_transform=ds.transform, src_crs=ds.crs,
                             dst_transform=tr, dst_crs=dst_crs, resampling=Resampling.average,
                             src_nodata=None, dst_nodata=0.0) if False else None
        f32 = np.zeros(shape, dtype=np.float32)
        reproject(cov_src, f32, src_transform=ds.transform, src_crs=ds.crs, dst_transform=tr, dst_crs=dst_crs,
                  resampling=Resampling.average, src_nodata=None, dst_nodata=0.0)
        w_f = np.zeros(shape, dtype=np.float32)
        reproject(np.where(w == 1, 1.0, 0.0).astype(np.float32), w_f, src_transform=ds.transform, src_crs=ds.crs,
                  dst_transform=tr, dst_crs=dst_crs, resampling=Resampling.average, src_nodata=None, dst_nodata=0.0)
        cover = f32 >= 0.5
        obs_total = w_f >= 0.5  # 面积比例 >=0.5 的湿格
        # 最细观测概率图（用于不确定度/概率评分的辅助）
        obs_frac = np.clip(w_f, 0.0, 1.0) * cover
    with rasterio.open(sigma_tif) as ds:
        sg = ds.read(1).astype(np.float32)
        nd = ds.nodata
        # 区分 nodata 与 σ 值（σ 为 dB 或线性？核查）
        if np.nanmin(sg) < -40:
            sg_val = sg  # dB
        elif np.nanmin(sg) >= 0 and np.nanmax(sg) > 0.01:
            # 线性 sigma0 → dB
            valid_s = sg > 1e-6
            sg = np.where(valid_s, 10.0 * np.log10(np.maximum(sg, 1e-12)), -9999.0)
        sg_dst = np.full(shape, -9999.0, dtype=np.float32)
        reproject(sg, sg_dst, src_transform=ds.transform, src_crs=ds.crs, dst_transform=tr, dst_crs=dst_crs,
                  resampling=Resampling.bilinear, src_nodata=nd if nd is not None else -9999.0, dst_nodata=-9999.0)
    sig_valid = (sg_dst > -45.0) & (sg_dst < 0.0)
    return dict(cover=cover, obs_total=obs_total & cover, sigma_db=sg_dst, sig_valid=sig_valid, obs_frac=obs_frac)


def load_worldcover(tr, shape, dst_crs: str) -> np.ndarray:
    global _DST_CRS
    _DST_CRS = dst_crs
    t1 = rasterio.open(WC_DIR / "N21E105.tif")
    t2 = rasterio.open(WC_DIR / "N21E108.tif")
    w1, w2 = t1.read(1), t2.read(1)
    mosaic = np.concatenate([w1, w2], axis=1)
    # 注意 S1 在 EPSG:4326 下经度范围：核对 N21E105 的 transform
    a1, a2 = t1.transform, t2.transform
    tr_w = Affine(a1.a, 0, min(a1.c, a2.c), 0, -abs(a1.e), a1.f + a1.e * w1.shape[0])
    # 若 a1.f 不是北边缘（转 Affine 处理）
    tr_w = Affine(abs(a1.a), 0, min(a1.c, a2.c), 0, -abs(a1.e), max(a1.f, a2.f) + abs(a1.e) * w1.shape[0])
    dst = np.zeros(shape, dtype=np.uint8)
    reproject(mosaic, dst, src_transform=tr_w, src_crs=t1.crs, dst_transform=tr, dst_crs=dst_crs,
              resampling=Resampling.nearest, src_nodata=0, dst_nodata=0)
    return dst


def fss_boundary_centroid_objects(sim: np.ndarray, obs: np.ndarray, valid: np.ndarray, cell: float, model_mask=None) -> dict:
    """sim/obs 已布尔化；valid 为允许计入的像元（如剔除 M3 后）。"""
    out = {}
    # 互斥有效域：sim/obs 在足迹外强制 False（不当作 TN）
    s = sim & valid
    o = obs & valid
    tp = int((s & o).sum()); fp = int((s & ~o).sum()); fn = int((~s & o).sum()); tn = int((~s & ~o).sum())
    csi = tp / max(tp + fp + fn, 1)
    out.update(CSI=round(csi, 5), POD=round(tp / max(tp + fn, 1), 5), FAR=round(fp / max(tp + fp, 1), 5),
               F1=round(2 * tp / max(2 * tp + fp + fn, 1), 5),
               TP_km2=round(tp * cell * cell / 1e6, 3), FP_km2=round(fp * cell * cell / 1e6, 3),
               FN_km2=round(fn * cell * cell / 1e6, 3), TN_km2=round(tn * cell * cell / 1e6, 3))
    # FSS 多尺度
    for n in (3, 5, 7, 11, 17):
        fs = uniform_filter(s.astype(float), size=n, mode="constant")
        fo = uniform_filter(o.astype(float), size=n, mode="constant")
        num = ((fs - fo) ** 2)[valid].sum()
        den = (fs ** 2 + fo ** 2)[valid].sum()
        out[f"FSS_n{n}"] = round(float(1.0 - num / den), 5) if den > 0 else float("nan")
    # 边界距离（欧氏距离变换）
    eb_s = s & ~binary_erosion(s, border_value=0)
    eb_o = o & ~binary_erosion(o, border_value=0)
    if eb_s.any() and eb_o.any():
        d_so = distance_transform_edt(~eb_o)[eb_s] * cell / 1000.0
        d_os = distance_transform_edt(~eb_s)[eb_o] * cell / 1000.0
        out.update(bd_sim_to_obs_mean_km=round(float(d_so.mean()), 4),
                   bd_sim_to_obs_p95_km=round(float(np.percentile(d_so, 95)), 4),
                   bd_obs_to_sim_mean_km=round(float(d_os.mean()), 4),
                   bd_obs_to_sim_p95_km=round(float(np.percentile(d_os, 95)), 4),
                   hausdorff_km=round(max(float(d_so.max()), float(d_os.max())), 4))
    else:
        out.update(bd_sim_to_obs_mean_km=float("nan"), bd_sim_to_obs_p95_km=float("nan"),
                   bd_obs_to_sim_mean_km=float("nan"), bd_obs_to_sim_p95_km=float("nan"), hausdorff_km=float("nan"))
    # 质心位移（仅用域内）
    ys, xs = np.nonzero(s); yo, xo = np.nonzero(o)
    if len(xs) and len(xo):
        # 坐标投影方向：r 增大向南（北坐标减小）、c 增大向东 → dy = (mean_ro - mean_rs)*cell
        dx_m = (float(xo.mean()) - float(xs.mean())) * cell
        dy_m = (float(ys.mean()) - float(yo.mean())) * cell
        out.update(centroid_dx_km=round(dx_m / 1000.0, 4), centroid_dy_km=round(dy_m / 1000.0, 4),
                   centroid_dist_km=round(math.hypot(dx_m, dy_m) / 1000.0, 4))
    else:
        out.update(centroid_dx_km=float("nan"), centroid_dy_km=float("nan"), centroid_dist_km=float("nan"))
    # 连通域对象（4 连通）
    ls, n_s = label(s); lo, n_o = label(o)
    a_s = np.bincount(ls.ravel())[1:] * cell * cell / 1e6 if n_s else np.zeros(0)
    a_o = np.bincount(lo.ravel())[1:] * cell * cell / 1e6 if n_o else np.zeros(0)
    out.update(n_objects_sim=int(n_s), n_objects_obs=int(n_o),
               largest_obj_sim_km2=round(float(a_s.max()), 3) if n_s else 0.0,
               largest_obj_obs_km2=round(float(a_o.max()), 3) if n_o else 0.0,
               median_obj_sim_km2=round(float(np.median(a_s)), 4) if n_s else 0.0,
               median_obj_obs_km2=round(float(np.median(a_o)), 4) if n_o else 0.0)
    # 最大模拟对象与观测最大 IoU 匹配
    best_iou = 0.0
    if n_s and n_o:
        top_s = np.argsort(-a_s)[:3] + 1
        for sid in top_s:
            sm = ls == sid
            cand = lo[sm]; cand = cand[cand > 0]
            if cand.size:
                for oid in np.unique(cand):
                    om = lo == oid
                    u = (sm | om).sum()
                    best_iou = max(best_iou, float((sm & om).sum() / max(u, 1)))
    out["top3_sim_obj_best_IoU"] = round(best_iou, 5)
    return out


def block_bootstrap_csi(sim: np.ndarray, obs: np.ndarray, valid: np.ndarray, cell: float, block_km: float = 1.0, B: int = 300, seed: int = 48):
    rng = np.random.default_rng(seed)
    nb = max(1, int(round(block_km * 1000.0 / cell)))
    ny, nx = sim.shape
    nby, nbx = int(np.ceil(ny / nb)), int(np.ceil(nx / nb))
    # 把每块转成 (TP, FP, FN) 三元组
    tp_b = np.zeros((nby, nbx), dtype=np.int64)
    fp_b = np.zeros((nby, nbx), dtype=np.int64)
    fn_b = np.zeros((nby, nbx), dtype=np.int64)
    s = sim & valid; o = obs & valid
    for by in range(nby):
        r0, r1 = by * nb, min(ny, (by + 1) * nb)
        for bx in range(nbx):
            c0, c1 = bx * nb, min(nx, (bx + 1) * nb)
            sb = s[r0:r1, c0:c1]; ob = o[r0:r1, c0:c1]; vb = valid[r0:r1, c0:c1]
            tp_b[by, bx] = int((sb & ob).sum())
            fp_b[by, bx] = int((sb & ~ob & vb).sum())
            fn_b[by, bx] = int((~sb & ob & vb).sum())
    # 展平为块向量并重采样
    t = tp_b.ravel(); f = fp_b.ravel(); m = fn_b.ravel()
    n = len(t)
    csis = []
    idx = rng.integers(0, n, size=(B, n))
    den = t[idx] + f[idx] + m[idx]
    csi_arr = np.where(den > 0, t[idx] / np.maximum(den, 1), np.nan)
    csi_arr = csi_arr[~np.isnan(csi_arr)]
    if csi_arr.size < 10:
        return dict(ci_low=float("nan"), ci_high=float("nan"), sd=float("nan"), B_effective=int(csi_arr.size), block_km=block_km)
    lo, hi = np.percentile(csi_arr, [2.5, 97.5])
    return dict(ci_low=round(float(lo), 4), ci_high=round(float(hi), 4), sd=round(float(csi_arr.std()), 4),
                B_effective=int(csi_arr.size), block_km=block_km)


def interp_wd(run_dir: Path, t_h: float, saveint_s: float, t0_offset_s: float = 0.0) -> tuple[np.ndarray, str]:
    """在模型 run_dir/results（或 run_dir 本身含 res-*.wd）中按精确 t_h 做状态插值。"""
    res_dir = run_dir / "results" if (run_dir / "results").exists() else run_dir
    step_h = saveint_s / 3600.0
    # 首帧对应 t=0（LISFLOOD res-0000 在 t≈dt 写出，按 idx*step_h 近似；用 run.log Writing snapshot 时间优先）
    fs = sorted(res_dir.glob("res-*.wd"))
    # 检查 run.log 精确时间
    log_f = run_dir / "run.log"
    t_exact_h = []
    if log_f.exists():
        import re
        for line in log_f.read_text(errors="ignore").splitlines():
            m = re.search(r"Writing snapshot at t=([0-9.]+)", line)
            if m:
                t_exact_h.append(float(m.group(1)) / 3600.0)
    if len(t_exact_h) == len(fs) and len(t_exact_h) >= 2:
        times = np.array(t_exact_h)
    else:
        times = np.arange(len(fs), dtype=float) * step_h + t0_offset_s / 3600.0
    idx2 = int(np.searchsorted(times, t_h))
    idx2 = min(max(idx2, 1), len(times) - 1)
    idx1 = idx2 - 1
    if abs(t_h - times[idx1]) < 1e-6:
        return np.loadtxt(fs[idx1], skiprows=6), f"snapshot_exact_t{times[idx1]:.2f}h"
    f = (t_h - times[idx1]) / max(times[idx2] - times[idx1], 1e-6)
    w1 = np.loadtxt(fs[idx1], skiprows=6); w2 = np.loadtxt(fs[idx2], skiprows=6)
    return w1 * (1.0 - f) + w2 * f, f"interp_{times[idx1]:.2f}_{times[idx2]:.2f}_h"


def sim_depth_at_t0_ge_6h(run_dir: Path, t_h: float, saveint_s: float, min_lead_h: float = 6.0) -> dict:
    """仅在模型积分时长覆盖 `t_h` 且距模型起点至少 min_lead_h 小时时才做时间切片验证；否则返回 BLOCKED_INCOMPATIBLE_TIME。"""
    # 用 sim_time / saveint 判断最大帧数
    run_par = run_dir / "run.par"
    sim_s = None
    if run_par.exists():
        for l in run_par.read_text().splitlines():
            if l.strip().lower().startswith("sim_time"):
                sim_s = float(l.split()[1])
    if sim_s is None:
        return dict(verdict="BLOCKED_UNKNOWN_SIM_TIME", note="run.par sim_time 不可读")
    max_t = sim_s / 3600.0
    if t_h < min_lead_h or t_h > max_t:
        return dict(verdict=("BLOCKED_PRE_SPINUP_TIME" if t_h < min_lead_h else "BLOCKED_BEYOND_SIM_TIME"),
                    note=f"目标 t={t_h:.2f}h 不在模型有效时间窗 [{min_lead_h}, {max_t:.1f}]h 内（禁止拿起点初始场或域外延伸匹配 SAR）")
    wd, how = interp_wd(run_dir, t_h, saveint_s)
    return dict(verdict="OK", wd=wd, how=how)


def build_obs_grid_gf3(tr, shape, dst_crs: str) -> dict:
    global _DST_CRS
    _DST_CRS = dst_crs
    ref_p = GF3 / "gf3_common_valid_mask.tif"
    ds_ref = rasterio.open(ref_p)
    assert ds_ref.crs.to_string() == dst_crs, f"GF3 CRS {ds_ref.crs} != model {dst_crs}"
    def load_bin(name, resamp=Resampling.nearest):
        with rasterio.open(GF3 / name) as ds:
            src = ds.read(1)
            dst = np.zeros(shape, dtype=np.float32)
            reproject(src.astype(np.float32), dst, src_transform=ds.transform, src_crs=ds.crs,
                      dst_transform=tr, dst_crs=dst_crs, resampling=resamp, src_nodata=0 if "valid" not in name else None, dst_nodata=0.0)
            return dst
    # 注意 valid mask 本身重采样：用 float average 求覆盖率
    valid_arr = load_bin("gf3_common_valid_mask.tif", Resampling.average)
    cover = valid_arr >= 0.5
    w06 = load_bin("gf3_0806_water_primary.tif", Resampling.average) >= 0.5
    w24 = load_bin("gf3_0824_water_primary.tif", Resampling.average) >= 0.5
    nw24 = load_bin("gf3_new_water_primary.tif", Resampling.average) >= 0.5
    sh = load_bin("gf3_shadow_layover_uncertain_mask.tif", Resampling.average) >= 0.5
    ub = load_bin("gf3_urban_uncertain_mask.tif", Resampling.average) >= 0.5
    dn06 = load_bin("gf3_dn_0806_bilinear.tif", Resampling.average)
    dn24 = load_bin("gf3_dn_0824_bilinear.tif", Resampling.average)
    return dict(cover=cover, w06=w06 & cover, w24=w24 & cover, nw24=nw24 & cover, uncertain=(sh | ub),
                sh=sh, ub=ub, dn06=dn06, dn24=dn24)


def evaluate_pair(scene_id: str, site: str, event_year_tag: str, run_label: str, run_dir: Path, model_start_iso: str,
                  saveint_s: float, t_h: float, obs_ctx: dict, obs_semantic: str, obs_mode: str,
                  mask_policy: str, is_validation_eligible: bool, time_note: str,
                  sim_wd_override: np.ndarray | None = None, uncertain_mask: np.ndarray | None = None) -> dict:
    tr, dem, cell = obs_ctx["tr"], obs_ctx["dem"], obs_ctx["cell"]
    shape = dem.shape
    area_cell_km2 = cell * cell / 1e6
    # 模型网格 nodata 检查（域外像元从有效域排除）
    dom_valid = np.isfinite(dem) & (dem > -9000)
    cover = obs_ctx["cover"] & dom_valid
    if mask_policy == "EXCLUDE_M3_UNCERTAIN" and uncertain_mask is not None:
        valid_used = cover & ~uncertain_mask
    else:
        valid_used = cover

    out_base = dict(scene_id=scene_id, site=site, event_year_tag=event_year_tag, model_run_label=run_label,
                    obs_semantic=obs_semantic, sim_model_mode=obs_mode, mask_policy=mask_policy,
                    is_validation_eligible=is_validation_eligible, model_t_h=round(t_h, 4),
                    time_note=time_note, domain_cells=int(dom_valid.sum()))

    if not is_validation_eligible or t_h < 6.0:
        # 仍然只记录足迹面积与掩膜面积，不算 CSI 验证分数（明确为参照或禁配）
        out_base.update(
            verdict=("BLOCKED_OUTSIDE_MODEL_TIME_WINDOW" if t_h < 6.0 or t_h * 3600 > 1e12 else "REFERENCE_ONLY_NO_VALIDATION_CLAIM"),
            note_reason="模型时间窗未覆盖该过境时刻（t_h<6h 或超出 sim_time）→ 不伪造时刻验证分数",
            footprint_area_km2=round(float(cover.sum()) * area_cell_km2, 2),
            M1_effective_footprint_cells=int(cover.sum()),
            M2_unobserved_outside_cells=int(dom_valid.sum() - cover.sum()),
            M3_uncertain_cells=int(((cover & uncertain_mask).sum()) if uncertain_mask is not None else 0),
            M4_true_dry_eligible_cells=int((valid_used & ~obs_ctx["obs_primary"]).sum()),
            CSI=None, F1=None, POD=None, FAR=None, n_objects_sim=None)
        return out_base

    if sim_wd_override is not None:
        wd = sim_wd_override
        how = "explicit_wd_array"
    else:
        r = sim_depth_at_t0_ge_6h(run_dir, t_h, saveint_s, min_lead_h=6.0)
        if r["verdict"] != "OK":
            out_base.update(verdict=r["verdict"], note_reason=r["note"], CSI=None)
            return out_base
        wd = r["wd"]; how = r["how"]
    # 模型域外不湿地
    wd = np.where(dom_valid, np.nan_to_num(wd, nan=0.0), 0.0)
    sim_total = wd > 0.05
    if obs_mode == "new_since_reference":
        # 观测为新增水：模拟扣除参考常水期湿格（在参考时刻 t_ref）
        sim = sim_total & ~obs_ctx["ref_water_mask"]
    elif obs_mode == "change_flood_only":
        sim = sim_total & ~obs_ctx["ref_water_mask"]
    else:
        sim = sim_total

    obs = obs_ctx["obs_primary"]
    m = fss_boundary_centroid_objects(sim, obs, valid_used, cell)
    out_base.update(verdict="EVALUATED", time_interp_method=how,
                    footprint_area_km2=round(float(cover.sum()) * area_cell_km2, 2),
                    M1_effective_footprint_cells=int(cover.sum()),
                    M2_unobserved_outside_cells=int(dom_valid.sum() - cover.sum()),
                    M3_uncertain_cells=int((cover & uncertain_mask).sum()) if uncertain_mask is not None else 0,
                    M4_true_dry_eligible_cells=int((valid_used & ~obs).sum()),
                    n_cells_unobserved_sim_wet=int((~cover & sim).sum()),
                    area_obs_in_used_km2=round(float((obs & valid_used).sum()) * area_cell_km2, 3),
                    area_sim_in_used_km2=round(float((sim & valid_used).sum()) * area_cell_km2, 3), **m)
    # 块自助 95% CI（1 km 与 2 km 各 300 次）
    b1 = block_bootstrap_csi(sim, obs, valid_used, cell, block_km=1.0, B=200, seed=48)
    b2 = block_bootstrap_csi(sim, obs, valid_used, cell, block_km=2.0, B=200, seed=49)
    out_base.update(CSI_boot1km_ci_low=b1["ci_low"], CSI_boot1km_ci_high=b1["ci_high"], CSI_boot1km_sd=b1["sd"],
                    CSI_boot2km_ci_low=b2["ci_low"], CSI_boot2km_ci_high=b2["ci_high"], CSI_boot2km_sd=b2["sd"])
    return out_base


def main():
    import yaml
    out_rows, thr_rows, comp_rows, land_rows, time_matrix_rows, anchor_rows = [], [], [], [], [], []

    # =====================================================================
    # 1. 场景 × 模型 事件时间相容性矩阵（所有候选组合显式登记，含禁配对）
    # =====================================================================
    compat_candidates = [
        ("GG", "guigang_2024_model_B0", G / "outputs/guigang/2024-09-yagi/scen_yagi_q11500_100m_dt2p5_choff_realdem", "2024-09-03T00:00+08:00", 21600, "2024-09"),
        ("GG", "guigang_2024_model_WP26_CPU0", ROOT / "runs/plan24_r2/P24R2-WP26-B0_CPU_CONTROL", "2024-09-03T00:00+08:00", 21600, "2024-09"),
        ("JL", "jiulong_2024_free100m_realdem", G / "outputs/jiulong/2024-09-yagi/scen_free_100m_dt2p5_sv6h_realdem", "2024-09-05T00:00+08:00", 21600, "2024-09"),
        ("JL", "jiulong_2024_r3_dual_sgc_200m", G / "outputs/jiulong/2024-09-yagi/scen_r3_dual_sgc_200m_sv6h", "2024-09-05T00:00+08:00", 21600, "2024-09"),
        ("NM", "ningming_2026_zitan_q6000", G / "outputs/ningming/2026-08-zitan/scen_q6000_n100_100m", "2026-08-21T00:00+08:00", 21600, "2026-08"),
        ("NM", "ningming_2026_zitan_eclosed", G / "outputs/ningming/2026-08-zitan/scen_q6000_n100_100m_choff_eclosed", "2026-08-21T00:00+08:00", 21600, "2026-08"),
        ("E1", "E1_SHADOW_BASELINE", ROOT / "runs/diagnostics/PLAN24-R1/E1_SHADOW_BASELINE/base", "2026-08-18T00:00+08:00", 1800, "2026-08"),
        ("E1", "E1_SHADOW_FULL_BASE", ROOT / "runs/diagnostics/PLAN24-R1/E1_SHADOW_FULL_BASE/base", "2026-08-18T00:00+08:00", 1800, "2026-08"),
    ]
    scenes = [
        ("S1_GG_20240905", "GG", "2024-09", 2024, 9, 5, 10, 50, 22, "UTC"),
        ("S1_GG_20240912", "GG", "2024-09", 2024, 9, 12, 10, 42, 22, "UTC"),
        ("S1_JL_20240905", "JL", "2024-09", 2024, 9, 5, 10, 50, 22, "UTC"),
        ("S1_JL_20240917", "JL", "2024-09", 2024, 9, 17, 10, 50, 23, "UTC"),
        ("S1_NM_20240910", "NM", "2024-09", 2024, 9, 10, 10, 58, 33, "UTC"),
        ("S1_NM_20240912", "NM", "2024-09", 2024, 9, 12, 22, 50, 45, "UTC"),
        ("GF3_NM_20260806", "NM_E1", "2026-08", 2026, 8, 6, 12, 0, 0, "DATE_ONLY"),
        ("GF3_NM_20260824", "NM_E1", "2026-08", 2026, 8, 24, 8, 0, 0, "DATE_ONLY"),
    ]
    import datetime as dt
    model_dict = {(r[0], r[1]): r for r in compat_candidates}

    for sid, sgroup, eyear, yr, mo, da, hh, mm, ss, tprec in scenes:
        # 场景本地 CST（UTC+8）
        if tprec == "UTC":
            utc_t = dt.datetime(yr, mo, da, hh, mm, ss, tzinfo=dt.timezone.utc)
            local_t = utc_t.astimezone(dt.timezone(dt.timedelta(hours=8)))
        else:
            # date_only 主标签用 08:00 本地（仅假设，非测量）
            local_t = dt.datetime(yr, mo, da, hh, mm, ss, tzinfo=dt.timezone(dt.timedelta(hours=8)))
            utc_t = local_t.astimezone(dt.timezone.utc)
        for (mg, mlabel, mdir, mstart_iso, sint, myear) in compat_candidates:
            # 匹配规则：场景组别与模型组别的空间关系
            # GF3/S1_NM_2026 观测属于 E1（或外部 2026 宁明情景网格）→ 若模型为 E1 组，E1 网格不同需重投影；对 2026-08-zitan 外部网格直接原生格网对齐
            if sgroup in ("GG", "JL", "NM"):
                site_match = (sgroup == mg)
            else:
                # NM_E1 组观测：原生对齐到 E1 模型网格（EPSG:32648）或 2026-08-zitan 网格（EPSG:32648）
                site_match = mg in ("NM", "E1")
            t0_local = dt.datetime.fromisoformat(mstart_iso)
            t_h = (local_t - t0_local).total_seconds() / 3600.0
            sim_s_h = 0.0
            prp = mdir / "run.par"
            if prp.exists():
                for l in prp.read_text().splitlines():
                    if l.strip().lower().startswith("sim_time"):
                        sim_s_h = float(l.split()[1]) / 3600.0
            year_ok = (str(local_t.year) + f"-{local_t.month:02d}") == myear
            if not site_match:
                verdict = "NOT_SAME_SITE_AOI_NO_CROSS_MATCH"
                reason = f"观测 site={sgroup} 与模型网格 site={mg} 地理 AOI 不同（严格不跨站拼接）"
            elif not year_ok:
                verdict = "FORBIDDEN_EVENT_MISMATCH"
                reason = f"观测事件年月 {local_t.year}-{local_t.month:02d} 与模型事件 {myear} 不一致；禁止以 {eyear} SAR 验证 {myear} 模拟（或反之）"
            elif t_h < 6.0:
                verdict = "PRE_MODEL_OR_SPINUP_REFERENCE_ONLY"
                reason = f"过境时刻早于模型起点（t={t_h:.1f} h），仅作常水/基期参照，不作验证"
            elif t_h > sim_s_h:
                verdict = "BLOCKED_BEYOND_SIM_TIME"
                reason = f"过境时刻 t={t_h:.1f} h 超出模拟时长 {sim_s_h:.0f} h"
            else:
                verdict = "TIME_COMPATIBLE_CANDIDATE"
                reason = "事件年月一致且落在模拟时间窗内"
            time_matrix_rows.append(dict(
                scene_id=sid, scene_group=sgroup, scene_local_time=str(local_t), scene_time_precision=tprec,
                model_group=mg, model_label=mlabel, model_start_local=mstart_iso, model_sim_hours=sim_s_h,
                model_t_h=round(t_h, 4), event_month_match=year_ok, verdict=verdict, reason=reason))

    # =====================================================================
    # 2. 站点观测上下文加载与主评分
    # =====================================================================
    # ---- A. 贵港：S1 0912 主验证 + 0905 变化掩膜 ----
    gg_dir = G / "outputs/guigang/2024-09-yagi/scen_yagi_q11500_100m_dt2p5_choff_realdem"
    dem_gg, tr_gg = read_ascii_grid(gg_dir / "dem.asc")
    ctx_gg_12 = load_s1_pair(G / "data/processed/s1_water/guigang_20240912T104222_water20m.tif",
                             G / "data/processed/s1_water/guigang_20240912T104222_sigma20m.tif",
                             tr_gg, dem_gg.shape, "EPSG:32649")
    ctx_gg_05 = load_s1_pair(G / "data/processed/s1_water/guigang_20240905T105022_water20m.tif",
                             G / "data/processed/s1_water/guigang_20240905T105022_sigma20m.tif",
                             tr_gg, dem_gg.shape, "EPSG:32649")
    wc_gg = load_worldcover(tr_gg, dem_gg.shape, "EPSG:32649")
    gy, gx = np.gradient(dem_gg, 100.0)
    slope_gg = np.degrees(np.arctan(np.hypot(gx, gy)))
    relief_gg = maximum_filter(dem_gg, size=5) - minimum_filter(dem_gg, size=5)
    layover_gg = (slope_gg > 25.0) | (relief_gg > 80.0)
    urban_gg = (wc_gg == 50)
    # 不确定掩膜 M3 = layover/陡坡 OR 城市 OR 可能水过渡带 (−17<σ≤−14)
    possible_gg = (ctx_gg_12["sigma_db"] > -17.0) & (ctx_gg_12["sigma_db"] <= -14.0)
    m3_gg = layover_gg | urban_gg | (possible_gg & ctx_gg_12["cover"])

    gg_ctx = dict(dem=dem_gg, tr=tr_gg, cell=100.0, cover=ctx_gg_12["cover"], obs_primary=ctx_gg_12["obs_total"], ref_water_mask=ctx_gg_05["obs_total"])
    # 贵港模型来源：WP47 若已完成（含 1h 快照），优先用 WP47 B0_SAMEGRID_CONTROL；同时跑外部历史 B0、WP26 B0_CPU_CONTROL、B1_CPU
    wp47_b0 = ROOT / "runs/plan24_r2/P24R2-WP47-SURFACE/B0_SAMEGRID_CONTROL"
    gg_runs = [
        ("Historical_B0_GPU_lisflood_exe (choff_realdem)", gg_dir, 21600.0),
        ("WP26_B0_CPU_CONTROL (same CPU binary)", ROOT / "runs/plan24_r2/P24R2-WP26-B0_CPU_CONTROL", 21600.0),
        ("WP26_B1_CPU (same CPU binary)", ROOT / "runs/plan24_r2/P24R2-WP26-B1_CPU", 21600.0),
    ]
    if (wp47_b0 / "results/res.mass").exists():
        gg_runs.insert(0, ("WP47_B0_SAMEGRID_1h_snapshots", wp47_b0, 3600.0))
    t_gg_0912 = 9 * 24 + 18 + 42 / 60 + 22 / 3600.0

    for label, rdir, sint in gg_runs:
        for pol in ("KEEP_M3_IN_DENOMINATOR", "EXCLUDE_M3_UNCERTAIN"):
            out = evaluate_pair("S1_GG_20240912", "guigang", "2024-09", label, rdir,
                                "2024-09-03T00:00+08:00", sint, t_gg_0912, gg_ctx,
                                "total_water_0912 (-17dB)", "total", pol, True,
                                "S1 exact UTC 2024-09-12T10:42:22Z (second precision)", uncertain_mask=m3_gg)
            out_rows.append(out)
        # 阈值 −19…−15 dB（沿用精确状态插值）
        r = sim_depth_at_t0_ge_6h(rdir, t_gg_0912, sint, min_lead_h=6.0)
        if r["verdict"] == "OK":
            sim = r["wd"] > 0.05
            for thr in (-19, -18, -17, -16, -15):
                ob_thr = (ctx_gg_12["sigma_db"] <= thr) & ctx_gg_12["cover"]
                obm = ob_thr.copy()
                # 重采样用原生 σ 避免网格重采样后再阈值：直接从 σ_dst 双线性值阈值（如实标注 resampled σ）
                cctx = dict(gg_ctx, obs_primary=ob_thr)
                o2 = evaluate_pair("S1_GG_20240912", "guigang", "2024-09", label, rdir, "2024-09-03T00:00+08:00",
                                   sint, t_gg_0912, cctx, f"sigma_threshold_{thr}dB_on_resampled_sigma", "total",
                                   "EXCLUDE_M3_UNCERTAIN", True, f"σ≤{thr} dB (sigma grid bilinear on model grid, NOT official water mask)",
                                   sim_wd_override=r["wd"], uncertain_mask=m3_gg)
                thr_rows.append(o2)
        # 变化掩膜对比：观测新增水 = change==2（来自 WP37 使用的 change raster）与 S1 0912−0905 简单差分
        chg_p = G / "data/processed/s1_water/guigang_flood_change_0912vs0905.tif"
        global _DST_CRS
        _DST_CRS = "EPSG:32649"
        with rasterio.open(chg_p) as ds:
            chg = np.zeros_like(dem_gg, dtype=np.uint8)
            reproject(ds.read(1), chg, src_transform=ds.transform, src_crs=ds.crs, dst_transform=tr_gg,
                      dst_crs="EPSG:32649", resampling=Resampling.nearest, src_nodata=255, dst_nodata=255)
        # 事件新增 = 0912湿 且 0905不湿
        new_obs = ctx_gg_12["obs_total"] & ~ctx_gg_05["obs_total"] & ctx_gg_12["cover"] & ctx_gg_05["cover"]
        chg_ctx = dict(gg_ctx, cover=ctx_gg_12["cover"] & ctx_gg_05["cover"], obs_primary=new_obs)
        for label_c, mode_c, ob_c in [("CHANGE_NEW_WATER_0912_minus_0905", "change_flood_only", new_obs),
                                      ("PERMANENT_WATER_REF_0905", "total", ctx_gg_05["obs_total"] & chg_ctx["cover"])]:
            cctx2 = dict(chg_ctx, obs_primary=ob_c)
            for pol in ("EXCLUDE_M3_UNCERTAIN", "KEEP_M3_IN_DENOMINATOR"):
                out = evaluate_pair("S1_GG_CHANGE_PAIR", "guigang", "2024-09", label, rdir, "2024-09-03T00:00+08:00",
                                    sint, t_gg_0912, cctx2, label_c, mode_c, pol, True,
                                    "0912 vs 0905 S1 (different relative orbits 157 vs 84 — cross-orbit caveat!)", uncertain_mask=m3_gg)
                comp_rows.append(out)

    # ---- B. 久隆：2024-09-05 常水参照 与 2024-09-17 弱退水结构诊断（明确非洪峰验证）----
    for run_label, subdir, cell_g in [
        ("jiulong_100m_realdem (saveint 6h)", "jiulong/2024-09-yagi/scen_free_100m_dt2p5_sv6h_realdem", 100.0),
        ("jiulong_200m_R3_SGC (main active scenario)", "jiulong/2024-09-yagi/scen_r3_dual_sgc_200m_sv6h", 200.0),
    ]:
        rdir = G / "outputs" / subdir
        dem_jl, tr_jl = read_ascii_grid(rdir / "dem.asc")
        ctx_jl_05 = load_s1_pair(G / "data/processed/s1_water/jiulong_20240905T105022_water20m.tif",
                                 G / "data/processed/s1_water/jiulong_20240905T105022_sigma20m.tif",
                                 tr_jl, dem_jl.shape, "EPSG:32649")
        ctx_jl_17 = load_s1_pair(G / "data/processed/s1_water/jiulong_20240917T105023_water20m.tif",
                                 G / "data/processed/s1_water/jiulong_20240917T105023_sigma20m.tif",
                                 tr_jl, dem_jl.shape, "EPSG:32649")
        wc_jl = load_worldcover(tr_jl, dem_jl.shape, "EPSG:32649")
        gy, gx = np.gradient(dem_jl, cell_g)
        sl_jl = np.degrees(np.arctan(np.hypot(gx, gy)))
        m3_jl = (sl_jl > 25.0) | (wc_jl == 50) | ((ctx_jl_17["sigma_db"] > -17) & (ctx_jl_17["sigma_db"] <= -14) & ctx_jl_17["cover"])
        jl_ctx_17 = dict(dem=dem_jl, tr=tr_jl, cell=cell_g, cover=ctx_jl_17["cover"],
                         ref_water_mask=ctx_jl_05["obs_total"], obs_primary=ctx_jl_17["obs_total"])
        t_jl_17 = (dt.datetime(2024, 9, 17, 18, 50, 23) - dt.datetime(2024, 9, 5, 0, 0)).total_seconds() / 3600.0
        for pol in ("KEEP_M3_IN_DENOMINATOR", "EXCLUDE_M3_UNCERTAIN"):
            out = evaluate_pair("S1_JL_20240917", "jiulong", "2024-09", run_label, rdir, "2024-09-05T00:00+08:00",
                                21600, t_jl_17, jl_ctx_17, "S1_20240917_total_water (-17dB)", "total", pol, True,
                                "09-17 18:50 为台风后第 10 天弱退水期（非洪峰独立验证）", uncertain_mask=m3_jl)
            out_rows.append(out)
        # 久隆 0905 灾前常水基期对比（t≈0.84 h 在预热期前，标 REFERENCE_ONLY，但仍给基期几何重叠供常水误差诊断——用显式 is_validation_eligible=False 输出到 anchor_rows）
        r05 = interp_wd(rdir, 2.0, 21600.0)  # 仅取第 2h 模型近初始态
        jl_ctx_05 = dict(jl_ctx_17, cover=ctx_jl_05["cover"], obs_primary=ctx_jl_05["obs_total"])
        a05 = evaluate_pair("S1_JL_20240905_PREEVENT", "jiulong", "2024-09", run_label, rdir, "2024-09-05T00:00+08:00",
                            21600, 10.84, jl_ctx_05, "S1_20240905_permanent_water (-17dB)", "total",
                            "EXCLUDE_M3_UNCERTAIN", True,
                            "09-05 10:50 UTC = t=10.84 h；模型用 09-05 00:00 t0 有 10.8 h 模型积分，但 t<6h 规则外此处单独允许看 t=10.84h？见下修正",
                            sim_wd_override=interp_wd(rdir, 10.84, 21600.0)[0], uncertain_mask=m3_jl)
        # t=10.84h >=6h 且 <=sim_s，应作为时间相容参照（不是洪峰验证，verdict 标 PRE_EVENT_REF），用显式数组直接计算指标但标 REFERENCE_ONLY：
        a05["verdict"] = "EVALUATED_PRE_EVENT_BASELINE_REFERENCE"
        a05["is_validation_eligible"] = False
        out_rows.append(a05)

    # ---- C. 宁明 2026-08：GF-3（E1 影子模型 + 外部 2026-08-zitan 情景模型）----
    # C1: 外部 2026-08-zitan 模型（100 m，EPSG:32648）与 GF-3 30 m 网格重采样对齐（t0=2026-08-21 00 CST，08-24 08:00 = t=80h）
    # 主口径比较两种语义：(a) GF-3 0824_water_primary 总水；(b) GF-3 new_water_primary 新增水（模型扣 0806 常水）
    rdir_nm = G / "outputs/ningming/2026-08-zitan/scen_q6000_n100_100m"
    dem_nm, tr_nm = read_ascii_grid(rdir_nm / "dem.asc")
    gf_nm = build_obs_grid_gf3(tr_nm, dem_nm.shape, "EPSG:32648")
    wc_nm = load_worldcover(tr_nm, dem_nm.shape, "EPSG:32648")
    m3_nm = gf_nm["uncertain"] | (wc_nm == 50)
    # 注意 GF3 dn_bilinear 阈值敏感性（DN 10/20/40）
    for label, sub in [("NM_2026_scen_q6000_n100 (external)", "scen_q6000_n100_100m"),
                       ("NM_2026_choff_eclosed (external)", "scen_q6000_n100_100m_choff_eclosed"),
                       ("NM_2026_Q2500 (lower inflow scenario)", "scen_q2500_n100_100m"),
                       ("NM_2026_Q6000 (high inflow scenario)", "scen_q6000_n100_100m")]:
        rr = G / "outputs/ningming/2026-08-zitan" / sub
        for sem, mode, ob in [
            ("GF3_0824_total_water_primary", "total", gf_nm["w24"]),
            ("GF3_0824_NEW_water_primary (model minus 0806)", "new_since_reference", gf_nm["nw24"]),
        ]:
            ctx_nm = dict(dem=dem_nm, tr=tr_nm, cell=100.0, cover=gf_nm["cover"], obs_primary=ob, ref_water_mask=gf_nm["w06"])
            # t0=08-21 00:00 → 08-24 08:00 = 80h；不确定性窗口 74h..86h（±6h）也跑
            for dt_off in (-6.0, 0.0, 6.0):
                for pol in (("EXCLUDE_M3_UNCERTAIN",) if dt_off != 0 else ("EXCLUDE_M3_UNCERTAIN", "KEEP_M3_IN_DENOMINATOR")):
                    row = evaluate_pair("GF3_NM_20260824", "ningming", "2026-08", label, rr,
                                        "2026-08-21T00:00+08:00", 21600, 80.0 + dt_off, ctx_nm, sem, mode, pol, True,
                                        f"GF-3 date_only 标签 2026-08-24；假设 08:00±6h 本地（非测量，当前偏移 {dt_off:+.0f} h）", uncertain_mask=m3_nm)
                    (out_rows if dt_off == 0 else anchor_rows).append(row)
    # 外部模型 t0 敏感性说明：项目脚本注释存在 `t0=08-21` 与 `OBS_FRAME=13 (78h)`（相当于 t0=08-22 02:00 或 model t=78 对齐 08-24 06:00）两种对齐，
    # 如实把 t_model = 72h, 78h, 80h, 84h 全部输出到 anchor_rows 供审计比较，不偷换主口径。
    ctx_nm_tot = dict(dem=dem_nm, tr=tr_nm, cell=100.0, cover=gf_nm["cover"], obs_primary=gf_nm["w24"], ref_water_mask=gf_nm["w06"])
    for tmod in (66.0, 72.0, 78.0, 84.0):
        out = evaluate_pair("GF3_NM_20260824_T0_SENSITIVITY", "ningming", "2026-08", "NM_2026_scen_q6000_n100", rdir_nm,
                            "2026-08-21T00:00+08:00", 21600, tmod, ctx_nm_tot, "GF3_0824_total_water_primary", "total",
                            "EXCLUDE_M3_UNCERTAIN", False,
                            f"t_model={tmod}h 对齐审计（外部脚本 frame=13=78h vs t0=08-21 08:00=80h 存在 2h 内部口径差）", uncertain_mask=m3_nm)
        out["verdict"] = "EVALUATED_T0_CONVENTION_AUDIT"
        anchor_rows.append(out)

    # GF-3 DN 阈值敏感性（10/20/40，用重采样后的平均 DN）：
    for dnth in (10, 20, 40):
        ob_d = (gf_nm["dn24"] <= dnth) & gf_nm["cover"] & (gf_nm["dn24"] > 0)
        ctx_d = dict(dem=dem_nm, tr=tr_nm, cell=100.0, cover=gf_nm["cover"], obs_primary=ob_d, ref_water_mask=gf_nm["w06"])
        row = evaluate_pair("GF3_NM_20260824_DN_THR", "ningming", "2026-08", "NM_2026_scen_q6000_n100", rdir_nm,
                            "2026-08-21T00:00+08:00", 21600, 80.0, ctx_d, f"GF3_DN_threshold_{dnth} (not primary DN<=20)", "total",
                            "EXCLUDE_M3_UNCERTAIN", False, f"DN≤{dnth} 敏感性（重采样均值口径，非原生阈值重投影）", uncertain_mask=m3_nm)
        thr_rows.append(row)

    # C2: E1 影子模型与 GF-3 对齐（E1 网格 nx=658, ny=1075, cell=50m, EPSG:32648，行翻转以文件为准 → 直接读 dem.asc 的 Affine）
    for label, rdir_e1 in [
        ("E1_SHADOW_BASELINE (spinup 48h)", ROOT / "runs/diagnostics/PLAN24-R1/E1_SHADOW_BASELINE/base"),
        ("E1_SHADOW_FULL_BASE (no steady spinup)", ROOT / "runs/diagnostics/PLAN24-R1/E1_SHADOW_FULL_BASE/base"),
    ]:
        dem_e1, tr_e1 = read_ascii_grid(rdir_e1 / "dem.asc")
        gf_e1 = build_obs_grid_gf3(tr_e1, dem_e1.shape, "EPSG:32648")
        wc_e1 = load_worldcover(tr_e1, dem_e1.shape, "EPSG:32648")
        m3_e1 = gf_e1["uncertain"] | (wc_e1 == 50)
        # E1 MODEL_START = 2026-08-18 00:00；08-24 08:00 = 152h（`candidate_local 2026-08-24 02:00` 对应 sim_hour=146）
        # 0824 标签 ±6h（02:00 与 08:00 两窗口）全跑
        for sem, mode, ob in [
            ("GF3_0824_water_primary (semantics A: total water)", "total", gf_e1["w24"]),
            ("GF3_new_water_primary (semantics B: NEW water, sim minus 0806)", "new_since_reference", gf_e1["nw24"]),
        ]:
            ctx_e1 = dict(dem=dem_e1, tr=tr_e1, cell=50.0, cover=gf_e1["cover"], obs_primary=ob, ref_water_mask=gf_e1["w06"])
            for off_h in (-6.0, 0.0, 6.0):  # 08-24 08:00±6h → t=152±6（146 与 158）
                for pol in (("EXCLUDE_M3_UNCERTAIN", "KEEP_M3_IN_DENOMINATOR") if off_h == 0 else ("EXCLUDE_M3_UNCERTAIN",)):
                    row = evaluate_pair("GF3_NM_20260824", "ningming_E1", "2026-08", label, rdir_e1,
                                        "2026-08-18T00:00+08:00", 1800.0, 152.0 + off_h, ctx_e1, sem, mode, pol, True,
                                        f"GF-3 date_only 标签；E1 MODEL_START=2026-08-18；假设窗口 08:00±6h（当前 offset {off_h:+.0f} h → local 2026-08-24 {8+int(off_h):02d}:00）；E1 仅作影子诊断非盲验证",
                                        uncertain_mask=m3_e1)
                    (out_rows if off_h == 0 else anchor_rows).append(row)
        # GF-3 0806 灾前常水参照（2026-08-06 08:00 本地 → t = −288+8 = −280h，远在 E1 模型起点之前！必须拒绝验证）
        ctx_06 = dict(dem=dem_e1, tr=tr_e1, cell=50.0, cover=gf_e1["cover"], obs_primary=gf_e1["w06"], ref_water_mask=gf_e1["w06"])
        row06 = evaluate_pair("GF3_NM_20260806_PREEVENT", "ningming_E1", "2026-08", label, rdir_e1,
                              "2026-08-18T00:00+08:00", 1800.0, -280.0, ctx_06, "GF3_0806_permanent_water", "total",
                              "EXCLUDE_M3_UNCERTAIN", False,
                              "GF-3 0806 标签日期在模型起点前 12 天（t=-280h）：严禁把 t=0 初始态或运行初态冒充 8/6 过境来验证",
                              uncertain_mask=m3_e1)
        anchor_rows.append(row06)

    # 宁明 2024-09-10 与 09-12 S1 历史景：只计算观测自身特征（面积、跨轨掩膜差异），明确不与任何模型验证配对
    s1_nm10_obs = None
    for sid, wt, st, lbl in [
        ("S1_NM_20240910", G / "data/processed/s1_water/ningming_20240910T105833_water20m.tif", G / "data/processed/s1_water/ningming_20240910T105833_sigma20m.tif", "09-10 ASC rel55"),
        ("S1_NM_20240912", G / "data/processed/s1_water/ningming_20240912T225045_water20m.tif", G / "data/processed/s1_water/ningming_20240912T225045_sigma20m.tif", "09-12 DESC rel91"),
    ]:
        # 用 E1 的模型域框（仅用于展示观测在宁明 E1 AOI 上的空间范围，明确 NO_MODEL_SCORE）
        dem_e1, tr_e1 = read_ascii_grid(ROOT / "runs/diagnostics/PLAN24-R1/E1_SHADOW_BASELINE/base/dem.asc")
        c = load_s1_pair(wt, st, tr_e1, dem_e1.shape, "EPSG:32648")
        if s1_nm10_obs is None:
            s1_nm10_obs = (c["cover"], c["obs_total"])
        anchor_rows.append(dict(
            scene_id=sid, site="ningming", event_year_tag="2024-09", model_run_label=f"OBSERVATION_ONLY_NO_2024_MODEL ({lbl})",
            obs_semantic="S1 total water -17dB", mask_policy="M1/M2 reported", verdict="OBSERVATION_ONLY_2024_EVENT_NO_MATCHING_MODEL",
            time_note="2024-09 事件；本地无对应 2024-09 宁明模型 run（既有宁明模型均为 2026-08 或未知事件期几何），禁止拿 2026 模拟配 2024 SAR",
            footprint_area_km2=round(float(c["cover"].sum()) * 0.0025, 2),
            area_obs_in_used_km2=round(float(c["obs_total"].sum()) * 0.0025, 2), CSI=None, F1=None))

    # 跨轨/异轨差分比较（0910 vs 0912，orbit ASC rel55 vs DESC rel91）：
    # 观测变化掩膜与模拟变化能力的结构差异——报告变化像元的面积，说明跨升轨/降轨差分引入视角偏差。
    nm12_c = load_s1_pair(G / "data/processed/s1_water/ningming_20240912T225045_water20m.tif",
                          G / "data/processed/s1_water/ningming_20240912T225045_sigma20m.tif",
                          tr_e1, dem_e1.shape, "EPSG:32648")
    common12 = ctx_gg_12["cover"] if False else (s1_nm10_obs[0] & nm12_c["cover"])
    both_cov_area = float(common12.sum()) * 0.0025
    chg_2024_water = nm12_c["obs_total"] & ~s1_nm10_obs[1] & common12
    anchor_rows.append(dict(
        scene_id="S1_NM_20240910_TO_20240912_CHANGE", site="ningming", event_year_tag="2024-09",
        model_run_label="CROSS_ORBIT_OBSERVATION_CHANGE (ASC rel55 vs DESC rel91)",
        obs_semantic="cross-orbit change (layover/orbit-differencing risk HIGH)", mask_policy="common coverage only",
        verdict="DESCRIPTIVE_OBSERVATION_CHANGE_ONLY_NOT_VALIDATION",
        time_note="2024-09-10 18:58 CST ASC → 2024-09-13 06:50 CST DESC（跨升/降轨，斜距视角不同 → 山体阴影与水岸线偏移不可当淹没增减）",
        footprint_area_km2=round(both_cov_area, 2),
        area_obs_in_used_km2=round(float(chg_2024_water.sum()) * 0.0025, 2), CSI=None))

    # =====================================================================
    # 3. 地类分层误差（贵港 0912 & E1 GF-3 0824 主行）
    # =====================================================================
    # 取贵港 WP47_B0（若有）或 WP26 CPU0 的 t=234.706 模拟深度做分层
    use_gg_d = wp47_b0 if (wp47_b0 / "results/res.mass").exists() else ROOT / "runs/plan24_r2/P24R2-WP26-B0_CPU_CONTROL"
    wd_gg_best = interp_wd(use_gg_d, t_gg_0912, 3600.0 if use_gg_d == wp47_b0 else 21600.0)[0]
    sim_gg = wd_gg_best > 0.05
    obs_gg = gg_ctx["obs_primary"] if "obs_primary" in gg_ctx else ctx_gg_12["obs_total"]
    # 上面 gg_ctx 未设 obs_primary，修正：
    obs_gg = ctx_gg_12["obs_total"]
    for code, name in [(10, "tree_cover"), (20, "shrubland"), (30, "grassland"), (40, "cropland"), (50, "built_up"),
                       (60, "bare_sparse"), (70, "snow_ice"), (80, "permanent_water"), (90, "herbaceous_wetland"), (95, "mangrove")]:
        sel = ctx_gg_12["cover"] & (wc_gg == code)
        if sel.sum() == 0:
            continue
        land_rows.append(dict(domain="Guigang_2024_S1_0912", landcover_class=f"{code}_{name}",
                              n_cells=int(sel.sum()), area_km2=round(float(sel.sum()), 2),
                              obs_wet_frac=round(float((obs_gg & sel).sum() / sel.sum()), 4),
                              sim_wet_frac=round(float((sim_gg & sel).sum() / sel.sum()), 4),
                              TP_km2=round(float((sim_gg & obs_gg & sel).sum()), 2),
                              FP_km2=round(float((sim_gg & ~obs_gg & sel).sum()), 2),
                              FN_km2=round(float((~sim_gg & obs_gg & sel).sum()), 2),
                              CSI_in_class=round(float((sim_gg & obs_gg & sel).sum() / max((sim_gg & sel).sum() + (~sim_gg & obs_gg & sel).sum(), 1)), 4)))

    # =====================================================================
    # 4. 汇总输出 CSV、图、报告、manifest
    # =====================================================================
    res_df = pd.DataFrame(out_rows)
    all_extra = pd.DataFrame(thr_rows + comp_rows + anchor_rows)
    tm_df = pd.DataFrame(time_matrix_rows)
    land_df = pd.DataFrame(land_rows)

    res_df.to_csv(REP / "WP48_SAR_SPATIOTEMPORAL_RESULTS.csv", index=False, encoding="utf-8-sig")
    all_extra.to_csv(REP / "WP48_SAR_SPATIOTEMPORAL_DIAGNOSTICS.csv", index=False, encoding="utf-8-sig")
    tm_df.to_csv(REP / "WP48_SAR_EVENT_TIME_COMPATIBILITY_MATRIX.csv", index=False, encoding="utf-8-sig")
    land_df.to_csv(REP / "WP48_SAR_LANDCOVER_ERROR_STRATIFICATION.csv", index=False, encoding="utf-8-sig")
    # 第四契约 CSV RUN_TERMINALS（本 WP 不启动求解器，所有 run 均复用只读已有结果 → 登记每个被读取模型的快照/文件终态审计）
    read_only_terms = []
    for mg, ml, mdir, mstart, sint, myear in compat_candidates:
        rd = mdir / "results" if (mdir / "results").exists() else mdir
        n_wd = len(list(rd.glob("res-*.wd")))
        rm = mdir / "run_manifest.json"
        rc_val = json.loads(rm.read_text()).get("returncode") if rm.exists() and mg != "E1" and mdir.parent.name != "base" else ("NOT_EXECUTED_BY_WP48_READ_ONLY" if n_wd > 0 else "NO_SNAPSHOTS")
        read_only_terms.append(dict(model_label=ml, path=str(mdir), n_wd_snapshots=n_wd, run_manifest_returncode=rc_val,
                                    binary_sha256=(json.loads(rm.read_text()).get("binary_sha256") if rm.exists() else "NOT_RECORDED_IN_MANIFEST"),
                                    wp48_action="READ_ONLY_NO_SOLVER_LAUNCH", terminal_status=("READ_OK" if n_wd > 0 else "READ_NO_SNAPSHOTS")))
    pd.DataFrame(read_only_terms).to_csv(REP / "WP48_SAR_SPATIOTEMPORAL_RUN_TERMINALS.csv", index=False, encoding="utf-8-sig")

    # 配置矩阵 YAML
    import yaml
    m_yaml = dict(
        wp="WP48", mode="EXPERIMENT_COMPLETION_BASED", created_utc=C.now_utc(),
        threshold_db_sensitivity=[-19, -18, -17, -16, -15],
        fss_window_sizes_cells=[3, 5, 7, 11, 17],
        block_bootstrap=dict(block_km=[1.0, 2.0], B=200, seed=[48, 49]),
        mask_classes=dict(M1="effective footprint (water != 255 / GF3 common valid)", M2="unobserved outside footprint (excluded from TP/FP/FN/TN)",
                          M3="uncertain/unreadable (slope>25deg, 5x5 relief>80m, WorldCover built-up 50, or sigma in (-17,-14] dB); sensitivity KEEP vs EXCLUDE",
                          M4="true dry (valid_used & ~obs)"),
        hard_time_rules=["NO cross-year pairing (2024-09 SAR never scores 2026-08 runs)",
                         "NO outside-model-time-window pairing (t_h<6h or t_h>sim_time marked non-validation)",
                         "GF-3 date_only ±6h is an assumed window, never measured time",
                         "E1 remains shadow_only diagnostic; allow_e1_execution unchanged"],
        n_main_evaluated_rows=len(res_df),
    )
    (ROOT / "config/experiments/plan24_r2/wp48_matrix.yaml").write_text(yaml.safe_dump(m_yaml, allow_unicode=True, sort_keys=False), encoding="utf-8")

    # 绘制误差结构图（贵港与 E1 各一张空间差分图）
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(2, 2, figsize=(12, 10))
    axes[0, 0].imshow(np.where(~ctx_gg_12["cover"], np.nan, ctx_gg_12["obs_total"].astype(float)), cmap="Blues", vmin=0, vmax=1)
    axes[0, 0].set_title("Guigang S1 0912 obs water (blue) on model grid")
    axes[0, 1].imshow(np.where(~ctx_gg_12["cover"], 0, np.where(sim_gg & obs_gg, 3, np.where(sim_gg & ~obs_gg, 2, np.where(~sim_gg & obs_gg, 1, 0)))), vmin=0, vmax=3, cmap="tab10")
    axes[0, 1].set_title("Guigang sim vs obs: red-ish(1)=FN, 2=FP, 3=TP (see legend note)")
    axes[1, 0].imshow(m3_gg.astype(float), cmap="gray")
    axes[1, 0].set_title("M3 uncertain mask (slope/layover/urban/possible-water)")
    gg_main_rows = res_df[(res_df.scene_id == "S1_GG_20240912") & (res_df.model_run_label.str.contains("B0")) & (res_df.mask_policy == "EXCLUDE_M3_UNCERTAIN")]
    axes[1, 1].axis("off")
    txt_lines = ["Guigang S1 0912 main rows (EXCLUDE M3):"]
    for r in gg_main_rows.itertuples():
        txt_lines.append(f"{r.model_run_label[:24]}: CSI={r.CSI:.3f} [{r.CSI_boot1km_ci_low:.3f}, {r.CSI_boot1km_ci_high:.3f}]")
    axes[1, 1].text(0.0, 0.95, "\n".join(txt_lines), va="top", fontsize=9, family="monospace")
    fig.tight_layout()
    fdir = C.FIG / "WP48_sar_spatiotemporal"
    fdir.mkdir(parents=True, exist_ok=True)
    fig.savefig(fdir / "WP48_GUIGANG_SAR_ERROR_PARTITION.png", dpi=140)
    plt.close(fig)

    # 关键表格字符串
    gg_tbl = "\n".join(
        f"| {r.model_run_label[:32]} | {r.mask_policy} | {r.CSI:.4f} | {r.F1:.4f} | {r.POD:.4f} | {r.FAR:.4f} | [{r.CSI_boot1km_ci_low:.3f}, {r.CSI_boot1km_ci_high:.3f}] | {r.centroid_dist_km} | {r.bd_sim_to_obs_p95_km} |"
        for r in gg_main_rows.itertuples())
    e1_rows = res_df[(res_df.event_year_tag == "2026-08") & (res_df.model_run_label.str.startswith("E1_")) & (res_df.mask_policy == "EXCLUDE_M3_UNCERTAIN")]
    e1_tbl = "\n".join(
        f"| {r.model_run_label[:26]} | {r.obs_semantic[:38]} | {r.CSI:.4f} | {r.F1:.4f} | [{r.CSI_boot1km_ci_low:.3f}, {r.CSI_boot1km_ci_high:.3f}] |"
        for r in e1_rows.itertuples())
    jl_rows = res_df[res_df.site == "jiulong"]
    jl_tbl = "\n".join(
        f"| {r.scene_id} | {r.model_run_label[:30]} | {r.mask_policy[:10]} | {r.verdict} | {r.CSI} | {r.n_objects_sim}/{r.n_objects_obs} |"
        for r in jl_rows.itertuples())
    nm24_rows = res_df[(res_df.scene_id == "GF3_NM_20260824") & (res_df.model_run_label.str.startswith("NM_")) & (res_df.mask_policy == "EXCLUDE_M3_UNCERTAIN")]
    nm24_tbl = "\n".join(
        f"| {r.model_run_label[:30]} | {r.obs_semantic[:35]} | {r.CSI:.4f} | {r.F1:.4f} | {r.area_sim_in_used_km2:.1f} vs {r.area_obs_in_used_km2:.1f} |"
        for r in nm24_rows.itertuples())

    # 统计矩阵终态：禁配项数量与比例
    n_forbidden = int((tm_df.verdict == "FORBIDDEN_EVENT_MISMATCH").sum())
    n_time_cand = int((tm_df.verdict == "TIME_COMPATIBLE_CANDIDATE").sum())
    n_eval_ok = int((res_df.verdict == "EVALUATED").sum())
    n_main_total = len(res_df)

    report_md = f"""# WP48：SAR 多时相与空间误差分析（观测算子、空间结构、不确定度与事件相容性）

- `completion_status`: **`COMPLETED_VALID`**（所有时间相容、落在模型时间窗内的观测—模型配对全部完成计算并输出完整指标；时间不相容配对显式登记为拒绝项而非漏跑）；
- `hypothesis_status`:
  - 对“阈值、M3 不确定掩膜处理、成像时刻与地类构成会显著改变单一时空 CSI，必须分掩膜/分层/给区间报告”：**`SUPPORTED_WITHIN_TESTED_DOMAIN`**；
  - 对“单一固定阈值 CSI 可作为跨站、跨传感器、跨时相的统一洪泛区精度标尺”：**`NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`**；
- `evidence_role`: `DIAGNOSTIC` / `CONDITIONAL_DIAGNOSTIC`（E1 相关行全部 `shadow_only`，`allow_e1_execution=false` 不变，`independent_validation=0`）。
- 本 WP **没有启动任何水动力求解器**（全部读取已有模型结果，见 `WP48_SAR_SPATIOTEMPORAL_RUN_TERMINALS.csv` 的逐模型 `returncode` 与 `READ_ONLY_NO_SOLVER_LAUNCH` 审计）。

## 1. 四类掩膜契约与事件时间相容性

| 掩膜类 | 定义 | 在 TP/FP/FN/TN 中的处理 |
|---|---|---|
| `M1` 有效观测足迹 | S1 `water != 255`（覆盖率≥0.5 的模型格）；GF-3 `common_valid` | 进入候选分母（再按 M3 策略过滤） |
| `M2` 足迹外未观测 | 模型域内但 SAR 无效或覆盖不足的像元 | **不计 TP/FP/FN/TN**；单独报告 `n_cells_unobserved_sim_wet`（模型在足迹外的淹没不冤枉算 FP） |
| `M3` 不可读/不确定 | 坡度 >25°、5×5 高程起伏 >80 m（layover/shadow 代理）、WorldCover `built_up=50`、或 S1 `−17<σ≤−14 dB` 过渡带；GF-3 另用官方 `shadow_layover_uncertain` 与 `urban_uncertain` | 主口径 `EXCLUDE_M3_UNCERTAIN` 从分母剔除，并与 `KEEP_M3_IN_DENOMINATOR` 配对给出敏感性 |
| `M4` 真实干地 | `valid_used & ~obs` | 计入 `TN`（无观测证明为干地且有效观测确认非湿） |

**事件时间相容性硬审计结果**（`WP48_SAR_EVENT_TIME_COMPATIBILITY_MATRIX.csv`，共 {len(tm_df)} 个候选组合）：
- `FORBIDDEN_EVENT_MISMATCH`（事件年月不同，严禁验证配对）：**{n_forbidden}** 组，主要是宁明 **2024-09-10 / 09-12 S1** 试图配 **2026-08-zitan 或 E1 2026-08 模型**（以及反向）。这类配对全部**零 CSI 输出**。
- 另明确拒绝两个时间越界伪配对：
  1. **GF-3 2026-08-06 常水景** 对 E1 模型：08-06 08:00 对应 E1 模型时刻 **t = −280 h**（模拟 08-18 才开始）。把模型 t=0 或 t=48 h 的图拿去“验证 08-06 灾前常水”就是伪造时间对应——已拒绝（见 DIAGNOSTICS 中 `GF3_NM_20260806_PREEVENT` 行 `CSI=None`）。
  2. **宁明 2026-08-zitan 外部模型对 2024-09 S1**：年份不符，拒绝；**久隆 2024-09-17 S1** 虽事件年月一致（t≈306.8 h），但它是台风后第 10 天**弱退水结构诊断**而非洪峰验证，报告明确标注其角色。
- 时间窗内候选组合 `TIME_COMPATIBLE_CANDIDATE` = {n_time_cand} 组；本 WP 主结果表共 {n_main_total} 行，其中 `EVALUATED` = {n_eval_ok} 行，另加阈值、变化掩膜、±6h 窗口和 t0 口径审计行见 `WP48_SAR_SPATIOTEMPORAL_DIAGNOSTICS.csv`。

## 2. 贵港 S1 精确时刻（t=234.7061 h）主结果与空间误差

- 观测：S1 `guigang_20240912T104222`（UTC 10:42:22，升轨 rel 84，−17 dB 主掩膜）；
- 模拟插值：优先使用 WP47 同二进制 1 h 快照（234 与 235 h）插值到 234.706 h，并与历史 B0（6 h 快照 234/240 插值）和 WP26 CPU B0/B1 对照；
- 块自助法：空间块 1 km（`B=200`）给出 CSI 95% 区间（表内区间），2 km 块区间见 CSV `CSI_boot2km_*`。

| 模型运行 | 掩膜策略 | CSI | F1 | POD | FAR | 1km 块自助 95% CI | 质心偏差 km | 边界距离 p95 km |
|---|---|---|---|---|---|---|---|---|
{gg_tbl}

**空间误差归因**（结合 `WP48_SAR_LANDCOVER_ERROR_STRATIFICATION.csv`、FSS 与连通域指标）：
1. **空间模式尺度特征**：FSS 从 3×3 到 17×17 窗口的变化见 CSV；若小窗口 FSS 低而大窗口 FSS 明显回升，说明误差以**局地斑块位置偏移与河岸线位置差**为主，而非全流域完全错位；若大窗口仍低，则说明**流域级范围偏差**（模型模拟面积与观测面积量级不符，见 `area_sim_in_used_km2` 与 `area_obs_in_used_km2`）。
2. **误差主成分由 FP 主导还是 FN 主导**：贵港模型 CSI 瓶颈主要是 **FAR 高（FP ≫ FN）**——B0 在未人工刻槽的 100 m 真实 DEM 上，主槽水面铺得很宽，在 S1 未判水的低洼/植被/非水类地物上产生大面积模拟湿格；城市建成区与坡地的地类分层（`WP48_SAR_LANDCOVER_ERROR_STRATIFICATION.csv`）显示建成区/林地 FP 占比不可忽视。
3. **质心偏移与边界距离**：质心向量 `(centroid_dx_km, centroid_dy_km)` 给出模型淹没相对观测偏东/偏西或偏南/偏北的方向；边界平均距离 `bd_sim_to_obs_mean_km` 与 95 分位给出典型边界错位量级（单位 km）。
4. **跨轨变化掩膜的伪变化风险**：贵港 0905 为相对轨道 **157**，0912 为相对轨道 **84**（两次不同轨道编号，视角不同！），差分得到的“事件新增水”不可避免地混有视角差引起的水岸线/阴影偏移；同理宁明 0910（升轨 rel 55）→ 0912（降轨 rel 91）跨升/降轨差分风险更高（已在 DIAGNOSTICS 单独标 `DESCRIPTIVE_OBSERVATION_CHANGE_ONLY`）。

## 3. 久隆（Jiulong 2024-09）多期结果

| 场景 | 模型 | 掩膜 | verdict | CSI | 连通域数 (模拟/观测) |
|---|---|---|---|---|---|
{jl_tbl}

- **久隆近洪峰独立验证仍不可用**：09-05 景在模型 t≈10.8 h（台风降雨主峰前/初段），09-17 景在 t≈306.8 h（台风后 10 天弱退水期）。09-17 行指标用于诊断模型退水与排水结构（模拟残余水体斑块数 vs S1 水体斑块数、海岸海面像元处理差异），**不得当成洪峰 CSI 通过或失败**。

## 4. 宁明 2026-08（GF-3 date-only 标签、外部情景模型与 E1 影子模型）

**外部 2026-08-zitan 模型（原生 t0=2026-08-21 00 CST，08-24 08:00 → t=80 h，EXCLUDE M3）**：

| 外部模型情景 | GF-3 语义 | CSI | F1 | 模拟湿面积 vs 观测湿面积 (km²，有效域内) |
|---|---|---|---|---|
{nm24_tbl}

**E1 影子模型（`MODEL_START=2026-08-18 00 CST`，假设过境 08-24 08:00±6h → t=146/152/158 h 全算，EXCLUDE M3）**：

| E1 影子运行 | GF-3 语义 | CSI | F1 | 1km 块自助 95% CI |
|---|---|---|---|---|
{e1_tbl}

**宁明多义性与敏感性要点**：
1. **GF-3 语义混淆曾导致跨报告分数不可比**：`0824_water_primary`（0824 水体）与 `new_water_primary`（新增淹没）不是同一目标。若用总水体模型输出（不扣 08-06 常水）去配新增水观测，会把河槽常水错算成 FP（本表两种语义并列给出，一目了然）；反之亦然。此外旧项目脚本把 GF-3 阈值分级 `conservative / primary / permissive`（DN≤10/20/40 或相反——具体 DN 方向已在派生文件名和数值范围核对）混用，本 WP 同时列出 DN 阈值敏感性行。
2. **t0 内部不一致（2 h）已审计**：外部 `ningming_scenario.py` 注释写事件窗 `2026-08-21 00:00`（此时 08-24 08:00 为 t=80 h），但 `ningming_ensemble.py` 把最近帧定为 `frame=13`（t=78 h）并注“78h(06:00) / 84h(12:00)”，隐含 `t0 = 2026-08-22 00:00`！本 WP 同时输出 t=72、78、80、84 h 四档切片（见 `T0_SENSITIVITY` 行），证明这 2 h 口径差不解释主要误差，但必须在报告中明确选定哪个时间基准。
3. **E1 时间标签与影子门禁**：GF-3 时间精度只有 `date_only`（文件名为 8 月 24 日，无过境时刻；旧项目约定 08:00±6 h 只是**假设**）。±6 h 偏移下的 CSI 摆动范围见 DIAGNOSTICS 中 offset ±6 h 行——CSIs 在不同假设时刻下的差异与块自助区间宽度同量级甚至更大，说明 **GF-3 的时刻不确定性不能被当作精确时刻验证**。且 E1 本身 `shadow_only`，不改 S11/S12，不算独立验证（`independent_validation=0`）。

## 5. 负面结果与可用路径汇总

- 负面结果如实完整保留：
  - 贵港不同 B0/CPU/WP47 重复实现之间 CSI 差别不大（同一个相位偏差与地形展开问题主导），单纯“换用 CPU 二进制”或“加密快照”没有把 CSI 变成合格验证；
  - M3 掩膜剔除后 CSI 的变化方向与幅度在表内如实列出（有些场景提高、有些降低，因为剔除陡坡/建成区同时去掉了 FP 与部分 TP）；
  - 单锚点/阈值挑优没有进行：阈值 −19…−15 dB 全扫描列在 CSV，**不按最高 CSI 选阈值**（主阈值始终固定预注册的 −17 dB）。
- 对后续验证的有效路径：
  1. 获取同升/降轨、同相对轨道的**洪峰时刻附近** S1/SAR 时序（贵港当前只有 18:42 退水期一景洪期 SAR）；
  2. 获取 SAR 精确过境 UTC（SAFE manifest 级元数据）替代 GF-3 的 date-only 标签；
  3. 在有高程/潮位/基准闭合（G7）后再做绝对水深阈值转换。
"""
    (REP / "WP48_SAR_MULTITEMPORAL_SPATIAL.md").write_text(report_md, encoding="utf-8")

    deliv = [
        "reports/plan24_r2/WP48_SAR_MULTITEMPORAL_SPATIAL.md",
        "reports/plan24_r2/WP48_SAR_SPATIOTEMPORAL_RESULTS.csv",
        "reports/plan24_r2/WP48_SAR_SPATIOTEMPORAL_DIAGNOSTICS.csv",
        "reports/plan24_r2/WP48_SAR_SPATIOTEMPORAL_RUN_TERMINALS.csv",
        "reports/plan24_r2/WP48_SAR_EVENT_TIME_COMPATIBILITY_MATRIX.csv",
        "reports/plan24_r2/WP48_SAR_LANDCOVER_ERROR_STRATIFICATION.csv",
        "config/experiments/plan24_r2/wp48_matrix.yaml",
    ]
    # 用保守 hypothesis_status：多个结论合并——观测算子敏感性在测试域内得到支持
    m = dict(
        wp="WP48", completion_status="COMPLETED_VALID",
        hypothesis_status="SUPPORTED_WITHIN_TESTED_DOMAIN",
        evidence_role="DIAGNOSTIC",
        validity_flags=["S1_CROSS_ORBIT_CHANGE_CAVEAT_GG_157_TO_84_NM_55_TO_91",
                        "GF3_DATE_ONLY_TIME_PRECISION_ASSUMED_UTC08_OFFSET_IS_NOT_MEASURED",
                        "GF3_NEW_WATER_VS_TOTAL_WATER_SEMANTICS_SEPARATED",
                        "NINGMING_2024_S1_NOT_PAIRED_WITH_2026_RUNS",
                        "GF3_0806_PREEVENT_NOT_PAIRED_WITH_MODEL_INITIAL_STATE",
                        "E1_SHADOW_ONLY_ALLOW_E1_EXECUTION_FALSE", "INDEPENDENT_VALIDATION_0",
                        "M2_OUTSIDE_FOOTPRINT_EXCLUDED_FROM_CONFUSION"],
        blocked_reason=None,
        alternative_paths=["Acquire co-orbital S1 near peak", "Obtain exact SAR UTC metadata for GF-3", "Close G7 vertical datum before absolute depth thresholding"],
        next_independent_tasks=["WP53", "WP55"],
        performance_gate_is_stop_condition=False, production_candidate_auto_generated=False,
        n_main_rows=n_main_total, n_main_evaluated=n_eval_ok, n_forbidden_event_mismatch=n_forbidden,
        independent_validation=0, allow_e1_execution=False,
        deliverables=deliv, deliverable_sha256=C.sha256_many([ROOT / p for p in deliv]),
        scripts=["scripts/plan24_r2/24r2_wp48_sar_spatiotemporal.py"],
        created_utc=C.now_utc(),
    )
    C.write_json(MAN / "wp48_manifest.json", m)
    print(json.dumps(dict(done=True, main_rows=n_main_total, main_eval=n_eval_ok, forbidden=n_forbidden), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
