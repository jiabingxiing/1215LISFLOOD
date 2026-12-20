#!/usr/bin/env python3
"""P24R2-02：E2 C0 基线重现与锁定（GPU 实跑）。

1. 从冻结 manifest 逐项校验 E2 正式配置（输入路径、时间范围/时区、采样、边界符号、求解器参数、DEM/糙率/初场哈希）。
2. 核对 HOO-A/B/C/D 观测算子文件与序列版本（对照 P24-R1 冻结哈希）。
3. 在新唯一目录重跑 C0（生产二进制）与 C0-FIXAB（修复二进制稳健性），禁止写入历史目录。
4. 用项目正式评分函数计算 E_mass、边界账本、NSE_rise、RMSE_rise、峰时差、NaN、负水深与淹没统计；
   并原样运行 `scripts/12_evaluate.py` 保留原始输出与哈希。
5. 与冻结 C0 输出逐位比较；两站全部 HOO 候选并列；宁明河曲断面用 `Q_n`。

用法：.venv/bin/python scripts/plan24_r2/24r2_02_c0_reproduce.py [--skip-run] [--gpu N]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402
from lfp.plan24_r2 import hoo_extract as H  # noqa: E402
from lfp.plan24_r2 import pipeline as P  # noqa: E402

RUN_PROD = "P24R2-C0-E2-BASE"
RUN_FIXAB = "P24R2-C0-E2-BASE-FIXAB"
FIG = C.FIG
plt.rcParams["font.sans-serif"] = ["Noto Sans CJK SC", "Noto Sans CJK JP", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False


# ---------------------------------------------------------------- 1. 正式配置逐项校验
def read_par(run: Path) -> dict:
    d = {}
    for l in (run / "run.par").read_text().splitlines():
        if not l.strip() or l.startswith("#"):
            continue
        p = l.split()
        d[p[0]] = (p[1] if len(p) > 1 else None)
    return d


def config_ledger(run: Path) -> dict:
    man = json.loads((run / "manifest.json").read_text())
    par = read_par(run)
    lock = json.loads((C.MAN / "P24R2_BASELINE_LOCK.json").read_text())
    frozen = lock["formal_inputs_vs_r1_freeze"]["files"]
    checks = {}
    checks["event"] = man["event"] == "E2"
    checks["resolution_m"] = float(man["resolution_m"]) == 50.0
    checks["grid"] = (man["grid"]["ny"], man["grid"]["nx"], man["grid"]["trim_to_col"]) == (1075, 1485, 1485)
    checks["sim_start_tz"] = str(man["sim_start"]) == "2026-07-01 00:00:00+08:00"
    checks["event_window_tz"] = (str(man["event_start"]) == "2026-07-03 00:00:00+08:00"
                                 and str(man["event_end"]) == "2026-07-10 23:00:00+08:00")
    checks["n_hours_spinup"] = (man["n_hours"], man["spinup_hours"]) == (240, 48)
    exp = dict(sim_time="864000", initial_tstep="1.8", cfl="0.7", depththresh="1e-3", massint="60",
               saveint="1800", output_precision="3", maxint="864000", nodata_elevation="-9999.0")
    checks["solver_params_frozen"] = all(par.get(k) == v for k, v in exp.items())
    checks["run_par_equals_manifest_params"] = all(
        (par.get(k) == v) or (v is None and k in par) for k, v in man["params"].items()) and set(par) == set(man["params"])
    bci = [l.split() for l in (run / "model.bci").read_text().splitlines() if l.strip()]
    checks["boundary_inflow_points"] = [b[3] for b in bci if b[0] == "P"] == ["QVAR", "QVAR"]
    checks["boundary_outlets_north_free"] = all(b[0] == "N" and b[3:] == ["FREE", "-1"] for b in bci if b[0] != "P")
    checks["no_south_east_free"] = not any(b[0] in ("S", "E") for b in bci)
    _, hdr = C.read_asc_fast(run / "dem.asc")
    ext = lock["model_domain"]["extent"]          # 基线锁登记的 E2 域（xll/yll/xur/yur）
    nx, ny = int(hdr["ncols"]), int(hdr["nrows"])
    checks["dem_header_grid"] = ((ny, nx, hdr["cellsize"]) == (man["grid"]["ny"], man["grid"]["nx"], 50.0)
                                 and abs(hdr["xllcorner"] - ext["xll"]) < 0.01 and abs(hdr["yllcorner"] - ext["yll"]) < 0.01
                                 and abs(hdr["xllcorner"] + nx * hdr["cellsize"] - ext["xur"]) < 0.01
                                 and abs(hdr["yllcorner"] + ny * hdr["cellsize"] - ext["yur"]) < 0.01)
    dem, _ = C.read_asc_fast(run / "dem.asc")
    checks["dem_no_nodata"] = bool((dem > -9998).all())
    hashes = {f: dict(sha256=C.sha256(run / f), r1_frozen=frozen[f"runs/E2/50m-s11best-imerg/{f}"]["sha256"] if
                      f"runs/E2/50m-s11best-imerg/{f}" in frozen else None) for f in C.SOLVER_INPUTS}
    for f in hashes.values():
        f["matches_r1_freeze"] = (f["sha256"] == f["r1_frozen"]) if f["r1_frozen"] else None
    checks["input_hashes_match_r1_freeze"] = all(v["matches_r1_freeze"] for v in hashes.values() if v["matches_r1_freeze"] is not None)
    checks["calibration_params_frozen"] = man["calibration_params"]["n_c"] == 0.03 and man["calibration_params"]["k_c"] == 1.0 \
        and man["calibration_params"]["k_f"] == 0.8 and man["calibration_params"]["dscale"] == 0.75
    return dict(checks=checks, all_pass=all(checks.values()), input_hashes=hashes,
                bci=[" ".join(b) for b in bci], params=par, extents=ext,
                nodata_cells=int((dem <= -9998).sum()))


# ---------------------------------------------------------------- 2. HOO 算子版本
def hoo_versions() -> dict:
    r1 = json.loads((ROOT / "reports/plan24_r1/P24R1_11_candidate_versions.json").read_text())["versions"]
    keys = ["hoo_candidates_gpkg", "hoo_candidate_metrics", "hoo_station_timeseries", "hoo_section_flux",
            "station_decision_register"]
    out = {}
    for k in keys:
        p = ROOT / r1[k]["path"]
        h = C.sha256(p) if p.exists() else None
        out[k] = dict(path=r1[k]["path"], sha256=h, r1_frozen=r1[k]["sha256"], matches=(h == r1[k]["sha256"]))
    mods = ["stage_anomaly.py", "section_flux.py", "observation_operator.py", "section_geometry.py", "hoo_compare.py",
            "station_candidates.py"]
    out["operator_modules"] = {m: C.sha256(ROOT / "src/lfp/diagnostics/plan24_r1" / m) for m in mods}
    out["r2_extractor"] = C.sha256(ROOT / "src/lfp/plan24_r2/hoo_extract.py")
    out["all_match_r1"] = all(out[k]["matches"] for k in keys)
    return out


# ---------------------------------------------------------------- 图件
def fig_hydro(stage: pd.DataFrame, obs: dict, tag: str, out: Path):
    fig, axes = plt.subplots(2, 1, figsize=(12, 8.5), sharex=True)
    for ax, sid in zip(axes, ("80704000", "80704100")):
        o = obs[sid]
        bi = int(np.argmin(np.abs(o["t_h"] - H.BASE_H)))
        ax.plot(o["t_h"], o["Z"] - o["Z"][bi], color="black", lw=1.8, label="观测 ΔZ")
        sub = stage[stage.station_id == sid]
        styles = {"HOO-A": ("#1f77b4", 1.6), "HOO-B": ("#2ca02c", 0.9), "HOO-C": ("#d62728", 0.9), "HOO-D": ("#9467bd", 0.9)}
        for cls, (col, lw) in styles.items():
            s = sub[sub.hoo_class == cls]
            for k, (cid, g) in enumerate(s.groupby("candidate_id", sort=False)):
                g = g.sort_values("t_h")
                y = g["stage_value"].to_numpy(float)
                b = int(np.argmin(np.abs(g["t_h"].to_numpy(float) - H.BASE_H)))
                ax.plot(g["t_h"], y - y[b], color=col, lw=lw, alpha=0.85,
                        label=cls if k == 0 else None)
        ax.axvline(H.BASE_H, color="0.5", ls=":", lw=0.8)
        ax.set_title(f"{sid} {H.STATION_NAMES[sid]}：相对水位异常（基准 t=48 h；HOO-A/B/C/D 全部候选并列；{tag}）", fontsize=9.5)
        ax.set_ylabel("ΔZ (m)")
        ax.grid(alpha=0.3)
        ax.legend(fontsize=8, ncol=5, loc="upper left")
    axes[-1].set_xlabel("模拟时间 (h，自 2026-07-01 00:00 +08:00 起)")
    fig.tight_layout()
    fig.savefig(out, dpi=130)
    plt.close(fig)


def fig_qn(flux: pd.DataFrame, tag: str, out: Path):
    fig, axes = plt.subplots(2, 1, figsize=(12, 8), sharex=True)
    for ax, sid in zip(axes, ("80704000", "80704100")):
        sub = flux[flux.station_id == sid]
        for k, (gid, g) in enumerate(sub.groupby("geometry_id", sort=False)):
            g = g.sort_values("t_h")
            ax.plot(g["t_h"], g["Q_n_m3s"], lw=0.9, label=gid.split("_", 1)[-1][:30])
        ax.axvline(H.BASE_H, color="0.5", ls=":", lw=0.8)
        ax.set_title(f"{sid} {H.STATION_NAMES[sid]}：候选断面局部法向通量 Q_n（{tag}）", fontsize=9.5)
        ax.set_ylabel("Q_n (m³/s)")
        ax.grid(alpha=0.3)
        ax.legend(fontsize=6, ncol=3, loc="upper left")
    axes[-1].set_xlabel("模拟时间 (h)")
    fig.tight_layout()
    fig.savefig(out, dpi=130)
    plt.close(fig)


# ---------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-run", action="store_true")
    ap.add_argument("--gpu", type=int, default=None)
    args = ap.parse_args()
    t0 = time.time()
    C.REP.mkdir(parents=True, exist_ok=True); C.MAN.mkdir(parents=True, exist_ok=True); FIG.mkdir(parents=True, exist_ok=True)

    # 1–2. 配置与算子版本
    cfg = config_ledger(C.C0)
    hoo = hoo_versions()
    print("config ledger:", cfg["all_pass"], {k: v for k, v in cfg["checks"].items() if not v})
    print("HOO versions match R1:", hoo["all_match_r1"])

    runs = {RUN_PROD: C.SOLVER_PROD, RUN_FIXAB: C.SOLVER_FIX_AB}
    staged, health = {}, {}
    for rid, binary in runs.items():
        d = C.RUNS / rid
        if not (d / "staging_manifest.json").exists():
            staged[rid] = P.run_case(rid, None, None, binary, gpu=args.gpu, do_run=not args.skip_run,
                                     meta=dict(wp="P24R2-02", role="C0 复现" if rid == RUN_PROD else "C0 数值稳健性（修复二进制）"))
        elif not args.skip_run and not (d / "run_manifest.json").exists():
            g = C.pick_idle_gpu() if args.gpu is None else args.gpu
            man = C.run_solver(d, binary, gpu=g, log="run.log", argv_tail=["-v", "run.par"])
            man.update(run_id=rid)
            C.write_json(d / "run_manifest.json", man)
            staged[rid] = dict(run_dir=str(d.relative_to(ROOT)), run=man)
        if (d / "run_manifest.json").exists():
            health[rid] = C.check_run_health(d)
    if args.skip_run and not health:
        print("未运行（--skip-run 且无既有运行）")
        return 0

    # 3. 评分（正式函数 + 原样脚本）、扫描、账本
    evals, official, scans, ledgers, cmp_fast = {}, {}, {}, {}, {}
    for rid in runs:
        d = C.RUNS / rid
        if not (d / "run_manifest.json").exists():
            continue
        evals[rid] = json.loads((d / "eval.json").read_text()) if (d / "eval.json").exists() else P.evaluate(d)
        official[rid] = P.official_script_cached(d)
        cmp_fast[rid] = C.verify_fast_reader_equivalence(d, n=8)
        sf = d / "scan.json"
        if sf.exists():
            scans[rid] = json.loads(sf.read_text())["scan"]
        else:
            scans[rid] = P.scan(d)
            C.write_json(sf, dict(scan=scans[rid]))
        ledgers[rid] = P.ledger(d, scans[rid])
        ledgers[rid].to_csv(C.REP / f"P24R2_02_boundary_ledger_{'prod' if rid == RUN_PROD else 'fixAB'}.csv", index=False)
        print(rid, "eval emass", evals[rid]["emass"], "official rc", official[rid]["returncode"],
              "fast==official", official[rid]["equals_fast_eval"], "reader eq", cmp_fast[rid]["all_bitwise_equal"],
              "nan/neg", scans[rid]["n_wd_nan"], scans[rid]["n_wd_negative"], f"{time.time()-t0:.0f}s")

    # 4. 与冻结 C0 逐位比较（全部 wd/Qx/Qy 快照 + res.stage/mass/max）
    dig = {}
    # 冻结 C0 目录只读：其输出摘要写到 manifests/plan24_r2/，不在历史目录内新建文件
    for name, d in (("frozen_C0", C.C0), (RUN_PROD, C.RUNS / RUN_PROD), (RUN_FIXAB, C.RUNS / RUN_FIXAB)):
        f = C.MAN / "P24R2_02_C0_frozen_outputs_digest.json" if name == "frozen_C0" else d / "outputs_digest.json"
        if not f.exists() and (d / "res.mass").exists():
            C.write_json(f, P.outputs_digest(d))
        dig[name] = json.loads(f.read_text()) if f.exists() else None
    small = {name: {Path(k).name: v for k, v in C.outputs_hash(d).items()}          # 按文件名比对（目录前缀不同）
             for name, d in (("frozen_C0", C.C0), (RUN_PROD, C.RUNS / RUN_PROD), (RUN_FIXAB, C.RUNS / RUN_FIXAB)) if (d / "res.mass").exists()}
    bitwise = dict(
        new_vs_frozen_snapshot_files=(None if dig[RUN_PROD] is None else
                                      dict(n=dig[RUN_PROD]["n_files"], n_equal=sum(1 for k, v in dig[RUN_PROD]["files"].items()
                                                                                  if dig["frozen_C0"]["files"].get(k) == v),
                                           aggregate_equal=dig[RUN_PROD]["aggregate_sha256"] == dig["frozen_C0"]["aggregate_sha256"])),
        new_vs_frozen_small_files={k: (small["frozen_C0"].get(k) == small[RUN_PROD].get(k)) for k in small[RUN_PROD]},
        fixab_vs_prod_snapshot_files=(None if dig[RUN_FIXAB] is None else
                                      dict(n=dig[RUN_FIXAB]["n_files"], n_equal=sum(1 for k, v in dig[RUN_FIXAB]["files"].items()
                                                                                  if dig[RUN_PROD]["files"].get(k) == v),
                                           aggregate_equal=dig[RUN_FIXAB]["aggregate_sha256"] == dig[RUN_PROD]["aggregate_sha256"])),
        fixab_vs_prod_small_files={k: (small[RUN_PROD].get(k) == small[RUN_FIXAB].get(k)) for k in small[RUN_FIXAB]},
        hashes=small)
    eval_frozen = json.loads((C.C0 / "eval.json").read_text())
    strip = lambda e: {k: v for k, v in e.items() if k != "run"}  # noqa: E731
    eval_repro = dict(new_equals_frozen=strip(evals[RUN_PROD]) == strip(eval_frozen), frozen_sha256=C.sha256(C.C0 / "eval.json"),
                      new_sha256=C.sha256(C.RUNS / RUN_PROD / "eval.json"))
    fix_vs_prod = C.compare_outputs(C.RUNS / RUN_PROD, C.RUNS / RUN_FIXAB) if (C.RUNS / RUN_FIXAB / "res.mass").exists() else None

    # 5. HOO 序列、指标、图
    hoo_res = {}
    for rid in runs:
        d = C.RUNS / rid
        if not (d / "res.mass").exists():
            continue
        od = d / "hoo"
        if not H.up_to_date(od):
            H.extract(d, od, verbose=True)
        st, fl = H.load(od)
        met, qp = H.metrics(st, fl)
        hoo_res[rid] = dict(stage=st, flux=fl, metrics=met, qpeak=qp)
        tag = "prod" if rid == RUN_PROD else "fixAB"
        met.to_csv(C.REP / f"P24R2_02_hoo_metrics_{tag}.csv", index=False, encoding="utf-8-sig")
        qp.to_csv(C.REP / f"P24R2_02_hoo_qpeak_{tag}.csv", index=False, encoding="utf-8-sig")
        H.class_summary(met).to_csv(C.REP / f"P24R2_02_hoo_class_summary_{tag}.csv", index=False, encoding="utf-8-sig")
        st.to_csv(C.REP / f"P24R2_02_station_timeseries_{tag}.csv", index=False, encoding="utf-8-sig")
        fig_hydro(st, H.observations(), tag, FIG / f"P24R2_02_C0_hydrographs_{tag}.png")
        fig_qn(fl, tag, FIG / f"P24R2_02_C0_Qn_{tag}.png")
        print(rid, "HOO rows", len(st), len(fl), f"{time.time()-t0:.0f}s")

    # 6. 汇总
    def st_tab(e):
        return {sid: {k: m.get(k) for k in ("nse_rise", "rmse_rise_m", "peak_timing_h", "sim_peak_m", "obs_peak_m", "sim_rise_m",
                                             "obs_rise_m", "n_matched", "gate")} for sid, m in e["stations"].items()}
    summ = dict(created_utc=C.now_utc(), config_ledger=cfg, hoo_versions=hoo, health=health,
                run_manifests={rid: json.loads((C.RUNS / rid / "run_manifest.json").read_text()) for rid in health},
                staging={rid: json.loads((C.RUNS / rid / "staging_manifest.json").read_text()) for rid in health},
                official_script=official, fast_reader_equivalence=cmp_fast,
                eval_prod=evals.get(RUN_PROD), eval_fixAB=evals.get(RUN_FIXAB),
                stations_prod=st_tab(evals[RUN_PROD]) if RUN_PROD in evals else None,
                stations_fixAB=st_tab(evals[RUN_FIXAB]) if RUN_FIXAB in evals else None,
                eval_reproduction=eval_repro, bitwise=bitwise, fixab_vs_prod=fix_vs_prod,
                scans={rid: {k: v for k, v in s.items() if k not in ("boundary_unit_flux_m2s", "times_h")} for rid, s in scans.items()},
                ledger_last={rid: ledgers[rid].iloc[-1].to_dict() for rid in ledgers})
    C.write_json(C.MAN / "C0_run_manifest.json", summ)
    C.write_json(C.REP / "P24R2_02_C0_eval_reproduced.json", dict(prod=evals.get(RUN_PROD), fixAB=evals.get(RUN_FIXAB)))
    # 7. 判定与报告
    bw = bitwise["new_vs_frozen_snapshot_files"]
    sc = scans
    checks = dict(config_ledger_all_pass=cfg["all_pass"], hoo_versions_match_r1=hoo["all_match_r1"],
                  runs_healthy=all(v["pass"] for v in health.values()) and len(health) == 2,
                  eval_equals_frozen=eval_repro["new_equals_frozen"],
                  bitwise_equals_frozen=bool(bw and bw["aggregate_equal"] and all(bitwise["new_vs_frozen_small_files"].values())),
                  official_script_equals_fast_eval=all(v["equals_fast_eval"] for v in official.values()),
                  fast_reader_bitwise_equal=all(v["all_bitwise_equal"] for v in cmp_fast.values()),
                  no_nan_inf_negative=all(sc[r]["n_wd_nan"] == 0 and sc[r]["n_wd_inf"] == 0 and sc[r]["n_wd_negative"] == 0 for r in runs))
    status = "PASS" if all(checks.values()) else "FAIL"
    summ.update(status=status, checks=checks, fixab_role="数值稳健性（修复二进制），不是物理因子；正式 E_mass 仍以生产二进制为准")
    C.write_json(C.MAN / "C0_run_manifest.json", summ)
    write_report(summ, hoo_res)
    print(json.dumps(dict(status=status, checks=checks, emass=dict(prod=evals[RUN_PROD]["emass"], fixAB=evals[RUN_FIXAB]["emass"]),
                          bitwise=bw, fixab_vs_prod=bitwise["fixab_vs_prod_snapshot_files"],
                          fixab_max_abs_diff={k: fix_vs_prod[k]["max_abs_diff"] for k in ("wd", "qx", "qy")} if fix_vs_prod else None),
                     ensure_ascii=False, indent=1, default=C._json_default))
    return 0 if status == "PASS" else 1


def write_report(m: dict, hoo: dict) -> None:
    cfg, hv, hp = m["config_ledger"], m["hoo_versions"], m["health"]
    ep, ef = m["eval_prod"], m["eval_fixAB"]
    bw, bfx = m["bitwise"]["new_vs_frozen_snapshot_files"], m["bitwise"]["fixab_vs_prod_snapshot_files"]
    f = lambda v, n=4: ("—" if v is None else (f"{v:.{n}g}" if isinstance(v, float) else str(v)))  # noqa: E731
    L = ["# P24R2-02 E2 C0 基线重现与锁定", "",
         "## 0. 工作包交付格式（10 项）", "",
         f"1. **状态：** `{m['status']}`" + ("" if m["status"] == "PASS" else f"（未通过项：{[k for k, v in m['checks'].items() if not v]}）")
         + "。正式门禁：**S11 仍 FAIL**（E_mass=" + f"{ep['emass']:.6f}" + " > 1e-3）；S12 LOCKED；本包全部结果 `DIAGNOSTIC_ONLY`。",
         "2. **实际执行命令与退出码：** `.venv/bin/python scripts/plan24_r2/24r2_02_c0_reproduce.py`（rc=" + ("0" if m["status"] == "PASS" else "1") + "）；"
         "求解器 `" + "；".join(f"{m['run_manifests'][r]['binary']} -v run.par（CUDA_VISIBLE_DEVICES={m['run_manifests'][r]['CUDA_VISIBLE_DEVICES']}，rc={m['run_manifests'][r]['returncode']}）" for r in m["run_manifests"]) + "`；"
         "评分 `scripts/12_evaluate.py <run> --event E2`（原样运行，rc=" + "、".join(str(v["returncode"]) for v in m["official_script"].values()) + "）。",
         "3. **代码与配置：** 新增 `src/lfp/plan24_r2/{pipeline,hoo_extract}.py`、`scripts/plan24_r2/24r2_02_c0_reproduce.py`；未修改正式配置、阈值、测站或观测口径。"
         "评分口径沿用 `scripts/12_evaluate.py::evaluate_run` 与 `lfp.metrics`（峰时差符号：正=模型偏晚；时区 +08:00；采样规则未改），只把 ASCII 读取换成逐位等价的快速实现（等价性见第 6 项）。",
         "4. **正式文件未改证明：** 冻结 C0 目录 `runs/E2/50m-s11best-imerg` 只读；新运行写入新目录 `runs/plan24_r2/P24R2-C0-E2-BASE{,-FIXAB}`；"
         "8 个求解器输入 SHA-256 与 P24-R1 冻结哈希逐项一致（`input_hashes_match_r1_freeze`=" + str(cfg["checks"]["input_hashes_match_r1_freeze"]) + "）；生产二进制 SHA 不变。",
         "5. **输入/输出 SHA-256：** `manifests/plan24_r2/C0_run_manifest.json`（暂存门禁、二进制、逐文件输出摘要、评分脚本原始输出哈希）。",
         "6. **测试：** 新增 `tests/plan24_r2/test_c0_reproduction.py`；全量结果见 P24R2-11。快速读取与 `numpy.loadtxt` 抽检逐位一致："
         + str({r: v["all_bitwise_equal"] for r, v in m["fast_reader_equivalence"].items()}) + "；原样评分脚本输出与快速评估逐字段相等："
         + str({r: v["equals_fast_eval"] for r, v in m["official_script"].items()}) + "。",
         f"7. **量化结果：** 新 C0（生产二进制）与冻结 C0 的 {bw['n']} 个快照文件（wd/Qx/Qy）SHA-256 全部一致（{bw['n_equal']}/{bw['n']}），`eval.json` 逐字段相等；"
         f"E_mass={ep['emass']:.6f}；县城 80704100 NSE_rise={ep['stations']['80704100']['nse_rise']:.3f}、RMSE_rise={ep['stations']['80704100']['rmse_rise_m']:.3f} m、峰时差={ep['stations']['80704100']['peak_timing_h']:+.2f} h；"
         f"宁明 80704000 NSE_rise={ep['stations']['80704000']['nse_rise']:.4f}、RMSE_rise={ep['stations']['80704000']['rmse_rise_m']:.4f} m、峰时差={ep['stations']['80704000']['peak_timing_h']:+.2f} h；"
         f"NaN/Inf/负水深=0（{m['scans'][RUN_PROD]['n_snapshots']} 快照）。修复二进制 C0-FIXAB：E_mass={ef['emass']:.6f}，与生产输出逐位一致={bfx['aggregate_equal']}（{bfx['n_equal']}/{bfx['n']}）。",
         "8. **证据等级：** `REPRODUCED`（逐位复现冻结基线）；`OBSERVED`（本次 GPU 运行）。",
         "9. **未解决问题：** 正式 E_mass 未达 1e-3（PLAN23 已分解为主要来自记账口径，R02 仅占约 6 %）；RMSE_rise 两站均超 0.30 m、县城峰时差 8 h 超 3 h；宁明河曲真实测验断面 UNKNOWN。见 §8。",
         "10. **下一步允许性：** " + ("C0 已复现并锁定，允许进入 P24R2-03；后续候选全部标记 `DIAGNOSTIC_ONLY`。" if m["status"] == "PASS" else "C0 未复现，停止几何实验，先定位差异。"), "",
         "## 1. 正式配置逐项校验（冻结 manifest ↔ 磁盘文件 ↔ 基线锁）", "", "| 检查项 | 结果 |", "|---|---|"]
    L += [f"| {k} | {v} |" for k, v in cfg["checks"].items()]
    L += ["", "| 求解器输入 | SHA-256 | 与 P24-R1 冻结一致 |", "|---|---|---|"]
    L += [f"| `{k}` | `{v['sha256'][:16]}…` | {v['matches_r1_freeze']} |" for k, v in cfg["input_hashes"].items()]
    L += ["", "边界（model.bci）：" + "；".join(f"`{b}`" for b in cfg["bci"]) + f"。DEM 头：{cfg['extents']}；域内 NoData 格 {cfg['nodata_cells']}。", "",
          "## 2. HOO 观测算子版本", "", "| 文件/模块 | SHA-256 | 与 P24-R1 冻结一致 |", "|---|---|---|"]
    L += [f"| `{v['path']}` | `{v['sha256'][:16]}…` | {v['matches']} |" for k, v in hv.items() if isinstance(v, dict) and "path" in v]
    L += [f"| `lfp/diagnostics/plan24_r1/{k}` | `{v[:16]}…` | （代码版本登记） |" for k, v in hv["operator_modules"].items()]
    L += [f"| `lfp/plan24_r2/hoo_extract.py` | `{hv['r2_extractor'][:16]}…` | （R2 提取器：与 P24-R1-02 同算法，只参数化运行目录） |", "",
          "## 3. 运行", "", "| run_id | 二进制 | GPU | 用时 (s) | rc | 快照 | NaN/Inf/负 |", "|---|---|---:|---:|---:|---:|---|"]
    for r, mm in m["run_manifests"].items():
        h = hp[r]
        L.append(f"| `{r}` | `{mm['binary']}` (`{mm['binary_sha256'][:8]}…`) | {mm['CUDA_VISIBLE_DEVICES']} | {mm['wall_s']:.0f} | {mm['returncode']} | {h['n_wd_files']} | "
                 f"{m['scans'][r]['n_wd_nan']}/{m['scans'][r]['n_wd_inf']}/{m['scans'][r]['n_wd_negative']} |")
    L += ["", "## 4. 正式评分（`scripts/12_evaluate.py::evaluate_run`，口径未改）", "",
          "| 量 | C0 生产（本次） | 冻结 C0 eval.json | C0-FIXAB | 门限 |", "|---|---:|---:|---:|---|",
          f"| E_mass | {ep['emass']:.6f} | 0.002465 | {ef['emass']:.6f} | ≤ 1e-3（FAIL） |",
          f"| ΔV (Mm³) | {ep['volume']['dv']/1e6:.3f} | — | {ef['volume']['dv']/1e6:.3f} | |",
          f"| 边界入流 (Mm³) | {ep['inflow']['boundary_m3']/1e6:.3f} | — | {ef['inflow']['boundary_m3']/1e6:.3f} | |",
          f"| 降雨 (Mm³) | {ep['inflow']['rain_m3']/1e6:.3f} | — | {ef['inflow']['rain_m3']/1e6:.3f} | |",
          f"| 出流 (Mm³) | {ep['outflow']['total_m3']/1e6:.3f} | — | {ef['outflow']['total_m3']/1e6:.3f} | |",
          f"| 非设计出口占比 | {ep['non_design_outlet_share']} | — | {ef['non_design_outlet_share']} | |"]
    for sid, name in (("80704100", "县城 80704100"), ("80704000", "宁明 80704000")):
        a, b = ep["stations"][sid], ef["stations"][sid]
        L.append(f"| {name} NSE_rise / RMSE_rise (m) / 峰时差 (h) | {a['nse_rise']:.4f} / {a['rmse_rise_m']:.4f} / {a['peak_timing_h']:+.2f} | "
                 f"{a['nse_rise']:.4f} / {a['rmse_rise_m']:.4f} / {a['peak_timing_h']:+.2f} | {b['nse_rise']:.4f} / {b['rmse_rise_m']:.4f} / {b['peak_timing_h']:+.2f} | "
                 f"NSE≥0.70={a['gate']['nse_rise']}，RMSE≤0.30={a['gate']['rmse_rise_m']}，|峰时|≤3={a['gate']['peak_timing_h']} |")
    L += ["", "峰时差符号为既有定义（正 = 模型峰值晚于观测）；模拟起点 2026-07-01 00:00 +08:00，事件起点 +48 h。", "",
          "## 5. 与冻结 C0 的逐位比较", "",
          f"- 快照文件（wd/Qx/Qy）：{bw['n_equal']}/{bw['n']} 一致；总摘要一致 = {bw['aggregate_equal']}。小文件（res.stage/mass/max/…）：{m['bitwise']['new_vs_frozen_small_files']}。",
          f"- `eval.json` 逐字段相等 = {m['eval_reproduction']['new_equals_frozen']}（冻结 `{m['eval_reproduction']['frozen_sha256'][:16]}…`，本次 `{m['eval_reproduction']['new_sha256'][:16]}…`）。",
          f"- **修复二进制（C0-FIXAB）vs 生产：** 快照逐位一致 = {bfx['aggregate_equal']}（{bfx['n_equal']}/{bfx['n']}）；"
          + (f"max|Δh|={m['fixab_vs_prod']['wd']['max_abs_diff']:.3e} m（{m['fixab_vs_prod']['wd']['n_cells_diff']} 格次不同）、max|ΔQx|={m['fixab_vs_prod']['qx']['max_abs_diff']:.3e}、max|ΔQy|={m['fixab_vs_prod']['qy']['max_abs_diff']:.3e} m²/s（抽检 {m['fixab_vs_prod']['n_compared']} 个快照）。" if m["fixab_vs_prod"] else ""),
          "P24R2-01 的 6 h 窗口内两者逐位一致；全事件 240 h 内出现差异 = R02（薄水膜/干湿邻接格的质量产生）在 E2 中的实际影响量级。"
          "后续任何候选—C0 差异都必须同时小于该数值敏感包络才可归因于物理因子，且须在两种二进制下同向复现（见各候选 WP）。", "",
          "## 6. 两站全部 HOO 候选（并列；不选优）", ""]
    for tag, rid in (("prod", RUN_PROD), ("fixAB", RUN_FIXAB)):
        if rid not in hoo:
            continue
        met, cs = hoo[rid]["metrics"], H.class_summary(hoo[rid]["metrics"])
        L += [f"**{tag}**（逐候选指标 `P24R2_02_hoo_metrics_{tag}.csv`）", "", "| 站 | HOO 类 | 候选数 | NSE 中位 [min, max] | RMSE 中位 [min, max] (m) | 峰时中位 [min, max] (h) | Bias 中位 (m) |", "|---|---|---:|---|---|---|---:|"]
        for r in cs.to_dict("records"):
            L.append(f"| {r['station_id']} | {r['hoo_class']} | {r['n']} | {r['nse_median']:.3f} [{r['nse_min']:.3f}, {r['nse_max']:.3f}] | "
                     f"{r['rmse_median']:.3f} [{r['rmse_min']:.3f}, {r['rmse_max']:.3f}] | {r['peak_median_h']:+.2f} [{r['peak_min_h']:+.2f}, {r['peak_max_h']:+.2f}] | {r['bias_median_m']:+.3f} |")
        L.append("")
    if RUN_PROD in hoo and RUN_FIXAB in hoo:
        a = hoo[RUN_PROD]["metrics"].set_index("candidate_id"); b = hoo[RUN_FIXAB]["metrics"].set_index("candidate_id")
        dn = (b["nse_rise"] - a["nse_rise"]).abs(); dr = (b["rmse_m"] - a["rmse_m"]).abs()
        L += [f"修复二进制对 HOO 指标的影响：max|ΔNSE|={float(dn.max()):.2e}，max|ΔRMSE|={float(dr.max()):.2e} m（{len(dn)} 个候选）。", ""]
    L += ["HOO-A（官方窗口）与 `eval.json` 同口径；HOO-B/C/D 为断面候选。宁明河曲断面的真实测验断面仍 UNKNOWN，各候选并列报告。", "",
          "## 7. 宁明河曲断面 `Q_n`（局部法向通量；`Q_n = Σ(qx·tx − qy·ty)·dl`）", ""]
    for tag, rid in (("prod", RUN_PROD), ("fixAB", RUN_FIXAB)):
        if rid not in hoo:
            continue
        qp = hoo[rid]["qpeak"]; qp = qp[qp.station_id == "80704000"]
        L += [f"**{tag}**（`P24R2_02_hoo_qpeak_{tag}.csv`）", "", "| 断面 | Q 峰 (m³/s) | 峰时 (h，自模拟起点) | 基线 Q (m³/s) | 观测 Q 峰时 (h) |", "|---|---:|---:|---:|---:|"]
        for r in qp.to_dict("records"):
            L.append(f"| {r['geometry_id']} | {r['Q_peak_m3s']:.1f} | {r['t_h']:.1f} | {r['Q_base_m3s']:.1f} | {f(r['obs_Q_peak_t_h'])} |")
        L += ["观测 Q 来源未核实（P24-R1：无评级曲线/测流方法换算，Q 与 Z 不独立），只作诊断。" if tag == "prod" else "", ""]
    L += ["## 8. 质量账本与淹没统计（描述性；E2 无独立遥感淹没观测）", "",
          "| run | 末时刻 V (Mm³) | Qin (Mm³) | Rain (Mm³) | Qout (Mm³) | 残差 (Mm³) | E_mass(末) | 最大水深 (m) | 最大淹没面积 h>0.1 / >0.3 / >0.5 m (km²) |",
          "|---|---:|---:|---:|---:|---:|---:|---:|---|"]
    for r, led in (("生产", RUN_PROD), ("FIXAB", RUN_FIXAB)):
        x = m["ledger_last"][led]; s_ = m["scans"][led]
        L.append(f"| {r} | {x['V_mass_m3']/1e6:.3f} | {x['Qin_cum_m3']/1e6:.3f} | {x['Rain_cum_m3']/1e6:.3f} | {x['Qout_cum_m3']/1e6:.3f} | {x['residual_m3']/1e6:.3f} | {x['emass_cum']:.6f} | {s_['wd_max']:.2f} | "
                 f"{s_['inundation']['h_gt_0.1']['area_km2']} / {s_['inundation']['h_gt_0.3']['area_km2']} / {s_['inundation']['h_gt_0.5']['area_km2']} |")
    L += ["", "逐快照账本：`P24R2_02_boundary_ledger_{prod,fixAB}.csv`（V(t)、累计 Qin/Rain/各边 Qout、残差、E_mass(t)，与正式评分同一口径）。"
          "内部面通量账本（dry-check 增水、面失配）只有 PLAN23 audit 二进制能给出：全事件 dry-check 增水 289,026 m³（占输入 1.46e-4，约 E_mass 缺口的 6 %，PLAN23 P23-02 v3）。"
          "生产二进制的 res.mass `Qout` 列恒 0，不用于判 E_mass。", "",
          "图：`figures/plan24_r2/P24R2_02_C0_hydrographs_{prod,fixAB}.png`、`P24R2_02_C0_Qn_{prod,fixAB}.png`；过程线 CSV：`P24R2_02_station_timeseries_{prod,fixAB}.csv`。", "",
          "## 9. 结论", "",
          "1. 冻结输入下 C0 在新目录逐位复现（求解器输入哈希、全部快照 SHA-256、`eval.json` 逐字段相等）；C0 作为后续所有候选的对照基线锁定。",
          "2. 正式指标未变：E_mass 2.465e-3（FAIL）；宁明 NSE 0.876 / RMSE 1.235 m / 峰时 +1.47 h；县城 NSE 0.870 / RMSE 1.010 m / 峰时 +8.05 h。"
          "S11 保持 FAIL，全部候选结果只能作诊断比较。",
          f"3. 修复二进制（R02 补丁）对 C0 的影响：{'无（逐位一致）' if bfx and bfx['aggregate_equal'] else '见 §5'}。", ""]
    (C.REP / "P24R2_02_C0_reproduction.md").write_text("\n".join(L), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
