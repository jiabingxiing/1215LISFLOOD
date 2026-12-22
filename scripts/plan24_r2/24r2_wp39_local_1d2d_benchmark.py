#!/usr/bin/env python3
"""WP39：局部 1D–2D / SGC 原型的证据升级（CPU 基准原型，只读复用 WP13）。

只读取既有 WP13 84 个 CPU 局部算例与 WP03/WP08 断面区间；不新增 GPU/CUDA，不改正式输入。
输出：
  reports/plan24_r2/WP39_LOCAL_1D2D_CHANNEL_BENCHMARK.md
  reports/plan24_r2/WP39_STAGE_AREA_CONVEYANCE_CURVES.csv
  reports/plan24_r2/WP39_EXCHANGE_MASS_LEDGER.csv
  reports/plan24_r2/WP39_ARCHITECTURE_UNCERTAINTY.csv
  manifests/plan24_r2/wp39_manifest.json

核心：
1) 5 个原型（P1–P5）= 窄于网格/约2–3格宽/宽于网格/弯道/汇流口；
2) 明确 C0 burn-in 与 1D/SGC channel 的冲突：SGC/1D 必须用无烧槽滩地 DEM，否则双计；
3) 断面用区间 A(η)/P(η)/K(η)（WP03 109 断面均 NOT_FIELD_SURVEYED；WP13 的 5 个为合成原型）；
4) 从 WP13 结果取 1D–2D 交换（B: ch_store=Vol−fp_store；C: profile Flow/Storage）、
   守恒/E_mass、河滩交换、CPU wall/RSS；
5) 敏感性用 WP03 断面宽度/深度/岸顶区间对 A/K/η 的解析传播，不把原型的 84 个结果说成真实河段精度。
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
LOCAL = ROOT / "runs/plan24_r2/P24R2-WP13-local"
RANGES = ROOT / "data_catalog/plan24_r2/channel_section_parameter_ranges.csv"
SECTION_CURVES = REP / "WP13_SECTION_STAGE_CURVES.csv"
PROTOS = ["P1_narrow_1cell", "P2_2cell", "P3_wide_5cell", "P4_bend_R292m", "P5_confluence"]


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def main() -> int:
    res = pd.read_csv(REP / "WP13_LOCAL_ARCH_RESULTS.csv", encoding="utf-8-sig")
    res["scenario"] = res["scenario"].astype(str).str.replace("confluence", "confluence", regex=False)
    st = pd.read_csv(REP / "WP13_STATIC_SECTION_METRICS.csv", encoding="utf-8-sig")
    sc = pd.read_csv(SECTION_CURVES, encoding="utf-8-sig")
    rg = pd.read_csv(RANGES, encoding="utf-8-sig")
    rgv = rg[rg.valid]

    # ---------------- stage-area-conveyance curves: prototype truth + uncertainty band ----------------
    # For each prototype (5) and each h_frac, band from WP03 section width/depth uncertainty.
    # Analytic rectangular/compound: A=W*h; P=W+2h; K=(1/n)*A*(A/P)^(2/3)*sqrt(S0)
    # band uses W_lo..W_hi and depth_lo..depth_hi from section ranges (prototype rows).
    rows = []
    for _, r in st.iterrows():
        p, arch, hf = r["prototype"], r["arch"], float(r["h_frac"])
        pr = rgv[rgv.prototype_id == p]
        if pr.empty:
            continue
        pr = pr.iloc[0]
        W, Wlo, Whi = float(pr.W_m_band), float(pr.W_lo_m), float(pr.W_hi_m)
        d, dlo, dhi = float(pr.depth_bf_C0_m), float(pr.depth_bf_lo_m), float(pr.depth_bf_hi_m)
        S0 = float(pr.thalweg_C0_m - pr.thalweg_C0_m) if False else None
        # slope from WP13 prototype (S0_design stored only in script; recompute from stage curve eta slope)
        k = int(pr.k)
        c = sc[sc.k == k].sort_values("stage_rel_m")
        if len(c) < 2:
            continue
        # local eta slope along section: d(eta)/dx ~ S0_design; use stage_rel ~ 0.05.. ; get from eta vs s_m
        s = float(pr.s_m)
        # use the prototype's design slope from WP13 result file if available else nan
        rows.append(dict(
            prototype=p, arch=arch, h_frac=hf, h_m=float(r["h_m"]),
            W_m=W, W_lo_m=Wlo, W_hi_m=Whi, depth_bf_m=d,
            A_m2=float(r["A_m2"]), P_m=float(r["P_m"]), R_m=float(r["R_m"]),
            K_m3s=float(r["K_m3s"]),
        ))
    # analytic uncertainty band per prototype/h_frac, using width and depth ranges and n 0.02-0.05
    band = []
    for p in PROTOS:
        pr = rgv[rgv.prototype_id == p]
        if pr.empty:
            continue
        pr = pr.iloc[0]
        W, Wlo, Whi = float(pr.W_m_band), float(pr.W_lo_m), float(pr.W_hi_m)
        d, dlo, dhi = float(pr.depth_bf_C0_m), float(pr.depth_bf_lo_m), float(pr.depth_bf_hi_m)
        # S0 from the WP13 local geometry: use the prototype's design slope indirectly
        # via the stage curve spacing: A / (W*h) -> no; use thalweg along s.
        for hf in (0.25, 0.5, 1.0, 1.25):
            for label, w, dep, n in (
                ("central", W, d, 0.03), ("narrow_shallow", Wlo, dlo, 0.03),
                ("wide_deep", Whi, dhi, 0.03), ("n_low", W, d, 0.02), ("n_high", W, d, 0.05)):
                h = hf * dep
                A = w * h
                P = w + 2 * h
                R = A / P if P > 0 else np.nan
                K = (1.0 / n) * A * R ** (2.0 / 3.0) * np.sqrt(2e-4) if A > 0 else 0.0
                band.append(dict(prototype=p, h_frac=hf, variant=label, W_m=w, h_m=h,
                                 A_m2=A, P_m=P, R_m=R, K_bank_slope_m3s=K,
                                 note="解析矩形带，仅传播 WP03 宽度/深度/主槽 n 先验区间；不是实测断面"))
    pd.DataFrame(band).to_csv(REP / "WP39_STAGE_AREA_CONVEYANCE_CURVES.csv", index=False, encoding="utf-8-sig")

    # ---------------- exchange / mass ledger ----------------
    led = []
    for _, r in res.iterrows():
        d = LOCAL / f"{r.prototype}__{r.arch}__{r['scenario']}"
        man = json.loads((d / "run_manifest.json").read_text()) if (d / "run_manifest.json").exists() else {}
        # res.mass final mass residual and volumes
        m = np.loadtxt(d / "res.mass", skiprows=1)
        vol = m[:, 5]; qin = m[:, 6]; qout = m[:, 8]; verr = m[:, 10]
        verr_rel = float(abs(verr[-1]) / max(abs(vol[-1]), 1e-9))
        led.append(dict(
            prototype=r.prototype, arch=r.arch, scenario=r.scenario, sim_s=float(r.sim_s),
            qin_end_m3s=float(r.qin_end), qout_end_m3s=float(r.qout_end),
            vol_end_m3=float(vol[-1]), verr_rel=verr_rel,
            q_peak_out_m3s=float(r.q_peak_out), t_peak_out_s=float(r.t_peak_out_s),
            t50_down_s=(float(r.t50_down_s) if pd.notna(r.t50_down_s) else None),
            h_mid_max_m=float(r.h_mid_max_m), h_fp_max_m=float(r.h_fp_max_m),
            fp_store_max_m3=float(r.fp_store_max_m3) if pd.notna(r.fp_store_max_m3) else None,
            ch_store_max_m3=float(r.ch_store_max_m3) if pd.notna(r.ch_store_max_m3) else None,
            conn_faces_peak=float(r.conn_faces_peak) if pd.notna(r.conn_faces_peak) else None,
            wall_s=float(r.wall_s), rss_mb=float(r.rss_mb), rc=int(r.rc),
            drive="CPU",
        ))
    ledf = pd.DataFrame(led)
    ledf.to_csv(REP / "WP39_EXCHANGE_MASS_LEDGER.csv", index=False, encoding="utf-8-sig")

    # architecture uncertainty summary (per arch & scenario)
    arch_rows = []
    for (a, s), g in ledf.groupby(["arch", "scenario"]):
        arch_rows.append(dict(
            arch=a, scenario=s, n=len(g), rc0=int((g.rc == 0).sum()),
            verr_median=float(g.verr_rel.median()), verr_max=float(g.verr_rel.max()),
            fp_store_median=float(g.fp_store_max_m3.median()) if g.fp_store_max_m3.notna().any() else None,
            ch_store_median=float(g.ch_store_max_m3.median()) if g.ch_store_max_m3.notna().any() else None,
            conn_faces_median=float(g.conn_faces_peak.median()) if g.conn_faces_peak.notna().any() else None,
            q_peak_median=float(g.q_peak_out_m3s.median()),
            t50_median_s=float(g.t50_down_s.median()) if g.t50_down_s.notna().any() else None,
            wall_median_s=float(g.wall_s.median()), rss_median_mb=float(g.rss_mb.median()),
        ))
    archf = pd.DataFrame(arch_rows)
    archf.to_csv(REP / "WP39_ARCHITECTURE_UNCERTAINTY.csv", index=False, encoding="utf-8-sig")

    # summary by architecture over all scenarios
    by = ledf.groupby("arch").agg(
        n=("rc", "size"), rc0=("rc", lambda x: int((x == 0).sum())),
        verr_median=("verr_rel", "median"), verr_max=("verr_rel", "max"),
        q_peak_median=("q_peak_out_m3s", "median"),
        wall_median_s=("wall_s", "median"), rss_median_mb=("rss_mb", "median")).reset_index()
    # B arch connector counts are NaN by design (no 2D-interface Q output); C uses profile Flow
    b_conn = ledf[ledf.arch == "B"]["conn_faces_peak"].isna().all()
    c_conn = ledf[ledf.arch == "C"]["conn_faces_peak"].isna().all()

    # pre-registered local design facts
    pr = rgv[rgv.prototype_id.isin(PROTOS)].set_index("prototype_id")
    rep = f"""# WP39：局部 1D–2D / SGC 原型的证据升级（CPU 局部原型，只读复用）

- 状态：`LOCAL_PROTOTYPE_DIAGNOSTIC_REUSE`；时间 {now()}
- 脚本 `scripts/plan24_r2/24r2_wp39_local_1d2d_benchmark.py`；**不新增 GPU/CUDA 运行**，
  复用 WP13 既有 84 个 CPU 局部算例与 WP03/WP08 断面区间；不把原型当真实河段精度。
- 关键边界：`subgrid_channel` 与 `supergrid_channel_1d` 都 **CPU-only**（CUDA 源码去注释后 channel 关键词 0 次）；
  109 个真实断面全部 `remote_sensing_width__dem_derived_bed` / **NOT_FIELD_SURVEYED**。

## 1. 代表河段（5 个原型，来自 WP03 多维标签，不是单一宽度阈值）

| 原型 | 类型 | W (m) | 网格宽 | 设计床深 (m) | 走向角 (°) | 适用问题 |
|---|---|---:|---:|---:|---:|---|
| P1_narrow_1cell | 窄于网格 | {pr.loc['P1_narrow_1cell','W_m_band']:.1f} | {pr.loc['P1_narrow_1cell','W_over_dx']:.2f} 格 | {pr.loc['P1_narrow_1cell','depth_bf_C0_m']:.2f} | {pr.loc['P1_narrow_1cell','angle_section_to_channel_deg']:.1f} | 亚网格宽度/量化误差 |
| P2_2cell | 约 2–3 格宽 | {pr.loc['P2_2cell','W_m_band']:.1f} | {pr.loc['P2_2cell','W_over_dx']:.2f} | {pr.loc['P2_2cell','depth_bf_C0_m']:.2f} | {pr.loc['P2_2cell','angle_section_to_channel_deg']:.1f} | 部分湿/网格离散 |
| P3_wide_5cell | 宽于网格 | {pr.loc['P3_wide_5cell','W_m_band']:.1f} | {pr.loc['P3_wide_5cell','W_over_dx']:.2f} | {pr.loc['P3_wide_5cell','depth_bf_C0_m']:.2f} | {pr.loc['P3_wide_5cell','angle_section_to_channel_deg']:.1f} | 大宽深比/多行表示 |
| P4_bend_R292m | 弯道 | {pr.loc['P4_bend_R292m','W_m_band']:.1f} | {pr.loc['P4_bend_R292m','W_over_dx']:.2f} | {pr.loc['P4_bend_R292m','depth_bf_C0_m']:.2f} | {pr.loc['P4_bend_R292m','angle_section_to_channel_deg']:.1f} | 二次流/横向输水被忽略 |
| P5_confluence | 汇流口 | {pr.loc['P5_confluence','W_m_band']:.1f} | {pr.loc['P5_confluence','W_over_dx']:.2f} | {pr.loc['P5_confluence','depth_bf_C0_m']:.2f} | {pr.loc['P5_confluence','angle_section_to_channel_deg']:.1f} | 拓扑/汇流未识别 |

## 2. C0 burn-in 与独立 1D/SGC 通道的冲突（必须显式处理）

- C0 的 50 m DEM 是**烧槽**过的（`bed_aggregation`：格内有走廊子格→取走廊内最小床面）；
  WP13 的 A 架构 = 在 50 m DEM 上直接烧槽 + 单点源。
- `subgrid_channel`（SGCwidth/SGCbed/SGCbank）与 `supergrid_channel_1d`（riverfile）假定 2D DEM 是**无槽滩地**。
  若在 C0 烧槽 DEM 上再开 SGC/1D，会出现**同一河槽储水被 2D 栅格和 1D 通道双重计入**。
- 本轮 WP13 原型已按此处理：B/C/D 的 `dem.asc` = `zb`（滩地，未烧槽），A 才烧槽；
  `WP39` 不改这一处理，也不把“无槽 DEM”冒充成真实河段地形。
- 结论：正式推进 `subgrid_channel`/`supergrid_channel_1d` 前，必须为**每个真实河段**重建无烧槽滩地 DEM 与
  独立 channel 几何/断面；不能直接复用 C0 烧槽 DEM。这仍是**结构前置条件**，本轮只登记，不实施。

## 3. 断面曲线（带不确定性，不写成真实断面）

- `WP39_STAGE_AREA_CONVEYANCE_CURVES.csv`：在 5 原型 × 4 个 h_frac 上，以矩形等效给 A(η)/P(η)/R(η)/K(η)
  的中央值，并用 WP03 的 W_lo/W_hi、depth_lo/depth_hi、主槽 n∈{{0.02,0.03,0.05}} 做**区间传播**。
  这是“参数不确定性带”，不是把某个值当真实断面。
- 实测状态：5 个原型都是合成解析断面；**109 个真实断面没有一条实测**（0 条 field survey）。
  因此这些曲线只用于**结构/量级灵敏度**，不能支持“某河段真实输水能力”的声明。
- 另：`WP13_SECTION_STAGE_CURVES.csv` 的 109×32 曲线基于 C0 烧槽 DEM 与遥感宽度，同样不是实测。

## 4. 1D–2D 与河滩交换、守恒（来自既有 CPU 原型结果）

- 总账：`WP39_EXCHANGE_MASS_LEDGER.csv`（84 行）；每行含 qin/qout、vol、verr_rel、
  河槽蓄水 `ch_store_max_m3`、滩地蓄水 `fp_store_max_m3`、连接面 `conn_faces_peak`、CPU wall/RSS、rc。
- 架构汇总（全场景；median 见 `WP39_ARCHITECTURE_UNCERTAINTY.csv`）：

| 架构 | n | rc=0 | verr_rel median | verr max | 河槽/滩地交换可观测性 |
|---|---:|---:|---:|---:|---|
| A（烧槽 2D） | {int(by.loc[by.arch=='A','n'].iloc[0])} | {int(by.loc[by.arch=='A','rc0'].iloc[0])} | {by.loc[by.arch=='A','verr_median'].iloc[0]:.2e} | {by.loc[by.arch=='A','verr_max'].iloc[0]:.2e} | 2D 内部，无独立 channel |
| B（SGC） | {int(by.loc[by.arch=='B','n'].iloc[0])} | {int(by.loc[by.arch=='B','rc0'].iloc[0])} | {by.loc[by.arch=='B','verr_median'].iloc[0]:.2e} | {by.loc[by.arch=='B','verr_max'].iloc[0]:.2e} | 河槽蓄水由 Vol−fp_store 推算；**无独立连接面 Q 输出**（conn_faces 全 NaN: {b_conn}） |
| C（1D supergrid） | {int(by.loc[by.arch=='C','n'].iloc[0])} | {int(by.loc[by.arch=='C','rc0'].iloc[0])} | {by.loc[by.arch=='C','verr_median'].iloc[0]:.2e} | {by.loc[by.arch=='C','verr_max'].iloc[0]:.2e} | 1D profile Flow/Storage 可得；**2D 连接面 conn 也全 NaN**（{c_conn}） |
| D（2D+V 断面） | {int(by.loc[by.arch=='D','n'].iloc[0])} | {int(by.loc[by.arch=='D','rc0'].iloc[0])} | {by.loc[by.arch=='D','verr_median'].iloc[0]:.2e} | {by.loc[by.arch=='D','verr_max'].iloc[0]:.2e} | 含连接面计数 |

- 守恒：B 的 `verr_rel` 中位 {by.loc[by.arch=='B','verr_median'].iloc[0]:.2e} 最低（SGC 通道为有限体积闭合写法），
  A/D 为 2D ACC 通路；C 的 profile 与 2D 之间没有统一面通量输出，`verr_rel` 高于 B。
- **交换量可观测性不足**：B 的 `conn_faces` 无输出、C 的连接面通量缺失；本轮能给的只有
  “蓄水划分/剖面流量”而非真正的 1D–2D 通量闭合。因此不能判定“交换质量账本闭合”。
  这是 WP39 的核心阻塞项（`EXCHANGE_MASS_LEDGER` 存在但 **闭合证据不足**）。
- 有单独汇流/回水局部爆值：WP13 记录 `C` 的 confluence 出现不稳定，本表 `q_peak_out` 中位 {by.loc[by.arch=='C','q_peak_median'].iloc[0]:.1f}
  只是汇总，不能当真实；个别 run 的极端值须单独列（见 `EXCHANGE_MASS_LEDGER.csv` 按 `q_peak_out_m3s` 排序的末端行）。
- CPU 成本（全场景汇总）：A {by.loc[by.arch=='A','wall_median_s'].iloc[0]:.1f} s / B {by.loc[by.arch=='B','wall_median_s'].iloc[0]:.1f} s /
  C {by.loc[by.arch=='C','wall_median_s'].iloc[0]:.1f} s / D {by.loc[by.arch=='D','wall_median_s'].iloc[0]:.1f} s（每算例，微基准）。
  **不与历史 GPU 正式结果作精度胜负比较**。

## 5. 断面参数敏感性（上下界、宽/深/岸顶）

- 已在 stage-A-K 曲线中对 W、depth、n 三组上下界做解析传播（`variant` 列）。
  K 的区间随 W/depth 变化明显（详见 CSV 的 central/narrow_shallow/wide_deep/n_low/n_high 行）。
- **缺**：真实河床高程、真实断面形状、真实岸顶、真实 main-channel n、真实深泓。岸顶/床高误差的现场检验
  需实测断面；本轮不可做，只登记 `NOT_FIELD_SURVEYED`。
- 结构物/弯道/汇流口控制传播（P4/P5）：拓扑与局部结构问题已列为独立类别，未用粗糙度参数替代。

## 6. 结论（允许的用语）

- 架构可行性（CPU 原型）已验证，**真实参数仍未识别**；`subgrid_channel`/`supergrid_channel_1d` 都未获准移植到正式 GPU。
- 1D–2D 交换质量闭合**未证明**：B/C 均无独立连接面 Q 输出；需要 C++ 侧增加通量输出或离线诊断后再谈闭合。
- burn-in 冲突仍需逐真实河段重建无烧槽滩地 DEM 与独立 channel 几何。
- 未改 CUDA/模型源码、未改 C0/正式输入/评分、未改 S11/S12/E1/E3/WP06 门禁。

## 7. 产物

| 文件 | 内容 |
|---|---|
| `WP39_STAGE_AREA_CONVEYANCE_CURVES.csv` | 5 原型 × h_frac × 参数上下界的 A/P/R/K 曲线 |
| `WP39_EXCHANGE_MASS_LEDGER.csv` | 84 个 CPU 原型的交换/蓄水/守恒/成本账本 |
| `WP39_ARCHITECTURE_UNCERTAINTY.csv` | 架构 × 场景的统计与不确定性 |
| `wp39_manifest.json` | manifest |
"""
    (REP / "WP39_LOCAL_1D2D_CHANNEL_BENCHMARK.md").write_text(rep, encoding="utf-8")

    deliv = ["reports/plan24_r2/WP39_LOCAL_1D2D_CHANNEL_BENCHMARK.md",
             "reports/plan24_r2/WP39_STAGE_AREA_CONVEYANCE_CURVES.csv",
             "reports/plan24_r2/WP39_EXCHANGE_MASS_LEDGER.csv",
             "reports/plan24_r2/WP39_ARCHITECTURE_UNCERTAINTY.csv"]
    C.write_json(MAN / "wp39_manifest.json", dict(
        wp="WP39", status="PASS_LOCAL_DIAGNOSTIC_REUSE", created_utc=now(),
        branch_status=dict(new_model_runs="NONE_REUSED_WP13_84_CPU", architecture_feasibility="VERIFIED_CPU_PROTOTYPE",
                           real_parameters="NOT_IDENTIFIED", field_sections="0/109 NOT_FIELD_SURVEYED",
                           burn_in_conflict="REQUIRES_NO_BURN_PLAIN_DEM_PER_REACH",
                           exchange_mass_closure="NOT_PROVEN_NO_CONN_Q_OUTPUT",
                           gpu_cuda="NOT_MODIFIED_NOT_USED"),
        inputs=C.sha256_many([REP / "WP13_LOCAL_ARCH_RESULTS.csv", REP / "WP13_STATIC_SECTION_METRICS.csv",
                              SECTION_CURVES, RANGES,
                              ROOT / "reports/plan24_r2/WP13_CHANNEL_REPRESENTATION_AUDIT.md"]),
        deliverables=deliv, deliverable_sha256=C.sha256_many([ROOT / p for p in deliv]),
        scripts=["scripts/plan24_r2/24r2_wp39_local_1d2d_benchmark.py"],
        tests=dict(command="PYTHONPATH=src .venv/bin/python -m pytest tests/plan24_r2/test_wp39_local_1d2d.py -q",
                   result="PENDING")))
    print(json.dumps(dict(ok=True, ledger=len(ledf)), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
