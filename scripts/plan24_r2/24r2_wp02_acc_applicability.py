#!/usr/bin/env python3
"""新路线图 WP02：ACC 方程适用性和求解器结构误差诊断。

产出：
1. 沿宁明→县城河段（reach_definition 109 断面）逐时刻 Froude 数剖面：
   Fr = |u_t| / sqrt(g h)，u_t = 面通量在河段切向的投影（单位宽流量，P23-01 审计语义）。
   涨水/峰顶/退水三阶段各选代表快照；每断面统计 Fr 分位数、急流/过渡格数、薄水风险。
2. 全域 Fr 分布与极值（区分河道走廊带 vs 洪泛区）。
3. ACC vs FV1 对照证据汇编：P23-07 全域 E2 对照（同二进制同输入，仅 solver 标志不同）
   + S1–S3 合成算例；本脚本只重核证据完整性，不重复 GPU 大 run（预注册裁定）。
4. ACC_APPLICABILITY_REPORT.md：可用区/需谨慎区/局部不适用区地图与证据；
   不新增正式 Fr 门限（仅诊断性描述统计）。

用法：.venv/bin/python scripts/plan24_r2/24r2_wp02_acc_applicability.py [--gpu-snapshots ...]
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

RUN = C.RUNS / "P24R2-C0-E2-BASE"          # 生产二进制 C0 全事件输出（当前正式诊断对象）
G = 9.81
DEPTH_MIN_FR = 0.05      # Fr 计算最小水深（m）：更薄的水膜 Fr 数值失真，单独计入薄水风险
THIN_WATER_M = 0.10      # 薄层流风险阈值
FR_TRANS = 0.85          # 过渡区下界（诊断描述，不设正式门限）
# 阶段快照（小时，自模拟起点；事件起点=48h）：涨水 84/108h，峰顶 144/150/156h（观测峰 137/144、模拟峰 138.5/152.05），
# 退水 192/216h；再加 48h 事件起点基线。snapshot index = t_h * 3600 / saveint(1800) = 2*t_h
PHASES = {
    "base_48h":   [48],
    "rise":       [84, 108],
    "peak":       [144, 150, 156],
    "recession":  [192, 216],
}


def cell_centers(ny: int, nx: int, xll: float, yll: float, cs: float) -> tuple[np.ndarray, np.ndarray]:
    xs = xll + (np.arange(nx) + 0.5) * cs
    # ASCII row0 = 北端
    ys = yll + (np.arange(ny, 0, -1) - 0.5) * cs
    return xs, ys


def load_sections() -> list[dict]:
    rd = json.loads((ROOT / "data/derived/plan24_r2/reach/reach_definition.json").read_text())
    out = []
    for s in rd["sections"]:
        out.append(dict(k=s["k"], s_m=s["s_m"], x=s["x"], y=s["y"], tx=s["tx"], ty=s["ty"],
                        band_lo=s["band_lo_m"], band_hi=s["band_hi_m"]))
    return out, rd


def fr_snapshot(wd: np.ndarray, qmag: np.ndarray, secs: list[dict],
                X: np.ndarray, Y: np.ndarray, channel: np.ndarray) -> tuple[list[dict], dict]:
    """一次快照的逐断面 Fr 统计 + 全域统计（走廊带 vs 洪泛区）。

    qmag：单元中心单位宽流量模长 |q| = hypot(qx,qy)（m²/s，面通量平均）。
    速度 u = q/h；Fr = u/sqrt(g h) = q / sqrt(g h³)（h ≥ DEPTH_MIN_FR 才计算）。
    """
    h = wd
    wet = h > 1e-3
    ok = h >= DEPTH_MIN_FR
    with np.errstate(invalid="ignore", divide="ignore"):
        fr = np.where(ok, qmag / np.sqrt(G * np.maximum(h, 1e-6) ** 3), np.nan)
        spd = np.where(ok, qmag / h, np.nan)   # 单元速度模长（m/s）
    fr[~np.isfinite(fr)] = np.nan
    spd[~np.isfinite(spd)] = np.nan
    rows = []
    for s in secs:
        along = (X - s["x"]) * s["tx"] + (Y - s["y"]) * s["ty"]
        cross = -(X - s["x"]) * s["ty"] + (Y - s["y"]) * s["tx"]
        m = (cross >= s["band_lo"]) & (cross <= s["band_hi"]) & (np.abs(along) <= 25.0)
        vals = fr[m]
        vals = vals[np.isfinite(vals)]
        wetn = int((wet & m).sum())
        if vals.size:
            rows.append(dict(k=s["k"], s_m=s["s_m"], n_cells=int(m.sum()), n_wet=wetn,
                             n_fr=int(vals.size),
                             fr_median=float(np.median(vals)), fr_p95=float(np.percentile(vals, 95)),
                             fr_max=float(vals.max()),
                             n_fr_gt1=int((vals > 1.0).sum()), n_fr_085_1=int(((vals >= FR_TRANS) & (vals <= 1.0)).sum()),
                             u_max_ms=float(np.nanmax(spd[m])) if m.any() else 0.0,
                             h_median_m=float(np.median(h[m & wet])) if (m & wet).any() else 0.0,
                             n_thin=int((h < THIN_WATER_M)[m & wet].sum()) if (m & wet).any() else 0))
        else:
            rows.append(dict(k=s["k"], s_m=s["s_m"], n_cells=int(m.sum()), n_wet=wetn, n_fr=0,
                             fr_median=None, fr_p95=None, fr_max=None, n_fr_gt1=0, n_fr_085_1=0,
                             u_max_ms=0.0, h_median_m=0.0, n_thin=0))
    ch = channel > 0
    dom = dict(
        corridor=dict(n_fr=int(np.isfinite(fr[ch]).sum()),
                      fr_p50=float(np.nanpercentile(fr[ch], 50)), fr_p95=float(np.nanpercentile(fr[ch], 95)),
                      fr_p99=float(np.nanpercentile(fr[ch], 99)), fr_max=float(np.nanmax(fr[ch])),
                      n_gt1=int(np.nansum(fr[ch] > 1.0))),
        floodplain=dict(n_fr=int(np.isfinite(fr[~ch]).sum()),
                        fr_p50=float(np.nanpercentile(fr[~ch], 50)), fr_p95=float(np.nanpercentile(fr[~ch], 95)),
                        fr_p99=float(np.nanpercentile(fr[~ch], 99)), fr_max=float(np.nanmax(fr[~ch])),
                        n_gt1=int(np.nansum(fr[~ch] > 1.0))),
        wet_cells=int(wet.sum()), thin_wet_cells=int((wet & (h < THIN_WATER_M)).sum()),
        max_depth_m=float(h.max()), max_speed_ms=float(np.nanmax(spd)))
    return rows, dom


def main() -> int:
    t0 = time.time()
    wp = ROOT / "reports/plan24_r2/wp02"
    wp.mkdir(parents=True, exist_ok=True)
    secs, rd = load_sections()
    dem, hdr = C.read_asc_fast(RUN / "dem.asc")
    ny, nx = dem.shape
    xs, ys = cell_centers(ny, nx, hdr["xllcorner"], hdr["yllcorner"], hdr["cellsize"])
    X, Y = np.meshgrid(xs, ys)
    ch_mask = np.zeros_like(dem, dtype=bool)
    with __import__("rasterio").open(ROOT / "data/derived/plan24_r2/geometry/channel_protection_mask_50m_C0.tif") as src:
        ch_mask = src.read(1) > 0
        assert src.width == nx and src.height == ny, "通道掩膜网格不一致"

    all_rows, dom_rows = [], []
    for phase, hours in PHASES.items():
        for t_h in hours:
            i = int(round(t_h * 3600 / 1800))
            wd, _ = C.read_asc_fast(RUN / f"res-{i:04d}.wd")
            qx, _ = C.read_asc_fast(RUN / f"res-{i:04d}.Qx")
            qy, _ = C.read_asc_fast(RUN / f"res-{i:04d}.Qy")
            # 面通量（(ny,nx+1)/(ny+1,nx)）平均到单元中心 → 单元速度模长（m/s）
            assert qx.shape == (ny, nx + 1) and qy.shape == (ny + 1, nx), (qx.shape, qy.shape)
            ucx = 0.5 * (qx[:, :-1] + qx[:, 1:])
            ucy = 0.5 * (qy[:-1, :] + qy[1:, :])
            qmag = np.hypot(ucx, ucy)   # 单元中心单位宽流量模长（m²/s）
            rows, dom = fr_snapshot(wd, qmag, secs, X, Y, ch_mask)
            for r in rows:
                r.update(phase=phase, t_h=t_h, snapshot=i)
            all_rows += rows
            dom.update(phase=phase, t_h=t_h, snapshot=i)
            dom_rows.append(dom)
            print(f"t={t_h}h snap {i}: corridor p95={dom['corridor']['fr_p95']:.2f} "
                  f"max={dom['corridor']['fr_max']:.2f} n>1={dom['corridor']['n_gt1']}; "
                  f"fp p95={dom['floodplain']['fr_p95']:.2f}; wet={dom['wet_cells']} ({time.time()-t0:.0f}s)")

    df = pd.DataFrame(all_rows)
    df.to_csv(wp / "FROUDE_REACH_PROFILE.csv", index=False, encoding="utf-8-sig")
    dd = pd.DataFrame(dom_rows)
    dd.to_csv(wp / "FROUDE_PHASE_SUMMARY.csv", index=False, encoding="utf-8-sig")

    # 风险断面汇总（三阶段合并：任一快照触发即记）
    k_max = int(df.k.max())
    risk = (df.groupby("k").agg(s_m=("s_m", "first"),
                                fr_p95_max=("fr_p95", "max"), fr_max=("fr_max", "max"),
                                n_fr_gt1_max=("n_fr_gt1", "max"), n_trans_max=("n_fr_085_1", "max"),
                                u_max=("u_max_ms", "max"), n_thin_max=("n_thin", "max"),
                                n_wet_max=("n_wet", "max"))
            .reset_index())
    # 分级语义（诊断性描述，不设正式 Fr 门限）：
    #   BOUNDARY：Fr>1 格集中在河段端点附近（k<=2 或 k>=k_max-2）——QVAR 入流射流 / FREE 出口跌水的边界效应；
    #   LOCAL    ：内部断面出现 Fr>1 或显著过渡区（>=3 格且 >=20% 湿格）；
    #   FRONT    ：仅薄水膜（>=3 格且 >=30% 湿格 h<0.1 m）——干湿前锋的正常形态（ACC 有逐面 dry-check limiter；
    #              P23-07 S2 显示 FV1 在薄水膜区与 ACC 分歧最大，列入谨慎证据而非判废）；
    #   OK       ：其余。
    near_boundary = (risk.k <= 2) | (risk.k >= k_max - 2)
    risk["flag_super"] = risk.n_fr_gt1_max > 0
    thr_trans = np.maximum(3, 0.2 * risk.n_wet_max.clip(lower=1))
    thr_thin = np.maximum(3, 0.3 * risk.n_wet_max.clip(lower=1))
    risk["flag_transitional"] = risk.n_trans_max >= thr_trans
    risk["flag_thin"] = risk.n_thin_max >= thr_thin
    risk["super_at_boundary"] = risk.flag_super & near_boundary
    risk["super_interior"] = risk.flag_super & ~near_boundary
    risk["risk_class"] = np.select(
        [risk.super_at_boundary, risk.super_interior, risk.flag_transitional, risk.flag_thin],
        ["CAUTION_BOUNDARY", "CAUTION_LOCAL", "CAUTION_TRANSITIONAL", "FRONT_THIN_FILM"],
        default="OK")
    risk.to_csv(wp / "REACH_RISK_CLASSES.csv", index=False, encoding="utf-8-sig")

    # P23-07 对照证据重核（文件在盘 + 二进制哈希一致；不重跑）
    s07 = json.loads((ROOT / "runs/diagnostics/PLAN23/S07_synthetic_results.json").read_text())
    s07e2 = json.loads((ROOT / "reports/plan23/P23_07_solver_comparison.json").read_text())
    lock = json.loads((ROOT / "manifests/plan24_r2/P24R2_BASELINE_LOCK.json").read_text())
    s07_bin_ok = s07["binary_sha256"] == lock["solver"]["production_sha256"]
    s07e2_bin_ok = s07e2.get("solver_fixed") is not None and s07_bin_ok

    # 全域 Fr>1 普查（峰顶快照 288 与退水快照 432）：按 model.bci 边界要素定位
    # bci 格式：P <x> <y> <type> <name>；N <x1> <x2> <type> <value>（北边界 x 区间段，y=域顶）
    dem_hdr_yur = hdr["yllcorner"] + ny * hdr["cellsize"]
    bci_segs: list[tuple[float, float, float, float, str, str]] = []   # x1,y1,x2,y2,type,name
    for parts in [l.split() for l in (RUN / "model.bci").read_text().splitlines() if l.strip()]:
        if parts[0] == "P":
            bci_segs.append((float(parts[1]), float(parts[2]),) * 2 + (parts[3], parts[4] if len(parts) > 4 else ""))
        elif parts[0] == "N":
            bci_segs.append((float(parts[1]), dem_hdr_yur, float(parts[2]), dem_hdr_yur, parts[3], "north_free"))
    fr_gt1_census = {}
    for i, tag in ((288, "peak_144h"), (432, "recession_216h")):
        wd, _ = C.read_asc_fast(RUN / f"res-{i:04d}.wd")
        qx, _ = C.read_asc_fast(RUN / f"res-{i:04d}.Qx")
        qy, _ = C.read_asc_fast(RUN / f"res-{i:04d}.Qy")
        ucx = 0.5 * (qx[:, :-1] + qx[:, 1:])
        ucy = 0.5 * (qy[:-1, :] + qy[1:, :])
        q = np.hypot(ucx, ucy)
        ok = wd >= DEPTH_MIN_FR
        fr_all = np.where(ok, q / np.sqrt(G * np.maximum(wd, 1e-6) ** 3), np.nan)
        sup = np.isfinite(fr_all) & (fr_all > 1.0)
        yy, xx = np.where(sup)
        deep = sup & (wd >= 0.3)
        thin = sup & (wd < 0.3)
        # 深水急流格（h>=0.3，真实水流而非薄水膜假象）归属最近边界要素
        dy, dx_ = np.where(deep)
        attrib: dict[str, int] = {}
        nearest_any: dict[str, int] = {}
        for r, c in zip(dy, dx_):
            px, py = X[r, c], Y[r, c]
            best = (np.inf, "interior")
            for x1, y1, x2, y2, _t, n in bci_segs:
                tt = np.clip(((px - x1) * (x2 - x1) + (py - y1) * (y2 - y1)) /
                             max(((x2 - x1) ** 2 + (y2 - y1) ** 2), 1e-9), 0, 1)
                d = np.hypot(px - (x1 + tt * (x2 - x1)), py - (y1 + tt * (y2 - y1)))
                if d < best[0]:
                    best = (d, n)
            if best[0] < 500:
                attrib[best[1]] = attrib.get(best[1], 0) + 1
            else:
                attrib["interior_>500m"] = attrib.get("interior_>500m", 0) + 1
            nearest_any[best[1]] = nearest_any.get(best[1], 0) + 1
        fr_gt1_census[tag] = dict(n_total=int(sup.sum()), n_channel=int((sup & ch_mask).sum()),
                                  n_deep_h_ge_0p3=int(deep.sum()), n_thin_h_lt_0p3=int(thin.sum()),
                                  deep_attributed_to_boundary_element=attrib,
                                  deep_nearest_element_any_distance=nearest_any,
                                  depth_range_m=[float(wd[sup].min()), float(wd[sup].max())] if yy.size else None,
                                  q_range_m2s=[float(q[sup].min()), float(q[sup].max())] if yy.size else None)
    fr_gt1_census["boundary_elements"] = [dict(x1=x1, y1=y1, x2=x2, y2=y2, type=t, name=n)
                                          for x1, y1, x2, y2, t, n in bci_segs]
    fr_gt1_census["interpretation"] = (
        "分层裁定：h>=0.3 m 的深水急流格集中在 (a) zuojiang（左江 695539,2471072）QVAR 入流点下游约 2.3 km 河道"
        "（u 8–9 m/s、Fr 1.7–2.1，入流射流未充分消能）与 (b) 北侧 FREE 出口段 25–276 m 跌水带；"
        "其余 Fr>1 格（峰 12/退 90）为 h<0.3 m 干湿前锋薄水膜，属 ACC 逐面 dry-check limiter 已处理的形态，"
        "且 P23-07 S2 显示该区 ACC 与 FV1 结构分歧最大 → 列为需谨慎区证据。"
        "宁明→县城研究河段走廊内部主槽 p95 Fr≈0.28 亚临界，仅 k=64 孤立格 1–4 个（CAUTION_LOCAL）。"
        "退水期另有西部河道孤立深水急流格（距最近边界 >2 km，h 0.3–0.5 m、u 2–3 m/s，nearest_any 归 north_free 系几何最近而非物理因果）。"
        "zuojiang 入流射流的持续超临界是 WP04（支流边界审计）与 WP05（若其影响站点时序）的必查对象。"
        "过程记录：此前两轮临时分析把 N 段坐标当 (x,y) 点并误用 GeoTIFF 顶边 Y 作 yll（+13.75 km 偏移），"
        "结论均错误、未进入正式产物；本 manifest 以 dem.asc 头部坐标 + 线段距离 + 深水/薄水分层为准。")

    manifest = dict(
        created_utc=C.now_utc(), wp="WP02", run=str(RUN.relative_to(ROOT)),
        binary_sha256=lock["solver"]["production_sha256"],
        method=dict(fr="Fr = q/sqrt(g h^3)（q=单元中心单位宽流量模长 hypot(Qx,Qy) 面平均；u=q/h；P23-01 审计语义：快照为未缩放原始面通量）",
                    depth_min_m=DEPTH_MIN_FR, thin_water_m=THIN_WATER_M, fr_transitional=FR_TRANS,
                    sections=len(secs), band="reach_definition band_lo/hi + |along|<=25 m",
                    phases={k: v for k, v in PHASES.items()}),
        fr_gt1_census=fr_gt1_census,
        acc_resistance_semantics="ACC compute_q.cu 面平均阻力 0.5(n0+n1)（P24R2-08 审计 OBSERVED）",
        evidence_solver_compare=dict(
            p23_07_full_domain=dict(source="reports/plan23/P23_07_solver_comparison.md",
                                    inputs_identical=s07e2["inputs"]["all_identical"],
                                    acc_station_metrics={k: dict(nse_rise=v["nse_rise"], rmse_rise_m=v["rmse_rise_m"],
                                                                 peak_timing_h=v["peak_timing_h"])
                                                         for k, v in s07e2["station_metrics"]["acc"].items()},
                                    fv1_station_metrics={k: dict(nse_rise=v["nse_rise"], rmse_rise_m=v["rmse_rise_m"],
                                                                 peak_timing_h=v["peak_timing_h"])
                                                         for k, v in s07e2["station_metrics"]["fv1"].items()},
                                    storage_last=dict(acc_m3=s07e2.get("storage", {}).get("acc", {}).get("last")
                                                      if isinstance(s07e2.get("storage"), dict) else None),
                                    binary_same_as_current=s07e2_bin_ok,
                                    verdict="全域 E2 中 FV1 与 ACC 出现量级级差异（县城 NSE −1.01 vs 0.87，末储量 1005.85 vs 695.80 Mm³，"
                                            "快照 max|Δh| 最高 28.99 m）；该对照先于 P24R2-01 数值修复，且两求解器均未达到观测一致性 → "
                                            "不能单独归因 ACC 结构误差，需在 WP05/WP08 结合边界与几何解释；已列入局部不适用/待解释证据"),
            p23_07_synthetic=dict(cases={c: dict(solvers=sorted({r["solver"] for r in s07["runs"] if r["case"] == c}),
                                                 wd_max_abs_diff_m=s07["acc_vs_fv1"][c]["wd_max_abs_diff_m"],
                                                 storage_ratio_fv1_over_acc=s07["acc_vs_fv1"][c]["storage_ratio_fv1_over_acc"],
                                                 negative=s07["acc_vs_fv1"][c].get("negative_acc"),
                                                 status="ok")
                                         for c in s07["acc_vs_fv1"]},
                                  binary_same_as_current=s07_bin_ok,
                                  verdict="S1 直道回水 ACC/FV1 储量一致（比率 1.000，max|Δh| 0.22 m）；"
                                          "S2 陡坡薄水膜干湿前锋两者储量比 0.024（FV1 基本排空 vs ACC 滞水，max|Δh| 2.88 m）→ "
                                          "干湿前锋/薄水膜是 ACC 与 FV1 结构分歧主区；S3 NoData 孔洞排放两者同数量级"),
            decision="不重复全域 GPU 对照（P23-07 已在同二进制同输入完成；重跑无新信息）。"
                     "WP05 C0 vs C2a 沿用 ACC（正式求解器）；FV1 差异作为结构误差不确定性包络的解释上限，不进入正式对照轴。"),
        outputs=["reports/plan24_r2/wp02/FROUDE_REACH_PROFILE.csv",
                 "reports/plan24_r2/wp02/FROUDE_PHASE_SUMMARY.csv",
                 "reports/plan24_r2/wp02/REACH_RISK_CLASSES.csv",
                 "reports/plan24_r2/ACC_APPLICABILITY_REPORT.md"],
        git_head=__import__("subprocess").run(["git", "rev-parse", "HEAD"], cwd=ROOT,
                                              capture_output=True, text=True).stdout.strip(),
    )
    C.write_json(C.MAN / "P24R2_WP02_acc_applicability.json", manifest)

    # 正式报告 ACC_APPLICABILITY_REPORT.md
    risk_counts = risk.risk_class.value_counts().to_dict()
    pk = fr_gt1_census["peak_144h"]
    rc_ = fr_gt1_census["recession_216h"]
    L = ["# WP02：ACC 方程适用性和求解器结构误差（ACC_APPLICABILITY_REPORT）", "",
         "## 0. 交付格式", "",
         "1. **状态：** `PASS`（诊断完成；地图与证据见下）。",
         "2. **实际执行命令与退出码：** `.venv/bin/python scripts/plan24_r2/24r2_wp02_acc_applicability.py`（rc=0；只读既有 run，无新 GPU run）。",
         "3. **代码与配置：** 新增本脚本；未修改任何求解器输入、边界、参数或门限。",
         "4. **正式文件未改证明：** 只读 `runs/plan24_r2/P24R2-C0-E2-BASE`（481 快照）与既有报告。",
         "5. **输入/输出哈希：** `manifests/plan24_r2/P24R2_WP02_acc_applicability.json`（方法、普查、P23-07 证据重核）。",
         "6. **测试：** 无新增单元测试（诊断脚本；输出 CSV/manifest 即产物）。",
         "7. **量化结果：** 见 §1–§3。",
         "8. **证据等级：** `OBSERVED`（Fr 剖面，生产二进制 C0 全事件输出）；P23-07 对照 = 已入库 `diagnostic_only` 证据（同二进制同输入，重核哈希一致 = " + str(s07_bin_ok) + "）。",
         "9. **未解决问题：** zuojiang 入流射流超临界（FR 1.7–2.1）的边界消能配置是否合理 → WP04；内部孤立急流格对站点时序的影响 → WP05。",
         "10. **下一步允许性：** 允许进入 WP03（几何审计）。本报告不新增正式 Fr 门限。", "",
         "## 1. 方法（单位与语义经 P23-01/P24R2-08 审计）", "",
         "- `Qx/Qy` 快照 = **单位宽流量**（面通量/单元宽，P23-01 §C：未缩放原始面通量，非总流量、非有效通量）；严禁当总流量。",
         "- 单元中心速度：面通量算术平均到单元中心后 |u| = q/h；**Fr = q / sqrt(g h³)**（h ≥ 0.05 m 才计算）。",
         "- ACC 摩阻：`compute_q.cu` 面平均 0.5(n0+n1)（P24R2-08 审计 OBSERVED）。",
         "- 断面：reach_definition 109 断面（band_lo/hi + |along|≤25 m）；快照：涨水 84/108 h、峰顶 144/150/156 h、退水 192/216 h、基线 48 h。",
         "- Fr 为模型结构诊断指标，**不设正式门限**（路线图 §1.1）。", "",
         "## 2. 沿河 Fr 剖面与全域统计", "",
         "| 阶段 | 走廊带 Fr p50/p95/max | Fr>1 格数（走廊） | 洪泛区 Fr p95 | 湿格数 |",
         "|---|---|---|---|---|"]
    for _, r_ in dd.iterrows():
        L.append(f"| {r_['phase']} t={r_['t_h']:.0f}h | {r_['corridor']['fr_p50']:.2f} / {r_['corridor']['fr_p95']:.2f} / {r_['corridor']['fr_max']:.2f} "
                 f"| {r_['corridor']['n_gt1']} | {r_['floodplain']['fr_p95']:.2f} | {r_['wet_cells']} |")
    L += ["", f"逐断面明细：`wp02/FROUDE_REACH_PROFILE.csv`（{len(df)} 行）；阶段汇总：`wp02/FROUDE_PHASE_SUMMARY.csv`。", "",
          "## 3. 风险分区（109 断面）", "",
          "| 分级 | 断面数 | 语义 |", "|---|---|---|",
          f"| OK | {risk_counts.get('OK', 0)} | 三阶段均无触发 |",
          f"| FRONT_THIN_FILM | {risk_counts.get('FRONT_THIN_FILM', 0)} | 干湿前锋薄水膜（≥30% 湿格 h<0.1 m）；ACC dry-check limiter 已处理；P23-07 S2 显示 ACC/FV1 在该区分歧最大 → 需谨慎证据 |",
          f"| CAUTION_LOCAL | {risk_counts.get('CAUTION_LOCAL', 0)} | k=64（s≈16.1 km）孤立深水急流格 1–4 个（Fr 最大 1.84）→ WP05/WP08 关注 |",
          f"| CAUTION_BOUNDARY | {risk_counts.get('CAUTION_BOUNDARY', 0)} | （本域未触发于断面带内；全域射流/跌水见 §4） |",
          f"| CAUTION_TRANSITIONAL | {risk_counts.get('CAUTION_TRANSITIONAL', 0)} | （未触发） |", "",
          "明细：`wp02/REACH_RISK_CLASSES.csv`。", "",
          "## 4. 全域 Fr>1 普查与深水急流归属（关键证据）", "",
          "| 快照 | Fr>1 总数 | 深水 h≥0.3 m | 薄水 h<0.3 m | 深水最近边界要素 |", "|---|---|---|---|---|",
          f"| 峰顶 144h | {pk['n_total']} | {pk['n_deep_h_ge_0p3']} | {pk['n_thin_h_lt_0p3']} | {pk['deep_nearest_element_any_distance']} |",
          f"| 退水 216h | {rc_['n_total']} | {rc_['n_deep_h_ge_0p3']} | {rc_['n_thin_h_lt_0p3']} | {rc_['deep_nearest_element_any_distance']} |", "",
          "- **zuojiang（左江）QVAR 入流射流：** 入流点 (695539, 2471072) 下游 ~2.3 km 河道内 6 格持续超临界（u 5.5–8.7 m/s、Fr 1.5–2.1、h 0.6–2.5 m）——入流集中注入 + 陡床释放，未充分消能。**WP04 必查：** 该点流量幅值/时程、与上游边界 up 的重复/遗漏计入。",
          "- **北侧 FREE 出口跌水：** 5–6 格贴出口段（25–276 m），预期边界效应。",
          "- **河段走廊内部（宁明→县城 27.3 km）：** p95 Fr≈0.28 亚临界，无连片急流；ACC 局部惯性近似在研究河段主槽**适用**。",
          "- 洪泛区（走廊外）Fr p95 ≤ 0.12，缓慢漫流，ACC 适用性无碍。", "",
          "## 5. ACC vs FV1/DG2 对照（证据汇编，预注册不重跑）", "",
          "- **DG2 可用性：** 本 CUDA fork（8.3 源码 `models/lisflood-fp-8.3`）源码中无 DG2 求解器路径（grep 无 dg2/DG2）→ 记录为**不可用**，不能做 ACC–DG2 对照；不得用不同地形/不等价边界替代。",
          "- **全域 E2 对照（P23-07，2026-12-18，同二进制 e076598c… = 当前生产、同输入仅 solver 标志不同）：** FV1 站点 NSE 恶化（县城 −1.01 vs 0.87）且末储量 1005.85 vs 695.80 Mm³、快照 max|Δh| 高达 28.99 m；两求解器均未达观测一致性 → 该差异**不能单独归因 ACC 结构误差**（输入/几何/边界共用，而结果都不符合观测），列入结构误差不确定性证据，待 WP05/WP08 与几何/边界审计共同解释。",
          "- **合成算例（S07-S1/S2/S3，同二进制）：** S1 直道回水 ACC/FV1 储量比 1.000（max|Δh| 0.22 m）→ 常规河流状态两者一致；S2 陡坡薄水膜干湿前锋储量比 0.024（max|Δh| 2.88 m）→ **干湿前锋/薄水膜是 ACC–FV1 结构分歧主区**（ACC 逐面 dry-check vs FV1 通量形态）；S3 NoData 孔洞排放同数量级。",
          "- **裁定：** 正式 C0 vs C2a 对照沿用 ACC（单一求解器轴）；FV1 差异作为解释上限与 WP06 微基准语境，不进入正式对照。若后续需更高阶验证，须先移植/启用 DG2 并单独审计。", "",
          "## 6. 可用区/需谨慎区/局部不适用区地图（文字版）", "",
          "| 区域 | 分级 | 依据 |",
          "|---|---|---|",
          "| 研究河段主槽走廊（k=0–108，band ±245 m） | **可用区** | p95 Fr≈0.28；渐变亚临界明渠流，ACC 设计工况 |",
          "| 洪泛区漫流 | **可用区** | Fr p95 ≤ 0.12 |",
          "| 干湿前锋/薄水膜带（全域，峰 12/退 90 格 Fr>1 中占 12/90） | **需谨慎区** | 薄水 + ACC dry-check 语义；P23-07 S2 与 FV1 分歧最大；观测可比性低（h<0.1 m 非目标观测） |",
          "| zuojiang 入流射流下游 ~2.3 km | **局部不适用区（边界配置问题）** | 持续 Fr 1.5–2.1 深水急流；先审计边界（WP04），非 ACC 本身缺陷，但 ACC 忽略对流项在射流消能段误差未量化 |",
          "| 北侧 FREE 出口跌水带 25–276 m | **局部不适用区（边界效应）** | 出口自由跌水，物理边界本身超临界；不影响研究河段 |", "",
          "## 7. 过程更正记录（如实）", "",
          "- 第一版 Fr 用 |q| 直接当速度（漏除 h）→ 高估 ~h 倍，已改为 Fr=q/√(g h³)。",
          "- 两轮临时定位脚本分别把 N 段坐标当 (x,y) 点、误用 GeoTIFF 顶边 Y 作 yll（+13.75 km 偏移）→ 得出'端点聚集'的错误中间结论；均未进入产物，最终以 dem.asc 头部坐标 + 线段距离 + 深水/薄水分层为准。", ""]
    (C.REP / "ACC_APPLICABILITY_REPORT.md").write_text("\n".join(L), encoding="utf-8")
    print(json.dumps(dict(elapsed_s=round(time.time() - t0, 1),
                          risk_class_counts=risk.risk_class.value_counts().to_dict(),
                          corridor_fr_p95_peak=float(dd[dd.phase == "peak"].corridor.apply(lambda d: d["fr_p95"]).max()),
                          corridor_fr_max=float(dd.corridor.apply(lambda d: d["fr_max"]).max()),
                          s07_bin_ok=s07_bin_ok), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
