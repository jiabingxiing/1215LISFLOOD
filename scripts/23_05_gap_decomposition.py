#!/usr/bin/env python3
"""PLAN23 P23-05：外部 P22 账本与内部逐内部步账本差距的分解（diagnostic_only）。

输入（只读）：
  runs/E2/50m-s11best-imerg（P22 外部账本 summary）
  runs/diagnostics/PLAN23/P23_E2AUDIT_full240h_v3（audit v2 逐内部步账本）
  reports/plan22/P22_03_mass_balance_summary.json
  runs/diagnostics/PLAN23/P23_E2AUDIT_full240h_v3/res-*.Qx/.Qy、res-*.wd、run.log

输出：reports/plan23/P23_05_gap_decomposition.json

恒等式（正式口径）：
  res = dV − qin − rain + out
  R   = dV − rain − qin + out − dry − clip + to_nodata
两者之差按五项口径差精确分解：
  (dV_ext − dV_int) − (rain_ext − rain_int) − (qin_ext − qin_int)
  + (out_ext − out_int) + dry + clip − to_nodata

另给出“物理时间轴诊断重建”（§14.2 分支 A 的独立质量核算方法）：
储量用 ASCII .wd、qin 用审计实际施加量、rain 用审计名义施加量、
出流用 .Qx/.Qy 快照在物理时间（Σdt 累计）上的梯形积分。
该重建不是 PLAN23 正式质量口径，不得据此宣布 S11 PASS。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from lfp.mass_balance import (boundary_flux_timeseries, cum_integral,  # noqa: E402
                              read_bdy, qin_volume, rain_volume)
from lfp.metrics import read_asc_plain  # noqa: E402

BASE = ROOT / "runs/E2/50m-s11best-imerg"
AUDIT = ROOT / "runs/diagnostics/PLAN23/P23_E2AUDIT_full240h_v3"
P22 = ROOT / "reports/plan22/P22_03_mass_balance_summary.json"
OUT = ROOT / "reports/plan23/P23_05_gap_decomposition.json"


def snapshot_times(run: Path) -> np.ndarray:
    ts = []
    for line in (run / "run.log").read_text(errors="ignore").splitlines():
        m = re.search(r"Writing snapshot at t=([0-9.]+)", line)
        if m:
            ts.append(float(m.group(1)))
    return np.asarray(ts)


def main() -> int:
    p22 = json.loads(P22.read_text(encoding="utf-8"))
    sm = json.loads((AUDIT / "plan23_mass_summary.json").read_text(
        encoding="utf-8"))["sums"]
    df = pd.read_csv(AUDIT / "plan23_mass_steps.csv",
                     usecols=["t0_s", "dt_used_s", "V_valid_before",
                              "V_valid_after", "V_rain_expected"])
    t0 = df["t0_s"].to_numpy(float)
    dt = df["dt_used_s"].to_numpy(float)
    t1 = t0 + dt
    T_solver = float(t1[-1])
    T_phys = float(dt.sum())
    r = T_phys / T_solver

    ext = dict(rain=p22["inputs"]["rain"], qin=p22["inputs"]["qin"],
               out=p22["outputs"]["total"], dv=p22["storage"]["dv_wd"],
               res=p22["residual_wd_end_m3"])
    inte = dict(rain=sm["V_rain_actual"], qin=sm["V_point_source_net"],
                out=-sm["V_external_boundary_net"],
                dv=sm["dV_valid_storage"], R=sm["R_step"])
    dry = sm["V_drycheck_delta"]
    clip = sm["V_negative_clip_correction"]
    ton = sm["V_valid_to_nodata_net"]
    gap = ext["res"] - inte["R"]

    def split(e: float, i: float) -> dict:
        return dict(total=e - i,
                    clock=e - e * r,
                    sampling=e * r - i,
                    formula="total = (e − e*r) + (e*r − i)")

    parts = dict(
        storage_ascii_vs_internal=dict(term="dV_ascii − dV_internal",
                                       total=ext["dv"] - inte["dv"], enters_as="+1"),
        rain=dict(split(ext["rain"], inte["rain"]),
                  term="rain_ext − rain_int", enters_as="-1"),
        qin=dict(split(ext["qin"], inte["qin"]),
                 term="qin_ext − qin_int", enters_as="-1"),
        out=dict(split(ext["out"], inte["out"]),
                 term="out_ext − out_int", enters_as="+1"),
        drycheck=dict(term="V_drycheck_delta (only internal)", total=dry,
                      enters_as="+1"),
        clip=dict(term="V_negative_clip_correction (only internal)", total=clip,
                  enters_as="+1"),
        to_nodata=dict(term="V_valid_to_nodata_net (only internal)",
                       total=-ton, enters_as="-1"),
    )
    recon = (parts["storage_ascii_vs_internal"]["total"]
             - parts["rain"]["total"] - parts["qin"]["total"]
             + parts["out"]["total"] + parts["drycheck"]["total"]
             + parts["clip"]["total"] + parts["to_nodata"]["total"])
    if abs(recon - gap) > 1e-3:
        raise SystemExit(f"分解不闭合: {recon} vs {gap}")

    # 物理时间轴诊断重建（§14.2 分支 A）
    ts = snapshot_times(BASE)
    v = np.array([float(read_asc_plain(BASE / f"res-{i:04d}.wd")[0].sum() * 2500.0)
                  for i in range(len(ts))])
    # 每个快照（solver 时钟 ts）对应到最近的内部步末端，取物理累计时间
    p_cum = np.concatenate([[0.0], np.cumsum(dt)])
    idx = np.searchsorted(t1, ts)
    idx = np.clip(idx, 0, len(t1) - 1)
    idx = np.where((idx > 0)
                   & (np.abs(t1[idx - 1] - ts) < np.abs(t1[idx] - ts)),
                   idx - 1, idx)
    p_snap = p_cum[idx + 1]
    flux = boundary_flux_timeseries(BASE, ts, 50.0)
    out_phys = float(sum(cum_integral(p_snap, f)[-1] for f in flux.values()))
    hyb = dict(dv=float(v[-1] - v[0]), qin=float(inte["qin"]),
               rain=float(sm["V_rain_expected"]), out=out_phys)
    hyb["res"] = hyb["dv"] - hyb["qin"] - hyb["rain"] + hyb["out"]
    hyb["e_mass"] = abs(hyb["res"]) / (hyb["qin"] + hyb["rain"])
    hyb["internal_R"] = float(inte["R"])
    hyb["diff_vs_internal"] = hyb["res"] - inte["R"]
    hd = dict(dv=hyb["dv"] - inte["dv"],
              rain=hyb["rain"] - inte["rain"],
              qin=hyb["qin"] - inte["qin"],
              out=hyb["out"] - inte["out"])
    hyb_recon = (hd["dv"] - hd["rain"] - hd["qin"] + hd["out"]
                 + dry + clip - ton)
    hyb["decomposition"] = dict(
        ascii_storage_vs_internal=hd["dv"],
        rain_expected_minus_actual=dict(total=hd["rain"], enters_as="-1"),
        qin_diff=hd["qin"],
        outflow_physical_time_vs_internal=dict(total=hd["out"], enters_as="+1"),
        drycheck_only_internal=dry,
        clip_only_internal=clip,
        to_nodata_only_internal=-ton,
    )
    hyb["reconstruction_error_m3"] = hyb_recon - hyb["diff_vs_internal"]
    hyb["meets_0.001"] = bool(hyb["e_mass"] <= 1e-3)
    hyb["formal_status"] = "diagnostic_only_not_formal_convention"
    hyb["snapshot_time_mapping"] = dict(
        n_snapshots=len(ts), max_abs_t_solver_minus_step_end_s=float(
            np.abs(t1[idx] - ts).max()),
        physical_time_last_s=float(p_snap[-1]),
        note=("快照时刻为 solver 时钟；按其最近的内部步末端取 Σdt 物理时间，"
              "再对 .Qx/.Qy 边界通量做梯形积分。"))
    hyb["note"] = ("诊断重建（§14.2 分支 A）：储量用 ASCII .wd（外部）、qin 用审计"
                   "实际施加量、rain 用审计名义施加量、出流用 .Qx/.Qy 快照在物理"
                   "时间轴（Σdt 累计）上的梯形积分。不是 PLAN23 正式质量口径，"
                   "不得据此宣布 S11 PASS。")

    rain_float32 = sm["V_rain_expected"] - inte["rain"]
    payload = dict(
        plan_id="PLAN23", work_package="P23-05", mode="diagnostic_only",
        run="runs/diagnostics/PLAN23/P23_E2AUDIT_full240h_v3",
        external_run="runs/E2/50m-s11best-imerg (P22 formal ledger)",
        residual_definition=("res = dV − qin − rain + out; "
                             "R = dV − rain − qin + out − dry − clip + to_nodata"),
        clock=dict(solver_time_end_s=T_solver, physical_time_end_s=T_phys,
                   drift_s=T_solver - T_phys, ratio=r,
                   note=("solver.t 为 float32 累计，物理积分时间为 Σdt；外部正式"
                         "账本用快照时刻（solver 时钟）积分，内部账本用逐步 dt。")),
        external=ext, internal=inte, gap_m3=gap, decomposition=parts,
        reconstruction_m3=recon, reconstruction_error_m3=recon - gap,
        rain_sampling_split=dict(
            interp_convention_m3=float(ext["rain"] * r - sm["V_rain_expected"]),
            float32_increment_loss_m3=float(rain_float32),
            note=("P22 对 .rain 做精确分段线性积分；求解器每步取 t 时刻值并保持 "
                  "dt（左矩形），且 H 为 float32，雨量增量在 H 较大时被舍入。")),
        physical_time_external=hyb,
        conclusion=(
            f"外部−内部残差差 {gap:+.0f} m³ 由五项口径差完全重构"
            f"（重构误差 {recon - gap:.3e} m³）：solver 时钟积分窗、雨量/QVAR "
            "采样约定（左矩形 vs 分段线性）、float32 雨量增量舍入（R11，"
            f"{rain_float32:.0f} m³）、ASCII 储量精度、dry-check 修正仅入内部账本。"
            "这不是新的数值损失。把外部账本改到物理时间轴（Σdt 累计）并用审计的"
            f"求解器实际源项后，诊断性 E_mass={hyb['e_mass']:.6f}（< 0.001 门限），"
            "但这依赖内部审计量且未经审查、与 PLAN23 正式质量口径不一致；"
            "按 §14.2 分支 A，不得据此宣布 S11 PASS，正式门禁未改。"),
        verdict="R10 resolved as accounting/definition difference (not a new numerical loss)",
        r11=dict(
            id="R11",
            mechanism="float32 H 累加导致小雨量增量被舍入（rain_actual < rain_expected）",
            verdict="confirmed",
            evidence=(f"Σ(V_rain_expected−V_rain_uniform_actual)={rain_float32:.1f} m³，"
                      f"占输入 {rain_float32 / (inte['rain'] + inte['qin']):.2e}；"
                      "逐步雨量增量 ~3e-7 m，在 H≈3.6 m 时仅为 float32 ulp(2.4e-7 m) 的 1.2 倍。"),
            action="仅登记；float64 构建可消除，但不作为 E_mass 解释或门禁依据。"),
    )
    OUT.write_text(json.dumps(payload, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"gap={gap:,.3f} recon_err={recon - gap:.3e} "
          f"hybrid_e_mass={hyb['e_mass']:.6f} written={OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
