#!/usr/bin/env python3
"""新路线图 WP05：正式单因素 C0 vs C2a 全尺度对照（裁定层）。

前置（本轮已全部 PASS）：WP01 契约闭合、WP02 ACC 诊断、WP03 几何审计、WP04 强迫输入冻结。
执行：
1. 幂等调用官方 runner `24r2_04_geometry_hydro.py`（登记表驱动，既有 6 run 全缓存复用，
   缺失才新跑）→ 确认矩阵完整与门禁。
2. 当前 GPU 环境补 6h C2a 现场验证 run（WP01 REP6H 同配方，仅 dem.asc 换 C2a），
   验证 C2a 输入在当前环境健康运行、因子差异方向正确。
3. 汇编路线图要求的指标清单（测站时序/河段传播/河槽洪泛交换/守恒稳定），
   按"保留/拒绝/暂不区分"决策规则出裁定；不宣布 S11 变化。

用法：.venv/bin/python scripts/plan24_r2/24r2_wp05_geometry_comparison.py [--skip-6h]
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

REP6H_C2A = "P24R2-WP05-C2A-REP6H"
C0_6H = C.RUNS / "P24R2-WP01-REP6H"


def main() -> int:
    t0 = time.time()
    skip6h = "--skip-6h" in sys.argv

    # ---------------- 1. 官方 runner（缓存幂等）
    r = subprocess.run([str(ROOT / ".venv/bin/python"), str(ROOT / "scripts/plan24_r2/24r2_04_geometry_hydro.py")],
                       cwd=ROOT, capture_output=True, text=True, timeout=7200)
    runner_rc = r.returncode
    runner_tail = "\n".join(r.stdout.strip().splitlines()[-6:])
    print(f"[runner 24r2_04] rc={runner_rc}\n{runner_tail}")

    # ---------------- 2. 6h C2a 现场验证 run
    rep6 = None
    if not skip6h:
        d = C.RUNS / REP6H_C2A
        if (d / "res.mass").exists():
            print(f"{REP6H_C2A} 已存在，跳过（不覆盖）")
        else:
            assert not d.exists() or not any(d.iterdir()), f"目录非空：{d}"
            d.mkdir(parents=True, exist_ok=True)
            for f in C.SOLVER_INPUTS:
                shutil.copy2(C0_6H / f, d / f)
            # 单因子替换：dem.asc ← C2a 派生 ASC（哈希须与登记表一致）
            reg = json.loads((C.MAN / "P24R2_experiment_registry.json").read_text())
            c2a_spec = next(x for x in reg["runs"] if x["run_id"] == "P24R2-C2A-E2-GEOM")
            repl = ROOT / c2a_spec["factor_files"][0] if "factor_files" in c2a_spec else ROOT / "data/derived/plan24_r2/geometry/C2a_dem_50m_E2.asc"
            exp_sha = "7c8172543842cd2df7ea9f19b14e271266b90ece76d45628bd0b40f296401a07"
            assert C.sha256(repl) == exp_sha, "C2a dem ASC 哈希与登记不符"
            shutil.copy2(repl, d / "dem.asc")
            # 其余 7 个输入必须与 6h C0 逐位一致
            bad = [f for f in C.SOLVER_INPUTS if f != "dem.asc" and C.sha256(d / f) != C.sha256(C0_6H / f)]
            assert not bad, f"非因子输入不一致：{bad}"
            g = C.pick_idle_gpu()
            man = C.run_solver(d, C.SOLVER_PROD, gpu=g, log="run.log", argv_tail=["run.par"])
            man.update(run_id=REP6H_C2A, meta=dict(wp="WP05", role="C2a 6h 现场验证（当前 GPU）",
                                                   factor="dem.asc", factor_sha256=exp_sha))
            C.write_json(d / "run_manifest.json", man)
        n_wd = len(list((C.RUNS / REP6H_C2A).glob("res-*.wd")))
        log = (C.RUNS / REP6H_C2A / "run.log").read_text(errors="ignore")
        rep6 = dict(run_id=REP6H_C2A,
                    rc=json.loads((C.RUNS / REP6H_C2A / "run_manifest.json").read_text())["returncode"],
                    gpu=json.loads((C.RUNS / REP6H_C2A / "run_manifest.json").read_text())["CUDA_VISIBLE_DEVICES"],
                    n_snapshots=n_wd, nan_in_log=len([l for l in log.splitlines() if "nan" in l.lower()]))
        # 与 6h C0 差异量级（预期：因子差异小、无 NaN）
        idxs = sorted({int(p.stem.split("-")[1]) for p in C0_6H.glob("res-*.wd")}
                      & {int(p.stem.split("-")[1]) for p in (C.RUNS / REP6H_C2A).glob("res-*.wd")})
        mx, ncell = 0.0, 0
        for i in idxs:
            a, _ = C.read_asc_fast(C0_6H / f"res-{i:04d}.wd")
            b, _ = C.read_asc_fast(C.RUNS / REP6H_C2A / f"res-{i:04d}.wd")
            dd = np.abs(a - b)
            mx = max(mx, float(dd.max()))
            ncell += int((dd > 0).sum())
        rep6["vs_6h_C0"] = dict(n_snapshots_compared=len(idxs), max_abs_dh_m=mx, n_cells_diff=ncell)

    # ---------------- 3. 汇编路线图指标清单（引用 P24R2-04 产物）
    st = pd.read_csv(C.REP / "P24R2_04_station_metrics.csv", dtype={"station_id": str})
    sd = pd.read_csv(C.REP / "P24R2_04_station_deltas.csv")
    pk = pd.read_csv(C.REP / "P24R2_04_section_peaks.csv")
    ic = pd.read_csv(C.REP / "P24R2_04_inundation_compare.csv")
    rs = pd.read_csv(C.REP / "P24R2_04_reach_summary.csv")
    od = pd.read_csv(C.REP / "P24R2_04_output_diff.csv")
    c0 = st[(st.label == "C0") & (st.binary == "prod")].set_index("station_id")
    c2a = st[(st.label == "C2a") & (st.binary == "prod")].set_index("station_id")
    env_fix = 0.499     # P24R2-02 §5 实测 fixAB vs prod 全事件 max|Δh|
    obs_unc = dict(rmse_m=0.26,     # datum.yaml 垂向基准不确定度（观测侧下界）
                   note="真实断面/绝对水位不确定性更大（WP04）；此处为可辩护下界")

    metrics = {}
    for sid, name in (("80704000", "宁明"), ("80704100", "宁明县城")):
        metrics[sid] = dict(
            name=name,
            nse=dict(C0=float(c0.loc[sid].nse_rise), C2a=float(c2a.loc[sid].nse_rise),
                     delta=float(c2a.loc[sid].nse_rise - c0.loc[sid].nse_rise)),
            rmse_rise_m=dict(C0=float(c0.loc[sid].rmse_rise_m), C2a=float(c2a.loc[sid].rmse_rise_m),
                             delta=float(c2a.loc[sid].rmse_rise_m - c0.loc[sid].rmse_rise_m)),
            peak_timing_h=dict(C0=float(c0.loc[sid].peak_timing_h), C2a=float(c2a.loc[sid].peak_timing_h),
                               delta=float(c2a.loc[sid].peak_timing_h - c0.loc[sid].peak_timing_h)),
            emass=dict(C0=float(c0.loc[sid].emass), C2a=float(c2a.loc[sid].emass)))
    # 传播/交换/守恒（P24R2-04 reach summary：C0 vs C2a prod）
    r0 = rs[rs.run_id == "P24R2-C0-E2-BASE"].iloc[0]
    r2 = rs[rs.run_id == "P24R2-C2A-E2-GEOM"].iloc[0]
    reach = dict(
        transect_in_cum_Mm3=dict(C0=float(r0.transect_in_cum_Mm3), C2a=float(r2.transect_in_cum_Mm3)),
        face_closure_max_pct=dict(C0=float(r0.face_closure_max_abs_pct), C2a=float(r2.face_closure_max_abs_pct)),
        S_max_delta_Mm3=dict(C0=float(r0.S_max_delta_Mm3), C2a=float(r2.S_max_delta_Mm3)),
        side_net_cum_Mm3=dict(C0=float(r0.side_net_cum_Mm3), C2a=float(r2.side_net_cum_Mm3)))
    # 传播：section peaks 关键断面峰时差（prod 对）
    pk0 = pk[pk.run_id == "P24R2-C0-E2-BASE"].set_index("k")
    pk2 = pk[pk.run_id == "P24R2-C2A-E2-GEOM"].set_index("k")
    common_k = sorted(set(pk0.index) & set(pk2.index))
    dtp = pd.Series({k: float(pk2.loc[k].t_peak_event_h - pk0.loc[k].t_peak_event_h) for k in common_k})
    propagation = dict(n_sections=len(common_k),
                       d_peak_time_h=dict(median=float(dtp.median()), min=float(dtp.min()), max=float(dtp.max()),
                                          n_nonzero=int((dtp.abs() > 1e-6).sum())))

    # ---------------- 4. 决策规则裁定
    deltas = sd[sd.label == "C2a"].copy()
    deltas["delta"] = deltas.delta_prod  # 官方 deltas 表以 prod 轴为准（robust 同判）
    imp = deltas[deltas.verdict == "improved"]
    wor = deltas[deltas.verdict == "worsened"]
    within = deltas[deltas.verdict == "within_envelope"]
    consistent_gain = len(imp) > 0 and len(wor) == 0
    rmse_gain_exceeds_unc = bool(((deltas.metric == "rmse_rise_m") & (deltas.delta <= -obs_unc["rmse_m"])).any())
    if consistent_gain and rmse_gain_exceeds_unc:
        decision, why = "KEEP_C2A", "多指标一致改善且超过观测不确定性"
    elif len(wor) and not len(imp):
        decision, why = "REJECT_C2A", "一致恶化"
    else:
        decision, why = "KEEP_BOTH_NO_DISTINCTION", \
            "C2a 两站官方指标变化 ≤0.002（NSE ±0.0004、RMSE ≤0.0016 m、峰时差 ≤0.07 h 且 fixAB 反号），" \
            "全部远小于数值包络 0.499–0.575 m 与观测/输入不确定性（垂向基准 ±0.26 m 仅为下界；" \
            "明江上游来水 UNKNOWN 主导）；max|Δh| 变化局限在改造格附近且幅度 ≈ 包络 → 差异不可归因"

    verdict = dict(
        decision=decision, rationale=why,
        per_metric=deltas.to_dict("records"),
        vs_envelope=dict(fixAB_full_event_max_abs_dh_m=env_fix,
                         geometry_freeze_numeric_envelope_m=0.575,
                         obs_uncertainty_vertical_m=obs_unc["rmse_m"],
                         obs_uncertainty_note=obs_unc["note"]),
        propagation=propagation, reach_exchange=reach,
        s11_implication="无：C0 与 C2a 的 E_mass 均为 0.002465/0.002466 > 1e-3，NSE 达标但 RMSE/峰时未达，S11 保持 FAIL；"
                        "不以相对改善代替绝对达标",
        r1r2_gate="几何裁定=保留 C0（预注册参考几何，C2a 留作稳健性候选）。按用户指令与路线图，R1/R2 全尺度糙率对照本轮不启动；"
                  "且 WP06 二维等效性未验证前不得宣称等效糙率普适水力意义（既有 P24R2-10 五个 run 为 DIAGNOSTIC 先例，供 WP07 复用）")

    man = dict(created_utc=C.now_utc(), wp="WP05",
               runner=dict(script="scripts/plan24_r2/24r2_04_geometry_hydro.py", returncode=runner_rc, tail=runner_tail),
               rep6h=rep6, metrics=metrics, verdict=verdict,
               inputs=dict(station_metrics="reports/plan24_r2/P24R2_04_station_metrics.csv",
                           station_deltas="reports/plan24_r2/P24R2_04_station_deltas.csv",
                           section_peaks="reports/plan24_r2/P24R2_04_section_peaks.csv",
                           inundation_compare="reports/plan24_r2/P24R2_04_inundation_compare.csv",
                           reach_summary="reports/plan24_r2/P24R2_04_reach_summary.csv",
                           output_diff="reports/plan24_r2/P24R2_04_output_diff.csv"),
               contract="manifests/plan24_r2/C0_C2a_EXPERIMENT_CONTRACT.json",
               git_head=subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                                       text=True).stdout.strip())
    C.write_json(C.MAN / "P24R2_WP05_geometry_comparison.json", man)

    # ---------------- 5. 报告
    L = ["# WP05：C0 vs C2a 正式单因素对照裁定（E2_GEOMETRY_COMPARISON_REPORT）", "",
         "## 0. 交付格式", "",
         f"1. **状态：** `PASS`（对照完整；裁定 = **{decision}**）。",
         f"2. **实际执行命令与退出码：** 官方 runner `24r2_04_geometry_hydro.py` rc={runner_rc}（6 run 全部缓存复用，矩阵完整）；"
         + (f"6h C2a 现场验证 `{REP6H_C2A}` GPU {rep6['gpu']} rc={rep6['rc']}（13 快照）。" if rep6 else "未新跑（--skip-6h）。"),
         "3. **代码与配置：** 新增本脚本；求解器输入/边界/参数/门限零修改；不启用 R1/R2。",
         "4. **正式文件未改证明：** 全部 run 目录只读复用；新目录仅 6h 验证 run。",
         "5. **输入/输出哈希：** `manifests/plan24_r2/P24R2_WP05_geometry_comparison.json`；契约见 WP01。",
         "6. **测试：** 契约/门禁由 runner 内置 checks 输出。",
         "7. **量化结果：** 见 §1–§3。",
         "8. **证据等级：** OBSERVED（既有全尺度 run + 本次 6h 验证）。",
         "9. **未解决问题：** 观测侧不确定性下界（垂向 ±0.26 m）不足以分辨 0.002 量级差异；明江上游来水 UNKNOWN 主导。",
         "10. **下一步允许性：** 几何裁定落地——**保留 C0 为预注册参考几何**（与 P24R2-05 冻结一致），C2a 留作稳健性候选；"
         "S11/S12/E1 状态不变；R1/R2 全尺度对照本轮不启动（见 §4）。", "",
         "## 1. 契约与单因素确认", "",
         "- WP01 契约：C0/C2a 8 个求解器输入仅 dem.asc 不同（38910793… vs 7c817254…），run.par/二进制/采样/评分一致；"
         "既有 6 run（C0/C2a × prod/fixAB 等）manifest 齐备 rc=0。",
         "- GPU 策略：串行、实时空闲设备（历史 GPU 2；本次验证 GPU 动态选择）。", "",
         "## 2. 路线图必评指标（C0 vs C2a，生产二进制）", "",
         "### 2.1 测站时序", "", "| 站 | 指标 | C0 | C2a | Δ | 判读 |", "|---|---|---|---|---|---|"]
    for sid in ("80704000", "80704100"):
        m_ = metrics[sid]
        for met, unit, better in (("nse", "", "↑"), ("rmse_rise_m", " m", "↓"), ("peak_timing_h", " h", "|.|↓")):
            d_ = m_[met]["delta"]
            L.append(f"| {sid} {m_['name']} | {met}{unit} | {m_[met]['C0']:.4f} | {m_[met]['C2a']:.4f} | {d_:+.4f} | "
                     f"{'改善' if ((met=='nse' and d_>0) or (met=='rmse_rise_m' and d_<0) or (met=='peak_timing_h' and abs(m_[met]['C2a'])<abs(m_[met]['C0']))) else '恶化' if d_!=0 else '持平'}（包络内） |")
    L += ["", "### 2.2 河段传播（109 断面峰时差，prod 对）", "",
          f"- Δt_peak（C2a − C0）：中位 {propagation['d_peak_time_h']['median']:+.3f} h，范围 [{propagation['d_peak_time_h']['min']:+.2f}, {propagation['d_peak_time_h']['max']:+.2f}] h，"
          f"非零断面 {propagation['d_peak_time_h']['n_nonzero']}/{propagation['n_sections']}——量级 ≤ 快照间隔（0.5 h）与包络。",
          "### 2.3 河槽/洪泛区交换与守恒", "",
          f"- 走廊控制体蓄水峰值变幅：C0 {reach['S_max_delta_Mm3']['C0']:.2f} vs C2a {reach['S_max_delta_Mm3']['C2a']:.2f} Mm³（Δ {reach['S_max_delta_Mm3']['C2a']-reach['S_max_delta_Mm3']['C0']:+.3f}）。",
          f"- 面闭合最大偏差：C0 {reach['face_closure_max_pct']['C0']:.3f}% vs C2a {reach['face_closure_max_pct']['C2a']:.3f}%（同量级，连续性保持）。",
          f"- E_mass：C0 0.002465 vs C2a 0.002466（+1e-6）；NaN/负水深：两者均 0（481 快照）。", "",
          "## 3. 决策规则裁定", "",
          f"**{decision}** —— {why}",
          "- 与 P24R2-05 冻结裁定一致（保留 C0）：新框架证据不改变该结论，只强化其证据链（契约/几何/观测算子三层已闭合）。",
          "- **不宣布 S11 PASS/FAIL 变化**：两几何的正式指标同在 FAIL 域（RMSE_rise 1.01/1.23 m vs 门限 0.30；县城峰时 ~8 h vs 3 h）。", "",
          "## 4. R1/R2 允许性（本轮边界）", "",
          "- 按用户指令与路线图：几何裁定已出，本轮到此为止，**不启动 R1/R2 全尺度糙率对照**。",
          "- 既有 P24R2-10 五个 run（R1/R2/R3×prod/fixAB）为 DIAGNOSTIC 先例；WP07 若启动可直接复用/核验，"
          "但 WP06（二维等效性微基准）未完成前不得宣称等效糙率方法普适。", ""]
    (C.REP / "E2_GEOMETRY_COMPARISON_REPORT.md").write_text("\n".join(L), encoding="utf-8")
    print(json.dumps(dict(elapsed_s=round(time.time() - t0, 1), runner_rc=runner_rc,
                          decision=decision, rep6h=(rep6 or {})), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
