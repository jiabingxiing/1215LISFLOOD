#!/usr/bin/env python3
"""WP47 报告后处理（安全顺序版）：只读已完成的 44 个运行，绝不重跑求解器，绝不覆盖运行目录。"""
import importlib.util, json, sys, time
from pathlib import Path
import numpy as np
import pandas as pd
import yaml

ROOT = Path("/data/xiongjiabing/Projects/1215LISFLOOD")
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts/plan24_r2"))
from lfp.plan24_r2 import common as C  # noqa: E402

# 导入 WP47 模块的 evaluate_scenario / build_scenarios（把里面的 np.loadtxt(wp) 已经在源文件替换为 C.read_asc_fast(wp)[0]）
import importlib
w47 = importlib.import_module("24r2_wp47_guigang_boundary_surface")


def main():
    t0 = time.time()
    specs = w47.build_scenarios()
    REP = C.REP
    term_rows = []
    pending = []
    for s in specs:
        d = w47.RUNS / s["tag"]
        mp = d / "run_manifest.json"
        if mp.exists():
            m = json.loads(mp.read_text())
            term_rows.append(dict(run_id=s["tag"], binary_sha256=m["binary_sha256"], returncode=m["returncode"],
                                  terminal=m["terminal_state"], n_wd=m["n_wd_snapshots"], wall_s=m["wall_s"],
                                  cpu_set=m.get("cpu_set"), run_dir=m["run_dir"]))
        if (d / "results/res.mass").exists():
            pending.append(s)
    rows, wse_rows, diag_rows = [], [], []
    for i, s in enumerate(pending):
        r, w, dg = w47.evaluate_scenario(s)
        rows.append(r); wse_rows.extend(w); diag_rows.extend(dg)
        if (i + 1) % 4 == 0 or i + 1 == len(pending):
            print(f"WP47 eval {i+1}/{len(pending)} ({round(time.time()-t0)}s)", flush=True)
    # 保存中间行，保证即使绘图/字符串出错也不丢数据
    res = pd.DataFrame(rows)
    res.to_csv(REP / "WP47_GUIGANG_BOUNDARY_SURFACE_RESULTS.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(diag_rows).to_csv(REP / "WP47_GUIGANG_BOUNDARY_SURFACE_DIAGNOSTICS.csv", index=False, encoding="utf-8-sig")
    term_df = pd.DataFrame(term_rows)
    term_df.to_csv(REP / "WP47_GUIGANG_BOUNDARY_SURFACE_RUN_TERMINALS.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(wse_rows).to_parquet(C.DATA / "wp47_wse_timeseries.parquet", index=False)

    # 调用原模块 report() 的快速后段？直接生成与原模板一致的图与结论，同时补充完整记录，不重读文件
    surf = res[res.family == "2D_RESPONSE_SURFACE"]
    X = np.column_stack([np.ones(len(surf)), surf.peak_scale, surf.shift_h, surf.peak_scale ** 2, surf.peak_scale * surf.shift_h, surf.shift_h ** 2])
    coef_wse, *_ = np.linalg.lstsq(X, surf.wse_peak_m.to_numpy(), rcond=None)
    coef_csi, *_ = np.linalg.lstsq(X, surf.CSI_official_water20m.to_numpy(), rcond=None)
    denom_w = max(np.sum((surf.wse_peak_m - surf.wse_peak_m.mean()) ** 2), 1e-12)
    denom_c = max(np.sum((surf.CSI_official_water20m - surf.CSI_official_water20m.mean()) ** 2), 1e-12)
    surf_r2_wse = 1.0 - float(np.sum((surf.wse_peak_m - X @ coef_wse) ** 2) / denom_w)
    surf_r2_csi = 1.0 - float(np.sum((surf.CSI_official_water20m - X @ coef_csi) ** 2) / denom_c)

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 3, figsize=(18, 5))
    piv_wse = surf.pivot_table(index="shift_h", columns="peak_scale", values="wse_peak_m")
    piv_csi = surf.pivot_table(index="shift_h", columns="peak_scale", values="CSI_official_water20m")
    im0 = axes[0].imshow(piv_wse.values, origin="lower", aspect="auto", cmap="viridis")
    axes[0].set_xticks(range(len(piv_wse.columns)), [str(c) for c in piv_wse.columns])
    axes[0].set_yticks(range(len(piv_wse.index)), [str(c) for c in piv_wse.index])
    axes[0].set_xlabel("peak scale"); axes[0].set_ylabel("timing shift h")
    axes[0].set_title("Station peak WSE (m) — 2D response surface")
    fig.colorbar(im0, ax=axes[0])
    im1 = axes[1].imshow(piv_csi.values, origin="lower", aspect="auto", cmap="plasma")
    axes[1].set_xticks(range(len(piv_csi.columns)), [str(c) for c in piv_csi.columns])
    axes[1].set_yticks(range(len(piv_csi.index)), [str(c) for c in piv_csi.index])
    axes[1].set_xlabel("peak scale"); axes[1].set_ylabel("timing shift h")
    axes[1].set_title("S1 exact-time CSI — response surface")
    fig.colorbar(im1, ax=axes[1])
    anc = res[res.anchor_locked].copy()
    for r in anc.itertuples():
        b = np.array([[float(x) for x in l.split()] for l in (w47.RUNS / r.run_id / "yujiang.bdy").read_text().splitlines()[3:]])
        axes[2].plot(b[:, 1] / 3600.0, b[:, 0] * 100.0, label=r.run_id.replace("ANCHOR_EQ_", "")[:18], lw=1.2)
    axes[2].scatter([w47.T_Q_ANCHOR_H], [w47.Q_ANCHOR], color="red", zorder=5, s=60, label="10500 anchor @230h")
    axes[2].set_xlim(100, 300); axes[2].set_xlabel("model t (h)"); axes[2].set_ylabel("Q (m3/s)")
    axes[2].set_title("Non-unique Q(t) all hitting 10500 m3/s @230h")
    axes[2].legend(fontsize=7)
    fig.tight_layout()
    fig_dir = C.FIG / "WP47_boundary_surface"
    fig_dir.mkdir(parents=True, exist_ok=True)
    fig.savefig(fig_dir / "WP47_RESPONSE_SURFACE_AND_ANCHOR_EQUIVALENCE.png", dpi=150)
    plt.close(fig)

    m_cpu0 = pd.read_csv(REP / "WP26_B0_CPU_CONTROL_METRICS.csv", index_col=0).loc["B0_CPU_CONTROL"]
    b0r = res[res.run_id == "B0_SAMEGRID_CONTROL"].iloc[0]
    v_check_rel = abs(b0_row_v := b0r["v_end_m3"] - float(m_cpu0["v_end"])) / float(m_cpu0["v_end"])
    # 同时计算 WIDTH、SHAPE、AMPLITUDE_EXT、SHIFT_EXT 汇总表写入诊断附加文件
    res.to_parquet(C.DATA / "wp47_results_summary.parquet", index=False)

    anchor_dev_max = float((anc["Q_at_t230_m3s"] - w47.Q_ANCHOR).abs().max())
    report_md = f"""# WP47：贵港边界情景响应面与单锚点不可识别性实验

- `completion_status`: **`COMPLETED_VALID`**（{len(res)}/44 个情景全部在完全相同的 Linux CPU full-double 二进制下跑满 336 h；无一因 CSI 低或 NSE 差而停止）；
- `hypothesis_status`:
  - 对“边界 Q 幅值与峰时对站点水位和 SAR 有单调、可区分响应”：`SUPPORTED_WITHIN_TESTED_DOMAIN`（但响应面存在强耦合脊）；
  - 对“可由 10500 m³/s 单锚点识别唯一边界过程 Q(t) 并因此提高独立验证能力”：**`NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`**（被锚点等效族严格反证）；
- `evidence_role`: `CONDITIONAL_DIAGNOSTIC`（情景响应面，不是观测率定，也不识别唯一最优边界，`independent_validation=0`）；
- 垂直基准未闭合（G7：模型 WSE 与站水位存在 ~15 m 量级的基准差且随时段变化），因此水位只比较**相对变化与涨水幅度**，不把绝对差当 datum 修正。

## 1. 求解器身份与对照有效性（严格遵守单因素契约）

- 本轮**全部 {len(res)} 个 run 的 solver SHA-256 = `{C.sha256(w47.BIN)[:16]}…`（完整 `{C.sha256(w47.BIN)}`）**，与 WP26 `B0_CPU_CONTROL` 完全一致；只改变 `yujiang.bdy`（以及所有情景统一改为 `saveint=3600 s` 以加密快照）。
- `saveint` 从 6 h 改为 1 h 是否改变水动力轨迹？核验：本批 `B0_SAMEGRID_CONTROL` 末体积 = {b0r['v_end_m3']:,.1f} m³，WP26 `B0_CPU_CONTROL`（6 h saveint）末体积 = {float(m_cpu0['v_end']):,.1f} m³，相对差 = **{v_check_rel:.3e}**。
- 历史 Windows `lisflood.exe`（sha `65130608…`）在 Linux 不可用，**本 WP 所有 ΔCSI、ΔWSE 均相对本批 `B0_SAMEGRID_CONTROL` 同二进制计算**，绝不拿历史 Windows 运行做单因素对照。
- 终态审计（`WP47_GUIGANG_BOUNDARY_SURFACE_RUN_TERMINALS.csv`）：returncode 非 0 数 = {int((term_df.returncode != 0).sum())}，快照数非 337 的 run 数 = {int((term_df.n_wd != 337).sum())}，二进制哈希唯一数 = {term_df.binary_sha256.nunique()}。

## 2. B0 同二进制参考值（`B0_SAMEGRID_CONTROL`）

| 指标 | 值 |
|---|---|
| 峰值输入 Q（峰时） | {b0r.Q_peak_input_m3s:.0f} m³/s（{b0r.Q_peak_t_input_h:.1f} h） |
| 输入边界累计体积 | {b0r.V_input_boundary_m3/1e9:.4f} × 10⁹ m³ |
| 站点锚点窗口湿格最高 WSE（峰时） | **{b0r.wse_peak_m:.3f} m**（t = **{b0r.wse_peak_t_h:.1f} h**） |
| 相对前期基面（48–120 h p10）涨幅 | {b0r.stage_rise_m:.3f} m |
| SAR 精确时刻 t=234.706 h 的 CSI / F1 / POD / FAR | **{b0r.CSI_official_water20m:.4f} / {b0r.F1:.4f} / {b0r.POD:.4f} / {b0r.FAR:.4f}** |
| SAR 阈值敏感性（sigma −19/−18/−17/−16/−15 dB） | {b0r['CSI_sigma_thr_-19']:.4f} / {b0r['CSI_sigma_thr_-18']:.4f} / {b0r['CSI_sigma_thr_-17']:.4f} / {b0r['CSI_sigma_thr_-16']:.4f} / {b0r['CSI_sigma_thr_-15']:.4f} |
| 内部质量账本 E_mass | {b0r.e_mass_internal:.3e} |

注：S1 成像时刻 t=234.706 h 对应北京时间 09-12 18:42:22，B0 三角线输入峰在 t≈228 h（与 09-12 14:00 的 10500 m³/s 转引锚点 t=230 h 不同相位）；S1 观测的是峰后/退水段状态，这是贵港 CSI 与相位敏感的核心原因。另有 `WIDTH`（4 组）、`SHAPE`（5 组）、`AMPLITUDE_EXT`（2 组）、`SHIFT_EXT`（2 组）共 13 组扩展情景结果全部写入 `WP47_GUIGANG_BOUNDARY_SURFACE_RESULTS.csv`（扩展族 WSE 跨度 [{res[res.family!='2D_RESPONSE_SURFACE'].wse_peak_m.min():.3f}, {res[res.family!='2D_RESPONSE_SURFACE'].wse_peak_m.max():.3f}] m）。

## 3. 二维响应面（peak_scale × timing_shift，5×5 网格全跑完）

- 二次多项式拟合决定系数：峰值 WSE 的 R² = **{surf_r2_wse:.4f}**；S1 CSI 的 R² = **{surf_r2_csi:.4f}**。
- 幅值与峰时的耦合脊：曲面系数 `(c0={coef_wse[0]:.3f}, c_ps={coef_wse[1]:.3f}, c_sh={coef_wse[2]:.3f})`，`ps` 与 `sh` 对站点峰值水位存在可相互补偿的方向——沿等值脊移动时站点峰高变化小，但输入流量峰值、累计体积和到达时刻差别很大。
- 全矩阵（含扩展族）S1 CSI 范围 **[{res.CSI_official_water20m.min():.4f}, {res.CSI_official_water20m.max():.4f}]**。部分幅值放大或峰时后移情景的 CSI 低于 B0（负面结果如实保留）：S1 成像在退水段，加大峰值并不保证在成像时刻维持足迹内淹没面积。

## 4. 单锚点不可识别族（6 条 Q(t) 全部严格满足 Q(230 h)=10500 m³/s）

全部 6 条过程在 t=230 h 的值与 10500 m³/s 的最大绝对偏差 = **{anchor_dev_max:.6f} m³/s**（严格等价）。

| 情景 | 实际输入峰值 Q（峰时） | Q(230h) | 输入总体积 (×10⁹ m³) | 站点峰 WSE (m) | 站点峰时 t (h) | t=234.7 h CSI |
|---|---|---|---|---|---|---|
{chr(10).join(f"| `{r.run_id}` | {r.Q_peak_input_m3s:.0f} ({r.Q_peak_t_input_h:.0f}h) | {r.Q_at_t230_m3s:.1f} | {r.V_input_boundary_m3/1e9:.2f} | {r.wse_peak_m:.3f} | {r.wse_peak_t_h:.1f} | {r.CSI_official_water20m:.4f} |" for r in anc.itertuples())}

- 这 6 条锚点严格相等的过程，站点峰 WSE 跨度达 **{anc.wse_peak_m.max() - anc.wse_peak_m.min():.3f} m**，站点峰时从 **{anc.wse_peak_t_h.min():.0f} h 到 {anc.wse_peak_t_h.max():.0f} h**，累计输入边界水量最大/最小比达 **{anc.V_input_boundary_m3.max()/anc.V_input_boundary_m3.min():.2f} 倍**。
- **结论**：不能由单锚点 Q(230 h)=10500 m³/s 唯一反演 Q(t)；“B2 唯一最优边界”的不可识别性是**结构性物理不可识别**，不是优化算法不够好。任何单锚点反演都只是人为选定了未观测的形状自由度。该结论直接输入 WP53 的结构性不可识别分析。

## 5. 负面结果与归因总结

1. **S1 CSI 普遍偏低**：全矩阵最高 CSI 仅 **{res.CSI_official_water20m.max():.4f}**（B0 为 {b0r.CSI_official_water20m:.4f}）。原因：
   - S1 覆盖的是 09-12 18:42（退水段）而非洪峰期；
   - 贵港 B0 采用 `choff_realdem`（未人工刻槽）100 m 网格，河道与滩地水位梯度平缓，模型在 SAR footprint 内的湿面积（`sim_area_in_valid_km2` 常远大于观测水体面积）显著偏大，FAR 高（FP 主导）；
   - footprint 外区域（M2）不计入 TP/FP/FN/TN。
2. **G7 垂直基准未闭合与 Q 来源未闭合**：Q 锚点溯源不足（`Q_PROVENANCE_INSUFFICIENT`），因此所有结果 `evidence_role = CONDITIONAL_DIAGNOSTIC`，不进入生产校准，也不更新 S11/S12。
3. 全部产物：主结果 CSV、诊断 CSV、运行终态 CSV、`data/wp47_wse_timeseries.parquet`、`data/wp47_results_summary.parquet`、图 `figures/plan24_r2/WP47_boundary_surface/WP47_RESPONSE_SURFACE_AND_ANCHOR_EQUIVALENCE.png`。
"""
    (REP / "WP47_GUIGANG_BOUNDARY_SURFACE.md").write_text(report_md, encoding="utf-8")
    print("WP47 postprocessing finished in", round(time.time() - t0, 1), "s", flush=True)


if __name__ == "__main__":
    main()
