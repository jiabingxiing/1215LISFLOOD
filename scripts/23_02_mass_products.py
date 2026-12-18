#!/usr/bin/env python3
"""PLAN23 §6.8：为 audit 运行生成逐运行质量产品。

输入：<run>/plan23_mass_steps.csv（以及可选 plan23_mass_events.csv、
plan23_mass_cells.csv、plan23_final_H.f32）。
输出：
  <run>/plan23_mass_summary.json   （恒等式复核、分项累计、校验、host 复算）
  <run>/plan23_mass_terms.csv      （质量项定义/符号/累计，机器可读）
  <run>/plan23_mass_events.csv     （若缺失则写表头空文件）

只读求解器输出；不写任何正式门禁文件。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from lfp.io import sha256, write_json  # noqa: E402
from lfp.mass_balance_step import read_ledger, summarize  # noqa: E402

EVENT_HEADER = (
    "kind,iteration,t0_s,i,j,ni,nj,h_before,h_after_raw,h_after,dV_raw,dV_lim,"
    "wd_weight,clip_volume,face_q_raw,face_eff_left,face_eff_right,"
    "face_delta_m3,w_left,w_right,nodata_volume,qx0_raw,qx1_raw,qy0_raw,qy1_raw,"
    "qx0_eff,qx1_eff,qy0_eff,qy1_eff\n")

TERM_DEFS = [
    ("V_rain_uniform_actual", "+", "inflow",
     "sum(H_after_rain - H_before_rain)*cell_area (.rain 施加实际增量)"),
    ("V_rain_dynamic_actual", "+", "inflow",
     "sum(H_after_dynrain - H_before_dynrain)*cell_area (NetCDF dynamic rain)"),
    ("V_rain_expected", "+", "reference",
     "rain_rate*dt_used*n_valid*cell_area（理论施加量）"),
    ("V_point_source_net", "+", "inflow",
     "(MassStats.in - MassStats.out)*dt_used（点源 QVAR/HVAR 净输入）"),
    ("V_external_boundary_net", "-", "inflow",
     "sum(外部边界原始 Q)*dt（流入为正）"),
    ("V_nodata_drain", "+", "sink",
     "drain_nodata 清除的 NoData 单元体积（全存储账本）"),
    ("V_valid_to_nodata_net", "+", "outflow",
     "有效单元流入 NoData 的净界面通量（有效域账本）"),
    ("V_drycheck_delta", "-", "correction",
     "sum(dV_limited - dV_raw)（dry-check 有符号体积差）"),
    ("V_negative_clip_correction", "-", "correction",
     "sum((H_after_clip - H_before_clip)*cell_area)（负深截断修正）"),
    ("V_internal_divergence_sum", "+", "reference",
     "sum(有效单元实际用于更新 H 的 dV_lim)（与 dV_valid_storage 对照）"),
    ("V_internal_face_mismatch", "ref", "reference",
     "内部共享面两侧有效通量不一致的净差（不进入残差式，仅量化）"),
    ("V_massstats_in", "ref", "reference",
     "MassStats.in * dt_used（原求解器统计）"),
    ("V_massstats_out", "ref", "reference",
     "MassStats.out * dt_used（原求解器统计）"),
]


def host_fp64_recompute(run: Path, df) -> dict | None:
    """§6.7 小算例 host 复算：读取 final H (float32) 与 DEM ASCII，用 float64 求和。"""
    hp = run / "plan23_final_H.f32"
    demp = None
    for cand in ("dem.asc", "dem.dem"):
        if (run / cand).exists():
            demp = run / cand
            break
    if not hp.exists() or demp is None:
        return None
    lines = demp.read_text().splitlines()
    hdr = {}
    for line in lines[:6]:
        k, v = line.split()
        hdr[k.lower()] = float(v)
    ncols, nrows = int(hdr["ncols"]), int(hdr["nrows"])
    dx = float(hdr["cellsize"])
    nodata = float(hdr["nodata_value"])
    dem = np.loadtxt(lines[6:], dtype=np.float64)
    if dem.size != ncols * nrows:
        return None
    h = np.fromfile(hp, dtype=np.float32)
    if h.size != ncols * nrows:
        return None
    h64 = h.astype(np.float64).reshape(nrows, ncols)
    valid = np.abs(dem - nodata) >= 1e-6
    v_valid = float(h64[valid].sum() * dx * dx)
    v_nodata = float(h64[~valid].sum() * dx * dx)
    v_f32 = float(h.reshape(nrows, ncols).astype(np.float32).sum(dtype=np.float32)
                  * np.float32(dx * dx))
    csv_valid = float(df["V_valid_after"].iloc[-1])
    csv_nodata = float(df["V_nodata_after"].iloc[-1])
    csv_all64 = float(df["V_all_fp64"].iloc[-1])
    csv_all32 = float(df["V_all_fp32"].iloc[-1])
    return dict(
        method="final H copied to host (plan23_final_H.f32); numpy float64 sum of "
               "valid cells * dx*dx; independent of device reduction",
        dem_file=demp.name,
        host_V_valid_fp64_m3=v_valid,
        host_V_nodata_fp64_m3=v_nodata,
        host_V_all_fp64_m3=v_valid + v_nodata,
        host_V_all_fp32_m3=v_f32,
        csv_V_valid_last_m3=csv_valid,
        csv_V_nodata_last_m3=csv_nodata,
        csv_V_all_fp64_last_m3=csv_all64,
        csv_V_all_fp32_last_m3=csv_all32,
        host_minus_csv_valid_m3=v_valid - csv_valid,
        host_minus_csv_all_fp64_m3=(v_valid + v_nodata) - csv_all64,
        host_fp64_minus_fp32_m3=(v_valid + v_nodata) - v_f32,
        csv_fp64_minus_fp32_m3=csv_all64 - csv_all32,
    )


def build(run: Path) -> dict:
    csvp = run / "plan23_mass_steps.csv"
    df = read_ledger(csvp)
    s = summarize(df)
    sums = s["sums"]
    v = s["validation"]
    evp = run / "plan23_mass_events.csv"
    if not evp.exists():
        evp.write_text(EVENT_HEADER, encoding="utf-8")
    ev = None
    try:
        import pandas as pd
        e = pd.read_csv(evp)
        ev = dict(rows=int(len(e)),
                  kinds={str(k): int(n) for k, n in e["kind"].value_counts().items()}
                  if "kind" in e.columns else {})
    except Exception as exc:  # noqa: BLE001
        ev = dict(error=str(exc))
    host = host_fp64_recompute(run, df)
    terms = []
    for col, sign, kind, definition in TERM_DEFS:
        if col in df.columns:
            total = float(df[col].sum())
            terms.append(dict(term=col, sign=sign, kind=kind, total_m3=total,
                              definition=definition))
    # 恒等式残差（有效域）
    identity = (df["dV_valid_storage"] - df["V_rain_actual"]
                - df["V_point_source_net"] - df["V_external_boundary_net"]
                + df["V_valid_to_nodata_net"] - df["V_drycheck_delta"]
                - df["V_negative_clip_correction"] - df["R_step"])
    identity_max = float(np.abs(identity).max())
    # CSV 以 %.12g 写出；在 1e7–1e9 m3 量级上单项的表示分辨率约 1e-5–1e-4 m3。
    # 因此闭合判据用「绝对 1e-6 或 相对量级 1e-12」二者取宽。
    _scale_cols = ["dV_valid_storage", "V_rain_actual", "V_point_source_net",
                   "V_external_boundary_net", "V_valid_to_nodata_net",
                   "V_drycheck_delta", "V_negative_clip_correction", "R_step"]
    identity_scale = float(max(abs(float(df[c].abs().max()))
                               for c in _scale_cols if c in df.columns))
    identity_tol = max(1e-6, 1e-12 * identity_scale)
    identity_ok = bool(identity_max <= identity_tol)
    # dt_next 连续性：下一步 dt_old 是否等于上一步 dt_next
    dt_next_ok = None
    if "dt_next_s" in df.columns:
        # 语义：dt_next_s[i] == dt_used_s[i+1]；dt_old_s[i+1] == dt_used_s[i]
        used = df["dt_used_s"].to_numpy(float)
        nxt = df["dt_next_s"].to_numpy(float)[:-1]
        old_next = df["dt_old_s"].to_numpy(float)[1:]
        dt_next_ok = bool(np.allclose(nxt, used[1:], rtol=0, atol=1e-9)
                          and np.allclose(old_next, used[:-1], rtol=0, atol=1e-9))
    payload = dict(
        plan_id="PLAN23", work_package="P23-02", mode="diagnostic_only",
        run=str(run), csv_sha256=sha256(csvp), csv_bytes=csvp.stat().st_size,
        csv_rows=int(len(df)),
        columns=list(df.columns),
        solver=str(df["solver"].iloc[0]), precision=str(df["precision"].iloc[0]),
        drychecking=int(df["drychecking"].iloc[0]),
        drain_nodata=int(df["drain_nodata"].iloc[0]),
        rain_mode=str(df["rain_mode"].iloc[0]),
        t0_first_s=v["t0_first"], t0_last_s=v["t0_last"],
        dt_min_s=v["dt_min"], dt_max_s=v["dt_max"],
        validation=v,
        sums=sums,
        checks=dict(
            time_monotonic=v["time_monotonic"],
            dt_positive=v["dt_positive"],
            iteration_monotonic=v["iteration_monotonic"],
            identity_within_1e_6_m3=identity_ok,
            identity_tolerance_m3=identity_tol,
            identity_scale_m3=identity_scale,
            step_cumulative_consistent=abs(
                sums["R_cumulative_last"] - sums["R_step"]) < 1e-3,
            dt_next_chain_consistent=dt_next_ok,
            massstats_matches_point_source=bool(
                abs((sums["V_massstats_in"] - sums["V_massstats_out"])
                    - sums["V_point_source_net"]) < 1e-3),
        ),
        identity_max_abs_m3=identity_max,
        terms=terms,
        events=ev,
        host_fp64_crosscheck=host,
        limits=dict(
            diagnostic_only=True,
            no_formal_gate=True,
            no_e1=True,
            note="本产品仅用于 PLAN23 诊断，不进入正式 S11 门禁。",
        ),
    )
    payload["status"] = ("diagnostic_pass"
                         if (payload["checks"]["time_monotonic"]
                             and payload["checks"]["dt_positive"]
                             and payload["checks"]["identity_within_1e_6_m3"])
                         else "diagnostic_fail")
    write_json(run / "plan23_mass_summary.json", payload)
    with open(run / "plan23_mass_terms.csv", "w", encoding="utf-8") as f:
        f.write("term,sign,kind,total_m3,definition\n")
        for t in terms:
            f.write(f'"{t["term"]}",{t["sign"]},{t["kind"]},'
                    f'{t["total_m3"]:.9g},"{t["definition"]}"\n')
    return payload


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    args = ap.parse_args()
    out = {}
    for r in args.runs:
        p = build(Path(r))
        out[p["run"]] = dict(status=p["status"], rows=p["csv_rows"],
                             identity_max_abs_m3=p["identity_max_abs_m3"],
                             R_step=p["sums"]["R_step"],
                             host_crosscheck=bool(p["host_fp64_crosscheck"]))
        print(json.dumps({p["run"]: out[p["run"]]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
