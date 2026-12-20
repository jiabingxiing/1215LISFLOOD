"""PLAN24-R2：E2 算例统一流水线（暂存门禁 → 运行 → 健康检查 → 正式评分 → 淹没统计 → 账本 → HOO）。

所有候选都走同一套函数、同一观测口径（`scripts/12_evaluate.py::evaluate_run`、
P24-R1 冻结的 HOO 观测算子），差异只允许来自 `factor_file`。
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from . import common as C

ROOT = C.ROOT
EVENT = "E2"
EVENT_START_H = 48.0            # 模拟起点 2026-07-01 00:00，事件起点 +48 h（P24-R1 BASE_H）
INUNDATION_THRESH_M = (0.1, 0.3, 0.5)   # 预注册的描述性淹没阈值（m）；非观测验证
DX2 = C.RESOLUTION_M ** 2


# ---------------------------------------------------------------- 运行 + 评分
def run_case(run_id: str, factor_file: str | None, replacement: Path | None, binary: Path,
             gpu: int | None = None, meta: dict | None = None, do_run: bool = True) -> dict:
    """暂存（单因素哈希门禁）→ 在实时空闲 GPU 上串行运行 → run_manifest.json。已存在则拒绝。"""
    run_dir = C.RUNS / run_id
    st = C.stage_single_factor(run_dir, factor_file, replacement)
    C.write_json(run_dir / "staging_manifest.json", dict(run_id=run_id, **st, meta=meta or {}))
    if not do_run:
        return dict(run_dir=str(run_dir.relative_to(ROOT)), staged_only=True, staging=st)
    g = C.pick_idle_gpu() if gpu is None else gpu
    man = C.run_solver(run_dir, binary, gpu=g, log="run.log", argv_tail=["-v", "run.par"])
    man.update(run_id=run_id, meta=meta or {})
    C.write_json(run_dir / "run_manifest.json", man)
    return dict(run_dir=str(run_dir.relative_to(ROOT)), staging=st, run=man)


def evaluate(run_dir: Path) -> dict:
    """项目正式评分函数（仅 ASCII 读取换等价快速实现；等价性由测试保证）→ eval.json。"""
    run_dir = Path(run_dir)
    off = C.load_official_evaluate()
    res = off.evaluate_run(run_dir, EVENT)
    C.write_json(run_dir / "eval.json", res)
    return res


def official_script_raw(run_dir: Path) -> dict:
    """原样运行 `scripts/12_evaluate.py`（未改动的慢速读取），保留原始输出与哈希，并与快速评估比对。"""
    run_dir = Path(run_dir)
    out = run_dir / "eval_official.json"
    cmd = [str(ROOT / ".venv/bin/python"), str(ROOT / "scripts/12_evaluate.py"),
           str(run_dir), "--event", EVENT, "--out", str(out)]
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    (run_dir / "eval_official.stdout.txt").write_text(p.stdout)
    stdout_sha = hashlib.sha256(p.stdout.encode()).hexdigest()
    rec = dict(command=cmd, returncode=p.returncode, stdout_sha256=stdout_sha,
               stdout_file=str((run_dir / "eval_official.stdout.txt").relative_to(ROOT)),
               eval_official_sha256=(C.sha256(out) if out.exists() else None),
               equals_fast_eval=exact_json_equal(out, run_dir / "eval.json"), stderr_tail=p.stderr[-400:], created_utc=C.now_utc())
    C.write_json(run_dir / "eval_official.meta.json", rec)
    return rec


def official_script_cached(run_dir: Path) -> dict:
    """已有原样脚本输出且文件哈希未变则复用记录，否则重新运行原样脚本。"""
    run_dir = Path(run_dir)
    mf, out = run_dir / "eval_official.meta.json", run_dir / "eval_official.json"
    if mf.exists() and out.exists():
        rec = json.loads(mf.read_text())
        if rec.get("eval_official_sha256") == C.sha256(out):
            rec["cached"] = True
            rec["equals_fast_eval"] = exact_json_equal(out, run_dir / "eval.json")
            return rec
    return official_script_raw(run_dir)


def exact_json_equal(a: Path, b: Path) -> bool | None:
    """两份评分 JSON 逐字段比较；忽略含浮点求和次序差异的序列字段不做近似——必须完全相等。"""
    if not (Path(a).exists() and Path(b).exists()):
        return None
    x, y = json.loads(Path(a).read_text()), json.loads(Path(b).read_text())
    return x == y


# ---------------------------------------------------------------- 全快照扫描 + 淹没统计
def _scan_chunk(args):
    run_dir, idx, thr = args
    out = []
    first = [None] * len(thr)
    dur = [None] * len(thr)
    mx = None
    for i in idx:
        wd, _ = C.read_asc_fast(Path(run_dir) / f"res-{i:04d}.wd")
        qx, _ = C.read_asc_fast(Path(run_dir) / f"res-{i:04d}.Qx")
        qy, _ = C.read_asc_fast(Path(run_dir) / f"res-{i:04d}.Qy")
        out.append((i, int(np.isnan(wd).sum()), int(np.isinf(wd).sum()), int((wd < -1e-9).sum()),
                    float(wd.min()), float(wd.max()), float(wd.sum()),
                    float(qy[0, :].sum()), float(qy[-1, :].sum()),
                    float(qx[:, 0].sum()), float(qx[:, -1].sum())))
        w = np.where(np.isfinite(wd), wd, 0.0)
        mx = w.astype(np.float32) if mx is None else np.maximum(mx, w)
        for k, t in enumerate(thr):
            wet = w > t
            if first[k] is None:
                first[k] = np.where(wet, i, -1).astype(np.int32)
                dur[k] = wet.astype(np.int32)
            else:
                first[k] = np.where(wet & (first[k] < 0), i, first[k])
                dur[k] += wet
    return out, mx, first, dur


def scan(run_dir: Path, thresholds=INUNDATION_THRESH_M, max_workers: int = 12) -> dict:
    """逐快照 NaN/Inf/负水深、网格水量、边缘面通量和，并累计最大水深/到达时间/持续时间。

    阈值为预注册的描述性统计（无 E2 独立淹没观测，不得称为已验证范围）。
    结果数组存 <run>/derived/inundation.npz（不入库）。
    """
    run_dir = Path(run_dir)
    times = C.snapshot_times(run_dir)
    n = len(times)
    thr = tuple(thresholds)
    chunks = [list(range(a, min(a + 8, n))) for a in range(0, n, 8)]
    rows, mx = [], None
    first = [None] * len(thr)
    dur = [None] * len(thr)
    with ProcessPoolExecutor(max_workers=max_workers) as ex:
        for out, m, f, d in ex.map(_scan_chunk, [(str(run_dir), c, thr) for c in chunks]):
            rows += out
            mx = m if mx is None else np.maximum(mx, m)
            for k in range(len(thr)):
                first[k] = f[k] if first[k] is None else np.where(first[k] < 0, f[k], np.minimum(first[k], f[k]))
                dur[k] = d[k] if dur[k] is None else dur[k] + d[k]
    rows.sort()
    a = np.asarray([r[1:] for r in rows], float)
    times_h = times / 3600.0
    dt_h = float(np.median(np.diff(times_h))) if n > 1 else float("nan")
    (run_dir / "derived").mkdir(exist_ok=True)
    np.savez_compressed(run_dir / "derived" / "inundation.npz", maxh=mx,
                        **{f"first_{t}": first[k] for k, t in enumerate(thr)},
                        **{f"dur_{t}": dur[k] for k, t in enumerate(thr)},
                        times_h=times_h)
    wet_now = {f"h_gt_{t}": (float((mx > t).sum() * DX2 / 1e6), float((mx > t).sum())) for t in thr}
    inun = {}
    for k, t in enumerate(thr):
        f = first[k]
        ext = f >= 0
        if ext.any():
            arr = (times_h[f[ext]] - EVENT_START_H)          # 事件相对小时（可为负=事件前已湿）
            d = dur[k][ext] * dt_h
            inun[f"h_gt_{t}"] = dict(n_cells=int(ext.sum()), area_km2=round(float(ext.sum() * DX2 / 1e6), 3),
                                     arrival_event_h_median=round(float(np.median(arr)), 2),
                                     arrival_event_h_p10=round(float(np.percentile(arr, 10)), 2),
                                     arrival_event_h_p90=round(float(np.percentile(arr, 90)), 2),
                                     n_wet_before_event=int((arr < 0).sum()),
                                     duration_h_median=round(float(np.median(d)), 2),
                                     duration_h_max=round(float(d.max()), 2))
        else:
            inun[f"h_gt_{t}"] = dict(n_cells=0, area_km2=0.0)
    return dict(
        n_snapshots=n, n_wd_nan=int(a[:, 0].sum()), n_wd_inf=int(a[:, 1].sum()),
        n_wd_negative=int(a[:, 2].sum()), wd_min=float(a[:, 3].min()), wd_max=float(a[:, 4].max()),
        t_wd_max_h=float(times_h[int(np.argmax(a[:, 4]))]),
        volume_grid_m3=dict(first=float(a[0, 5] * DX2), last=float(a[-1, 5] * DX2),
                            max=float(a[:, 5].max() * DX2), min=float(a[:, 5].min() * DX2),
                            series=(a[:, 5] * DX2).tolist()),
        boundary_unit_flux_m2s=dict(north=a[:, 6].tolist(), south=a[:, 7].tolist(),
                                    west=a[:, 8].tolist(), east=a[:, 9].tolist()),
        times_h=times_h.tolist(),
        inundation=inun, max_extent_by_threshold=wet_now,
        thresholds_m=list(thr), snapshot_interval_h=dt_h,
        note="描述性淹没统计；E2 无独立遥感淹没观测，不得表述为已由范围观测验证")


def max_depth_map(run_dir: Path) -> np.ndarray:
    with np.load(Path(run_dir) / "derived" / "inundation.npz") as z:
        return z["maxh"]


# ---------------------------------------------------------------- 质量账本
def rain_cum_m3(run_dir: Path, t_h: np.ndarray) -> np.ndarray:
    """与正式评分脚本同一口径：时间戳 < t_h 的各小时强度（mm/h）求和 × 全域面积。"""
    run_dir = Path(run_dir)
    lines = (run_dir / "net_rain.rain").read_text().splitlines()
    n_rain = int(lines[1].split()[0])
    rain = np.array([[float(x) for x in l.split()] for l in lines[2:2 + n_rain]])
    _, hdr = C.read_asc_fast(run_dir / "start.wd")
    area = float(hdr["nrows"] * hdr["ncols"] * DX2)
    return np.array([rain[rain[:, 1] < t, 0].sum() * area * 1e-3 for t in t_h])


def ledger(run_dir: Path, scan_res: dict | None = None) -> pd.DataFrame:
    """逐快照外部质量账本（与 scripts/12_evaluate.py 相同的 Qin/Rain/Qout 口径）。"""
    run_dir = Path(run_dir)
    if scan_res is None:
        f = run_dir / "scan.json"
        if not f.exists():
            raise ValueError("需要先 scan() 并写 scan.json")
        scan_res = json.loads(f.read_text())
    times_h = np.asarray(scan_res["times_h"], float)
    times_s = times_h * 3600.0
    b = scan_res["boundary_unit_flux_m2s"]
    res = C.RESOLUTION_M
    north, south = np.asarray(b["north"]) * res, np.asarray(b["south"]) * res
    west, east = np.asarray(b["west"]) * res, np.asarray(b["east"]) * res
    cum = lambda q: -np.concatenate([[0.0], np.cumsum(0.5 * (q[1:] + q[:-1]) * np.diff(times_s))])  # noqa: E731
    sys.path.insert(0, str(ROOT / "src"))
    from lfp.metrics import cumulative_inflow, read_bdy, read_mass
    bdy = read_bdy(run_dir / "model.bdy")
    mass = read_mass(run_dir / "res.mass")
    v0 = float(mass["V"].iloc[0])
    qin = np.array([cumulative_inflow(bdy, t, res) for t in times_s])
    rain = rain_cum_m3(run_dir, times_h)
    v_n, v_s, v_w, v_e = cum(north), cum(south), cum(west), cum(east)
    v_mass = np.interp(times_s, mass["t"].to_numpy(float), mass["V"].to_numpy(float))
    dv = v_mass - v0
    vout = v_n + v_s + v_w + v_e          # 正式脚本口径：各边 -∫q（北/西出流为正）
    resid = dv - (qin + rain - vout)
    df = pd.DataFrame(dict(
        t_h=times_h, t_event_h=times_h - EVENT_START_H, V_mass_m3=v_mass,
        V_grid_m3=np.asarray(scan_res["volume_grid_m3"]["series"], float),
        dV_m3=dv, Qin_cum_m3=qin, Rain_cum_m3=rain, Qout_cum_m3=vout,
        Qout_north_cum_m3=v_n, Qout_south_cum_m3=v_s, Qout_west_cum_m3=v_w, Qout_east_cum_m3=v_e,
        residual_m3=resid, emass_cum=np.abs(resid) / np.maximum(qin + rain, 1e-9)))
    return df


# ---------------------------------------------------------------- 哈希
def sha_files(paths) -> dict:
    return {str(Path(p).relative_to(ROOT)): C.sha256(Path(p)) for p in sorted(Path(x) for x in paths) if Path(p).exists()}


def outputs_digest(run_dir: Path, patterns=("res-*.wd", "res-*.Qx", "res-*.Qy")) -> dict:
    """全部快照文件的 SHA-256 清单与总摘要（逐位比较用）。"""
    run_dir = Path(run_dir)
    files = [p for pat in patterns for p in run_dir.glob(pat)]
    h = {p.name: C.sha256(p) for p in sorted(files)}
    agg = hashlib.sha256("".join(f"{k}:{v}\n" for k, v in sorted(h.items())).encode()).hexdigest()
    return dict(n_files=len(h), aggregate_sha256=agg, files=h)
