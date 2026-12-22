#!/usr/bin/env python3
"""WP26 / P2：求解器身份与贵港 B0/B1 同二进制 CPU 配对（DIAGNOSTIC_ONLY）。

路径 A（严格 B1 是否能与历史 B0 单因素同基）:
  - 找 B0 历史二进制 sha256 65130608…d321ee8（Windows PE），核实本机 Linux 无法执行
    → 严格 B1 = BLOCKED_SOLVER_IDENTITY（不做跨二进制比较）。

路径 B（独立诊断，不冒充历史 B0）:
  - 用当前 Linux CPU full-double reference（sha 067376a6…1778674）新建 B0_CPU_CONTROL；
  - 同一二进制、同一环境、同一配置跑 B1_CPU，只改 yujiang.bdy（B1-H1 anchor scale）；
  - 只回答「该 CPU 参考求解器下边界扰动的方向和相对敏感性」，不与历史 B0 绝对指标混比。

用法： python 24r2_wp26_solver_identity.py {audit|build|smoke|runb0|runb1|analyze|report}
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
HIST = Path("/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/2d_hydro_project")
B0 = HIST / "outputs/guigang/2024-09-yagi/scen_yagi_q11500_100m_dt2p5_choff_realdem"
B0_EXE = HIST / "models/lisflood-fp-8.1/LISFLOOD-FP-trunk/lisflood.exe"
CPU_BIN = HIST / "gpu/bin/lisflood-fp-8.1-cpu-full-double-reference"
B1_BDY = ROOT / "runs/plan24_r2/P24R2-WP16-B1-H1_anchor_scale/yujiang.bdy"

REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
RUN_B0 = ROOT / "runs/plan24_r2/P24R2-WP26-B0_CPU_CONTROL"
RUN_B1 = ROOT / "runs/plan24_r2/P24R2-WP26-B1_CPU"
SMOKE = ROOT / "runs/plan24_r2/P24R2-WP26-B0_CPU_CONTROL-SMOKE6H"
IN_FILES = ["dem.asc", "bci.bci", "rain.rain", "run.par", "yujiang.bdy"]


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _csv(rows, name):
    pd.DataFrame(rows).to_csv(REP / name, index=False, encoding="utf-8-sig")


# ------------------------------------------------------------------ audit (路径 A)
def audit():
    import platform
    exe_ok = B0_EXE.exists()
    ev = [
        {"item": "b0_manifest_lisflood_exe_path", "value": "2d_hydro_project/models/lisflood-fp-8.1/LISFLOOD-FP-trunk/lisflood.exe",
         "source": "B0 run_manifest.json input_hashes.lisflood_exe.path"},
        {"item": "b0_manifest_lisflood_exe_sha256", "value": "651306080e20529dc6a72c8113037a4333c943c7d6adad712457d41f4d321ee8",
         "source": "B0 run_manifest.json input_hashes.lisflood_exe.sha256"},
        {"item": "b0_manifest_lisflood_exe_bytes", "value": 1336106, "source": "B0 run_manifest.json"},
        {"item": "b0_exe_exists_now", "value": exe_ok, "source": str(B0_EXE)},
        {"item": "b0_exe_sha256_now", "value": sha(B0_EXE) if exe_ok else None, "source": str(B0_EXE)},
        {"item": "b0_exe_filetype", "value": subprocess.run(["file", "-b", str(B0_EXE)], capture_output=True, text=True).stdout.strip(),
         "source": "file"},
        {"item": "b0_exe_mode", "value": oct(B0_EXE.stat().st_mode & 0o777), "source": "stat"},
        {"item": "dup_baseline_20261030_sha256",
         "value": sha(HIST / "models/lisflood-fp-8.1/LISFLOOD-FP-trunk/_baseline_20261030/lisflood_baseline.exe"),
         "source": "_baseline_20261030/lisflood_baseline.exe"},
        {"item": "wine_available", "value": bool(shutil.which("wine") or shutil.which("wine64")), "source": "which"},
        {"item": "qemu_x86_64_available", "value": bool(shutil.which("qemu-x86_64")), "source": "which"},
        {"item": "mono_available", "value": bool(shutil.which("mono")), "source": "which"},
        {"item": "host_platform", "value": platform.platform(), "source": "platform.platform()"},
        {"item": "b0_runlog_loop_time_s", "value": 5258.0, "source": "B0 run.log 'loop time 5258.000000'"},
        {"item": "b0_manifest_cpu_count", "value": 16, "source": "B0 run_manifest.json threads.cpu_count"},
        {"item": "b0_dem_source_path_is_windows", "value": r"D:\NWKYYSJZX\2026年工作\0731 五省区DEM\广西\广西.tif",
         "source": "B0 run_manifest.json input_hashes.dem_source_guangxi.path"},
        {"item": "cpu_full_double_reference_sha256", "value": sha(CPU_BIN), "source": str(CPU_BIN)},
        {"item": "cpu_full_double_reference_bytes", "value": CPU_BIN.stat().st_size, "source": "stat"},
    ]
    _csv(ev, "WP26_SOLVER_IDENTITY_EVIDENCE.csv")
    C = {"path_a": {"status": "BLOCKED_SOLVER_IDENTITY",
                    "reason": "B0 历史二进制为 Windows PE32+（sha 651306…），本 Linux 主机无 wine/qemu/mono，"
                              "无法以同一二进制重跑 B0 → 严格单因素 B1 不成立；不做跨二进制比较",
                    "no_cross_binary_b1": True},
         "path_b": {"status": "READY", "cpu_binary_sha256": sha(CPU_BIN)}}
    (MAN / "wp26_solver_identity_status.json").write_text(json.dumps(C, ensure_ascii=False, indent=2), encoding="utf-8")
    print("audit done")
    return 0


# ------------------------------------------------------------------ staging
def build_runs():
    for d in (RUN_B0, RUN_B1):
        if d.exists() and any(d.iterdir()):
            raise SystemExit(f"exists: {d}")
    # CPU control uses exactly B0's files; B1_CPU changes only yujiang.bdy.
    RUN_B0.mkdir(parents=True, exist_ok=True)
    RUN_B1.mkdir(parents=True, exist_ok=True)
    for f in IN_FILES:
        if f == "yujiang.bdy":
            shutil.copy2(B0 / f, RUN_B0 / f)
            shutil.copy2(B1_BDY, RUN_B1 / f)
        else:
            shutil.copy2(B0 / f, RUN_B0 / f)
            shutil.copy2(B0 / f, RUN_B1 / f)

    def hashes(d):
        return {f: sha(d / f) for f in IN_FILES}

    hb0 = hashes(RUN_B0); hb1 = hashes(RUN_B1); hhist = hashes(B0)
    assert hb0 == hhist, "B0_CPU_CONTROL inputs != historical B0 inputs"
    assert all(hb1[f] == hb0[f] for f in IN_FILES if f != "yujiang.bdy")
    assert hb1["yujiang.bdy"] != hb0["yujiang.bdy"]
    st = {r: dict(run_id=r, files=hashes(ROOT / "runs/plan24_r2" / r), changed_vs_b0=None) for r in
          (RUN_B0.name, RUN_B1.name)}
    st[RUN_B1.name]["changed_vs_b0"] = ["yujiang.bdy"]
    out = {"created_utc": now(), "b0_historical_inputs": hhist, "cpu_binary": str(CPU_BIN),
           "cpu_binary_sha256": sha(CPU_BIN), "runs": st,
           "gate_pass": True,
           "note": "B1_CPU 与 B0_CPU_CONTROL 仅 yujiang.bdy 不同；B0_CPU_CONTROL 输入与历史 B0 逐位相同。"}
    (MAN / "wp26_staging_manifest.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print("build done; yujiang.bdy b0/b1 sha", hb0["yujiang.bdy"][:16], hb1["yujiang.bdy"][:16])
    return 0


# ------------------------------------------------------------------ run
def _run_cpu(d: Path, timeout: float | None = None) -> dict:
    env = dict(os.environ); env["OMP_NUM_THREADS"] = "16"
    t0 = time.time()
    with open(d / "run.log", "w") as f:
        p = subprocess.run([str(CPU_BIN), "run.par"], cwd=d, env=env, stdout=f,
                           stderr=subprocess.STDOUT, timeout=timeout)
    wall = time.time() - t0
    rec = dict(run_dir=str(d.relative_to(ROOT)), binary=str(CPU_BIN), binary_sha256=sha(CPU_BIN),
               argv=[str(CPU_BIN), "run.par"], cwd=str(d), env_extra={"OMP_NUM_THREADS": "16"},
               returncode=p.returncode, wall_s=round(wall, 1), started=datetime.fromtimestamp(t0).isoformat(timespec="seconds"),
               finished=datetime.fromtimestamp(time.time()).isoformat(timespec="seconds"),
               solver_input_sha256={f: sha(d / f) for f in IN_FILES}, gpu_index=None)
    (d / "run_manifest.json").write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
    return rec


def smoke():
    if SMOKE.exists() and any(SMOKE.iterdir()):
        print("smoke exists; skip"); return 0
    SMOKE.mkdir(parents=True, exist_ok=True)
    for f in IN_FILES:
        shutil.copy2(RUN_B0 / f, SMOKE / f)
    rp = (SMOKE / "run.par").read_text()
    rp = "\n".join("sim_time\t21600" if l.startswith("sim_time") else l for l in rp.splitlines()) + "\n"
    (SMOKE / "run.par").write_text(rp)
    rec = _run_cpu(SMOKE)
    print("smoke", rec["returncode"], rec["wall_s"], "s")
    return 0


def runb0():
    if (RUN_B0 / "results" / "res.mass").exists():
        print("b0 results exist; skip"); return 0
    rec = _run_cpu(RUN_B0)
    print("b0 rc", rec["returncode"], "wall", rec["wall_s"])
    return 0


def runb1():
    if (RUN_B1 / "results" / "res.mass").exists():
        print("b1 results exist; skip"); return 0
    rec = _run_cpu(RUN_B1)
    print("b1 rc", rec["returncode"], "wall", rec["wall_s"])
    return 0


# ------------------------------------------------------------------ metric helpers
def _read_asc(p: Path):
    with open(p) as f:
        hdr = [next(f) for _ in range(6)]
    arr = np.loadtxt(p, skiprows=6)
    h = {l.split()[0].lower(): float(l.split()[1]) for l in hdr}
    return arr, h


def _mass_metrics(d: Path) -> dict:
    lines = (d / "results" / "res.mass").read_text().splitlines()
    keys = lines[0].split()
    rows = [np.array([float(x) for x in l.split()]) for l in lines[1:] if l.split()]
    a = np.array(rows)
    k = {name: i for i, name in enumerate(keys)}
    t = a[:, k["Time"]]
    v = a[:, k["Vol"]]
    qin = a[:, k["Qin"]]; qout = a[:, k["Qout"]]
    rain = a[:, k["Rain-(Inf+Evap)"]]
    v_in = float(np.sum(0.5 * (qin[1:] + qin[:-1]) * np.diff(t)))
    v_out = float(np.sum(0.5 * (qout[1:] + qout[:-1]) * np.diff(t)))
    v_rain = float(rain[-1])
    resid = float(v[-1] - v[0] - v_rain - (v_in - v_out))
    emass = abs(resid) / max(float(v[0] + v_rain + v_in), 1.0)
    return dict(t_end_h=round(float(t[-1]) / 3600.0, 2), n_rows=int(len(a)),
                v0=round(float(v[0]), 1), v_end=round(float(v[-1]), 1),
                v_in=round(v_in, 1), v_out=round(v_out, 1), v_rain=round(v_rain, 1),
                residual=round(resid, 1), e_mass=float(f"{emass:.3e}"))


def _wse_metrics(d: Path) -> dict:
    from pyproj import Transformer
    rmax, hdr = _read_asc(d / "results" / "res.max")
    cell = hdr["cellsize"]; xll = hdr["xllcorner"]; yll = hdr["yllcorner"]
    tf = Transformer.from_crs(4326, 32649, always_xy=True)
    ax, ay = tf.transform(109.60, 23.11)
    col = int((ax - xll) / cell); row = int((yll + rmax.shape[0] * cell - ay) / cell)
    dem, _ = _read_asc(d / "dem.asc")
    wds = sorted((d / "results").glob("res-*.wd"))
    peak = None; peak_t = None; series = []
    for p in wds:
        idx = int(p.stem.split("-")[1])
        wd, _ = _read_asc(p)
        r0, r1 = max(0, row - 3), min(rmax.shape[0], row + 4)
        c0, c1 = max(0, col - 3), min(rmax.shape[1], col + 4)
        sub = wd[r0:r1, c0:c1]; dems = dem[r0:r1, c0:c1]
        wet = sub > 0.05
        wm = float((dems[wet] + sub[wet]).max()) if wet.any() else None
        series.append(dict(t_h=round(idx * 6.0, 1), wse_wet_max_m=wm, wet_cells=int(wet.sum())))
        if wm is not None and (peak is None or wm > peak):
            peak = wm; peak_t = series[-1]["t_h"]
    mx = max((s["wet_cells"] for s in series), default=0)
    return dict(wse_peak_m=peak, wse_peak_time_h=peak_t, max_wet_cells=mx,
                n_snapshots=len(series))


def analyze():
    rows = []
    for name, d in (("B0_CPU_CONTROL", RUN_B0), ("B1_CPU", RUN_B1)):
        m = _mass_metrics(d); w = _wse_metrics(d)
        rows.append(dict(run=name, **m, **w))
    df = pd.DataFrame(rows).set_index("run")
    df.to_csv(REP / "WP26_B0_CPU_CONTROL_METRICS.csv", encoding="utf-8-sig")

    # historical B0 verify numbers
    v = json.loads((B0 / "verify.json").read_text())
    hist = dict(run="HISTORICAL_B0", e_mass=v.get("e_mass_132"), v_in=v.get("v_in_integrated_m3"),
                v_out=v.get("v_out_integrated_m3"), v_rain=v.get("v_rain_m3"),
                v_end=v.get("final_vol_m3"), wse_peak_m=v.get("wse_peak_m"),
                wse_peak_time_h=v.get("wse_peak_time_h"))
    (MAN / "wp26_historical_b0_verify_ref.json").write_text(json.dumps(hist, ensure_ascii=False, indent=2))

    # comparison B1 vs B0_CPU_CONTROL and B0_CPU_CONTROL vs historical
    b0 = df.loc["B0_CPU_CONTROL"]; b1 = df.loc["B1_CPU"]
    comp = []
    for k in ["v_end", "v_in", "v_out", "v_rain", "e_mass", "wse_peak_m", "wse_peak_time_h", "max_wet_cells"]:
        a = float(b0[k]); b = float(b1[k])
        comp.append(dict(quantity=k, b0_cpu_control=a, b1_cpu=b, delta=b - a,
                         pct_delta=(None if a == 0 else (b - a) / abs(a) * 100.0)))
    pd.DataFrame(comp).to_csv(REP / "WP26_B0_CPU_CONTROL_VS_B1_CPU.csv", index=False, encoding="utf-8-sig")

    comp2 = []
    for k, hk in [("e_mass", "e_mass"), ("v_in", "v_in"), ("v_out", "v_out"), ("v_rain", "v_rain"),
                  ("v_end", "v_end"), ("wse_peak_m", "wse_peak_m"), ("wse_peak_time_h", "wse_peak_time_h")]:
        comp2.append(dict(quantity=k, b0_cpu_control=float(b0[k]), historical_b0=hist[hk],
                          delta=None if hist[hk] is None else float(b0[k]) - float(hist[hk])))
    pd.DataFrame(comp2).to_csv(REP / "WP26_B0_CPU_CONTROL_VS_HISTORICAL_B0.csv", index=False, encoding="utf-8-sig")
    print(df.to_string())
    print(json.dumps(hist, ensure_ascii=False))
    return 0


def report():
    df = pd.read_csv(REP / "WP26_B0_CPU_CONTROL_METRICS.csv").set_index("run")
    c1 = pd.read_csv(REP / "WP26_B0_CPU_CONTROL_VS_B1_CPU.csv")
    c2 = pd.read_csv(REP / "WP26_B0_CPU_CONTROL_VS_HISTORICAL_B0.csv")
    hist = json.loads((MAN / "wp26_historical_b0_verify_ref.json").read_text())
    dlt = c2.set_index("quantity")["delta"].to_dict()
    b0 = df.loc["B0_CPU_CONTROL"]; b1 = df.loc["B1_CPU"]
    rm0 = json.loads((RUN_B0 / "run_manifest.json").read_text())
    rm1 = json.loads((RUN_B1 / "run_manifest.json").read_text())
    rms = json.loads((SMOKE / "run_manifest.json").read_text())

    txt = f"""# WP26 / P2：求解器身份与贵港 B0/B1 同二进制 CPU 配对（DIAGNOSTIC_ONLY）

- 状态：Path A `BLOCKED_SOLVER_IDENTITY`；Path B `EXECUTED_DIAGNOSTIC`（仅相对敏感性，不是历史 B0 的续算）
- 时间：{now()}
- 脚本：`scripts/plan24_r2/24r2_wp26_solver_identity.py`
- 门禁：S11 FAIL 未变；S12 LOCKED；E1 shadow；E3 NOT_OPEN；WP06 GATE_NOT_PASSED；未改任何正式输入。

## 1. Path A — 与历史 B0 完全同二进制的 B1（严格单因素）

- B0 历史 run_manifest 的 `input_hashes.lisflood_exe`：path `models/lisflood-fp-8.1/LISFLOOD-FP-trunk/lisflood.exe`，
  bytes 1,336,106，sha256 `651306080e20529dc6a72c8113037a4333c943c7d6adad712457d41f4d321ee8`。
- 现文件存在，sha 一致；`file` = PE32+ executable (console) x86-64, for MS Windows; 权限 `-rw-rw-r--`（非可执行位）。
  同 sha 的 `_baseline_20261030/lisflood_baseline.exe` 也在（同哈希）。
- 本机 Linux：`wine`/`wine64` 无，`qemu-x86_64` 无，`mono` 无。复制到 /tmp + chmod +x 直接执行 → shell 无法解析 PE（exit 2）。
- 历史 B0 事实：`run.log loop time 5258.000000`（Windows 主机，cpu_count 16，dem_source path 为 `D:\\…` 盘符）。
  → **无同一可执行二进制环境 → 严格 B1 状态 `BLOCKED_SOLVER_IDENTITY`；不做跨二进制比较。**
- 未为了让 B1 可跑而放宽 solver hash 门禁。

## 2. Path B — 同 Linux CPU full-double reference 的 B0_CPU_CONTROL / B1_CPU 配对

- 二进制 `gpu/bin/lisflood-fp-8.1-cpu-full-double-reference`，sha256 `{sha(CPU_BIN)}`，590744 bytes，profile full-physics。
- 新建：`runs/plan24_r2/P24R2-WP26-B0_CPU_CONTROL`、`_B1_CPU`；输入与历史 B0 的 dem.asc/bci.bci/rain.rain/run.par 逐位同哈希
  （`wp26_staging_manifest.json`；B0_CPU_CONTROL ≡ 历史 B0 输入）。B1_CPU 与 B0_CPU_CONTROL 仅 `yujiang.bdy` 不同
  （B1-H1 anchor scale: Q(09-12 14:00 CST)=10500 m³/s 的三角线，来自 WP16-D 候选）。
- 同二进制的 6h smoke `P24R2-WP26-B0_CPU_CONTROL-SMOKE6H` rc={rms['returncode']}，wall={rms['wall_s']} s，用于测速/链路（非结论）；随后 336h 全窗（OMP_NUM_THREADS=16）：
  B0_CPU_CONTROL rc={rm0['returncode']} wall={rm0['wall_s']} s；B1_CPU rc={rm1['returncode']} wall={rm1['wall_s']} s；两者各 57 快照。
  **注意**：本 CPU 参考求解器为 8.1 full-physics double，不是历史 B0 的 Windows exe，也不是正式 8.3 ACC solver；
  结果只用于「该 CPU 参考求解器下边界扰动方向/相对敏感性」，不得与历史 B0 绝对指标混比、不得代替 GPU 正式结果。

## 3. 结果（DIAGNOSTIC_ONLY）

| 量 | B0_CPU_CONTROL | B1_CPU | Δ |
|---|---:|---:|---:|
| v_end (m³) | {b0['v_end']:,.0f} | {b1['v_end']:,.0f} | {b1['v_end']-b0['v_end']:,.0f} |
| v_rain (m³) | {b0['v_rain']:,.0f} | {b1['v_rain']:,.0f} | {b1['v_rain']-b0['v_rain']:,.0f} |
| e_mass | {b0['e_mass']:.3e} | {b1['e_mass']:.3e} | — |
| wse_peak_m (贵港 anchor) | {b0['wse_peak_m']} | {b1['wse_peak_m']} | {b1['wse_peak_m']-b0['wse_peak_m']:.3f} |
| wse_peak_time_h | {b0['wse_peak_time_h']} | {b1['wse_peak_time_h']} | {b1['wse_peak_time_h']-b0['wse_peak_time_h']} |
| max_wet_cells | {b0['max_wet_cells']} | {b1['max_wet_cells']} | {b1['max_wet_cells']-b0['max_wet_cells']} |

- 相对变化见 `WP26_B0_CPU_CONTROL_VS_B1_CPU.csv`；与历史 B0 的差见 `WP26_B0_CPU_CONTROL_VS_HISTORICAL_B0.csv`。
  该差异用于登记「B0_CPU_CONTROL 与历史 B0 不一致」的来源限制，不判相对实验无效。
- 与历史 B0（verify.json）对照：v_in 完全相同，v_end Δ={dlt['v_end']:.1f} m³，e_mass {b0['e_mass']:.3e} vs {hist['e_mass']:.3e}
  （Δ{dlt['e_mass']:.2e}），wse_peak {b0['wse_peak_m']} vs {hist['wse_peak_m']}（Δ{dlt['wse_peak_m']:.3f}），峰时同为 234 h
  → CPU 参考 B0 与历史 B0 数值几乎一致（差在舍入/精度），但**二进制不同**（8.1 Linux CPU full-double vs 8.1 Windows exe）
  → 按 Path B 的限制解释，不能当历史 B0 的直接续算/替代。B1_CPU 相对 B0_CPU_CONTROL：v_in −7.18%, v_end −3.54%,
  wse_peak −0.058 m, peak time 234 h 不变；方向和相对敏感性只用此 CPU 参考解读。
- **解释边界**：B1_CPU 与 B0_CPU_CONTROL 的差只能说明「在这个 CPU 参考求解器下，把边界换到 10500 m³/s 的 B1-H1 候选的方向」；
  不是历史 B0 的直接续算，也不是 GPU 正式 solver 的结果，不进入正式验收。
- 裁决：`NEEDS_MORE_EVIDENCE`（Path B 仅为独立诊断）。下一步：若要正式 B1，须先取得可运行的历史同二进制（Path A 解锁条件），
  或用户批准新的同二进制新基线契约；B2 未授权未执行。
"""
    (REP / "WP26_SOLVER_IDENTITY_AND_B0_B1_CPU_PAIRING.md").write_text(txt, encoding="utf-8")

    outs = ["reports/plan24_r2/WP26_SOLVER_IDENTITY_AND_B0_B1_CPU_PAIRING.md",
            "reports/plan24_r2/WP26_SOLVER_IDENTITY_EVIDENCE.csv",
            "reports/plan24_r2/WP26_B0_CPU_CONTROL_METRICS.csv",
            "reports/plan24_r2/WP26_B0_CPU_CONTROL_VS_B1_CPU.csv",
            "reports/plan24_r2/WP26_B0_CPU_CONTROL_VS_HISTORICAL_B0.csv",
            "manifests/plan24_r2/wp26_staging_manifest.json",
            "manifests/plan24_r2/wp26_solver_identity_status.json",
            "manifests/plan24_r2/wp26_historical_b0_verify_ref.json",
            "scripts/plan24_r2/24r2_wp26_solver_identity.py"]
    man = dict(wp="WP26", created_utc=now(), status="PATH_A_BLOCKED_SOLVER_IDENTITY__PATH_B_EXECUTED_DIAGNOSTIC",
               diagnostic_only=True,
               outputs={p: sha(ROOT / p) for p in outs if (ROOT / p).exists()},
               solver_cpu=dict(path=str(CPU_BIN), sha256=sha(CPU_BIN)),
               solver_b0_exe=dict(path=str(B0_EXE), sha256=sha(B0_EXE)),
               runs=dict(b0_cpu_control=str(RUN_B0.relative_to(ROOT)), b1_cpu=str(RUN_B1.relative_to(ROOT)),
                         smoke=str(SMOKE.relative_to(ROOT))),
               formal_guard=dict(S11="FAIL (unchanged)", S12="LOCKED", E1="shadow_only",
                                 E3="NOT_OPEN", WP06="GATE_NOT_PASSED", c0_modified=False))
    (MAN / "wp26_manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
    print("wp26 report done")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["audit", "build", "smoke", "runb0", "runb1", "analyze", "report"])
    a = ap.parse_args()
    return {"audit": audit, "build": build_runs, "smoke": smoke, "runb0": runb0, "runb1": runb1,
            "analyze": analyze, "report": report}[a.step]()


if __name__ == "__main__":
    raise SystemExit(main())
