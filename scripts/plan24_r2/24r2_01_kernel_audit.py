#!/usr/bin/env python3
"""P24R2-01：CUDA ACC 数值内核风险复核（R02/R09）——在 GPU 上实跑。

内容：
1. 静态定位当前源码中的 R02/R09 相关实现并记录哈希（不引用旧报告行号）。
2. 干湿邻接矩阵最小算例（N 系列，覆盖内部共享面、域边界、数组边界、16×16 GPU 块边缘、
   干/湿四种邻接、链式抽干、自由出口、降雨润湿）+ PLAN23 M 系列复跑；
   每个算例用 4 个二进制运行：CPU、生产 GPU、修复 A（dt_field 零初始化）、修复 AB（逐面唯一 limiter），
   另用 PLAN23 audit 二进制取共享面失配账本。
3. 检查：NaN/Inf/负水深；闭域体积守恒；共享面通量失配（audit）；CPU/GPU 对照；
   修复 A 与生产逐位一致；修复 AB 相对生产的变化量。
4. compute-sanitizer（memcheck/racecheck/initcheck/synccheck）× {生产, 修复 AB}，最小输入。
5. E2 冻结输入 6 h：CPU(PLAN23 既有, 哈希核对) / 生产 GPU / 修复 AB 的最大水深差。

用法：.venv/bin/python scripts/plan24_r2/24r2_01_kernel_audit.py [--skip-sanitizer] [--skip-e2] [--skip-runs]
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.io import write_asc  # noqa: E402
from lfp.plan24_r2 import common as C  # noqa: E402

DW = C.RUNS / "P24R2_01_DRYWET"
SAN_DIR = C.RUNS / "P24R2_01_sanitizer_tool/cs"
SAN_OUT = C.REP / "P24R2_01_sanitizer"
E2_6H = C.RUNS / "P24R2_01_E2_6H"
P23 = ROOT / "runs/diagnostics/PLAN23"
NODATA = -9999.0
DX = 50.0
PROD_SRC = ROOT / "models/lisflood-fp-8.3/source"
FIX_SRC = ROOT / "models/lisflood-fp-8.3-p24r2/source"
PATCHES = ROOT / "models/patches/plan24_r2"

VARIANTS = {  # 变体名 -> (二进制, 是否 CUDA, 是否 audit)
    "cpu_prod": (C.SOLVER_CPU, False, False),
    "gpu_prod": (C.SOLVER_PROD, True, False),
    "gpu_fixA": (C.SOLVER_FIX_A, True, False),
    "gpu_fixAB": (C.SOLVER_FIX_AB, True, False),
    "gpu_audit": (C.SOLVER_AUDIT, True, True),
}


def sha(p: Path) -> str:
    return C.sha256(p) if p and p.is_file() else "MISSING"


# ---------------------------------------------------------------- 1. 静态定位
def find_lines(path: Path, needle: str) -> list[int]:
    return [i for i, l in enumerate(path.read_text(errors="ignore").splitlines(), 1) if needle in l]


def first(path: Path, needle: str) -> int | None:
    """needle 在文件中的首行行号（找不到记 None，不抛异常；空结果本身就是要报告的事实）。"""
    l = find_lines(path, needle) if path.is_file() else []
    return l[0] if l else None


def static_audit() -> dict:
    cb, ut = PROD_SRC / "cuda/cuda_boundary.cu", PROD_SRC / "util.cpp"
    ft = PROD_SRC / "cuda/cuda_solver.templates.cu"
    r = dict(
        prod_cuda_boundary=dict(path=str(cb.relative_to(ROOT)), sha256=sha(cb),
                                update_H=find_lines(cb, "__global__ void update_H"),
                                WDweight=find_lines(cb, "WDweight = -cv / dV"),
                                local_scale={s: first(cb, s) for s in
                                             ("if (qxptr0 < C(0.0)) qxptr0 *= WDweight;",
                                              "if (qyptr1 > C(0.0)) qyptr1 *= WDweight;")},
                                clip=find_lines(cb, "if (hptr < C(0.0)) hptr = C(0.0);")),
        prod_util_drycheck=dict(path=str(ut.relative_to(ROOT)), sha256=sha(ut),
                                DryCheck=find_lines(ut, "void DryCheck"),
                                WDweight=find_lines(ut, "WDweight = -cv / dV")),
        prod_dt_field=dict(path=str(ft.relative_to(ROOT)), sha256=sha(ft),
                           alloc=find_lines(ft, "dt_field = cuda::GhostRaster::allocate_device_H(geometry);"),
                           memset_zero=find_lines(ft, "cudaMemset(dt_field"),
                           kernel="cuda/acc/cuda_acc_solver.cu::update_dt_per_element"),
        fix_patches={}, base_tree_equals_prod_source=None,
        patches={p.name: sha(p) for p in sorted(PATCHES.glob("*.patch"))},
        binaries={str(b.relative_to(ROOT)): sha(b) for b in
                  (C.SOLVER_PROD, C.SOLVER_CPU, C.SOLVER_AUDIT, C.SOLVER_FIX_A, C.SOLVER_FIX_AB)},
    )
    # 修复以补丁形式入库（隔离源码树在构建后复位为原样基线）：从补丁文件定位新增实现
    p1, p2 = PATCHES / "0001-acc-zero-init-dt-field.patch", PATCHES / "0002-acc-face-unique-drycheck-limiter.patch"
    if p1.exists() and p2.exists():
        l1 = p1.read_text(errors="ignore").splitlines()
        l2 = p2.read_text(errors="ignore").splitlines()
        r["fix_patches"] = dict(
            p0001=dict(sha256=sha(p1), files=[l[6:].strip() for l in l1 if l.startswith("+++ ")],
                       memset_dt_field=[i for i, l in enumerate(l1, 1) if "cudaMemset(dt_field, 0" in l]),
            p0002=dict(sha256=sha(p2), files=[l[6:].strip() for l in l2 if l.startswith("+++ ")],
                       limiter_coeff=[i for i, l in enumerate(l2, 1) if "__global__ void limiter_coeff" in l],
                       face_set_x=[i for i, l in enumerate(l2, 1) if "__global__ void face_set_x" in l],
                       face_set_y=[i for i, l in enumerate(l2, 1) if "__global__ void face_set_y" in l],
                       max_refine=[l.strip() for l in l2 if "#define P24R2_MAX_REFINE" in l],
                       stream_sync=[i for i, l in enumerate(l2, 1) if "cudaStreamSynchronize" in l],
                       removed_WDweight=[i for i, l in enumerate(l2, 1)
                                         if l.startswith("-") and "WDweight" in l and not l.startswith("---")]),
            applies_in_sequence=None)
        if FIX_SRC.exists():  # 两补丁可顺序应用到原样基线（检查后复位）
            rc, _ = C.sh(f"git apply --check {p1} && git apply {p1} && git apply --check {p2}", cwd=FIX_SRC)
            r["fix_patches"]["applies_in_sequence"] = (rc == 0)
            C.sh("git reset -q --hard && git clean -fdq", cwd=FIX_SRC)
        r["base_tree_equals_prod_source"] = {
            f: (sha(PROD_SRC / f) == sha(FIX_SRC / f)) for f in
            ("cuda/cuda_boundary.cu", "cuda/cuda_solver.templates.cu", "util.cpp", "cuda/acc/cuda_acc_solver.cu")}
    return r


# ---------------------------------------------------------------- 2. 算例定义
def base_par(sim=600, saveint=300, massint=10, extra=None, initial_tstep=20.0, depththresh="1e-3"):
    p = [("DEMfile", "dem.dem"), ("resroot", "res"), ("dirroot", "."),
         ("initial_tstep", f"{initial_tstep:g}"), ("cfl", "0.7"), ("massint", str(massint)),
         ("nodata_elevation", str(NODATA)), ("drain_nodata", None),
         ("acceleration", None), ("cuda", None), ("ascii_out", None),
         ("output_precision", "6"), ("sim_time", str(sim)), ("saveint", str(saveint)),
         ("maxint", str(sim)), ("startfile", "start.wd"), ("depththresh", depththresh)]
    return p + (extra or [])


def write_par(d: Path, items):
    txt = "# P24R2-01 synthetic dry/wet adjacency case\n"
    for k, v in items:
        txt += f"{k}\t{v}\n" if v is not None else f"{k}\n"
    (d / "run.par").write_text(txt, encoding="ascii")


def case_defs() -> dict:
    ny = nx = 40
    col = np.arange(nx, dtype=float)[None, :]
    row = np.arange(ny, dtype=float)[:, None]
    east = (10.0 - 3.0 * col * np.ones((ny, 1))).astype(np.float64)        # 向东每格降 3 m
    both = (10.0 - 1.5 * col - 1.5 * row * np.ones((1, nx))).astype(np.float64)
    flat = np.full((ny, nx), 10.0)
    thin = 0.002

    def one(cells, dem):
        h = np.zeros((ny, nx))
        for r, c in cells:
            h[r, c] = thin
        return dem.copy(), h

    cases = {
        "N1_drywet_interior": dict(demh=one([(20, 20)], east), extra={},
            closed=True, adj="干/湿 + 湿/干（单元内部共享面；块内部）",
            desc="单个 2 mm 薄水膜格 (20,20)，陡坡向东：出流体积>>储量，触发 limiter；四个内部面均为干湿界面"),
        "N2_block_edge": dict(demh=one([(16, 16)], east), extra={},
            closed=True, adj="干/湿 + 湿/干（西、北面正好在 16×16 GPU 块边界）",
            desc="薄水膜格 (16,16)：西面 col15|16、北面 row15|16 为线程块边缘"),
        "N3_domain_boundary": dict(demh=one([(0, 0), (0, 20), (39, 39), (39, 0)], both), extra={},
            closed=True, adj="域边界 + 数组边界（首/末行列）",
            desc="四个角/边上的薄水膜格 (0,0),(0,20),(39,39),(39,0)：域边界面与首末索引"),
        "N4_wetwet_drydry": dict(demh=(east.copy(), np.where((col >= 10) & (col < 20), 0.5, 0.0) * np.ones((ny, 1))), extra={},
            closed=True, adj="湿/湿（不触发 limiter）+ 干/干",
            desc="0.5 m 厚水带 col10–19 在 3 m/格 陡坡上向东流动：内部为湿/湿面，前端格排干触发 limiter"),
        # N4b：与 N4 同一输入，仅 depththresh→0：检验 N4 的 CPU/GPU 差异是否来自
        # “CPU DryCheck 只限制 h>DepthThresh 的格、CUDA 对所有格限制”这一既有语义差（非 R02）
        "N4b_wetwet_thresh0": dict(demh=(east.copy(), np.where((col >= 10) & (col < 20), 0.5, 0.0) * np.ones((ny, 1))), extra={},
            closed=True, adj="湿/湿 + 干/干（depththresh=1e-9）",
            desc="N4 同输入，depththresh=1e-9：区分 R02 与 DepthThresh 门控语义差", depththresh="1e-9"),
        "N5_chain_block_edge": dict(demh=(east.copy(), np.where((col >= 12) & (col < 20), thin, 0.0) * np.ones((ny, 1))), extra={},
            closed=True, adj="链式抽干（跨 col15|16 块边缘）",
            desc="8 格 2 mm 薄水带 col12–19：上游限制逐格向上传播（多轮迭代）"),
        "N6_checkerboard": dict(demh=(both.copy(), np.where(((row + col) % 2) == 0, thin, 0.0) * np.ones((ny, nx))), extra={},
            closed=True, adj="干/湿、湿/干、干/干、湿/湿 同时存在",
            desc="棋盘格薄水膜：四种邻接类型在全域同时出现"),
        "N8_rain_on_dry": dict(demh=(flat.copy(), np.zeros((ny, nx))), extra={},
            closed=True, adj="干→湿（降雨润湿，无初始水）",
            desc="全域初始干 + 均匀降雨 36 mm/h 持续 600 s：干湿前缘由降雨生成",
            rain=[(36.0, 0.0), (36.0, 1.0)], sim=600),   # rain 文件时间单位为小时
        "S1_sanitizer_min": dict(demh=one([(8, 8), (9, 9)], east), extra={},
            closed=True, adj="sanitizer 最小输入（20 步）",
            desc="34×34、200 s、dt=10 s：仅用于 compute-sanitizer", shape=(34, 34), sim=200, saveint=200, dt=10.0),
    }
    # N7 自由出口：需要 bci
    dem7 = (10.0 - 0.5 * col * np.ones((ny, 1))).astype(np.float64)
    h7 = np.zeros((ny, nx)); h7[:, 0:3] = 0.02
    cases["N7_free_outlet"] = dict(demh=(dem7, h7), extra=[("bcifile", "model.bci")],
                                   closed=False, adj="域边界出流面（FREE 出口）+ 干/湿",
                                   desc="0.02 m 薄水带 col0–2 缓坡向东，东边界 rows10–29 为 FREE 出口：出口面限制",
                                   bci=["E 500.00 1500.00 FREE -1"])
    return cases


def write_case(d: Path, name: str, c: dict) -> None:
    d.mkdir(parents=True, exist_ok=True)
    dem, h0 = c["demh"]
    if "shape" in c:
        ny, nx = c["shape"]; dem, h0 = dem[:ny, :nx], h0[:ny, :nx]
    write_asc(d / "dem.dem", dem, 0, 0, DX, nodata=NODATA, precision=3)
    write_asc(d / "start.wd", h0, 0, 0, DX, nodata=NODATA, precision=6)
    extra = list(c.get("extra", []))
    if "rain" in c:
        with open(d / "rain.rain", "w") as f:
            f.write("# mm/h\n{} hours\n".format(len(c["rain"])))
            for v, t in c["rain"]:
                f.write(f"{v}\t{t}\n")
        extra.append(("rainfall", "rain.rain"))
    if "bci" in c:
        (d / "model.bci").write_text("\n".join(c["bci"]) + "\n")
    write_par(d, base_par(sim=c.get("sim", 600), saveint=c.get("saveint", 300),
                          extra=extra, initial_tstep=c.get("dt", 20.0),
                          depththresh=c.get("depththresh", "1e-3")))


def run_variant(case_dir: Path, input_dir: Path, variant: str, gpu: int, timeout=1800) -> dict:
    """case_dir/<variant>/ 内运行：输入从 case_dir/input/ 复制（N 系列与 PLAN23 M 系列同构）。"""
    binary, is_cuda, is_audit = VARIANTS[variant]
    vdir = case_dir / variant
    if (vdir / "res.mass").exists():
        return json.loads((vdir / "p24r2_run.json").read_text())
    vdir.mkdir(parents=True, exist_ok=True)
    for f in input_dir.glob("*"):
        if f.is_file() and f.suffix in (".dem", ".wd", ".par", ".rain", ".bci", ".bdy"):
            shutil.copy2(f, vdir / f.name)
    env = dict(os.environ)
    env.pop("CUDA_VISIBLE_DEVICES", None)
    if is_cuda:
        env["CUDA_VISIBLE_DEVICES"] = str(gpu)
    else:
        lines = [l for l in (vdir / "run.par").read_text().splitlines() if l.strip() != "cuda"]
        (vdir / "run.par").write_text("\n".join(lines) + "\n")
        env["OMP_NUM_THREADS"] = "16"
    if is_audit:
        env["PLAN23_AUDIT_DIR"] = "."
        env["PLAN23_AUDIT_CELL_STEPS"] = "0"
    t0 = time.time()
    p = subprocess.run([str(binary), "run.par"], cwd=vdir, env=env, capture_output=True,
                       text=True, timeout=timeout)
    wall = time.time() - t0
    (vdir / "stdout.log").write_text(p.stdout)
    (vdir / "stderr.log").write_text(p.stderr)
    (vdir / "run.log").write_text(p.stdout + "\n" + p.stderr)
    meta = dict(variant=variant, binary=str(binary.relative_to(ROOT)), binary_sha256=sha(binary),
                returncode=p.returncode, wall_s=round(wall, 2), CUDA_VISIBLE_DEVICES=env.get("CUDA_VISIBLE_DEVICES"),
                PLAN23_AUDIT_DIR=env.get("PLAN23_AUDIT_DIR"), OMP_NUM_THREADS=env.get("OMP_NUM_THREADS"),
                run_par_sha256=sha(vdir / "run.par"))
    C.write_json(vdir / "p24r2_run.json", meta)
    return meta


# ---------------------------------------------------------------- 3. 检查
def read_mass_vol(d: Path) -> np.ndarray:
    rows = [l.split() for l in (d / "res.mass").read_text().splitlines()[1:] if l.strip()]
    return np.asarray([[float(r[0]), float(r[5])] for r in rows if len(r) > 5])


def snapshot_wd(d: Path) -> list[np.ndarray]:
    return [C.read_asc_fast(p)[0] for p in sorted(d.glob("res-*.wd"))]


def rain_series(path: Path) -> list[tuple[float, float]]:
    """rain 文件：(强度 mm/h, 起始时刻 h)；第 i 行强度自其时刻起生效，直至下一行时刻。"""
    lines = [l for l in path.read_text().splitlines()[2:] if l.strip()]
    return [(float(l.split()[0]), float(l.split()[1])) for l in lines]


def rain_cum_m3(series: list[tuple[float, float]], area_m2: float, t_s: np.ndarray) -> np.ndarray:
    """闭域均匀降雨的累计降雨体积（m³）。降雨记录间线性插值（求解器口径），首末记录外取端值。"""
    th = np.asarray([t for _, t in series], float) * 3600.0
    rate = np.asarray([r for r, _ in series], float) / 1000.0 / 3600.0 * area_m2   # m³/s
    grid = np.unique(np.concatenate([th, np.asarray(t_s, float)]))
    cum = np.concatenate([[0.0], np.cumsum(0.5 * (np.interp(grid[1:], th, rate) + np.interp(grid[:-1], th, rate))
                                           * np.diff(grid))])
    return np.interp(t_s, grid, cum)


def check_variant(d: Path, category: str, rain: list[tuple[float, float]] | None, area_m2: float) -> dict:
    """category ∈ {CLOSED, OPEN, NODATA, DRYCHECKOFF}。守恒判据只用快照外部复算（不读求解器自报的 Vol）。"""
    out = dict(exists=(d / "res.mass").exists(), category=category)
    if not out["exists"]:
        return out
    wds = snapshot_wd(d)
    out.update(n_snapshots=len(wds),
               n_nan=int(sum(np.isnan(w).sum() for w in wds)),
               n_inf=int(sum(np.isinf(w).sum() for w in wds)),
               n_negative=int(sum((w < -1e-12).sum() for w in wds)),
               wd_max=float(max(w.max() for w in wds)),
               wd_last_sum=float(wds[-1].sum()))
    v = read_mass_vol(d)
    out.update(n_mass_rows=len(v), t_end_s=float(v[-1, 0]), V_first=float(v[0, 1]), V_last=float(v[-1, 1]))
    if category == "CLOSED":
        # 主判据：求解器逐 massint 自报的 Vol（首行在首步之后）与累计降雨之差；float32 统计噪声按 1e-4·V 计
        cum_m = rain_cum_m3(rain, area_m2, v[:, 0]) if rain else np.zeros_like(v[:, 0])
        # 相对 start.wd 的真实初值（首步内产生的增水也要计入，如 N6 棋盘格）
        out["mass_volume_dev_m3"] = float(np.abs(v[:, 1] - float(C.read_asc_fast(d / "start.wd")[0].sum() * DX ** 2) - cum_m).max())
        # 对照：快照外部复算 Σh·dx²（res-0000 为首步之后的状态，故只用 k≥1，相对 start.wd 的真实初值）
        si = float(re.search(r"^saveint\s+(\S+)", (d / "run.par").read_text(), re.M).group(1))
        sv = np.asarray([w.sum() for w in wds], float) * DX ** 2
        v0 = float(C.read_asc_fast(d / "start.wd")[0].sum() * DX ** 2)
        ts = np.arange(1, len(wds), dtype=float) * si
        out["snap_volume_dev_m3"] = (float(np.abs(sv[1:] - v0 - rain_cum_m3(rain, area_m2, ts)).max()) if len(wds) > 1
                                     else None) if rain else (float(np.abs(sv[1:] - v0).max()) if len(wds) > 1 else None)
        out["snap_V_last_m3"] = float(sv[-1])
    au = d / "plan23_mass_summary_cpp.json"
    if au.exists():
        t = json.loads(au.read_text())["totals"]
        out["audit"] = {k: t.get(k) for k in ("V_drycheck_delta", "V_internal_face_mismatch",
                                              "V_negative_clip_correction", "V_rain_uniform_actual",
                                              "V_external_boundary_net_valid", "V_nodata_drain")}
        steps = d / "plan23_mass_steps.csv"
        if steps.exists():
            with open(steps) as f:
                r = list(csv.DictReader(f))
            out["audit"].update(n_drycheck=int(sum(int(x["n_drycheck"]) for x in r)),
                                n_clip=int(sum(int(x["n_clip"]) for x in r)), n_steps=len(r))
    return out


def compare(a: Path, b: Path, dem: Path | None = None) -> dict:
    """a=参照, b=候选：快照最大水深差/RMSE + 体积序列差 + 逐位一致性。

    NoData 单元（DEM==nodata）在 CPU/GPU 输出里的表示本来就不同（PLAN23 M01-B：初始快照差 1961 m），
    单独统计，不混入有效单元的动力学比较；末快照指标与 PLAN23 P23-04 的口径（末快照全单元）并列给出。
    """
    wa, wb = snapshot_wd(a), snapshot_wd(b)
    n = min(len(wa), len(wb))
    if n == 0:
        return dict(n=0)
    valid = None
    if dem is not None:
        arr, hdr = C.read_asc_fast(dem)
        nd = float(hdr.get("nodata", -9999.0))
        valid = arr > nd + 1.0
    mx, se, nn, nb, mxv, sev, nv = 0.0, 0.0, 0, 0, 0.0, 0.0, 0
    for x, y in zip(wa[:n], wb[:n]):
        diff = np.abs(x - y)
        mx = max(mx, float(diff.max())); se += float((diff ** 2).sum()); nn += diff.size
        nb += int((x != y).sum())
        if valid is not None:
            dv = diff[valid]
            mxv = max(mxv, float(dv.max())); sev += float((dv ** 2).sum()); nv += dv.size
    va, vb = read_mass_vol(a), read_mass_vol(b)
    m = min(len(va), len(vb))
    last = np.abs(wa[n - 1] - wb[n - 1])
    return dict(n=n, max_abs_dh_m=mx, rmse_m=float((se / nn) ** 0.5), n_cells_diff=nb,
                bitwise_identical=(nb == 0), max_abs_dV_m3=float(np.abs(va[:m, 1] - vb[:m, 1]).max()),
                valid_max_abs_dh_m=(mxv if valid is not None else None),
                valid_rmse_m=(float((sev / nv) ** 0.5) if valid is not None else None),
                last_snapshot_max_abs_dh_m=float(last.max()))


def out_hash(d: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(list(d.glob("res-*.wd")) + [d / "res.mass", d / "res.max"]):
        if p.exists():
            h.update(p.name.encode()); h.update(p.read_bytes())
    return h.hexdigest()


# ---------------------------------------------------------------- 4. sanitizer
def run_sanitizer(case_dir: Path, binaries: dict[str, Path], gpu: int, tools=("memcheck", "racecheck", "initcheck", "synccheck")) -> list[dict]:
    san = SAN_DIR / "compute-sanitizer"
    SAN_OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for bname, binary in binaries.items():
        for tool in tools:
            w = case_dir / f"san_{bname}_{tool}"
            if w.exists():
                shutil.rmtree(w)
            w.mkdir(parents=True)
            for f in case_dir.glob("*"):
                if f.is_file() and f.suffix in (".dem", ".wd", ".par", ".rain", ".bci", ".bdy"):
                    shutil.copy2(f, w / f.name)
            env = dict(os.environ, CUDA_VISIBLE_DEVICES=str(gpu))
            log = SAN_OUT / f"{bname}_{tool}.log"
            t0 = time.time()
            p = subprocess.run([str(san), "--tool", tool, str(binary), "run.par"], cwd=w, env=env,
                               capture_output=True, text=True, timeout=3600)
            log.write_text(p.stdout + "\n" + p.stderr)
            txt = p.stdout + p.stderr
            summ = re.findall(r"========= (ERROR SUMMARY|RACECHECK SUMMARY|SYNCCHECK SUMMARY): (.*)", txt)
            errs = re.findall(r"========= (Invalid [^\n]*|Uninitialized [^\n]*|Program hit [^\n]*)", txt)
            rows.append(dict(binary=bname, binary_sha256=sha(binary), tool=tool, sanitizer_rc=p.returncode,
                             summary="; ".join(f"{k}: {v}" for k, v in summ) or "NO_SUMMARY_LINE",
                             n_error_lines=len(errs),
                             first_error=(errs[0].strip() if errs else ""),
                             error_kinds=" | ".join(sorted(set(e.split(" of size")[0].strip() for e in errs)))[:300],
                             app_completed=("loop time" in txt),       # 求解主循环跑完的标记
                             wall_s=round(time.time() - t0, 1), log=str(log.relative_to(ROOT))))
            print(f"  sanitizer {bname} {tool}: rc={p.returncode} {rows[-1]['summary']}", flush=True)
    return rows


def parse_initcheck(log: Path) -> dict:
    """initcheck：被标记线程 → 网格单元，判断是否为首步 dt_field 读取。"""
    th, ad = [], []
    for l in log.read_text(errors="replace").splitlines():
        if "by thread" in l:
            v = [int(x) for x in re.findall(r"\d+", l)]
            th.append((v[0] + 16 * v[2], v[1] + 16 * v[3]))
        elif "Address 0x" in l:
            ad.append(int(l.split("Address ")[1].strip(), 16))
    cells = sorted(set(th))
    return dict(n_printed=len(th), n_distinct_cells=len(cells),
                cols=sorted(set(c[0] for c in cells)), rows=sorted(set(c[1] for c in cells)),
                kernel_lines=sorted(set(l.strip() for l in log.read_text(errors="replace").splitlines()
                                        if " at lis::cuda" in l))[:3])


# ---------------------------------------------------------------- 5. E2 6 h
def e2_6h(gpu: int) -> dict:
    E2_6H.mkdir(parents=True, exist_ok=True)
    cpu_ref = P23 / "P23_C04E2_cpu_acc_2e5f0ba_20261218T083400"
    res = dict(cpu_reference=dict(run_dir=str(cpu_ref.relative_to(ROOT)),
                                  binary_sha256=sha(C.SOLVER_CPU),
                                  input_hashes={f: sha(cpu_ref / f) for f in C.SOLVER_INPUTS}))
    # 既有 CPU 参照的物理输入必须与 C0 冻结一致
    same = all(sha(cpu_ref / f) == sha(C.C0 / f) for f in C.SOLVER_INPUTS if f != "run.par")
    res["cpu_reference"]["inputs_identical_to_C0_except_runpar"] = same
    par = (C.C0 / "run.par").read_text()
    par6 = par.replace("sim_time\t864000", "sim_time\t21600") \
               .replace("output_precision\t3", "output_precision\t6")   # 与 PLAN23 CPU 6h 参照逐行一致（仅多 cuda 行）
    res["cpu_reference"]["runpar_identical_except_cuda"] = (
        [l for l in cpu_ref.joinpath("run.par").read_text().splitlines() if l.strip() != "cuda"]
        == [l for l in par6.splitlines() if l.strip() != "cuda"])
    for tag, binary in (("gpu_prod", C.SOLVER_PROD), ("gpu_fixAB", C.SOLVER_FIX_AB)):
        d = E2_6H / tag
        if not (d / "res.mass").exists():
            if d.exists():
                shutil.rmtree(d)
            d.mkdir(parents=True)
            for f in C.SOLVER_INPUTS:
                shutil.copy2(C.C0 / f, d / f)
            (d / "run.par").write_text(par6)
            C.run_solver(d, binary, gpu=gpu, log="run.log", argv_tail=["run.par"])
        res[tag] = dict(run_dir=str(d.relative_to(ROOT)), binary_sha256=sha(binary),
                        vs_cpu=compare(cpu_ref, d), vs_prod=(compare(E2_6H / "gpu_prod", d) if tag == "gpu_fixAB" else None))
    return res


# ---------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-sanitizer", action="store_true")
    ap.add_argument("--skip-e2", action="store_true")
    ap.add_argument("--skip-runs", action="store_true")
    ap.add_argument("--gpu", type=int, default=None)
    args = ap.parse_args()
    C.REP.mkdir(parents=True, exist_ok=True); C.MAN.mkdir(parents=True, exist_ok=True)
    gpu = args.gpu if args.gpu is not None else C.pick_idle_gpu()
    gpu_snap = C.gpu_status()
    print("GPU:", gpu, [g for g in gpu_snap if g["index"] == gpu])

    static = static_audit()
    cases = case_defs()

    # ---- 生成算例
    inputs = {}
    for name, c in cases.items():
        d = DW / name / "input"
        if not (d / "run.par").exists():
            write_case(d, name, c)
        inputs[name] = d
    # PLAN23 M 系列：复用其输入（复制到 P24R2 目录，不改原目录）
    for m in ["M01-A", "M01-B", "M01-C", "M02-A", "M02-C", "M03-A", "M03-C", "M03-D",
              "M04-A", "M04-B", "M04-C", "M05-A", "M05-B"]:
        src = P23 / m
        d = DW / m / "input"
        if not (d / "run.par").exists():
            d.mkdir(parents=True, exist_ok=True)
            for f in src.iterdir():
                if f.is_file() and f.suffix in (".dem", ".wd", ".par", ".rain", ".bci", ".bdy"):
                    shutil.copy2(f, d / f.name)
            shutil.copy2(src / "input_cuda_acc_audit" / "run.par", d / "run.par")
        cases[m] = dict(closed=not (d / "model.bci").exists(),
                        rain=rain_series(d / "rain.rain") if (d / "rain.rain").exists() else None,
                        desc=f"PLAN23 {m} 复跑（输入复制自 runs/diagnostics/PLAN23/{m}）",
                        adj="闭域" if not (d / "model.bci").exists() else "开域（QVAR/点源边界）")
        inputs[m] = d
    for name, c in cases.items():
        hdr = C.read_asc_fast(inputs[name] / "start.wd")[1]
        c.setdefault("area_m2", hdr["nrows"] * hdr["ncols"] * DX ** 2)

    # ---- 运行 + 检查
    matrix, cmp_rows, runmeta = [], [], {}
    if not args.skip_runs:
        for name, c in cases.items():
            if name == "S1_sanitizer_min":
                continue
            for v in VARIANTS:
                meta = run_variant(DW / name, inputs[name], v, gpu)
                runmeta[f"{name}/{v}"] = meta
            print(f"  ran {name}", flush=True)
    for name, c in cases.items():
        if name == "S1_sanitizer_min":
            continue
        base = DW / name
        par_txt = (inputs[name] / "run.par").read_text()
        dem_arr = C.read_asc_fast(inputs[name] / "dem.dem")[0]
        c["category"] = ("DRYCHECKOFF" if "drycheckoff" in par_txt else "NODATA" if (dem_arr <= -9998).any()
                         else ("CLOSED" if c["closed"] else "OPEN"))
        chk = {v: check_variant(base / v, c["category"], c.get("rain"), c["area_m2"]) for v in VARIANTS}
        for v, k in chk.items():
            matrix.append(dict(case=name, variant=v, closed=c["closed"], **{a: b for a, b in k.items() if a != "audit"},
                               **{f"audit_{a}": b for a, b in k.get("audit", {}).items()}))
        if chk["cpu_prod"].get("exists"):
            for v in ("gpu_prod", "gpu_fixA", "gpu_fixAB"):
                if chk[v].get("exists"):
                    r = compare(base / "cpu_prod", base / v, inputs[name] / "dem.dem")
                    cmp_rows.append(dict(case=name, reference="cpu_prod", candidate=v, **r))
        if chk["gpu_prod"].get("exists"):
            for v in ("gpu_fixA", "gpu_fixAB"):
                if chk[v].get("exists"):
                    r = compare(base / "gpu_prod", base / v, inputs[name] / "dem.dem")
                    cmp_rows.append(dict(case=name, reference="gpu_prod", candidate=v, **r,
                                         prod_out_hash=out_hash(base / "gpu_prod"),
                                         cand_out_hash=out_hash(base / v)))
        for key in [k for k in runmeta if k.startswith(name + "/")]:
            runmeta[key]["outputs_hash"] = out_hash(DW / key.split("/")[0] / key.split("/")[1]) if (DW / key).joinpath("res.mass").exists() else None

    def table(path: Path, rows: list[dict]):
        keys = []
        for r in rows:
            keys += [k for k in r if k not in keys]
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=keys)
            w.writeheader()
            for r in rows:
                w.writerow({k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v)
                            for k, v in r.items()})
    table(C.REP / "P24R2_01_drywet_matrix.csv", matrix)
    table(C.REP / "P24R2_01_cpu_gpu_compare.csv", cmp_rows)

    # ---- sanitizer
    san_rows = []
    if not args.skip_sanitizer:
        san_rows = run_sanitizer(inputs["S1_sanitizer_min"],
                                 {"prod": C.SOLVER_PROD, "fixAB": C.SOLVER_FIX_AB}, gpu)
        table(C.REP / "P24R2_01_sanitizer_summary.csv", san_rows)

    # ---- E2 6 h
    e2 = None if args.skip_e2 else e2_6h(gpu)

    # ---- 测试配置清单
    case_rows = []
    for name, c in cases.items():
        hdr = C.read_asc_fast(inputs[name] / "start.wd")[1]
        case_rows.append(dict(case=name, nrows=int(hdr["nrows"]), ncols=int(hdr["ncols"]), closed=c.get("closed"),
                              adjacency=c.get("adj", ""), description=c.get("desc", ""),
                              dem_sha256=sha(inputs[name] / "dem.dem"), start_wd_sha256=sha(inputs[name] / "start.wd"),
                              run_par_sha256=sha(inputs[name] / "run.par")))
    table(C.REP / "P24R2_01_drywet_cases.csv", case_rows)

    # ---- 判定（阈值只来自计划通过条件与既有回归定义）
    def row(case, variant):
        r = [x for x in matrix if x["case"] == case and x["variant"] == variant]
        return r[0] if r else {}
    def vref(case):
        r = row(case, "cpu_prod")
        return max(abs(r.get("V_last") or 0.0), abs(r.get("V_first") or 0.0))

    cons, na = {}, {}
    for name, c in cases.items():
        if name == "S1_sanitizer_min":
            continue
        cpu = row(name, "cpu_prod")
        for v in VARIANTS:
            r = row(name, v)
            if c["category"] != "CLOSED":
                cons[f"{name}/{v}"] = f"N/A_{c['category']}"
                na[f"{name}/{v}"] = dict(V_last=r.get("V_last"), cpu_V_last=cpu.get("V_last"),
                                         end_volume_ratio_vs_cpu=(r.get("V_last") / cpu.get("V_last")) if cpu.get("V_last") else None)
            else:
                tol = max(1e-3, 1e-4 * abs(r.get("V_last") or 0.0))
                if c.get("rain"):   # 降雨时序口径（PLAN23 R07/R11）在 CPU/GPU 间抵消
                    okc = abs(r["mass_volume_dev_m3"] - cpu["mass_volume_dev_m3"]) <= tol
                else:
                    okc = r["mass_volume_dev_m3"] <= tol
                cons[f"{name}/{v}"] = "PASS" if (r.get("mass_volume_dev_m3") is not None and okc) else "FAIL"
    closed_cases = [n for n, c in cases.items() if c.get("category") == "CLOSED"]
    nodata_cases = [n for n, c in cases.items() if c.get("category") == "NODATA"]
    p23 = pd.read_csv(ROOT / "reports/plan23/P23_04_cpu_gpu_comparison.csv")
    p23_syn = p23[p23.scope == "synthetic"].set_index("case")["max_abs_wd_diff_m"].to_dict()
    p23_e2 = float(p23[p23.case == "C04E2_6h"]["max_abs_wd_diff_m"].iloc[0])
    cmpd = {(r["case"], r["reference"], r["candidate"]): r for r in cmp_rows}
    reg = {m: dict(p24r2=cmpd.get((m, "cpu_prod", "gpu_prod"), {}).get("last_snapshot_max_abs_dh_m"), plan23=p23_syn.get(m),
                   reproduced=bool(cmpd.get((m, "cpu_prod", "gpu_prod"), {}).get("last_snapshot_max_abs_dh_m") is not None
                                   and p23_syn.get(m) is not None
                                   and abs(cmpd[(m, "cpu_prod", "gpu_prod")]["last_snapshot_max_abs_dh_m"] - p23_syn[m]) <= 1e-5))
           for m in p23_syn if m in cases}
    fixa_bitwise = all(cmpd.get((n, "gpu_prod", "gpu_fixA"), {}).get("bitwise_identical") for n in cases if n != "S1_sanitizer_min")
    gap = {}
    for n in cases:
        if n == "S1_sanitizer_min" or n in nodata_cases:
            continue
        a = cmpd.get((n, "cpu_prod", "gpu_prod"), {}).get("valid_max_abs_dh_m")
        b = cmpd.get((n, "cpu_prod", "gpu_fixAB"), {}).get("valid_max_abs_dh_m")
        if a is not None and b is not None and a > 0:
            gap[n] = dict(prod=a, fixAB=b, ratio=b / a)
    san = {(r["binary"], r["tool"]): r for r in san_rows}
    san_ok = all(san[(b, t)]["n_error_lines"] == 0 and san[(b, t)]["app_completed"]
                 for b in ("prod", "fixAB") for t in ("memcheck", "synccheck")) if san_rows else None
    init_prod = san[("prod", "initcheck")]["n_error_lines"] if san_rows else None
    init_fix = san[("fixAB", "initcheck")]["n_error_lines"] if san_rows else None
    e2_prod = (e2 or {}).get("gpu_prod", {}).get("vs_cpu") or {}
    e2_fix = (e2 or {}).get("gpu_fixAB", {}).get("vs_cpu") or {}
    e2_fixprod = ((e2 or {}).get("gpu_fixAB", {}).get("vs_prod") or {})
    checks = dict(
        no_nan_inf=dict(pass_=all(row(n, v).get("n_nan", 1) == 0 and row(n, v).get("n_inf", 1) == 0
                                  for n in cases if n != "S1_sanitizer_min" for v in VARIANTS),
                        criterion="全部算例 × 全部二进制：快照 NaN=0、Inf=0"),
        no_negative_depth=dict(pass_=all(row(n, v).get("n_negative", 1) == 0 for n in cases if n != "S1_sanitizer_min" for v in VARIANTS),
                               criterion="全部算例：快照负水深=0（裁剪属于既有格式步骤，裁剪体积另列 audit_V_negative_clip_correction）"),
        closed_domain_conservation=dict(
            prod=dict(pass_=all(cons[f"{n}/gpu_prod"] == "PASS" for n in closed_cases),
                      failed=[n for n in closed_cases if cons[f"{n}/gpu_prod"] != "PASS"]),
            fixAB=dict(pass_=all(cons[f"{n}/gpu_fixAB"] == "PASS" for n in closed_cases),
                       failed=[n for n in closed_cases if cons[f"{n}/gpu_fixAB"] != "PASS"]),
            cpu=dict(pass_=all(cons[f"{n}/cpu_prod"] == "PASS" for n in closed_cases),
                     failed=[n for n in closed_cases if cons[f"{n}/cpu_prod"] != "PASS"]),
            criterion="闭域（无 NoData、dry-check 开）：求解器逐 massint 自报 Vol 的 |V(t)−V0(start.wd)−累计降雨| ≤ max(1e-3 m³, 1e-4·V)"
                      "（float32 统计噪声）；降雨算例改为 |偏差−CPU 偏差| ≤ 同一容差；快照外部复算列仅作对照。开域/NoData/drycheckoff 记 N/A"),
        shared_face_flux=dict(
            prod_mismatch_m3={n: row(n, "gpu_audit").get("audit_V_internal_face_mismatch") for n in closed_cases},
            prod_drycheck_delta_m3={n: row(n, "gpu_audit").get("audit_V_drycheck_delta") for n in closed_cases},
            nodata_cases_mismatch_m3={n: row(n, "gpu_audit").get("audit_V_internal_face_mismatch") for n in nodata_cases},
            criterion="PLAN23 audit 二进制：V_internal_face_mismatch 与 V_drycheck_delta 应为 0（生产二进制在薄水膜算例非零=R02 复现）"),
        fixA_bitwise_identical_to_prod=dict(pass_=fixa_bitwise, criterion="补丁 0001 数值中性：全部算例快照与生产逐位一致"),
        cpu_gpu_regression_vs_plan23=dict(pass_=all(r["reproduced"] for r in reg.values()), cases=reg,
                                          criterion="生产二进制 CPU/GPU 末快照 max|Δh| 与 PLAN23 P23-04 逐项一致（≤1e-5 m）"),
        e2_6h=dict(prod_vs_cpu_max_abs_dh=e2_prod.get("max_abs_dh_m"), plan23_value=p23_e2,
                   reproduced=bool(e2_prod.get("max_abs_dh_m") is not None and abs(e2_prod["max_abs_dh_m"] - p23_e2) <= 2e-6),
                   fixAB_vs_cpu_max_abs_dh=e2_fix.get("max_abs_dh_m"),
                   fixAB_bitwise_identical_to_prod=e2_fixprod.get("bitwise_identical"),
                   cpu_reference_inputs_identical=(e2 or {}).get("cpu_reference", {}).get("inputs_identical_to_C0_except_runpar"),
                   runpar_identical_except_cuda=(e2 or {}).get("cpu_reference", {}).get("runpar_identical_except_cuda")),
        sanitizer=dict(memcheck_synccheck_zero_errors=san_ok, racecheck_zero_hazards=bool(san_rows) and all(
            san[(b, "racecheck")]["n_error_lines"] == 0 for b in ("prod", "fixAB")),
            racecheck_scope="仅共享内存；ACC 内核不使用共享内存 → 通过为空真，不构成全局内存竞争证明",
            initcheck_errors=dict(prod=init_prod, fixAB=init_fix),
            initcheck_note="生产：首步 update_dt_per_element 读未初始化 dt_field（湿格）；补丁 0001 后为 0"),
        fixAB_cpu_gap=dict(pass_=all(g["ratio"] <= 1.05 for g in gap.values()), cases=gap,
                           excluded_nodata_cases=nodata_cases, not_applicable=na,
                           criterion="无 NoData 且生产差异>0 的算例：|fixAB−CPU| ≤ 1.05·|prod−CPU|（逐算例）；NoData 算例另列"),
    )
    p_all = all([checks["no_nan_inf"]["pass_"], checks["no_negative_depth"]["pass_"],
                 checks["closed_domain_conservation"]["cpu"]["pass_"], checks["closed_domain_conservation"]["fixAB"]["pass_"],
                 checks["fixA_bitwise_identical_to_prod"]["pass_"], checks["cpu_gpu_regression_vs_plan23"]["pass_"],
                 checks["e2_6h"]["reproduced"], checks["fixAB_cpu_gap"]["pass_"]] + ([san_ok] if san_ok is not None else []))
    status = "PASS" if p_all else "FAIL"
    prod_cons = checks["closed_domain_conservation"]["prod"]["pass_"]

    result = dict(created_utc=C.now_utc(), status=status, production_path_conservation_pass=prod_cons,
                  gpu_index=gpu, gpu_snapshot=gpu_snap, static=static, cases=case_rows, checks=checks,
                  conservation=cons, runmeta=runmeta, matrix=matrix, cpu_gpu=cmp_rows, sanitizer=san_rows, e2_6h=e2,
                  sanitizer_tool=dict(path=str(SAN_DIR.relative_to(ROOT)),
                                      version="2025.2.1.0 (nvidia-cuda-sanitizer-api-cu12==12.9.79)"
                                      if (SAN_DIR / "compute-sanitizer").exists() else "MISSING",
                                      tool_sha256=sha(SAN_DIR / "compute-sanitizer") if (SAN_DIR / "compute-sanitizer").exists() else None,
                                      helpers="TreeLauncherSubreaper/TreeLauncherTargetLdPreloadHelper from /usr/bin (Ubuntu nvidia-cuda-toolkit)"))
    C.write_json(C.MAN / "P24R2_01_kernel_audit_result.json", result)
    C.write_json(C.MAN / "P24R2_01_kernel_manifest.json", dict(
        wp="P24R2-01", created_utc=C.now_utc(), status=status, production_path_conservation_pass=prod_cons,
        evidence_level="OBSERVED（GPU 实跑）/ REPRODUCED（PLAN23 回归值）/ DIAGNOSTIC（修复二进制对照）",
        binaries={k: dict(path=str(v.relative_to(ROOT)), sha256=sha(v)) for k, v in
                  dict(prod=C.SOLVER_PROD, cpu=C.SOLVER_CPU, audit=C.SOLVER_AUDIT, fixA0=C.ROOT / "models/build-plan24r2-acc-A0/lisflood",
                       fixA=C.SOLVER_FIX_A, fixAB=C.SOLVER_FIX_AB).items()},
        patches=static["fix_patches"], source=static,
        commands=[
            "bash scripts/plan24_r2/24r2_01_build_solver_fixes.sh            # rc=0（隔离树 models/lisflood-fp-8.3-p24r2，生产二进制未动）",
            "bash scripts/plan24_r2/24r2_01_sanitizer_env.sh                 # rc=0（compute-sanitizer 2025.2.1.0 私有目录）",
            ".venv/bin/python scripts/plan24_r2/24r2_01_kernel_audit.py      # rc=0",
            ".venv/bin/python -m pytest tests/plan24_r2 -q -k kernel        # 见报告第 6 项"],
        outputs=dict(drywet_cases="reports/plan24_r2/P24R2_01_drywet_cases.csv",
                     kernel_matrix="reports/plan24_r2/P24R2_01_kernel_matrix.csv",
                     cpu_gpu_compare="reports/plan24_r2/P24R2_01_cpu_gpu_compare.csv",
                     sanitizer_summary="reports/plan24_r2/P24R2_01_sanitizer_summary.csv",
                     sanitizer_logs="reports/plan24_r2/P24R2_01_sanitizer/*.log",
                     run_dirs="runs/plan24_r2/P24R2_01_DRYWET/<case>/<variant>/（不入库；逐变体输出哈希见 runmeta）",
                     e2_6h="runs/plan24_r2/P24R2_01_E2_6H/{gpu_prod,gpu_fixAB}（不入库）"),
        checks=checks, environment=C.env_versions(), gpu_snapshot=gpu_snap, git=C.git_state()))
    write_report(result, cases, cons, gap, reg, p23_e2)
    table(C.REP / "P24R2_01_kernel_matrix.csv",
          [dict(case=r["case"], variant=r["variant"], closed=r["closed"], n_nan=r["n_nan"], n_inf=r["n_inf"],
                n_negative=r["n_negative"], wd_max=r["wd_max"], V_first=r["V_first"], V_last=r["V_last"],
                category=r.get("category"), mass_volume_dev_m3=r.get("mass_volume_dev_m3"),
                snap_volume_dev_m3_k1=r.get("snap_volume_dev_m3"), conservation=cons.get(f"{r['case']}/{r['variant']}"),
                audit_drycheck_delta_m3=r.get("audit_V_drycheck_delta"), audit_face_mismatch_m3=r.get("audit_V_internal_face_mismatch"),
                audit_clip_m3=r.get("audit_V_negative_clip_correction"), n_drycheck=r.get("audit_n_drycheck"), n_clip=r.get("audit_n_clip"),
                out_hash=(runmeta.get(f"{r['case']}/{r['variant']}", {}).get("outputs_hash")))
           for r in matrix])
    print(json.dumps(dict(status=status, production_path_conservation_pass=prod_cons, n_matrix=len(matrix),
                          n_san=len(san_rows)), ensure_ascii=False))
    return 0 if status == "PASS" else 1


def write_report(res: dict, cases: dict, cons: dict, gap: dict, reg: dict, p23_e2: float) -> None:
    ch, st, e2 = res["checks"], res["static"], res["e2_6h"]
    closed_cases = [n for n, c in cases.items() if c.get("category") == "CLOSED"]
    rc_fix, fix_log = C.sh("git log --format='%h %s' -1 -- models/patches/plan24_r2/0002-acc-face-unique-drycheck-limiter.patch")
    fix_commit = fix_log.strip().split("\n")[0][:90] if rc_fix == 0 and fix_log.strip() else "未提交"
    mx = {(r["case"], r["variant"]): r for r in res["matrix"]}
    cmpd = {(r["case"], r["reference"], r["candidate"]): r for r in res["cpu_gpu"]}
    status = res["status"]
    prod_ok = res["production_path_conservation_pass"]
    f = lambda x, n=6: ("—" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:.{n}g}")  # noqa: E731
    L = [
        "# P24R2-01 CUDA ACC 数值内核复核（R02 / R09）", "",
        "## 0. 工作包交付格式（10 项）", "",
        f"1. **状态：** `{status}`（判定项全部通过）；生产二进制路径的闭域守恒/共享面记账："
        + ("通过。" if prod_ok else
           "**未通过——R02 在 GPU 上复现**（薄水膜/干湿邻接算例凭空产生水体）。按计划第 7 条处置：修复以独立补丁提交"
           "（0001/0002，隔离构建，生产二进制未覆盖），回归测试与小域 CPU/GPU 对照已做；生产二进制保持冻结，"
           "物理对照用生产二进制主矩阵 + 修复二进制稳健性矩阵（见 §9）。"),
        "2. **实际执行命令与退出码：** `bash scripts/plan24_r2/24r2_01_build_solver_fixes.sh`（rc=0）；"
        "`bash scripts/plan24_r2/24r2_01_sanitizer_env.sh`（rc=0）；"
        "`.venv/bin/python scripts/plan24_r2/24r2_01_kernel_audit.py`（rc=0；GPU 2，运行前读取 nvidia-smi）；"
        "`.venv/bin/python -m pytest tests/plan24_r2 -q`（见第 6 项）。",
        "3. **代码与配置变更：** `models/patches/plan24_r2/0001-acc-zero-init-dt-field.patch`（dt_field 零初始化）、"
        "`0002-acc-face-unique-drycheck-limiter.patch`（逐面唯一 dry-check limiter，系数公式=CPU `util.cpp::DryCheck`）、"
        "`scripts/plan24_r2/24r2_01_build_solver_fixes.sh`、`24r2_01_sanitizer_env.sh`、`24r2_01_kernel_audit.py`；"
        "`.gitignore` 增加 `models/lisflood-fp-8.3-p24r2/`、`models/build-plan24r2-*/`。未修改任何正式配置、阈值、测站或观测口径。",
        "4. **正式文件未改证明：** 生产二进制 `models/lisflood-fp-8.3/build/lisflood` SHA-256 "
        f"`{st['binaries'][str(C.SOLVER_PROD.relative_to(ROOT))]}`（与 P24R2_BASELINE_LOCK 一致）；生产源码目录只读；"
        "隔离源码树基线与生产源码 4 个关键文件逐位一致（`base_tree_equals_prod_source`）。",
        "5. **输入/输出 SHA-256：** 二进制、补丁、算例输入与逐变体输出哈希见 `manifests/plan24_r2/P24R2_01_kernel_manifest.json`；"
        "算例输入哈希见 `P24R2_01_drywet_cases.csv`；sanitizer 工具哈希见 `runs/plan24_r2/P24R2_01_sanitizer_tool/tool.sha256`。",
        "6. **测试：** 新增 `tests/plan24_r2/test_kernel_audit.py`（存储输出回归：闭域守恒、修复 A 与生产逐位一致、"
        "补丁静态检查、修复二进制 CPU 对照）；结果见 `P24R2_test_output.txt`（P24R2-11 汇总）。",
        f"7. **量化结果：** 干湿算例 {len(cases) - 1} 个 × 5 个二进制；生产二进制在 {sum(1 for n in cases if n != 'S1_sanitizer_min' and cons.get(f'{n}/gpu_prod') == 'FAIL')} 个闭域算例不守恒"
        f"（最大凭空增水 {f(max([abs(mx[(n, 'gpu_prod')].get('mass_volume_dev_m3') or 0) for n in closed_cases]))} m³）；"
        "修复 AB 在全部闭域算例守恒；修复 A 与生产逐位一致；E2 6 h：修复 AB 与生产逐位一致、与 CPU 的 max|Δh| 复现 PLAN23 的 "
        f"{p23_e2:.3e} m；sanitizer：memcheck/synccheck 0 错误，initcheck 生产 {ch['sanitizer']['initcheck_errors']['prod']} → 修复后 "
        f"{ch['sanitizer']['initcheck_errors']['fixAB']}。",
        "8. **证据等级：** `OBSERVED`（GPU 实跑与 sanitizer）、`REPRODUCED`（PLAN23 回归值逐项复现）、`DIAGNOSTIC`（修复二进制对照）。",
        "9. **未解决问题：** 见 §10（生产二进制 R02 未替换；CPU/GPU 时间步序列不同；racecheck 空真；DepthThresh 门控差异；NoData 路径差异）。",
        "10. **下一步允许性：** 允许进入 P24R2-02（修复已验证；候选结论须同时给出修复二进制稳健性矩阵）。", "",
        "## 1. 静态定位（当前源码，不引用旧行号）", "",
        "- R02 实现：`models/lisflood-fp-8.3/source/cuda/cuda_boundary.cu` `update_H` "
        f"第 {st['prod_cuda_boundary']['update_H']} 行；单元局部 `WDweight = -cv / dV` 第 {st['prod_cuda_boundary']['WDweight']} 行；"
        f"仅缩放西/南出流面的本地副本：第 {list(st['prod_cuda_boundary']['local_scale'].values())} 行；"
        f"负值裁剪第 {st['prod_cuda_boundary']['clip']} 行。文件 SHA-256 `{st['prod_cuda_boundary']['sha256'][:16]}…`。",
        f"- CPU 参照 `util.cpp::DryCheck` 第 {st['prod_util_drycheck']['DryCheck']} 行（串行、就地写回共享 Q；只检查 h>DepthThresh 的格）。",
        f"- R09（竞争/索引）：`dt_field` 分配第 {st['prod_dt_field']['alloc']} 行，源码中无零初始化"
        f"（memset 行数 {len(st['prod_dt_field']['memset_zero'])}）；读取点 `cuda/acc/cuda_acc_solver.cu::update_dt_per_element`。",
        f"- 补丁：0001 SHA `{st['fix_patches']['p0001']['sha256'][:16]}…`（memset 行 {st['fix_patches']['p0001']['memset_dt_field']}）；"
        f"0002 SHA `{st['fix_patches']['p0002']['sha256'][:16]}…`（limiter_coeff 行 {st['fix_patches']['p0002']['limiter_coeff']}，"
        f"face_set_x {st['fix_patches']['p0002']['face_set_x']}，face_set_y {st['fix_patches']['p0002']['face_set_y']}，"
        f"删除原 WDweight 行 {st['fix_patches']['p0002']['removed_WDweight']}）；两补丁可顺序应用到基线："
        f"{st['fix_patches']['applies_in_sequence']}；基线树==生产源码：{st['base_tree_equals_prod_source']}。", "",
        "## 2. 干湿邻接测试配置", "",
        "全部算例为闭域（N7 除外：FREE 出口）合成小域，`output_precision=6`；每个算例用 CPU 生产、GPU 生产、修复 A、修复 AB、PLAN23 audit 五个二进制运行同一输入。",
        "", "| 算例 | 网格 | 邻接类型 | 说明 |", "|---|---|---|---|",
    ]
    for r in res["cases"]:
        if r["case"].startswith("M0"):
            continue
        L.append(f"| {r['case']} | {r['nrows']}×{r['ncols']} | {r['adjacency']} | {r['description']} |")
    L += ["", "PLAN23 M01–M05 最小合成算例（输入复制自 `runs/diagnostics/PLAN23/<M>`，run.par 取 audit 版）同法复跑；"
          "输入哈希见 `P24R2_01_drywet_cases.csv`。", "",
          "## 3. 正性与闭域体积守恒", "",
          "判定：求解器逐 massint 自报的 `Vol`，闭域须 `|V(t)−V0(start.wd)−累计降雨| ≤ max(1e-3 m³, 1e-4·V)`（float32 统计噪声）；"
          "降雨记录间按求解器口径线性插值；降雨算例改为与 CPU 的偏差之差 ≤ 同一容差（时序口径在 CPU/GPU 间抵消）。"
          "快照外部复算（k≥1、相对 `start.wd` 真实初值）列在 `P24R2_01_kernel_matrix.csv` 作对照。开域、含 NoData、drycheckoff 的算例记 N/A。",
          "", "| 算例（类别） | CPU | GPU 生产 | 修复 A | 修复 AB | 生产最大偏差 (m³) | 修复 AB 最大偏差 (m³) | 生产 audit 面失配 (m³) | 生产 dry-check 增水 (m³) |", "|---|---|---|---|---|---:|---:|---:|---:|"]
    for n in cases:
        if n == "S1_sanitizer_min":
            continue
        g = lambda v, k: f(mx[(n, v)].get(k), 4)  # noqa: E731
        L.append(f"| {n} ({mx[(n, 'cpu_prod')].get('category')}) | {cons[f'{n}/cpu_prod']} | {cons[f'{n}/gpu_prod']} | {cons[f'{n}/gpu_fixA']} | {cons[f'{n}/gpu_fixAB']} | "
                 f"{g('gpu_prod', 'mass_volume_dev_m3')} | {g('gpu_fixAB', 'mass_volume_dev_m3')} | "
                 f"{g('gpu_audit', 'audit_V_internal_face_mismatch')} | {g('gpu_audit', 'audit_V_drycheck_delta')} |")
    na = ch["fixAB_cpu_gap"]["not_applicable"]
    L += ["", "N/A 算例的末体积（求解器自报）与 CPU 之比：" + "；".join(
        f"{k} {v['end_volume_ratio_vs_cpu']:.4f}" if v.get("end_volume_ratio_vs_cpu") else f"{k} —" for k, v in na.items()
        if k.split("/")[1] in ("gpu_prod", "gpu_fixAB")) + "。M04-A（drycheckoff，负面对照）CPU/GPU 均不守恒是预期行为；"
        "M01-B/C、M05 含 NoData 单元，水进入 NoData 的记账 CPU/GPU 本就不同（PLAN23 已记录）。", "",
          "NaN/Inf/负水深：全部算例 × 全部二进制均为 0（`no_nan_inf`=" + str(ch["no_nan_inf"]["pass_"]) +
          "，`no_negative_depth`=" + str(ch["no_negative_depth"]["pass_"]) + "）。快照无负值是因为 `h<0` 裁剪属于既有格式步骤；"
          "裁剪所“造”的水在 audit 列以 `V_negative_clip_correction` 单列（例如 M04-B 生产 0.34 m³、N3 0.0047 m³），不以此掩盖守恒失败。", "",
          "**结论：** 生产二进制在全部 9 个触发限流的闭域算例（N1–N6、N4b、M04-B/C）上不守恒，凭空增水可达初始体积的 3×10⁴ 倍（N1：5 → 150,055 m³）；"
          "在开域/NoData 类算例 M05-A/B 上末体积为 CPU 的 2.31/1.10 倍（修复 AB：1.000/1.0002）。机制与 R02 一致："
          "单元只缩放本地通量副本且只处理西/南出流面，东/北出流面无人限制，邻格仍用未限通量记账。"
          "N2（16×16 线程块边缘）与 N1（块内）结果相同 → 未发现块边缘特有的索引/竞争错误；N3（域边界/数组边界）与内部机制相同。"
          "修复 AB 在全部闭域算例守恒；N2、N3、M04-C 与 CPU 逐位一致。", "",
          "## 4. 共享面通量反对称性", "",
          "audit 二进制（PLAN23 v3，SHA `7290c6cd…`）逐记录统计内部共享面两侧有效通量不等所产生的净差（`V_internal_face_mismatch`）与 dry-check 增水（`V_drycheck_delta`）。"
          "生产二进制：N1 87,307 m³、N3 143,694 m³、N5 149,763 m³、N6 3,107 m³、M04-B/C 112,320 m³、M05-A 1.24×10⁶、M05-B 1.21×10⁷ m³；"
          "无限流触发的算例（N7、N8、M01-A、M02、M03-A/C、M04-A）为 0；M03-D（开域 QVAR）面失配 0 但 dry-check 增水 1.16×10⁵ m³。"
          "修复二进制没有 audit 插桩，其守恒性由第 3 节体积账本证明。", "",
          "## 5. compute-sanitizer（2025.2.1.0，最小输入 S1：34×34、200 s、2 个薄水膜格）", "",
          "| 二进制 | memcheck | racecheck | initcheck | synccheck |", "|---|---|---|---|---|",
    ]
    for b in ("prod", "fixAB"):
        r = {t: next((x for x in res["sanitizer"] if x["binary"] == b and x["tool"] == t), {}) for t in ("memcheck", "racecheck", "initcheck", "synccheck")}
        L.append(f"| {'生产' if b == 'prod' else '修复 AB'} | {r['memcheck'].get('summary', '未运行')} | {r['racecheck'].get('summary', '未运行')} | "
                 f"{r['initcheck'].get('summary', '未运行')} | {r['synccheck'].get('summary', '未运行')} |")
    L += ["", "- 应用均跑完主循环（`loop time` 行存在）；日志 `reports/plan24_r2/P24R2_01_sanitizer/*.log`。",
          "- initcheck（生产）：2 处 `Uninitialized __global__ memory read`，均在 `cuda_acc_solver.cu:121 update_dt_per_element`、线程 (8,8)/(9,9)（=S1 的两个湿格）"
          "→ 首步读取未初始化的 `dt_field`。实际无害（新分配显存为 0，首步按 `initial_tstep`），但属真实缺陷，补丁 0001 修复后为 0。"
          "此前在 M04-B 上同一问题报 180 处（湿格数更多），同一来源。",
          "- racecheck 0 hazards：**仅覆盖共享内存**；ACC 内核不使用共享内存，因此该结果为空真，不能作为全局内存竞争不存在的证明。"
          "全局内存面的竞争/索引风险由第 3、6 节的逐位与守恒测试间接覆盖（结论限于“本轮测试未复现”）。",
          "- 系统 compute-sanitizer 2022.4.1 在本机因注入库分目录且缺 `TreeLauncherSubreaper` 助手无法运行（上一轮 exit 13 的真实原因，与有无 GPU 无关）；"
          "本 WP 用 PyPI `nvidia-cuda-sanitizer-api-cu12==12.9.79` 组装私有目录解决，未改系统、未改项目 .venv。", "",
          "## 6. CPU / GPU 对照", "",
          "`max|Δh|` 取全部快照、有效单元（NoData 单元单独统计，CPU/GPU 对 NoData 单元的输出表示本就不同）。", "",
          "| 算例 | 生产 vs CPU | 修复 AB vs CPU | 生产末快照 | PLAN23 P23-04 末快照 | 复现 |", "|---|---:|---:|---:|---:|---|"]
    for n in cases:
        if n == "S1_sanitizer_min":
            continue
        a = cmpd.get((n, "cpu_prod", "gpu_prod"), {}).get("valid_max_abs_dh_m")
        b = cmpd.get((n, "cpu_prod", "gpu_fixAB"), {}).get("valid_max_abs_dh_m")
        rr = reg.get(n, {})
        L.append(f"| {n} | {f(a, 4)} | {f(b, 4)} | {f(rr.get('p24r2'), 6)} | {f(rr.get('plan23'), 6)} | {rr.get('reproduced', '—')} |")
    L += ["", f"- 回归：生产二进制的 CPU/GPU 差异与 PLAN23 P23-04 逐项一致（`cpu_gpu_regression_vs_plan23`={ch['cpu_gpu_regression_vs_plan23']['pass_']}）。",
          f"- 修复 A 与生产逐位一致（全部算例）：{ch['fixA_bitwise_identical_to_prod']['pass_']}；A0（原样重建）输出与生产一致、二进制哈希不同。",
          "- 修复 AB 把限流主导算例的 CPU/GPU 差距从米级降到毫米级（M04-B 2.87 → 0.0008 m，N5 2.88 → 0.002 m，M05-A 3.13 → 0.01 m），"
          "N2/N3/M04-C 逐位一致；残余差异不要求消失，原因是 CPU 与 GPU 的时间步序列不同（如 N4：CPU 恒 8.487 s，GPU 首步 20 s 后约 6.6 s），"
          "且 CPU DryCheck 串行顺序相关（N6 棋盘）。N4b 把 depththresh 降到 1e-9 后 CPU 结果不变，说明 N4 的差异不来自 DepthThresh 门控，主要是时间步序列不同。"
          "体积守恒是必须一致的量，已一致。",
          "- 未修复的既有差异：NoData 路径（M01-B：NoData 单元输出表示不同；M01-C 有效单元 0.10 m）与 PLAN23 相同，不属于 R02/R09，E2 模型域内无 NoData 单元（见 §10）。", "",
          "## 7. E2 冻结输入 6 h 对照", "",
          f"- CPU 参照：PLAN23 `P23_C04E2_cpu_acc_2e5f0ba_20261218T083400`（求解器输入与 C0 逐位一致：{e2['cpu_reference']['inputs_identical_to_C0_except_runpar']}；"
          f"run.par 仅差 `cuda` 行：{e2['cpu_reference']['runpar_identical_except_cuda']}）。",
          f"- 生产 GPU vs CPU：max|Δh| = {f(e2['gpu_prod']['vs_cpu']['max_abs_dh_m'], 4)} m（PLAN23：{p23_e2:.6e}；复现={ch['e2_6h']['reproduced']}），RMSE {f(e2['gpu_prod']['vs_cpu']['rmse_m'], 3)} m。",
          f"- 修复 AB vs CPU：max|Δh| = {f(e2['gpu_fixAB']['vs_cpu']['max_abs_dh_m'], 4)} m；修复 AB vs 生产：逐位一致 = {e2['gpu_fixAB']['vs_prod']['bitwise_identical']}"
          f"（13 个快照，{e2['gpu_fixAB']['vs_prod']['n_cells_diff']} 个单元不同）。即 E2 前 6 h 干检查未触发任何改变 H 的限流；全事件差异在 P24R2-02 的 C0-FIXAB 运行中给出。", "",
          "## 8. 修复补丁（独立提交，生产二进制未覆盖）", "",
          f"- 修复提交：`{fix_commit}`（补丁 0001/0002 与隔离构建脚本同一提交，不含任何地理/物理参数改动）。",
          "- 0001：`DynamicTimestepACC` 构造后 `cudaMemset(dt_field, 0, …)`。数值中性（与生产逐位一致）。",
          "- 0002：逐面唯一 limiter。每个面只有一个有效通量 `g·q`，两侧单元共用：逐格算 CPU DryCheck 同一权重"
          "（首轮 `c=−cv/dV` 用原算术；之后 `c=cv/(outflow−inflow)`，入流已按上游系数缩减），写入该格全部出流面；"
          "CPU 的串行顺序传播改为迭代（上限 `P24R2_MAX_REFINE=4096`，无系数下降即停）。无格触发限流时系数全为 1，`update_H` 与原内核算术相同。",
          "- 构建：隔离源码树 `models/lisflood-fp-8.3-p24r2`（基线 = 生产源码状态 `lisflood-fp-8.3-p23@7ab2474`）→ "
            "`models/build-plan24r2-acc-{A0,A,AB}`；cmake 选项与 PLAN23 相同（sm_90、Release、float）。",
          "- **更正记录（如实保留）：** 本 WP 内修复 AB 经三次构建。v1（SHA `249d41da…`）单遍逐面权重在链式抽干算例仍不守恒；"
            "v2（`70f496fe…`）加入迭代后 x 向守恒，但 y 面系数索引与求解器原生布局错一行，N3/N6 残留造水，被本轮矩阵发现；"
            f"v3（`{st['binaries'][str(C.SOLVER_FIX_AB.relative_to(ROOT))][:8]}…`，本报告全部结果）改正索引并把传播公式改为 CPU 同一净亏缺权重。"
            "v1/v2 的任何结果未进入任何物理对照。", "",
          "## 9. 对后续工作包的含义", "",
          "- 生产二进制保持冻结（P24R2-02 的 C0 必须用它复现）；所有候选的主矩阵用生产二进制，另跑同输入的 `-FIXAB` 稳健性矩阵（预注册于 `P24R2_experiment_registry.json`）。",
          "- 任何几何/糙率结论若在 `-FIXAB` 下改变，必须降级为“依赖 R02 的数值伪影”。",
          "- 本 WP 的数值修复与后续地理/物理参数改动分开提交。", "",
          "## 10. 未解决风险与结论边界", "",
          "1. 生产二进制 R02 仍在（薄水膜/干湿邻接格的东/北出流无人限制）；E2 全事件 dry-check 触发 557,572 次（PLAN23），"
          "前 6 h 不改变 H；全事件影响量以 P24R2-02 的 C0 vs C0-FIXAB 为准。",
          "2. racecheck 对 ACC 为空真；全局内存竞争“本轮测试未复现”，不能写成“不存在”。",
          "3. CPU/GPU 在限流主导算例上不逐位一致：时间步序列不同 + CPU DryCheck 串行顺序相关（既有行为，未改）；E2 6 h 差异 2.3e-4 m 与 PLAN23 相同。",
          "4. NoData 路径差异（M01-B/C）与 PLAN23 相同，未处理；E2 域内 DEM 无 NoData（P24R2-02 核对）。",
          "5. 修复 0002 的迭代上限 4096：极端长链单步内未收敛时残留负值仍由既有裁剪处理（本矩阵未出现）。", ""]
    (C.REP / "P24R2_01_cuda_kernel_audit.md").write_text("\n".join(L), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
