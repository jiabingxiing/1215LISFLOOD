"""P23-07：ACC 与 FV1 受控对照（只读运行结果）。

两条路径的 Q 输出格式不同：
- ACC：面通量 ny×(nx+1) / (ny+1)×nx，CUDA 输出 m²/s，CPU 输出 m³/s；
- FV1：单元中心 ny×nx（`.Qx/.Qy` 均为 cell-centered，见
  `cuda_fv1_snapshot.cu` 写 `U.HU/U.HV`），且 `.mass` 的 Qin/Qout 列口径与
  ACC 不同（FV1 `accumulate_mass` 在每步被调用两次，`create_entry` 在
  `stats.write` 前又清零累计量；实测输出值量级等于边界流量，不是时段体积）。

因此本模块**不**把 FV1 `.mass` 直接用于 E_mass；只做：
1. 站点指标（窗口湿格最大水深，`evaluate_rise`，base=48 h，与 P22-01 同口径）；
2. 储量（`.wd` 积分）与 ACC/基线对照；
3. FV1 边界通量的**近似**诊断（用 cell-centered HV 第一行/最后一行的
   `sum*dx`，明确标注不是边界面的严格通量，不用于正式 E_mass）；
4. `.mass` 口径缺陷登记。
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .diagnostics import hours_since
from .metrics import evaluate_rise, read_asc_plain, read_mass, read_stage, window_wet_max

TZ = "Asia/Shanghai"
SPIN_H = 48.0


def wd_storage(run: Path, res: float = 50.0) -> dict:
    fs = sorted(run.glob("res-*.wd"))
    v = []
    for p in fs:
        a, _ = read_asc_plain(p)
        v.append(float(a.sum() * res * res))
    return dict(n=int(len(fs)), first_m3=v[0] if v else None,
                last_m3=v[-1] if v else None,
                first_file=fs[0].name if fs else None,
                last_file=fs[-1].name if fs else None,
                snapshots=v)


def stage_metrics(run: Path, proc: pd.DataFrame, stations=("80704000", "80704100"),
                  base_h: float = SPIN_H) -> dict:
    arr, _ = read_stage(run / "res.stage")
    probe_file = run / "stage_probes.json"
    if not probe_file.exists():
        probe_file = Path("runs/E2/50m-s11best-imerg/stage_probes.json")
    probes = __import__("json").loads(probe_file.read_text())
    t = arr[:, 0] / 3600.0
    sim0 = pd.Timestamp("2026-07-01 00:00", tz=TZ)
    out = {}
    for st in probes["stations"]:
        sid = st["station"]
        if sid not in stations:
            continue
        h = window_wet_max(arr, st["window_probe_indices"])
        g = proc[proc.station_id.astype(str) == sid].sort_values("time")
        to = np.asarray(hours_since(g["time"], sim0), dtype=float)
        m = evaluate_rise(t, h, to, g["Z"].to_numpy(float), base_time_h=base_h)
        m.update(station_id=sid, name=st.get("name"))
        out[sid] = m
    return out


def mass_file_diagnostics(run: Path) -> dict:
    m = read_mass(run / "res.mass")
    return dict(
        n_rows=int(len(m)),
        t_first=float(m.t.iloc[0]), t_last=float(m.t.iloc[-1]),
        qin_last=float(m.Qin.iloc[-1]), qout_last=float(m.Qout.iloc[-1]),
        v_first=float(m.V.iloc[0]), v_last=float(m.V.iloc[-1]),
        verror_last=float(m.Verror.iloc[-1]),
        qerror_last=float(m.Qerror.iloc[-1]),
        note=("FV1 的 Qin/Qout 列量级等于边界流量（m3/s）而非时段体积；"
              "ACC 的 Qout 恒 0（stats.cpp 硬编码）。两者都不可直接用于 E_mass。"),
    )


def fv1_boundary_approx(run: Path, res: float = 50.0) -> dict:
    """cell-centered Q 的边界近似（仅供量级对照，不作正式 E_mass）。"""
    fs = sorted(run.glob("res-*.Qx"))
    rows = []
    for p in fs:
        qx, _ = read_asc_plain(p)
        qy, _ = read_asc_plain(str(p).replace(".Qx", ".Qy"))
        rows.append(dict(
            qx=qy.shape,
            north_out_m3s=float(-qy[0, :].sum() * res),
            south_out_m3s=float(qy[-1, :].sum() * res),
            west_in_m3s=float(-qx[:, 0].sum() * res),
            east_out_m3s=float(qx[:, -1].sum() * res),
        ))
    return dict(n=len(rows), rows=rows,
                note=("FV1 的 HU/HV 是 cell-centered（ny×nx）；边界面的真实通量"
                      "不是首/末行 cell-centered 值，故这些数只作量级参考。"))


def fv1_vs_acc(run_fv1: Path, run_acc: Path, res: float = 50.0) -> dict:
    """FV1 与 ACC 快照储量/水深差（同快照 index，不同 solver 时间戳会略有差异）。"""
    ff = sorted(run_fv1.glob("res-*.wd"))
    fa = sorted(run_acc.glob("res-*.wd"))
    n = min(len(ff), len(fa))
    rows = []
    for i in (0, n // 4, n // 2, 3 * n // 4, n - 1):
        a, _ = read_asc_plain(ff[i])
        b, _ = read_asc_plain(fa[i])
        d = a - b
        rows.append(dict(snapshot=int(i),
                         fv1_sum_m3=float(a.sum() * res * res),
                         acc_sum_m3=float(b.sum() * res * res),
                         max_abs_diff_m=float(np.max(np.abs(d))),
                         rmse_m=float(np.sqrt(np.mean(d * d)))))
    return dict(n_snapshots=n, rows=rows)
