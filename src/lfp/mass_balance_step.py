"""PLAN23 逐内部步质量账本读取、校验与汇总（P23-02/P23-05）。

输入为 `plan23_mass_steps.csv`（P23-02 audit 构建输出）。本模块只做
解析与守恒恒等式复核，不修改求解器或原始运行。
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

AUDIT_COLUMNS = [
    "iteration", "t0_s", "dt_old_s", "dt_used_s", "t1_s", "solver", "precision",
    "drychecking", "drain_nodata", "rain_mode",
    "V_valid_before", "V_valid_after", "dV_valid_storage",
    "V_nodata_before", "V_nodata_after", "V_rain_actual",
    "V_point_source_net", "V_external_boundary_net_valid", "V_nodata_drain",
    "V_valid_to_nodata_net", "V_drycheck_delta", "V_negative_clip_correction",
    "V_face_mismatch_all", "V_face_mismatch_valid", "R_step", "R_cumulative",
    "V_drycheck_delta_all", "V_negative_clip_correction_all",
    "V_external_boundary_net_all", "R_step_all", "R_cumulative_all",
    "n_drycheck", "n_drycheck_valid", "n_clip", "n_clip_valid",
    "n_valid", "n_nodata", "V_all_fp64", "V_all_fp32",
    "volume_fp64_minus_fp32",
]


def read_ledger(path) -> pd.DataFrame:
    df = pd.read_csv(path)
    # 兼容旧版 audit CSV（无 dt_old_s 列）；新版必须包含全部列。
    missing = [c for c in AUDIT_COLUMNS if c not in df.columns]
    if missing == ["dt_old_s"]:
        df = df.copy()
        df["dt_old_s"] = df["dt_used_s"]
    elif missing:
        raise ValueError(f"audit CSV 缺列: {missing}")
    return df


def step_residual_identity(df: pd.DataFrame) -> np.ndarray:
    """按 PLAN23 §6.5 有效域账本恒等式复算 R_step 与 CSV 的差。"""
    lhs = (df["dV_valid_storage"] - df["V_rain_actual"]
           - df["V_point_source_net"] - df["V_external_boundary_net_valid"]
           + df["V_valid_to_nodata_net"] - df["V_drycheck_delta"]
           - df["V_negative_clip_correction"])
    return lhs.to_numpy() - df["R_step"].to_numpy()


def validate(df: pd.DataFrame) -> dict:
    t0 = df["t0_s"].to_numpy(float)
    dt = df["dt_used_s"].to_numpy(float)
    return dict(
        n_steps=int(len(df)),
        iteration_monotonic=bool(np.all(np.diff(df["iteration"].to_numpy(float)) > 0)),
        time_monotonic=bool(np.all(np.diff(t0) >= 0)),
        dt_positive=bool(np.all(dt > 0)),
        t0_first=float(t0[0]), t0_last=float(t0[-1]),
        dt_min=float(dt.min()), dt_max=float(dt.max()),
        identity_max_abs_m3=float(np.abs(step_residual_identity(df)).max()),
        r_step_sum_m3=float(df["R_step"].sum()),
        r_cumulative_last_m3=float(df["R_cumulative"].iloc[-1]),
        r_identity_finite=bool(np.isfinite(df["R_step"]).all()),
    )


def summarize(df: pd.DataFrame) -> dict:
    v = validate(df)
    sums = {c: float(df[c].sum()) for c in (
        "dV_valid_storage", "V_rain_actual", "V_point_source_net",
        "V_external_boundary_net_valid", "V_valid_to_nodata_net",
        "V_drycheck_delta", "V_negative_clip_correction",
        "V_face_mismatch_all", "V_face_mismatch_valid", "R_step",
        "V_nodata_drain")}
    sums["R_cumulative_last"] = float(df["R_cumulative"].iloc[-1])
    sums["n_drycheck"] = int(df["n_drycheck"].sum())
    sums["n_drycheck_valid"] = int(df["n_drycheck_valid"].sum())
    sums["n_clip"] = int(df["n_clip"].sum())
    sums["n_clip_valid"] = int(df["n_clip_valid"].sum())
    sums["n_valid"] = int(df["n_valid"].iloc[-1])
    sums["n_nodata"] = int(df["n_nodata"].iloc[-1])
    sums["V_all_fp64_last"] = float(df["V_all_fp64"].iloc[-1])
    sums["V_all_fp32_last"] = float(df["V_all_fp32"].iloc[-1])
    sums["volume_fp64_minus_fp32_last"] = float(df["volume_fp64_minus_fp32"].iloc[-1])
    sums["max_abs_R_step"] = float(df["R_step"].abs().max())
    return dict(validation=v, sums=sums)


def write_summary(path, df: pd.DataFrame) -> dict:
    s = summarize(df)
    Path(path).write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")
    return s
