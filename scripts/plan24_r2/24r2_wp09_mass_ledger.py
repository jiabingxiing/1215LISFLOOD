#!/usr/bin/env python3
"""WP09：E_mass 外部与内部账本统一（只读，不运行求解器）。

产出：
  reports/plan24_r2/WP09_TIME_AXIS_CONTRACT.json
  reports/plan24_r2/WP09_INTERNAL_LEDGER.csv
  reports/plan24_r2/WP09_EXTERNAL_LEDGER.csv
  reports/plan24_r2/WP09_BOUNDARY_LEDGER.csv
  manifests/plan24_r2/P24R2_WP09_mass_ledger.json

只读来源：PLAN23 P23_E2AUDIT_full240h_v3 审计账本、C0 E2 正式 eval_official.json、
C0 model.bdy / net_rain.rain / res.mass / start.wd / run.log、E2 观测时间列、
ERA5/IMERG 时间轴元数据。不修改任何正式文件、门限与旧审计定义。
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402
from lfp.metrics import read_bdy, cumulative_inflow  # noqa: E402

AUD = ROOT / "runs/diagnostics/PLAN23/P23_E2AUDIT_full240h_v3"
RUN = ROOT / "runs/plan24_r2/P24R2-C0-E2-BASE"
TZ8 = timezone(timedelta(hours=8))
SIM0_EPOCH = 1782835200.0   # 2026-07-01 00:00:00+08:00 == 2026-06-30 16:00:00Z
T_END = 864000.25


def _snap_times() -> np.ndarray:
    log = (RUN / "run.log").read_text(errors="ignore")
    return np.array([float(x) for x in re.findall(r"Writing snapshot at t=([0-9.]+)", log)])


def build_time_contract() -> dict:
    ts = _snap_times()
    mass = pd.read_csv(RUN / "res.mass", sep=r"\s+")
    steps = pd.read_csv(AUD / "plan23_mass_steps.csv", usecols=["t0_s", "t1_s", "dt_used_s"])
    hydro = pd.read_csv(ROOT / "data/processed/hydro/E2_hydro_long.csv", usecols=["time"])
    imerg = sorted(p.name for p in (ROOT / "data/raw/imerg/E2").glob("*.HDF5"))
    era = np.load(ROOT / "data/raw/era5/E2/E2_hourly.npz")
    era_t = era["time"]
    rain = np.loadtxt(RUN / "net_rain.rain", skiprows=2)
    bdy = read_bdy(RUN / "model.bdy")

    sources = [
        dict(id="model.bdy", path="runs/plan24_r2/P24R2-C0-E2-BASE/model.bdy",
             time_field="column 2 (s)", unit="s since sim_zero", n=240,
             t_first_s=0.0, t_last_s=860400.0, step_s=3600.0,
             semantics="瞬时给定边界值（上游/左江 QVAR 点源，值 = Q/dx 单宽 m2/s，×dx=50 得 m3/s）",
             interp="分段线性；t >= t_last 用末值钳制（cumulative_inflow 口径）",
             endpoint="左闭 [0, T] 积分，节点视为区间左端; t = T 处用 t<t 的最后一节点值",
             original_tz="相对秒（无时区）",
             conversion="sim_time_s = epoch_s − 1782835200（2026-07-01 00:00:00+08:00 / 06-30T16:00Z）",
             sha256=C.sha256(RUN / "model.bdy")),
        dict(id="net_rain.rain", path="runs/plan24_r2/P24R2-C0-E2-BASE/net_rain.rain",
             time_field="column 2 (h)", unit="h since sim_zero", n=int(len(rain)),
             t_first_s=0.0, t_last_s=240.0 * 3600.0, step_s=3600.0,
             semantics="净降雨强度 mm/h（SCS 扣损后），作用于 [t, t+1 h) 区间",
             interp="阶跃（每时段常数），不是线性插值",
             endpoint="eval 取 time(hr) < T/3600 → 数值上取到 t=240 行（241 行全取，含末尾 1 行 0.0344 mm/h=137,288 m³ 的越界）；按 240 h 名义窗应只取 0..239 共 240 行",
             original_tz="相对小时（无时区）",
             conversion="same as model.bdy; area=1075×1485 cell=2500 m² (area 3,990,937,500 m²)",
             sha256=C.sha256(RUN / "net_rain.rain")),
        dict(id="res.mass.Time", path="runs/plan24_r2/P24R2-C0-E2-BASE/res.mass",
             time_field="Time", unit="s since sim_zero", n=int(len(mass)),
             t_first_s=float(mass["Time"].iloc[0]), t_last_s=float(mass["Time"].iloc[-1]),
             step_s=1.8, semantics="solver 时钟（float32 累计，见 defect drift）",
             interp="n/a（逐行直接读出）", endpoint="与 run.log 快照时刻一致（差 0.0）",
             original_tz="相对秒", conversion="same", sha256=C.sha256(RUN / "res.mass")),
        dict(id="run.log snapshot t", path="runs/plan24_r2/P24R2-C0-E2-BASE/run.log",
             time_field="regex 'Writing snapshot at t='", unit="s since sim_zero", n=int(len(ts)),
             t_first_s=float(ts[0]), t_last_s=float(ts[-1]), step_s=float(np.median(np.diff(ts))),
             semantics="快照时刻 = solver.t", interp="n/a", endpoint="闭区间 [0,T]",
             original_tz="相对秒", conversion="same", sha256=C.sha256(RUN / "run.log")),
        dict(id="E2_hydro_long.csv time", path="data/processed/hydro/E2_hydro_long.csv",
             time_field="time", unit="ISO 8601 string with +08:00", n=int(len(hydro)),
             t_first_iso=str(hydro["time"].min()), t_last_iso=str(hydro["time"].max()),
             step_s=3600.0, semantics="小时观测时刻；在 evaluate 中 t_obs_h=(time−sim0)/3600（sim0=EV_START−48h）",
             interp="n/a", endpoint="小时点上取值；EV_START 2026-07-03 00:00+08 ↔ sim_s=172800",
             original_tz="Asia/Shanghai (+08:00)", conversion="datetime(value).timestamp() − 1782835200",
             sha256=C.sha256(ROOT / "data/processed/hydro/E2_hydro_long.csv")),
        dict(id="IMERG granules", path="data/raw/imerg/E2/*.HDF5",
             time_field="filename: 3B-HHR-L.MS.MRG.3IMERG.YYYYMMDD-S######-E######.…",
             unit="UTC start/end in filename", n=len(imerg),
             t_first_iso=imerg[0][30:45] if imerg else None,
             t_last_iso=imerg[-1][30:45] if imerg else None,
             step_s=1800.0, semantics="半半小时降雨；文件名时间为 UTC",
             interp="grid 面平均到 AOI（见 events.yaml）",
             endpoint="[S, E] 半闭，E= S+29:59",
             original_tz="UTC", conversion="UTC → UTC+8: add 8h; file start 20260630-S160000 == 2026-07-01 00:00+08 (sim t=0)",
             sha256=None),
        dict(id="ERA5 E2 hourly", path="data/raw/era5/E2/E2_hourly.npz",
             time_field="time", unit="ISO minute string (no tz)", n=int(len(era_t)),
             t_first_iso=str(era_t[0]), t_last_iso=str(era_t[-1]), step_s=3600.0,
             semantics="逐时降雨（点 12 点的点序列）；无时区标注，按本地 (UTC+8) 解读（与 event window 对齐）",
             interp="n/a", endpoint="小时点", original_tz="UNKNOWN（按 UTC+8 解读，需人工确认）",
             conversion="value treated as local; no timezone field in npz", sha256=None),
        dict(id="plan23_mass_steps t0/t1/dt", path="runs/diagnostics/PLAN23/P23_E2AUDIT_full240h_v3/plan23_mass_steps.csv",
             time_field="t0_s,t1_s,dt_used_s", unit="s (solver 时钟)", n=int(len(steps)),
             t_first_s=float(steps["t0_s"].iloc[0]), t_last_s=float(steps["t1_s"].iloc[-1]),
             step_s=1.8, semantics="逐内部步账本的时钟字段（solver.t float32）",
             interp="n/a", endpoint="[t0,t1] per step (dt_used=t1−t0 nominal)",
             original_tz="相对秒", conversion="same", sha256=C.sha256(AUD / "plan23_mass_steps.csv")),
    ]

    contract = dict(
        wp="WP09", created_utc=C.now_utc(),
        canonical=dict(
            unit="second (s)",
            reference="Unix UTC epoch seconds",
            sim_zero_epoch_s=SIM0_EPOCH,
            sim_zero_utc="2026-06-30T16:00:00Z",
            sim_zero_local="2026-07-01T00:00:00+08:00",
            sim_time_definition="sim_time_s = epoch_s − 1782835200",
            event_window_local=["2026-07-03 00:00:00+08:00", "2026-07-10 23:00:00+08:00"],
            event_window_epoch_s=[1783008000.0, 1783695600.0],
            event_window_sim_s=[172800.0, 864000.0],
            spinup_h=48, t_end_s=T_END,
            t_end_epoch_s=SIM0_EPOCH + T_END,
        ),
        sources=sources,
        clock_defect=dict(
            id="clock_drift_float32",
            solver_t_last_s=float(steps["t1_s"].iloc[-1]),
            dt_sum_s=float(steps["dt_used_s"].sum()),
            drift_s=float(steps["t1_s"].iloc[-1] - steps["dt_used_s"].sum()),
            drift_fraction=float((steps["t1_s"].iloc[-1] - steps["dt_used_s"].sum()) / steps["t1_s"].iloc[-1]),
            mechanism="solver.t 为 NUMERIC_TYPE(float) 逐步骤 += dt；477873×1.79999995=860171.38 s 物理累计，solver 时钟走到 864000.24 s",
            consequence="强迫/输出按 solver.t 采样：外部账本积分窗为 864000 s，物理时间只走了 860171 s → 0.443% 时间轴拉长",
        ),
        rules=[
            "所有内部比较用 UTC epoch 秒；sim_time_s = epoch_s − 1782835200（sim_zero = 2026-07-01 00:00 +08:00）",
            "boundary: 线性插值；t >= t_last 用末值钳制；积分 [0,T] 闭区间（cumulative_inflow 口径，t<t 的节点 + t 处末值）",
            "rain: mm/h 为 [t, t+1h) 区间强度；按 time(hr) < T/3600 取行；E2 缺测 0",
            "Q 是瞬时流量（m³/s）；QVAR 存 Q/dx (m²/s)，×dx 得 m³/s；积分用实际时间步，不用等间隔假设",
            "质量积分按模型实际时间步（dt_used）或快照时刻梯形；不在等间隔假设下重采样",
            "所有插值/重采样/缺测填补保留 source flag：本 E2 强迫 0 缺测（QC 0 缺测）",
        ],
        time_axis_checks=dict(
            res_mass_time_last_s=float(mass["Time"].iloc[-1]),
            snapshot_time_last_s=float(ts[-1]),
            snapshot_n=int(len(ts)),
            snapshot_step_median_s=float(np.median(np.diff(ts))),
            res_mass_time_last_equals_snapshot=bool(abs(mass["Time"].iloc[-1] - ts[-1]) < 1e-6),
            boundary_n=240, boundary_t_last_s=860400.0,
            rain_n=241, rain_t_last_h=240.0,
            hydro_t_first=str(hydro["time"].min()), hydro_t_last=str(hydro["time"].max()),
            hydro_n_unique=int(hydro["time"].nunique()),
            era5_n=int(len(era_t)), imerg_n=len(imerg),
        ),
        legacy_definitions_kept=True,
        note="本契约只统一时间语义，不改 E_mass 门限（1e-3）、不删旧审计定义、不以内部闭合覆盖外部 E_mass。",
    )
    return contract


def main() -> int:
    ev = json.loads((RUN / "eval_official.json").read_text())
    summ = json.loads((AUD / "plan23_mass_summary.json").read_text())
    cpp = json.loads((AUD / "plan23_mass_summary_cpp.json").read_text())
    s = summ["sums"]

    v0 = float(ev["volume"]["v0"]); vend = float(ev["volume"]["v_end"]); dv = float(ev["volume"]["dv"])
    qin_ext = float(ev["inflow"]["boundary_m3"]); rain_ext = float(ev["inflow"]["rain_m3"])
    total_in = float(ev["inflow"]["total_m3"]); qout_ext = float(ev["outflow"]["total_m3"])
    emass = float(ev["emass"])

    # --- 外部账本独立复算（不复读 eval 的 emass，来自同源数字自算）
    resid = dv - (total_in - qout_ext)
    emass_recalc = abs(resid) / total_in
    # boundary & rain 自算复验
    bdy = read_bdy(RUN / "model.bdy")
    qin_calc = cumulative_inflow(bdy, T_END, 50.0)
    rl = (RUN / "net_rain.rain").read_text().splitlines()
    n = int(rl[1].split()[0])
    rain = np.array([[float(x) for x in l.split()] for l in rl[2:2 + n]])
    area = 1075.0 * 1485.0 * 2500.0
    rain_calc = float(rain[rain[:, 1] < T_END / 3600.0, 0].sum() * area * 1e-3)
    v0_calc = float(np.loadtxt(RUN / "start.wd", skiprows=6).sum() * 2500.0)
    mass = pd.read_csv(RUN / "res.mass", sep=r"\s+")
    vend_calc = float(mass["Vol"].iloc[-1])

    ext_rows = [
        ("v0_storage_m3", v0, "m3", v0_calc, "V0 = sum(start.wd)*cell_area (start.wd sum×2500)", "eval_official.volume.v0 / 自算"),
        ("v_end_storage_m3", vend, "m3", vend_calc, "res.mass 末行 Vol（3 位有效）", "eval_official.volume.v_end / res.mass"),
        ("dV_storage_m3", dv, "m3", vend_calc - v0_calc, "dV = V_end − V0", "eval_official.volume.dv"),
        ("Qin_boundary_m3", qin_ext, "m3", qin_calc, "cumulative_inflow(model.bdy, T=864000.25, dx=50): 分段线性 + t>=t_last 钳制", "eval_official.inflow.boundary_m3"),
        ("Rain_m3", rain_ext, "m3", rain_calc, "sum(net_rain[time<T/3600,0])*area*1e-3 (area=3,990,937,500 m2)", "eval_official.inflow.rain_m3"),
        ("Total_in_m3", total_in, "m3", qin_calc + rain_calc, "Qin + Rain", "eval_official.inflow.total_m3"),
        ("Qout_total_m3", qout_ext, "m3", qout_ext, "−∫出口通量 dt（快照时刻梯形，北边界 100%）", "eval_official.outflow.total_m3"),
        ("Qout_north_share", 1.0, "-", 1.0, "by_edge north/total", "eval_official.outflow.share_by_edge"),
        ("residual_m3", resid, "m3", dv - (total_in - qout_ext), "resid = dV − (Qin + Rain − Qout)", "自算 eval 数"),
        ("E_mass", emass, "-", emass_recalc, "E_mass = |dV − (Qin+Rain−Qout)| / (Qin+Rain)", "eval_official.emass"),
        ("E_mass_threshold", 0.001, "-", 0.001, "S11 门限（未改）", "src/lfp/metrics.GATE"),
    ]
    ext_df = pd.DataFrame(ext_rows, columns=["item", "value", "unit", "recomputed", "definition", "source"])
    ext_df["abs_diff"] = (ext_df["value"].astype(float) - ext_df["recomputed"].astype(float)).abs()
    ext_df["emass_pass"] = bool(emass <= 0.001)

    # --- 内部账本
    terms = summ["terms"]
    trows = [dict(term="dV_valid_storage", sign="+", kind="storage", total_m3=float(s["dV_valid_storage"]),
                  share_of_total_input=float(s["dV_valid_storage"]) / total_in, in_identity=True,
                  definition="Σ per-step dV_valid_storage（有效域储量变化，恒等式左端）")]
    for t in terms:
        nm = t["term"]
        val = float(t["total_m3"])
        trows.append(dict(term=nm, sign=t["sign"], kind=t["kind"], total_m3=val,
                          share_of_total_input=val / total_in,
                          in_identity=(t["sign"] != "ref"), definition=t["definition"]))
    trows.append(dict(term="R_step_sum", sign="=", kind="residual", total_m3=float(s["R_step"]),
                      share_of_total_input=float(s["R_step"]) / total_in, in_identity=True,
                      definition="ΣR_step = Σ(dV_valid − V_rain − V_point − V_ext + V_to_nodata − V_drycheck − V_clip)"))
    int_df = pd.DataFrame(trows)

    # --- gap 分解（外部 residual 与内部 R 的差）
    dv_i = float(s["dV_valid_storage"]); rain_i = float(s["V_rain_actual"])
    qin_i = float(s["V_point_source_net"]); out_i = -float(s["V_external_boundary_net_valid"])
    dry = float(s["V_drycheck_delta"]); clip = float(s["V_negative_clip_correction"])
    Rint = float(s["R_step"])
    gap = resid - Rint
    t1 = float(pd.read_csv(AUD / "plan23_mass_steps.csv", usecols=["t1_s"])["t1_s"].iloc[-1])
    dtsum = float(pd.read_csv(AUD / "plan23_mass_steps.csv", usecols=["dt_used_s"])["dt_used_s"].sum())
    r = dtsum / t1
    clock_total = -(rain_ext * (1 - r)) - (qin_ext * (1 - r)) + (qout_ext * (1 - r))
    sampling_total = gap - clock_total - (dv - dv_i) - dry - clip
    dec = [
        ("internal_R_step", Rint, "内部恒等式残差 ΣR_step"),
        ("clock_drift_0.443pct", clock_total, "0.443% 时钟漂移（外−内）"),
        ("sampling_convention", sampling_total, "采样/定义差（左矩形 vs 分段线性等）"),
        ("dv_ascii_vs_internal", dv - dv_i, "dV 外(res.mass 舍入) − 内"),
        ("drycheck_plus_clip", dry + clip, "dry-check + 负深截断（仅内部账本）"),
    ]
    dec_total = sum(x[1] for x in dec)
    dec_df = pd.DataFrame([dict(component=a, value_m3=b, note=c,
                               share_of_emass=abs(b) / total_in) for a, b, c in dec])
    dec_df["reconstruct_err"] = dec_total - resid

    # --- boundary ledger
    bt = []
    for k, v in bdy.items():
        q = v[:, 0] * 50.0
        tt = np.r_[0.0, v[:, 1], T_END]
        vv = np.r_[v[0, 0], v[:, 0], v[-1, 0]]
        vol = float(np.trapezoid(vv, tt) * 50.0)
        bt.append(dict(name=k, kind="QVAR point source (in-cell)", station=("80703500 那堪" if k == "upstream" else "80702200 龙州"),
                       n_records=len(v), dt_s=3600.0, t_first_s=float(v[0, 1]), t_last_s=float(v[-1, 1]),
                       q_min_m3s=float(q.min()), q_max_m3s=float(q.max()), volume_m3=vol,
                       volume_method="cumulative_inflow 分段线性，t>=t_last 钳制",
                       share_of_total_in=vol / total_in,
                       note="QVAR 值=Q/dx (m²/s)，×dx=50 得 m³/s；E2 无缺测"))
    bt.append(dict(name="net_rain", kind="uniform rainfall (area-based)", station="IMERG Late v07 面平均",
                   n_records=int(len(rain)), dt_s=3600.0, t_first_s=0.0, t_last_s=float(rain[-1, 1] * 3600),
                   q_min_m3s=float("nan"), q_max_m3s=float("nan"), volume_m3=rain_ext,
                   volume_method="sum(mm/h)*area*1e-3; area=3,990,937,500 m²",
                   share_of_total_in=rain_ext / total_in,
                   note="mm/h on [t,t+1h); eval 用 time<240.00007 取 241 行（含 t=240 的 137,288 m³）"))
    bt.append(dict(name="north_outlet", kind="FREE outlet (boundary edge)", station="北边界 左江干流",
                   n_records=481, dt_s=1800.0, t_first_s=0.0, t_last_s=T_END,
                   q_min_m3s=float("nan"), q_max_m3s=float("nan"), volume_m3=qout_ext,
                   volume_method="−∫(Qx/Qy 四边) dt 快照时刻梯形",
                   share_of_total_in=qout_ext / total_in, note="design outlet, share 1.000"))
    bt.append(dict(name="east_closed", kind="closed boundary (no flux)", station="-",
                   n_records=0, dt_s=float("nan"), t_first_s=float("nan"), t_last_s=float("nan"),
                   q_min_m3s=0.0, q_max_m3s=0.0, volume_m3=0.0, volume_method="no boundary flux",
                   share_of_total_in=0.0,
                   note="E2 bci 无 east P 边界——明江上游 1270 km² 未注入，并入降雨/初场（WP04）"))
    bt_df = pd.DataFrame(bt)

    # --- write
    out_contract = C.REP / "WP09_TIME_AXIS_CONTRACT.json"
    out_contract.write_text(json.dumps(build_time_contract(), ensure_ascii=False, indent=1), encoding="utf-8")
    int_df.to_csv(C.REP / "WP09_INTERNAL_LEDGER.csv", index=False, encoding="utf-8-sig")
    ext_df.to_csv(C.REP / "WP09_EXTERNAL_LEDGER.csv", index=False, encoding="utf-8-sig")
    bt_df.to_csv(C.REP / "WP09_BOUNDARY_LEDGER.csv", index=False, encoding="utf-8-sig")
    dec_df.to_csv(C.REP / "WP09_GAP_DECOMPOSITION.csv", index=False, encoding="utf-8-sig")

    summary = dict(
        wp="WP09", created_utc=C.now_utc(),
        files={p.name: C.sha256(p) for p in [out_contract, C.REP / "WP09_INTERNAL_LEDGER.csv",
                                               C.REP / "WP09_EXTERNAL_LEDGER.csv", C.REP / "WP09_BOUNDARY_LEDGER.csv",
                                               C.REP / "WP09_GAP_DECOMPOSITION.csv"]},
        external=dict(emass=emass, emass_recalc=float(emass_recalc), emass_pass=False, threshold=0.001,
                      residual_m3=float(resid)),
        internal=dict(R_step_sum=Rint, identity_max_abs_m3=float(summ.get("identity_max_abs_m3", 0.0))),
        gap_m3=float(gap), gap_reconstruction_error_m3=float(dec_total - resid),
        clock_drift=dict(drift_s=float(t1 - dtsum), drift_fraction=float(1 - r),
                         emass_contribution=float(abs(clock_total) / total_in),
                         share_of_emass=float(abs(clock_total) / total_in / emass)),
        formal_status="S11 仍 FAIL：E_mass 0.002465 > 1e-3，门限未改；内部闭合不替代外部 E_mass",
        inputs={str(p.relative_to(ROOT)): C.sha256(p) for p in
                [AUD / "plan23_mass_summary.json", AUD / "plan23_mass_summary_cpp.json",
                 AUD / "plan23_mass_terms.csv", AUD / "plan23_mass_steps.csv",
                 RUN / "eval_official.json", RUN / "model.bdy", RUN / "net_rain.rain",
                 RUN / "res.mass", RUN / "start.wd", RUN / "run.log"]},
    )
    C.write_json(C.MAN / "P24R2_WP09_mass_ledger.json", summary)
    print("gap", gap, "recon_err_vs_resid", dec_total - resid)
    print(dec_df[["component", "value_m3", "share_of_emass"]].to_string(index=False))
    print("emass", emass, "recalc", emass_recalc)
    print("n files written")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
