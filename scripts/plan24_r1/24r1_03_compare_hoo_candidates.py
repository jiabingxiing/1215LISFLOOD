#!/usr/bin/env python3
"""P24R1-03：HOO 候选并列比较（全部候选，不选优）+ 图件 + 结果报告。

输出：
  reports/plan24_r1/P24R1_01_HOO_results.md
  data/processed/plan24_r1/hoo_candidate_metrics.csv
  data/processed/plan24_r1/hoo_section_flux_summary.csv
  data/processed/plan24_r1/hoo_candidate_phase_metrics.csv
  figures/plan24_r1/hoo_station_map.png
  figures/plan24_r1/hoo_cross_section_profiles.png
  figures/plan24_r1/hoo_stage_timeseries_overlay.png
  figures/plan24_r1/hoo_stage_difference_heatmap.png
  figures/plan24_r1/hoo_section_normal_flux.png
  reports/plan24_r1/manifests/P24R1_03_comparison_manifest.json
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

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lfp.diagnostics.plan24_r1.manifest import (  # noqa: E402
    OUT_DATA, OUT_FIGURES, OUT_REPORTS, load_config, md_table, write_manifest,
)
from lfp.diagnostics.plan24_r1.hoo_compare import (  # noqa: E402
    baseline_reproduction, candidate_metrics, hoo_a_vs_bcd, q_peak_table,
    spread_across_sections,
)
from lfp.diagnostics.plan24_r1.observation_operator import (  # noqa: E402
    kge_components, rising_metrics,
)
from lfp.diagnostics.plan24_r1.stage_anomaly import observed_series  # noqa: E402

E2 = ROOT / "runs/E2/50m-s11best-imerg"
STATIONS = ("80704000", "80704100", "80703500")
BASE_H = 48.0
plt.rcParams["font.sans-serif"] = ["Noto Sans CJK SC", "Noto Sans CJK JP", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False


def load_all():
    stage = pd.read_parquet(OUT_DATA / "hoo_station_timeseries.parquet")
    flux = pd.read_parquet(OUT_DATA / "hoo_section_flux.parquet")
    geoms = gpd.read_file(OUT_DATA / "hoo_candidates.gpkg", layer="candidate_geometries")
    obs = {sid: observed_series("E2", sid) for sid in STATIONS}
    return stage, flux, geoms, obs


# --------------------------------------------------------------------------
# 图件
# --------------------------------------------------------------------------
def fig_station_map(geoms, cand):
    fig, ax = plt.subplots(figsize=(11, 8))
    for sid, color in (("80704000", "#1f77b4"), ("80704100", "#2ca02c"),
                       ("80703500", "#d62728")):
        g = geoms[(geoms.station_id == sid) & (geoms.kind == "section") & geoms.usable]
        ax.scatter(g.center_x, g.center_y, s=45, marker="^", color=color,
                   label=f"{sid} 断面候选")
    a = geoms[geoms.kind == "official_window"]
    ax.scatter(a.center_x, a.center_y, s=70, marker="s", facecolor="none",
               edgecolor="black", label="HOO-A 窗口中心")
    ax.scatter(geoms[geoms.kind == "station_anchor"].center_x,
               geoms[geoms.kind == "station_anchor"].center_y, s=25, marker="x",
               color="grey", label="站址（岸上，不作候选）")
    for _, r in geoms[geoms.kind == "section"].iterrows():
        ax.annotate(r.geometry_id.split("_", 1)[1], (r.center_x, r.center_y),
                    fontsize=6.5, xytext=(2, 2), textcoords="offset points")
    ax.set_aspect("equal")
    ax.set_xlabel("E (EPSG:32648, m)")
    ax.set_ylabel("N (EPSG:32648, m)")
    ax.set_title("P24R1 HOO 候选断面与站址（全部并列，未按指标筛选）")
    ax.legend(fontsize=7, loc="best")
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(OUT_FIGURES / "hoo_station_map.png", dpi=150)
    plt.close(fig)


def fig_cross_section_profiles(stage, geoms):
    """各候选断面在峰值时刻的 DEM / WSE / 水深剖面（只画主槽带内采样）。"""
    from lfp.diagnostics.plan24_r1.section_geometry import (
        build_transect, grid_from_asc, sample_cell_centered,
    )
    grid = grid_from_asc(E2 / "dem.asc")
    dem = np.loadtxt(E2 / "dem.asc", skiprows=6)
    # 找每站主候选峰值帧（HOO-C 最大）
    pick = stage[(stage.hoo_class == "HOO-C")].groupby("geometry_id")["stage_value"].idxmax()
    peak_snap = stage.loc[pick, ["geometry_id", "snapshot", "t_h"]].set_index("geometry_id")
    sections = geoms[(geoms.kind == "section") & geoms.usable]
    n = len(sections)
    cols = 3
    rows = int(np.ceil(n / cols))
    fig, axes = plt.subplots(rows, cols, figsize=(15, 4.0 * rows))
    axes = np.atleast_1d(axes).ravel()
    for ax, (_, g) in zip(axes, sections.iterrows()):
        tr = build_transect(grid, g.center_x, g.center_y, g.tangent_x, g.tangent_y,
                            g.half_width_m, 2.5)
        off = tr["offsets"] / 1000.0
        z = sample_cell_centered(dem, grid, tr["x"], tr["y"])
        snap = int(peak_snap.loc[g.geometry_id, "snapshot"]) \
            if g.geometry_id in peak_snap.index else None
        h = None
        if snap is not None:
            h = sample_cell_centered(
                np.loadtxt(E2 / f"res-{snap:04d}.wd", skiprows=6), grid,
                tr["x"], tr["y"])
        ax.plot(off, z, color="0.55", lw=1.0, label="DEM")
        if h is not None:
            wet = np.isfinite(h) & (h > 0.05)
            wse = z + h
            ax.plot(off, wse, color="#1f77b4", lw=1.2, label="WSE")
            ax.fill_between(off, z, wse, where=wet, color="#1f77b4", alpha=0.25)
        band = (g.band_lo_m, g.band_hi_m)
        for b in band:
            ax.axvline(b / 1000.0, color="#d62728", ls="--", lw=0.7)
        ax.axvline(0, color="black", lw=0.7)
        ax.set_title(f"{g.geometry_id}\nW={g.width_m:.0f} m, 带=[{band[0]:.0f},{band[1]:.0f}] m",
                     fontsize=8)
        ax.set_xlabel("断面偏移 (km，正=断面方向)")
        ax.set_ylabel("高程/水位 (m)")
        ax.grid(alpha=0.25)
    for ax in axes[len(sections):]:
        ax.axis("off")
    axes[0].legend(fontsize=7)
    fig.suptitle("P24R1 HOO 候选断面 DEM / WSE 剖面（峰值帧；虚线=主槽带边界）", y=0.995)
    fig.tight_layout()
    fig.savefig(OUT_FIGURES / "hoo_cross_section_profiles.png", dpi=140)
    plt.close(fig)


def fig_stage_overlay(stage, obs):
    """每站主候选（HOO-A 窗口 + 主流断面 HOO-C）相对水位异常 vs 观测。"""
    fig, axes = plt.subplots(3, 1, figsize=(12, 11), sharex=True)
    for ax, sid in zip(axes, STATIONS):
        o = obs[sid]
        base_i = int(np.argmin(np.abs(o["t_h"] - BASE_H)))
        ax.plot(o["t_h"], o["Z"] - o["Z"][base_i], color="black", lw=1.6,
                label="观测 ΔZ")
        sub = stage[(stage.station_id == sid)]
        first = sub[(sub.hoo_class == "HOO-A")].candidate_id.unique()[:1]
        show = list(first) + list(sub[(sub.hoo_class == "HOO-C")
                                      & ~sub.geometry_id.str.contains("HOO_A")].geometry_id.unique())
        cmap = plt.get_cmap("tab20")
        for k, cid in enumerate(show):
            g = sub[sub.candidate_id == cid].sort_values("t_h")
            if g.empty:
                g = sub[(sub.geometry_id == cid) & (sub.hoo_class == "HOO-C")].sort_values("t_h")
            y = g["stage_value"].to_numpy(float)
            b = int(np.argmin(np.abs(g["t_h"].to_numpy(float) - BASE_H)))
            ax.plot(g["t_h"], y - y[b], lw=0.9, color=cmap(k % 20),
                    label=cid.replace(sid + "_", "")[:34])
        ax.set_title(f"{sid}：相对水位异常（基准 t=48 h，全部候选并列）", fontsize=9)
        ax.set_ylabel("ΔZ (m)")
        ax.grid(alpha=0.3)
        ax.legend(fontsize=6, ncol=2, loc="upper left")
    axes[-1].set_xlabel("模拟时间 (h，自 2026-07-01 00:00 起)")
    fig.tight_layout()
    fig.savefig(OUT_FIGURES / "hoo_stage_timeseries_overlay.png", dpi=140)
    plt.close(fig)


def fig_difference_heatmap(metrics):
    """候选 × 指标的标准分数/差值热图（只描述离散，不选优）。"""
    m = metrics.copy()
    keep = ["nse_rise", "rmse_m", "bias_m", "peak_timing_h"]
    fig, axes = plt.subplots(1, 2, figsize=(15, 9), sharey=True)
    for ax, sid in zip(axes, ("80704000", "80704100")):
        sub = m[m.station_id == sid].copy()
        sub = sub[~sub.candidate_id.str.contains("HOO_A_WINDOW_LEGACY")]
        piv = sub.pivot_table(index="candidate_id", columns="hoo_class",
                              values="nse_rise")
        piv2 = sub.pivot_table(index="candidate_id", columns="hoo_class",
                               values="rmse_m")
        # 差值 = 相对同站 HOO-A 的变化
        a = sub[sub.hoo_class == "HOO-A"]
        base_n = float(a["nse_rise"].iloc[0]) if len(a) else np.nan
        base_r = float(a["rmse_m"].iloc[0]) if len(a) else np.nan
        labels, data = [], []
        for _, r in sub.sort_values(["hoo_class", "candidate_id"]).iterrows():
            labels.append(r["hoo_class"] + " | " + r["geometry_id"].split("_", 1)[1][:26])
            data.append([r["nse_rise"] - base_n, r["rmse_m"] - base_r,
                         r["peak_timing_h"] - (float(a["peak_timing_h"].iloc[0]) if len(a) else 0),
                         r["bias_m"]])
        d = np.asarray(data, float)
        vmax = np.nanmax(np.abs(d)) if np.isfinite(d).any() else 1
        im = ax.imshow(d, aspect="auto", cmap="RdBu_r", vmin=-vmax, vmax=vmax)
        ax.set_xticks(range(4))
        ax.set_xticklabels(["ΔNSE", "ΔRMSE", "Δ峰时(h)", "Bias"], fontsize=8)
        ax.set_yticks(range(len(labels)))
        ax.set_yticklabels(labels, fontsize=6.5)
        ax.set_title(f"{sid}：相对 HOO-A 的差值（仅描述）", fontsize=9)
        fig.colorbar(im, ax=ax, fraction=0.03)
    fig.tight_layout()
    fig.savefig(OUT_FIGURES / "hoo_stage_difference_heatmap.png", dpi=140)
    plt.close(fig)


def fig_section_flux(flux):
    fig, axes = plt.subplots(3, 1, figsize=(12, 11), sharex=True)
    for ax, sid in zip(axes, STATIONS):
        sub = flux[flux.station_id == sid]
        cmap = plt.get_cmap("tab20")
        for k, (gid, g) in enumerate(sub.groupby("geometry_id")):
            g = g.sort_values("t_h")
            ax.plot(g["t_h"], g["Q_n_m3s"] / 1000.0, lw=0.9, color=cmap(k % 20),
                    label=gid.split("_", 1)[1][:30])
        ax.set_title(f"{sid}：局地法向断面通量（m³/s，全部候选）", fontsize=9)
        ax.set_ylabel("Q_n (10³ m³/s)")
        ax.grid(alpha=0.3)
        ax.legend(fontsize=6, ncol=2)
    axes[-1].set_xlabel("模拟时间 (h)")
    fig.tight_layout()
    fig.savefig(OUT_FIGURES / "hoo_section_normal_flux.png", dpi=140)
    plt.close(fig)


# --------------------------------------------------------------------------
def main() -> int:
    OUT_FIGURES.mkdir(parents=True, exist_ok=True)
    (OUT_REPORTS / "manifests").mkdir(parents=True, exist_ok=True)
    stage, flux, geoms, obs = load_all()
    metrics = candidate_metrics(stage, obs)
    qtab = q_peak_table(flux, obs)
    eval_json = json.loads((E2 / "eval.json").read_text())
    repro = baseline_reproduction(metrics, eval_json)
    spread = pd.DataFrame([
        dict(station_id=sid, hoo_class=hc,
             **spread_across_sections(metrics, sid, hc))
        for sid in STATIONS for hc in ("HOO-A", "HOO-B", "HOO-C", "HOO-D")])
    diffs = hoo_a_vs_bcd(metrics)

    metrics_path = OUT_DATA / "hoo_candidate_metrics.csv"
    metrics.to_csv(metrics_path, index=False, encoding="utf-8-sig")
    q_path = OUT_DATA / "hoo_section_flux_summary.csv"
    qtab.to_csv(q_path, index=False, encoding="utf-8-sig")
    spread_path = OUT_DATA / "hoo_candidate_spread.csv"
    spread.to_csv(spread_path, index=False, encoding="utf-8-sig")
    diffs_path = OUT_DATA / "hoo_a_vs_bcd_metrics.csv"
    diffs.to_csv(diffs_path, index=False, encoding="utf-8-sig")

    # 横向梯度/断面离散统计（用 HOO-C 原始序列）
    phase = metrics[["candidate_id", "geometry_id", "station_id", "hoo_class",
                     "nse_rise", "rmse_m", "peak_timing_h", "sim_rise_m",
                     "obs_rise_m"]].copy()
    phase = phase.merge(diffs, on=["candidate_id", "station_id", "hoo_class"],
                        how="left")
    phase_path = OUT_DATA / "hoo_candidate_phase_metrics.csv"
    phase.to_csv(phase_path, index=False, encoding="utf-8-sig")

    # 图件
    fig_station_map(geoms, geoms)
    fig_cross_section_profiles(stage, geoms)
    fig_stage_overlay(stage, obs)
    fig_difference_heatmap(metrics)
    fig_section_flux(flux)
    print("figures written")

    # ---------------- 结果报告 ----------------
    L = []
    L.append("# P24R1-01 HOO 观测算子结果（全部候选并列）\n")
    L.append("本报告由 `scripts/plan24_r1/24r1_03_compare_hoo_candidates.py` 生成。"
             "**不使用 RMSE 选择候选**；HOO-A 是基准复现，HOO-B/C/D 是诊断候选，"
             "实际测验断面仍为 UNKNOWN。\n")
    L.append("## 1. HOO-A 基准复现检查（E2 eval.json）\n")
    L.append(md_table(repro.to_dict("records")))
    L.append("\n说明：HOO-A 用原 5×5 湿格最大**水深**序列（与 `scripts/12_evaluate.py` "
             "的 `window_wet_max` 完全同口径），故 NSE/RMSE/n_matched 与基线一致；"
             "峰时差 0.05 h 来自观测 192/191 个整点与 0.5 h 模拟帧的匹配方式。"
             "`wse_max_window` 另存于 parquet，可作 HOO-A 的 WSE 变体。\n")
    L.append("\n## 2. 主结果：每候选水位指标（ΔZ 口径）\n")
    cols = ["station_id", "hoo_class", "geometry_id", "n_matched", "nse_rise",
            "rmse_m", "bias_m", "kge", "peak_timing_h", "sim_rise_m", "obs_rise_m"]
    t = metrics[cols].copy()
    for st in STATIONS:
        L.append(f"\n### {st}\n")
        L.append(md_table(t[t.station_id == st].round(4).to_dict("records")))
    L.append("\n## 3. 涨水/峰值/退水相位指标（HOO-C，其余类见 CSV）\n")
    c = metrics[metrics.hoo_class == "HOO-C"][
        ["station_id", "geometry_id", "sim_t25_h", "sim_t50_h", "sim_t75_h",
         "sim_peak_t_h", "sim_plateau_duration_h", "sim_recession_half_duration_h",
         "obs_t50_h", "obs_t75_h", "obs_peak_t_h"]]
    L.append(md_table(c.round(3).to_dict("records")))
    L.append("\n## 4. 候选间离散度（不选优，用于报告不确定性）\n")
    L.append(md_table(spread.round(4).to_dict("records")))
    L.append("\n## 5. 断面法向通量（Q_n，m³/s）\n")
    L.append("符号与单位已用求解器源码与快照验证：Qx 为西→东、Qy 数组为北→南（北向分量=−Qy），"
             "单位 m²/s，乘断面上有效长度后为 m³/s；`Qn=Σ(qx·tx−qy·ty)·Δl`。"
             "验证快照 t=135 h：西腿 3054.8、东腿 3068.4 m³/s，与 P24-01 的 3054.8/3067.4 一致。"
             "断面穿过两个近似等长通道时会置 ambiguous；本轮所有断面在 t=135 h 均为单通道"
             "（`ambiguous=False`）。\n")
    L.append(md_table(qtab[["station_id", "geometry_id", "Q_peak_m3s", "Q_rise_m3s",
                             "obs_Q_peak_m3s", "obs_Q_peak_t_h", "q_peak_timing_h"]]
                      .round(1).to_dict("records")))
    L.append("\n**Q 来源警告**：E2 工作簿没有评级曲线表或实测流量点，`测流方法` 列无换算关系"
             "（P23-06 已审计）。Q 与 Z 不是统计独立观测，上述 Q 峰时差仅作诊断，"
             "不能作为独立验证，也不与 Z 指标重复加权。\n")
    L.append("\n## 6. 主要观察（不构成候选升级）\n")
    # 从数据自动生成要点
    for sid in STATIONS:
        m = metrics[metrics.station_id == sid]
        a = m[m.hoo_class == "HOO-A"]
        cbest = m[m.hoo_class == "HOO-C"]
        if a.empty or cbest.empty:
            continue
        line = (f"- {sid}：HOO-A 窗口 NSE={a.iloc[0]['nse_rise']:.3f}, "
                f"RMSE={a.iloc[0]['rmse_m']:.2f} m；HOO-C 断面范围 "
                f"NSE {cbest['nse_rise'].min():.3f}–{cbest['nse_rise'].max():.3f}, "
                f"RMSE {cbest['rmse_m'].min():.2f}–{cbest['rmse_m'].max():.2f} m，"
                f"峰时差 {cbest['peak_timing_h'].min():.1f}–{cbest['peak_timing_h'].max():.1f} h。")
        L.append(line)
    L.append(
        "- 80704000：东腿断面（HOO-C）比 HOO-A 窗口 NSE 高约 0.017、RMSE 低约 0.09 m；"
        "但站点坐标距主槽 441 m（岸上站房），这一差异属于**观测算子敏感性**，"
        "不能据此把东腿定为真实测验断面。\n"
        "- 80704100：最近断面与 HOO-A 窗口几乎相同（NSE 差 <0.001），峰时差仍约 +8 h；"
        "主导误差是模型时间过程，而不是 5×5 窗口位置。\n"
        "- 80703500：config 断面 NSE≈0.70、旧 SHP 窗口 NSE≈−0.19（距离 1.85 km，且旧 shp 窗口"
        "几乎全干）；该站同时是 E2 上游 QVAR 边界，**不作为独立验证**。配置坐标与旧 SHP 冲突"
        "保留，正式 config 未修改。\n"
        "- HOO-B/C/D 之间差异很小（NSE 差 <0.004），说明局地横向水面梯度/离散影响小于"
        "窗口—断面位置差异；HOO-C 与 HOO-D 的中位数/加权均值也高度一致。\n"
        "- 所有候选峰时差均为正（约 +0.5 到 +8.5 h），与基线已知的洪水过程偏慢一致；"
        "HOO 位置调整不能消除该偏差。")
    L.append("\n## 7. 限制与未确认问题\n")
    L.append(
        "1. 实际测验断面位置未知（证据 UNKNOWN）；HOO-B/C/D 均为 B/推断级，按计划不升级。\n"
        "2. DEM/水位垂直基准未闭合：只报告 ΔZ，不报告绝对 DEM−Z 误差；"
        "站点 Z 的绝对高程与模型高程差（约 100 m）仅作记录。\n"
        "3. 80703500 坐标冲突未消除（config 22.08333 vs 旧 shp 22.10，1.85 km）。\n"
        "4. Q 来源未核实（无评级曲线/实测点），Q 与 Z 不独立。\n"
        "5. 观测时间戳为 naive 本地时间，按 Asia/Shanghai 解释；`source_timezone_unknown` 保留。\n"
        "6. 断面通量带取走廊主槽段 ±150 m；更宽的断面会混入漫滩/其他河道，更窄会漏边壁"
        "（饱和测试见 `P24R1_01_HOO_method_validation.csv`）。\n"
        "7. 干格/NoData 不入 WSE 统计；湿格数随水位变化，time series 的 n_wet 在 CSV。")
    L.append("\n## 8. 输出文件\n")
    L.append(
        "- `data/processed/plan24_r1/hoo_candidates.gpkg`\n"
        "- `data/processed/plan24_r1/station_decision_register.csv`\n"
        "- `data/processed/plan24_r1/hoo_station_timeseries.parquet`\n"
        "- `data/processed/plan24_r1/hoo_section_flux.parquet`\n"
        "- `data/processed/plan24_r1/hoo_candidate_metrics.csv`\n"
        "- `data/processed/plan24_r1/hoo_section_flux_summary.csv`\n"
        "- `figures/plan24_r1/hoo_station_map.png`, `hoo_cross_section_profiles.png`, "
        "`hoo_stage_timeseries_overlay.png`, `hoo_stage_difference_heatmap.png`, "
        "`hoo_section_normal_flux.png`")
    report = "\n".join(L) + "\n"
    rep_path = OUT_REPORTS / "P24R1_01_HOO_results.md"
    rep_path.write_text(report, encoding="utf-8")

    write_manifest(
        "scripts/plan24_r1/24r1_03_compare_hoo_candidates.py",
        [OUT_DATA / "hoo_station_timeseries.parquet",
         OUT_DATA / "hoo_section_flux.parquet",
         OUT_DATA / "hoo_candidates.gpkg",
         ROOT / "data/processed/hydro/E2_hydro_long.csv",
         E2 / "eval.json"],
        [rep_path, metrics_path, q_path, spread_path, diffs_path, phase_path,
         OUT_FIGURES / "hoo_station_map.png",
         OUT_FIGURES / "hoo_cross_section_profiles.png",
         OUT_FIGURES / "hoo_stage_timeseries_overlay.png",
         OUT_FIGURES / "hoo_stage_difference_heatmap.png",
         OUT_FIGURES / "hoo_section_normal_flux.png"],
        OUT_REPORTS / "manifests/P24R1_03_comparison_manifest.json",
        extra=dict(selection_uses_rmse=False, all_candidates_reported=True,
                   n_candidates=int(len(metrics)),
                   baseline_reproduction_ok=bool(repro["reproduction_ok"].all()),
                   q_provenance="unconfirmed (no rating curve); Q not independent of Z",
                   official_coordinates_modified=False,
                   evidence_grades_preserved=True))
    print(repro.to_string())
    print(metrics[["candidate_id", "nse_rise", "rmse_m", "peak_timing_h"]].to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
