"""P23-04：CPU ACC 与 CUDA ACC 一致性比较（只读运行结果）。

本模块读取 `runs/diagnostics/PLAN23/` 下成对的 CPU/CUDA ACC 输出，计算
逐快照水深差、储量差、负水深/NaN 计数，并汇总 P23-03 合成算例的差分。
不改写任何运行目录或输入。

重要单位差异（P23-04 源码核查结论）：
- CPU ACC 的 `.Qx/.Qy` 输出是 **m³/s**（`fp_acc.cpp::CalcFPQxAcc` 返回 `Q*dx`）；
- CUDA ACC 的 `.Qx/.Qy` 输出是 **m²/s**（`cuda_acc_snapshot.cu` 写 `Qxold`，
  `update_flow_variables_x` 已除以 dx）。
因此 CPU/CUDA 边界通量比较前必须把 CPU 的 Q 除以 dx，否则会得到 50 倍的
虚假差异。本模块在 `compare_fluxes()` 中显式处理该换算。
"""
from __future__ import annotations

import glob
from pathlib import Path

import numpy as np

from .metrics import read_asc_plain

# 成对运行的比较清单：case -> (cuda_dir, cpu_dir, note, dt_scale)
# dt_scale: CPU 与 CUDA 输出 Q 的单位换算（CPU m3/s / dx = CUDA m2/s）
DEFAULT_PAIRS = {
    "C04-06_6h": dict(
        cuda="runs/diagnostics/PLAN23/P23_E2AUDIT_short6h_p6",
        cpu="runs/diagnostics/PLAN23/P23_C04E2_cpu_acc_2e5f0ba_20261218T083400",
        note="E2 前 6 h，precision=6，初始 state 相同",
    ),
    "C04-06_24h": dict(
        cuda=None,
        cpu="runs/diagnostics/PLAN23/P23_C04E2_cpu_acc_2e5f0ba_20261218T104500",
        note="E2 前 24 h CPU 运行（CUDA 仅有 6 h 快照，见 P23-08）",
    ),
}


def _wd_files(d: Path) -> list[str]:
    return sorted(glob.glob(str(d / "res-*.wd")))


def compare_snapshots(cuda_dir: str | Path, cpu_dir: str | Path) -> dict:
    """逐快照比较 CPU/CUDA 的 .wd（同形状、同时刻）。"""
    ca, cp = Path(cuda_dir), Path(cpu_dir)
    fa, fp = _wd_files(ca), _wd_files(cp)
    n = min(len(fa), len(fp))
    if n == 0:
        return dict(status="missing_outputs", cuda=str(ca), cpu=str(cp))
    rows = []
    for i in range(n):
        a, ha = read_asc_plain(fa[i])
        b, hb = read_asc_plain(fp[i])
        if a.shape != b.shape:
            return dict(status="shape_mismatch", index=i,
                        cuda=list(a.shape), cpu=list(b.shape))
        d = a - b
        rows.append(dict(
            snapshot=i,
            cuda_file=Path(fa[i]).name, cpu_file=Path(fp[i]).name,
            max_abs_m=float(np.max(np.abs(d))),
            rmse_m=float(np.sqrt(np.mean(d * d))),
            mean_abs_m=float(np.mean(np.abs(d))),
            cuda_sum_m3=float(a.sum() * 2500.0),
            cpu_sum_m3=float(b.sum() * 2500.0),
            dsum_m3=float(d.sum() * 2500.0),
            cuda_wet=int((a > 0.05).sum()), cpu_wet=int((b > 0.05).sum()),
            cuda_negative=int((a < 0).sum()), cpu_negative=int((b < 0).sum()),
            cuda_nan=int(np.isnan(a).sum()), cpu_nan=int(np.isnan(b).sum()),
        ))
    return dict(status="ok", n_snapshots=n,
                first=rows[0], last=rows[-1],
                max_abs_m=max(r["max_abs_m"] for r in rows),
                max_rmse_m=max(r["rmse_m"] for r in rows),
                rows=rows)


def compare_fluxes(cuda_dir: str | Path, cpu_dir: str | Path, res: float,
                   dx: float | None = None) -> dict:
    """边界 Q 通量比较（CPU Q 单位 m3/s，CUDA Q 单位 m2/s；CPU/dx 归一）。"""
    from .mass_balance import boundary_fluxes, read_qx, read_qy
    ca, cp = Path(cuda_dir), Path(cpu_dir)
    dx = float(dx if dx is not None else res)
    fs_c = sorted(glob.glob(str(ca / "res-*.Qx")))
    fs_p = sorted(glob.glob(str(cp / "res-*.Qx")))
    n = min(len(fs_c), len(fs_p))
    if n == 0:
        return dict(status="missing_flux_outputs")
    rows = []
    for i in range(n):
        qx_c = read_qx(fs_c[i]); qy_c = read_qy(str(fs_c[i]).replace(".Qx", ".Qy"))
        qx_p = read_qx(fs_p[i]) / dx; qy_p = read_qy(str(fs_p[i]).replace(".Qx", ".Qy")) / dx
        bc = boundary_fluxes(qx_c, qy_c, res)
        bp = boundary_fluxes(qx_p, qy_p, res)
        rows.append(dict(snapshot=i, cuda=bc, cpu=bp,
                         north_cuda_m3s=bc["north"], north_cpu_m3s=bp["north"]))
    return dict(status="ok", n_snapshots=n,
                north_cuda_m3s=[r["north_cuda_m3s"] for r in rows],
                north_cpu_m3s=[r["north_cpu_m3s"] for r in rows],
                rows=rows,
                note="CPU .Qx/.Qy 为 m3/s（已除以 dx），CUDA 为 m2/s")


def synthetic_pair_summary(cases: dict) -> list[dict]:
    """把 P23-03 的 cuda_vs_cpu 结果整理为 P23-04 行。"""
    out = []
    for name, c in cases.items():
        v = c.get("cuda_vs_cpu")
        if not v:
            continue
        out.append(dict(
            case=name,
            wd_max_abs_diff_m=v["wd_max_abs_diff_m"],
            wd_rmse_m=v["wd_rmse_m"],
            cuda_sum_m3=v["cuda_sum_m3"], cpu_sum_m3=v["cpu_sum_m3"],
            cuda_wet_cells=v["cuda_wet_cells"], cpu_wet_cells=v["cpu_wet_cells"],
            R_step_m3=c.get("R_step_m3"),
            V_drycheck_delta_m3=c.get("V_drycheck_delta_m3"),
            V_face_mismatch_valid_m3=c.get("V_face_mismatch_valid_m3"),
            V_nodata_drain_m3=c.get("V_nodata_drain_m3"),
            classification=classify(v["wd_max_abs_diff_m"]),
        ))
    return out


def classify(max_abs_diff_m: float) -> str:
    if max_abs_diff_m <= 1e-3:
        return "agree_within_1mm"
    if max_abs_diff_m <= 0.05:
        return "small_difference"
    return "large_difference"


def summarize_pair(pair: dict) -> dict:
    rec = dict(status="ok")
    if pair.get("cuda"):
        snap = compare_snapshots(pair["cuda"], pair["cpu"])
        rec.update(snapshot_agreement=snap)
        if snap.get("status") == "ok":
            rec.update(
                cases_compared=snap["n_snapshots"],
                max_abs_wd_diff_m=snap["max_abs_m"],
                max_rmse_m=snap["max_rmse_m"],
                final_cuda_sum_m3=snap["last"]["cuda_sum_m3"],
                final_cpu_sum_m3=snap["last"]["cpu_sum_m3"],
                units="m; m3",
            )
    return rec
