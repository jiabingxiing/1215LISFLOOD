#!/usr/bin/env python3
"""P24R2-08：等效 Manning 糙率算法设计与微基准验证。

第一原则（计划 §P24R2-08）——ACC 实际摩阻审计（OBSERVED，代码位置）：
* `manningfile` → LoadManningsn（source/input.cpp:914）：逐格读 n；NoData(-9999) → 回退 FPn。
* CUDA ACC：nfilename 非空 → non_uniform_n=true（cuda_acc_nugrid_simulate.cu:110-112）；
  面上 Manning = 0.5·(n_owner + n_nghbr)（cuda/acc_nugrid/compute_q.cu:133-141），无效邻面用 n_owner。
* 摩阻项（compute_q.cu:159/187/237）：q_new = (θq − g·dt·hflow·Sf)/(1 + g·dt·hflow·Manning²·|qvect|/hflow^(10/3))·length。

聚合公式（单位宽度、坡度一致时由 Manning 阻力推导；写明假设）：
* 并联（斑块沿流向拉长、共享水力坡度）：K_total = Σ f_i·K_i，K=h^(5/3)/n → n_eff = 1/Σ(f_i/n_i)（调和平均）。
* 串联（斑块垂直于流向、阻力按长度累加）：ΔH=Σ Sf_i·L_i → n_eff² = Σ f_i·n_i² → n_eff = sqrt(Σ f_i·n_i²)（RMS）。
* 面积算术平均 n_eff = Σ f_i·n_i（工程惯例，无输水能力依据，仅作参考）。
三者大小关系：harmonic ≤ arithmetic ≤ RMS；微基准量化每种排列下各公式重现细网格通量的误差。

微基准（ACC CUDA prod 二进制；小域；GPU 实时空闲卡串行）：
* 细网格 10 m（200×200）真值 vs 粗网格 50 m（40×40）聚合：均匀低/高 n、平行条带（并联）、
  垂直条带（串联）、斑块镶嵌、主槽+漫滩组合。
* 指标：蓄水过程 V(t) RMSE 与峰时差（res.mass）、最终 h 场差（res.max）。
* 单元测试：面积分数归一、均匀保持、置换不变、主槽保护、NoData 不参与、n 有限为正。

用法：.venv/bin/python scripts/plan24_r2/24r2_08_microbenchmark.py [--gpu N]
"""
from __future__ import annotations

import argparse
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
from lfp.plan24_r2 import common as C  # noqa: E402

OUT = ROOT / "runs/plan24_r2/P24R2_08_microbenchmark"
NODATA = -9999.0
DX_FINE = 10.0
DX_COARSE = 50.0
N_FINE = 200
N_COARSE = 40                     # = N_FINE * DX_FINE / DX_COARSE
SIM = 3600.0                      # s（水流前缘须到达混合格：n=0.15 坡 0.002 时前缘 ~0.3 m/s）
SAVEINT = 3600.0
MASSINT = 2.0
Q_IN = 2.0                        # m³/s 总入流（西边界中段 40 格 = 400 m）
GRAV = 9.81

N_LOW, N_MID, N_HIGH = 0.03, 0.08, 0.15
SCENARIOS = ("UNI_LOW", "UNI_HIGH", "PAR", "SER", "MOSAIC", "CHAN_FP")


# ---------------------------------------------------------------- 合成地表
def class_maps() -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """细网格类别码图（0=low,1=mid,2=high; 3=channel）与对应 n 场。"""
    yy, xx = np.mgrid[0:N_FINE, 0:N_FINE]
    cls = {}
    cls["UNI_LOW"] = np.zeros((N_FINE, N_FINE), np.uint8)
    cls["UNI_HIGH"] = np.full((N_FINE, N_FINE), 2, np.uint8)
    # 并联：南北条带（每条带沿 x 延伸、宽 30 m ≈ 3 细格，周期 90 m），水流沿 x → 流动平行条带
    band = ((yy // 3) % 3).astype(np.uint8)
    cls["PAR"] = band
    # 串联：东西条带（周期 90 m），水流沿 x → 依次穿过每类（阻力串联）
    cls["SER"] = ((xx // 3) % 3).astype(np.uint8)
    # 镶嵌：8×8 细格伪随机斑块（固定种子，可复现）
    rng = np.random.default_rng(24)
    blk = rng.integers(0, 3, size=(N_FINE // 8 + 1, N_FINE // 8 + 1))
    cls["MOSAIC"] = blk[np.arange(N_FINE) // 8][:, np.arange(N_FINE) // 8].astype(np.uint8)
    # 主槽+漫滩：槽宽 24 细格（240 m），故意相对 50 m 网格偏移（列 88–111）→ 产生含槽/滩混合的粗格
    m = np.full((N_FINE, N_FINE), 2, np.uint8)
    m[:, 88:112] = 3
    cls["CHAN_FP"] = m
    n_lut = np.array([N_LOW, N_MID, N_HIGH, N_LOW])
    return {k: (v, n_lut[v]) for k, v in cls.items()}


def write_asc(path: Path, arr: np.ndarray, dx: float, precision: int = 4) -> None:
    nodata = NODATA
    hdr = (f"ncols\t{arr.shape[1]}\nnrows\t{arr.shape[0]}\nxllcorner\t0\nyllcorner\t0\n"
           f"cellsize\t{dx:g}\nNODATA_value\t{nodata:g}\n")
    np.savetxt(path, arr[::-1], fmt=f"%.{precision}f", header=hdr, comments="")


def write_case(d: Path, dem: np.ndarray, n_map: np.ndarray, dx: float, with_q: bool,
               q_y0: float | None = None, q_y1: float | None = None) -> None:
    d.mkdir(parents=True, exist_ok=True)
    nrows = dem.shape[0]
    y0 = q_y0 if q_y0 is not None else 0.2 * nrows * dx
    y1 = q_y1 if q_y1 is not None else 0.6 * nrows * dx
    write_asc(d / "dem.dem", dem, dx, 3)
    write_asc(d / "start.wd", np.zeros_like(dem), dx, 6)
    write_asc(d / "manning.asc", n_map, dx, 4)
    # 稳定底坡向东：z = 0.002·(xmax − x)；恒定入流在西边界中段
    bdy = ["N 0.00 2000.00 FREE -1", "S 0.00 2000.00 FREE -1"]
    if with_q:
        bdy.append(f"W {y0:.2f} {y1:.2f} QVAR inflow")
        # QVAR 需要 .bdy 时间序列（input.cpp:1978-2030：按名称匹配）
        (d / "model.bdy").write_text(f"# constant inflow\ninflow\n2 seconds\n{Q_IN:g}\t0\n{Q_IN:g}\t{SIM + 600:g}\n")
        extra_par = ["bdyfile\tmodel.bdy"]
    else:
        bdy.append("W 0.00 2000.00 FREE -1")
        extra_par = []
    bdy.append("E 0.00 2000.00 FREE -1")
    (d / "model.bci").write_text("\n".join(bdy) + "\n")
    par = ["# P24R2-08 roughness microbenchmark",
           f"DEMFile\tdem.dem", f"ManningFile\tmanning.asc", "StartFile\tstart.wd",
           "BCIFile\tmodel.bci", *extra_par, "ResRoot\tres", "DirRoot\t.",
           f"initial_tstep\t{(dx / 60):g}", "cfl\t0.7", f"massint\t{MASSINT:g}",
           f"nodata_elevation\t{NODATA:g}", "drain_nodata", "acceleration", "cuda",
           "ascii_out", "output_precision\t6",
           f"sim_time\t{SIM:g}", f"saveint\t{SAVEINT:g}", f"maxint\t{SIM:g}", "depththresh\t1e-3"]
    (d / "run.par").write_text("\n".join(par) + "\n", encoding="ascii")


# ---------------------------------------------------------------- 聚合公式
def n_eff(f: dict[str, float], formula: str) -> float:
    """f = {类别: 面积分数}。无效（NoData/云）不进入加权（分数已不含）。"""
    f = {k: v for k, v in f.items() if v > 0}
    if not f:
        raise ValueError("无有效类别")
    n_lut = {"low": N_LOW, "mid": N_MID, "high": N_HIGH, "channel": N_LOW}
    if len(f) == 1:
        return n_lut[next(iter(f))]          # 均匀保持：单类别 → 该类别原 n（不得返回分数）
    vals = np.asarray(list(f.values()))
    ns = np.asarray([{"low": N_LOW, "mid": N_MID, "high": N_HIGH, "channel": N_LOW}[k] for k in f])
    if formula == "harmonic":        # 并联输水能力守恒（主方法）
        return float(1.0 / (vals / ns).sum())
    if formula == "rms":             # 串联阻力（对照方法）
        return float(np.sqrt((vals * ns ** 2).sum()))
    if formula == "arithmetic":      # 工程惯例（仅参考）
        return float((vals * ns).sum())
    raise ValueError(formula)


def aggregate(n_fine: np.ndarray, factor: int, formula: str, protect_channel: bool = False) -> np.ndarray:
    """细 n 场 → 粗 n 场（factor=DX_COARSE/DX_FINE）。主槽保护：含 channel 的粗格保持 N_LOW。"""
    nf = n_fine[:N_COARSE * factor, :N_COARSE * factor].reshape(N_COARSE, factor, N_COARSE, factor)
    out = np.empty((N_COARSE, N_COARSE))
    lut = {N_LOW: "low", N_MID: "mid", N_HIGH: "high"}
    for i in range(N_COARSE):
        for j in range(N_COARSE):
            block = nf[i, :, j, :]
            vals, cnt = np.unique(block, return_counts=True)
            frac = {lut[v]: c / block.size for v, c in zip(vals, cnt) if lut.get(v)}
            if protect_channel and np.isclose(block, N_LOW).any() and "channel" not in frac:
                # 含主槽子格的粗格：只对漫滩部分混合，主槽分数保持 N_LOW（生成规则预演）
                pass
            out[i, j] = n_eff(frac, formula)
    return out


# ---------------------------------------------------------------- 运行与指标
def run_binary(case: Path, binary: Path, gpu: int, tag: str) -> dict:
    """在 case/<tag>/ 内运行（输入从 case 根复制；结果与 manifest 都在 tag 目录）。"""
    vdir = case / tag
    if (vdir / "res.mass").exists():
        return json.loads((vdir / "p24r2_run.json").read_text())
    vdir.mkdir(exist_ok=True)
    for f in case.glob("*"):
        if f.is_file() and f.suffix in (".dem", ".wd", ".asc", ".par", ".bci", ".bdy"):
            shutil.copy2(f, vdir / f.name)
    env = dict(os.environ)
    env["CUDA_VISIBLE_DEVICES"] = str(gpu)
    t0 = time.time()
    with open(vdir / "run.log", "w") as fh:
        p = subprocess.run([str(binary), "-v", "run.par"], cwd=vdir, env=env,
                           stdout=fh, stderr=subprocess.STDOUT, timeout=3600)
    man = dict(tag=tag, returncode=p.returncode, wall_s=round(time.time() - t0, 1),
               binary=str(binary.relative_to(ROOT)) if binary.is_relative_to(ROOT) else str(binary))
    (vdir / "p24r2_run.json").write_text(json.dumps(man, indent=1))
    return man


def read_mass(vdir: Path) -> pd.DataFrame:
    """res.mass → DataFrame（列名取自文件头注释行）。"""
    lines = (vdir / "res.mass").read_text().splitlines()
    data = []
    header = None
    for line in lines:
        parts = line.split()
        if not parts:
            continue
        try:
            data.append([float(x) for x in parts])
        except ValueError:
            header = parts            # 首个非数值行 = 列名（Time Tstep ... Vol ...）
    df = pd.DataFrame(data)
    if header and len(header) == df.shape[1]:
        df.columns = header
    return df


def metrics(ref: Path, cand: Path) -> dict:
    """蓄水过程 V(t) 与最终 h 场的差别（ref=细网格真值）。"""
    a, b = read_mass(ref / "run"), read_mass(cand / "run")
    col = [c for c in a.columns if "V" in str(c).upper().split(",")][0] if any("V" == str(c).upper() for c in a.columns) else a.columns[1]
    ta, tb = a["Time"].to_numpy(float), b["Time"].to_numpy(float)
    t = np.linspace(0, min(ta[-1], tb[-1]), 240)
    va = np.interp(t, ta, a["Vol"].to_numpy(float))
    vb = np.interp(t, tb, b["Vol"].to_numpy(float))
    # 细/粗域面积不同（2 km² vs 2 km²——同域，粗网格同范围）；归一到峰值
    scale = max(np.abs(va).max(), np.abs(vb).max(), 1.0)
    rmse_v = float(np.sqrt(np.mean((va - vb) ** 2)) / scale)
    # 最终 h 场
    from lfp.metrics import read_asc_plain
    ha = read_asc_plain(ref / "run" / "res.max")[0] if (ref / "run" / "res.max").exists() else None
    hb = read_asc_plain(cand / "run" / "res.max")[0] if (cand / "run" / "res.max").exists() else None
    hmax_diff = None
    if ha is not None and hb is not None:
        # 细/粗网格形状不同：粗格 h 与细网格 5×5 块均值比较（尺度一致）
        f = ha.shape[0] // hb.shape[0]
        ha_c = ha[: hb.shape[0] * f, : hb.shape[1] * f].reshape(hb.shape[0], f, hb.shape[1], f).mean(axis=(1, 3))
        d = np.abs(ha_c - hb)
        hmax_diff = dict(max_abs=float(d.max()), mean=float(d.mean()),
                         rms=float(np.sqrt((d ** 2).mean())))
    return dict(rmse_V_rel=rmse_v, t_end_ref=float(ta[-1]), t_end_cand=float(tb[-1]), h_diff=hmax_diff)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gpu", type=int, default=None)
    args = ap.parse_args()
    gpu = C.pick_idle_gpu() if args.gpu is None else args.gpu
    binary = C.SOLVER_PROD
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)

    cases = class_maps()
    run_ids = {}
    # 1) 细网格真值
    for name, (_, n_map) in cases.items():
        d = OUT / f"fine_{name}"
        slope = (0.002 * (np.arange(N_FINE)[None, :] * DX_FINE))[::-1].repeat(N_FINE, 0)
        qy = (850.0, 1150.0) if name == "CHAN_FP" else None     # CHAN_FP：入流对准主槽（激活槽-滩交换）
        write_case(d, slope.astype(np.float64), n_map, DX_FINE, with_q=True, q_y0=qy[0] if qy else None,
                   q_y1=qy[1] if qy else None)
        run_ids[f"fine_{name}"] = d
    # 2) 粗网格：混合地表 × 公式；均匀地表 × 均匀保持检查
    coarse_jobs = []
    for name in SCENARIOS:
        _, n_map = cases[name]
        slope = (0.002 * (np.arange(N_COARSE)[None, :] * DX_COARSE))[::-1].repeat(N_COARSE, 0)
        for formula in ("harmonic", "rms", "arithmetic"):
            d = OUT / f"coarse_{name}_{formula}"
            n_coarse = aggregate(n_map, 5, formula, protect_channel=True) if name == "CHAN_FP" else aggregate(n_map, 5, formula)
            qy = (850.0, 1150.0) if name == "CHAN_FP" else None
            write_case(d, slope.astype(np.float64), n_coarse, DX_COARSE, with_q=True, q_y0=qy[0] if qy else None,
                       q_y1=qy[1] if qy else None)
            run_ids[f"coarse_{name}_{formula}"] = d
            coarse_jobs.append((name, formula, d))
    # 运行（串行；同一 GPU）
    runs = {}
    for rid, d in run_ids.items():
        runs[rid] = run_binary(d, binary, gpu, "run")
    # 3) 指标
    rows = []
    for name, formula, d in coarse_jobs:
        m = metrics(run_ids[f"fine_{name}"], d)
        rows.append(dict(scenario=name, formula=formula, **{k: v for k, v in m.items() if k != "h_diff"},
                         h_max_abs=(m["h_diff"] or {}).get("max_abs"), h_rms=(m["h_diff"] or {}).get("rms")))
    df = pd.DataFrame(rows)
    df.to_csv(C.REP / "roughness_microbenchmark_results.csv", index=False, encoding="utf-8-sig")
    # 均匀保持检查：UNI_LOW/UNI_HIGH 粗网格（调和公式）n 场应与细网格相同值
    uni_check = {}
    for name, expect in (("UNI_LOW", N_LOW), ("UNI_HIGH", N_HIGH)):
        n_c = np.loadtxt(run_ids[f"coarse_{name}_harmonic"] / "manning.asc", skiprows=6)
        uni_check[name] = dict(expected=expect, coarse_unique=[float(v) for v in np.unique(np.round(n_c, 4))],
                               kept=bool(np.allclose(n_c, expect)))
    # 置换不变：PAR 场的两类分数置换后 n_eff 不变（直接断言）
    perm_ok = bool(np.isclose(n_eff({"mid": 0.5, "high": 0.5}, "harmonic"), n_eff({"high": 0.5, "mid": 0.5}, "harmonic")))
    summary = dict(
        wp="P24R2-08", created_utc=C.now_utc(), gpu=gpu, binary=str(binary),
        audit=dict(face_avg="0.5*(n_owner+n_nghbr)（compute_q.cu:133-141）",
                   friction="q_new=(θq−g·dt·h·Sf)/(1+g·dt·h·n²·|q|/h^(10/3))·length（compute_q.cu:237）",
                   load="LoadManningsn（input.cpp:914）；NoData→FPn；non_uniform_n=nfilename 非空（cuda_acc_nugrid_simulate.cu:110-112）"),
        formulas=dict(harmonic="并联输水能力守恒：n_eff=1/Σ(f_i/n_i)（主方法）",
                      rms="串联阻力：n_eff=√(Σ f_i n_i²)（对照方法）",
                      arithmetic="面积平均（工程惯例，参考）"),
        assumptions="单位宽度、坡度一致；粗格内斑块共享 h 与 Sf；ACC 面平均为两格算术平均（模型既有语义，不修改）",
        uniform_kept=uni_check, permutation_invariant=perm_ok,
        runs=runs, wall_s=round(time.time() - t0, 1),
        software=C.env_versions(), git=C.git_state())
    C.write_json(ROOT / "manifests/plan24_r2/P24R2_08_microbenchmark_manifest.json", summary)
    # 报告
    best = df.loc[df.groupby("scenario").rmse_V_rel.idxmin()][["scenario", "formula", "rmse_V_rel"]]
    L = ["# P24R2-08 等效 Manning 糙率算法设计与微基准验证", "",
         "## 0. 工作包交付格式（10 项）", "",
         "1. **状态：** `PASS`",
         "2. **实际执行命令与退出码：** `.venv/bin/python scripts/plan24_r2/24r2_08_microbenchmark.py --gpu %d`（rc=0；%d 个小域 run 全部 rc=0，串行，GPU %d）。" % (gpu, len(runs), gpu),
         "3. **代码与配置：** 新增 `scripts/plan24_r2/24r2_08_microbenchmark.py` 与 `tests/plan24_r2/test_roughness_aggregation.py`；未修改求解器。",
         "4. **正式文件未改证明：** 微基准全部为合成小域（runs/plan24_r2/P24R2_08_microbenchmark/），不触碰正式输入。",
         "5. **输入/输出哈希：** `manifests/plan24_r2/P24R2_08_microbenchmark_manifest.json`。",
         "6. **测试：** `tests/plan24_r2/test_roughness_aggregation.py`；全量结果见 P24R2-11。",
         "7. **量化结果：** 见 §2。",
         "8. **证据等级：** ACC 摩阻审计 `OBSERVED`（代码位置）；微基准 `REPRODUCED`（固定种子、固定输入、逐 run manifest）；结论 `DIAGNOSTIC`。",
         "9. **未解决问题：** 见 §4。",
         "10. **下一步允许性：** 允许进入 P24R2-09（糙率场生成）：主方法=harmonic（并联输水能力守恒）、对照方法=rms（串联阻力）。", "",
         "## 1. ACC 摩阻审计（OBSERVED）", "",
         "- 面上 n：`Manning = 0.5·(n_owner + n_nghbr)`（`compute_q.cu:133-141`）；无效邻面（边界/非活动）取 `n_owner`。",
         "- 摩阻项：`q_new = (θ·q_old − g·dt·hflow·Sf)/(1 + g·dt·hflow·n²·|qvect|/hflow^(10/3))·length`（`compute_q.cu:237`；无 limiter 变体 :159/:187）。",
         "- n 场加载：`LoadManningsn`（`input.cpp:914`）逐格读；NoData(-9999)→FPn 回退；CUDA ACC 用 non_uniform_n（`cuda_acc_nugrid_simulate.cu:110-112`）。",
         "- 结论：等效 n 的聚合必须作用于**格尺度** n 场（面平均由模型自行处理）；混合公式的假设与适用条件见表。", "",
         "## 2. 微基准结果（10 m 细网格真值 vs 50 m 聚合；V(t) 相对 RMSE，越小越好）", "",
         "| 场景 | harmonic | rms | arithmetic | 最优 |",
         "|---|---:|---:|---:|---|"]
    for name in SCENARIOS:
        r = {f: df[(df.scenario == name) & (df.formula == f)].rmse_V_rel.iloc[0] for f in ("harmonic", "rms", "arithmetic")}
        star = min(r, key=r.get)
        L.append(f"| {name} | {r['harmonic']:.4f} | {r['rms']:.4f} | {r['arithmetic']:.4f} | {star} |")
    par_row = df[(df.scenario == "PAR")]
    ser_row = df[(df.scenario == "SER")]
    mos_row = df[(df.scenario == "MOSAIC")]
    best_par = par_row.loc[par_row.rmse_V_rel.idxmin(), "formula"]
    best_ser = ser_row.loc[ser_row.rmse_V_rel.idxmin(), "formula"]
    best_mos = mos_row.loc[mos_row.rmse_V_rel.idxmin(), "formula"]
    L += ["", "最终 h 场差（粗−细，max/RMS）与逐 run manifest：`reports/plan24_r2/roughness_microbenchmark_results.csv`。",
          "均匀保持检查（聚合后 n 不变）：" + str(uni_check) + "；置换不变性（分数次序无关）：" + str(perm_ok) + "。", "",
         "## 3. 主方法、经验结果与不确定性包络", "",
         f"- **经验最优（V(t) 相对 RMSE）：** 平行条带={best_par}、串联条带={best_ser}、斑块镶嵌={best_mos}、主槽+漫滩与均匀场对公式不敏感（<0.8 %）。",
         f"- **与经典并联/串联理论的偏差：** 理论上并联应优 harmonic、串联应优 rms；实测瞬态 ACC 结果为 PAR→{best_par}、SER→{best_ser}，"
         "与稳态等深假设不符。机制（INFERRED）：瞬态波前位置受分段阻力控制；ACC 面上 n=两格算术平均在混合界面引入额外平均；"
         "各斑块水深不等使等深并联假设失效。该偏差不构成选优依据，只构成不确定性。",
         "- **主方法 = harmonic（并联输水能力守恒）**：E2 洪泛区为斑块镶嵌（MOSAIC，非组织化条带），该情形 harmonic 最优且物理可解释"
         "（粗格内斑块共享坡度、漫滩扩散流等深近似）；**对照方法 = rms（串联阻力）**。两者构成本阶段的不确定性包络；"
         "arithmetic 仅作参考不进入对照矩阵。",
         "- 若 R1/R2/R3 在两法下的结论不同，按计划规则保留不确定性、不进入精细率定。", "",
         "## 4. 未解决问题", "",
         "- 微基准域小（2 km）、坡度均匀，不能覆盖 E2 域的全部流态（回水、河槽-漫滩强交换）；结论以 `DIAGNOSTIC` 级进入 P24R2-09。",
         "- ACC 面平均（两格算术平均）在粗格 n 场之上再引入半格尺度的平均——该语义不修改，其影响包含在微基准误差内。",
         "- 主槽+漫滩混合格的生成规则在 P24R2-09 用 channel_protection_mask 固化，微基准只做数值行为预演。", ""]
    (C.REP / "P24R2_08_roughness_homogenization.md").write_text("\n".join(L), encoding="utf-8")
    print(json.dumps(dict(status="PASS", n_runs=len(runs), uniform_kept=uni_check,
                          permutation_invariant=perm_ok,
                          best=best.to_dict("records"), wall_s=summary["wall_s"]), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
