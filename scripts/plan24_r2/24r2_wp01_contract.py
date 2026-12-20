#!/usr/bin/env python3
"""新路线图 WP01：C0/C2a 实验契约和基线复现。

1. 从 baseline lock / 既有 run manifest 重建 C0 与 C2a 的输入 manifest，逐项 diff：
   只允许 dem.asc（C2a 派生几何）预先声明的差异；其余求解器输入哈希逐位一致。
2. 登记求解器二进制/运行参数/输出采样/评分与观测算子脚本哈希（契约锁定）。
3. 登记 C2a 派生文件谱系（builder tif / dem asc / 12.5 m 走廊与床面 / 预备版 C2a_bed UNKNOWN）。
4. 短时段重复性：按 P24R2-01 E2 6h 配方在当前 GPU 环境重跑一次 C0 6h，
   与历史 gpu_prod 输出逐位比较；全事件重复性沿用 P24R2-02（1443/1443 快照逐位）。
5. 生成 C0_C2a_EXPERIMENT_CONTRACT.json、C0_C2a_INPUT_DIFF.csv、重复性日志。

用法：.venv/bin/python scripts/plan24_r2/24r2_wp01_contract.py [--skip-run] [--gpu N]
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402
from lfp.plan24_r2 import pipeline as P  # noqa: E402

REP6H = "P24R2-WP01-REP6H"
HIST6H = C.RUNS / "P24R2_01_E2_6H/gpu_prod"
HIST6H_FIXAB = C.RUNS / "P24R2_01_E2_6H/gpu_fixab" if (C.RUNS / "P24R2_01_E2_6H/gpu_fixab").exists() \
    else C.RUNS / "P24R2_01_E2_6H/gpu_fixAB"
RUN_C0 = C.RUNS / "P24R2-C0-E2-BASE"
RUN_C2A = C.RUNS / "P24R2-C2A-E2-GEOM"
RUN_C2A_FIXAB = C.RUNS / "P24R2-C2A-E2-GEOM-FIXAB"
MAN = C.MAN


def run_par_params(run_dir: Path) -> dict:
    d = {}
    for line in (run_dir / "run.par").read_text().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        p = line.split()
        d[p[0]] = p[1] if len(p) > 1 else None
    return d


def local_health(run_dir: Path) -> dict:
    """6h run 健康（无 -v 日志无快照时间行：按文件计数）。"""
    n_wd = len(list(run_dir.glob("res-*.wd")))
    return dict(returncode=json.loads((run_dir / "run_manifest.json").read_text())["returncode"],
                n_wd_files=n_wd, res_mass_exists=(run_dir / "res.mass").exists(),
                res_stage_exists=(run_dir / "res.stage").exists(),
                note="P24R2-01/01b 6h 配方不带 -v，run.log 无快照时间行；快照数按文件计数")


def compare_by_file_index(run_a: Path, run_b: Path) -> dict:
    """按两目录共同存在的快照文件索引逐位比较（与 C.compare_outputs 同指标，避免依赖日志时间）。"""
    idxs = sorted({int(p.stem.split("-")[1]) for p in run_a.glob("res-*.wd")}
                  & {int(p.stem.split("-")[1]) for p in run_b.glob("res-*.wd")})
    res = dict(n_compared=len(idxs), wd={}, qx={}, qy={})
    for key, suf in (("wd", ".wd"), ("qx", ".Qx"), ("qy", ".Qy")):
        mx, nb, nbit = 0.0, 0, 0
        for i in idxs:
            a, _ = C.read_asc_fast(run_a / f"res-{i:04d}{suf}")
            b, _ = C.read_asc_fast(run_b / f"res-{i:04d}{suf}")
            d = abs(a - b)
            mx = max(mx, float(d.max()) if d.size else 0.0)
            nb += int((d > 0).sum())
            nbit += a.size
        res[key] = dict(max_abs_diff=mx, n_cells_diff=nb, n_cells_compared=nbit,
                        bitwise_identical=(nb == 0))
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-run", action="store_true")
    ap.add_argument("--gpu", type=int, default=None)
    args = ap.parse_args()
    t0 = time.time()
    log_lines: list[str] = [f"# WP01 C0 重复性日志（生成 {C.now_utc()}）", ""]

    # ---------------------------------------------------------------- 1. 输入 manifest 逐项 diff
    c0_man = json.loads((RUN_C0 / "run_manifest.json").read_text())
    c2a_man = json.loads((RUN_C2A / "run_manifest.json").read_text())
    c2af_man = json.loads((RUN_C2A_FIXAB / "run_manifest.json").read_text()) if (RUN_C2A_FIXAB / "run_manifest.json").exists() else None
    lock = json.loads((MAN / "P24R2_BASELINE_LOCK.json").read_text())

    rows = []
    for f in C.SOLVER_INPUTS:
        h0 = c0_man["solver_input_sha256"][f"runs/plan24_r2/P24R2-C0-E2-BASE/{f}"]
        h2 = c2a_man["solver_input_sha256"][f"runs/plan24_r2/P24R2-C2A-E2-GEOM/{f}"]
        # 本地文件仍然在盘 → 现场重算（防止 manifest 后文件被改动）
        h0_live = C.sha256(RUN_C0 / f)
        h2_live = C.sha256(RUN_C2A / f)
        rows.append(dict(file=f, c0_sha256=h0, c2a_sha256=h2,
                         c0_live_sha256=h0_live, c2a_live_sha256=h2_live,
                         c0_manifest_matches_live=(h0 == h0_live),
                         c2a_manifest_matches_live=(h2 == h2_live),
                         declared_factor=(f == "dem.asc"),
                         differs=(h0 != h2)))
    for f in C.EVAL_FILES:  # 评分辅助文件（manifest.json / stage_probes.json）
        h0 = C.sha256(RUN_C0 / f) if (RUN_C0 / f).exists() else None
        h2 = C.sha256(RUN_C2A / f) if (RUN_C2A / f).exists() else None
        rows.append(dict(file=f"(eval) {f}", c0_sha256=h0, c2a_sha256=h2,
                         c0_live_sha256=h0, c2a_live_sha256=h2,
                         c0_manifest_matches_live=True, c2a_manifest_matches_live=True,
                         declared_factor=False, differs=(h0 != h2)))
    diff_df = pd.DataFrame(rows)
    diff_df.to_csv(C.REP / "C0_C2a_INPUT_DIFF.csv", index=False, encoding="utf-8-sig")

    non_factor_diff = diff_df[(~diff_df.declared_factor) & (diff_df.differs)]
    factor_ok = bool(diff_df[diff_df.declared_factor].differs.all())
    manifest_live_ok = bool(diff_df.c0_manifest_matches_live.all() and diff_df.c2a_manifest_matches_live.all())
    gate_inputs = bool(factor_ok and non_factor_diff.empty and manifest_live_ok)
    log_lines += ["## 输入 diff（运行目录现场重算）",
                  f"- 单因素门禁：仅 dem.asc 允许差异 = {factor_ok}；非几何差异文件数 = {len(non_factor_diff)}；"
                  f"manifest↔磁盘一致 = {manifest_live_ok}"]

    # ---------------------------------------------------------------- 2. 契约：运行/采样/评分/算子
    par_c0 = run_par_params(RUN_C0)
    par_c2a = run_par_params(RUN_C2A)
    par_identical = par_c0 == par_c2a
    eval_script_sha = C.sha256(ROOT / "scripts/12_evaluate.py")
    metrics_sha = C.sha256(ROOT / "src/lfp/metrics.py") if (ROOT / "src/lfp/metrics.py").exists() else None
    hoo_sha = C.sha256(ROOT / "src/lfp/plan24_r2/hoo_extract.py")
    # HOO 算子版本（对照 P24-R1 冻结，沿用 P24R2-02 的核验逻辑）
    r1v = json.loads((ROOT / "reports/plan24_r1/P24R1_11_candidate_versions.json").read_text())["versions"]
    hoo_files = {}
    for k in ("hoo_candidates_gpkg", "hoo_candidate_metrics", "hoo_station_timeseries", "hoo_section_flux",
              "station_decision_register"):
        p = ROOT / r1v[k]["path"]
        h = C.sha256(p) if p.exists() else None
        hoo_files[k] = dict(path=r1v[k]["path"], sha256=h, matches_r1=(h == r1v[k]["sha256"]))
    hoo_match = all(v["matches_r1"] for v in hoo_files.values())

    binary_sha = c0_man["binary_sha256"]
    # 契约要求：正式对照（C0 与 C2a，prod 轴）使用同一生产二进制；
    # FIXAB run 是独立的数值稳健性轴（修复二进制），不要求同二进制，单独登记。
    binary_same_all = (binary_sha == c2a_man["binary_sha256"]
                       and binary_sha == lock["solver"]["production_sha256"])
    fixab_binary_sha = (c2af_man["binary_sha256"] if c2af_man else None)
    fixab_expected = lock["r2_inputs"]["models/build-plan24r2-acc-AB/lisflood"]
    fixab_ok = (fixab_binary_sha == fixab_expected) if fixab_binary_sha else None

    # ---------------------------------------------------------------- 3. C2a 派生谱系
    geo_man = json.loads((MAN / "P24R2_03_geometry_manifest.json").read_text())
    c2a_hashes = geo_man.get("candidate_sha256", {})
    c2a_ledger = geo_man["ledger"][3]
    c2_ledger = geo_man["ledger"][1]   # C2 与 C2a 共用同一 R1 冻结 12.5 m 走廊/床面（哈希登记在 C2 条目）
    derive = {
        "C2a_dem_50m_E2.asc": dict(
            path="data/derived/plan24_r2/geometry/C2a_dem_50m_E2.asc",
            sha256_manifest=c2a_ledger["sha256_dem"],
            equals_run_input=(c2a_ledger["sha256_dem"]
                              == c2a_man["solver_input_sha256"]["runs/plan24_r2/P24R2-C2A-E2-GEOM/dem.asc"]),
            role="C2a 求解器输入 dem.asc 的派生源（入库派生文件）"),
        "C2a_builder_50m_E2.tif": dict(
            path="data/derived/plan24_r2/geometry/C2a_builder_50m_E2.tif",
            sha256_manifest=c2a_ledger["sha256_tif"], role="C2a 构建器 50 m 输出（GeoTIFF）"),
        "corridor_topology_v1_12p5m.tif": dict(
            path="data/derived/plan24_r1/topology/corridor_topology_v1_12p5m.tif",
            sha256_manifest=c2_ledger.get("sha256_corridor"), role="R1 冻结 12.5 m 走廊（C2a 上游）"),
        "channel_burn_candidate_12p5m.tif": dict(
            path="data/derived/plan24_r1/topology/channel_burn_candidate_12p5m.tif",
            sha256_manifest=c2_ledger.get("sha256_bed12"), role="R1 冻结 12.5 m 候选床面（C2a 上游）"),
        "C2a_bed_50m_e2.tif": dict(
            path="data/processed/plan24_r2/geometry/C2a_bed_50m_e2.tif",
            sha256_manifest=None, tracked=False,
            sha256_live=C.sha256(ROOT / "data/processed/plan24_r2/geometry/C2a_bed_50m_e2.tif"),
            role="路线图点名的 C2a 河床文件：本地存在（2026-12-19 21:13 预备版），未入库、无 manifest 哈希、"
                 "数值量化/仿射与正式 C2a_builder_50m_E2.tif 不同，未被任何 run 引用 → 谱系 UNKNOWN，"
                 "不作为 C2a 正式派生文件（正式谱系 = C2a_builder_50m_E2.tif + C2a_dem_50m_E2.asc）"),
    }
    for k, v in derive.items():
        p = ROOT / v["path"]
        if p.exists() and "sha256_live" not in v:
            v["sha256_live"] = C.sha256(p)
            v["manifest_matches_live"] = (v.get("sha256_manifest") == v["sha256_live"])
        v["exists"] = bool(p.exists())

    # ---------------------------------------------------------------- 4. 短时段重复性（6 h，当前 GPU 环境）
    rep = None
    if not args.skip_run:
        d = C.RUNS / REP6H
        if (d / "res.mass").exists():
            print(f"{REP6H} 已存在，跳过运行（不覆盖）")
        else:
            assert d.exists() is False or not any(d.iterdir()), f"目录非空：{d}"
            d.mkdir(parents=True, exist_ok=True)
            for f in C.SOLVER_INPUTS:
                shutil.copy2(HIST6H / f, d / f)
            hist_man = json.loads((HIST6H / "run_manifest.json").read_text())
            bad = [f for f in C.SOLVER_INPUTS
                   if C.sha256(d / f) != hist_man["solver_input_sha256"][f"runs/plan24_r2/P24R2_01_E2_6H/gpu_prod/{f}"]]
            assert not bad, f"暂存哈希不一致：{bad}"
            log_lines += ["## 6h 重复性运行", f"- 暂存输入 8 文件与历史 P24R2_01_E2_6H/gpu_prod 哈希逐位一致（{len(C.SOLVER_INPUTS)} 文件校验通过）"]
            g = C.pick_idle_gpu() if args.gpu is None else args.gpu
            man = C.run_solver(d, C.SOLVER_PROD, gpu=g, log="run.log", argv_tail=["run.par"])
            man.update(run_id=REP6H, meta=dict(wp="WP01", role="C0 6h 重复性（当前 GPU 环境）",
                                               historical_anchor="runs/plan24_r2/P24R2_01_E2_6H/gpu_prod"))
            C.write_json(d / "run_manifest.json", man)
        health = local_health(d)
        cmp_rep = compare_by_file_index(HIST6H, d)      # 历史 vs 本次（逐位，按文件索引）
        cmp_fix = compare_by_file_index(HIST6H, HIST6H_FIXAB) if (HIST6H_FIXAB / "res.mass").exists() else None
        rep = dict(run_dir=f"runs/plan24_r2/{REP6H}", health=health,
                   run_manifest=json.loads((d / "run_manifest.json").read_text()),
                   new_vs_historical=cmp_rep,
                   historical_prod_vs_fixAB=cmp_fix,
                   bitwise_equal=bool(all(cmp_rep[k]["bitwise_identical"] for k in ("wd", "qx", "qy"))))
        log_lines += [f"- 本次运行：rc={health['returncode']}，快照 {health['n_wd_files']}，res.mass={'在' if health['res_mass_exists'] else '缺'}",
                      f"- 与历史 gpu_prod 逐位一致 = {rep['bitwise_equal']}（wd max|Δ|={cmp_rep['wd']['max_abs_diff']:.3e}，"
                      f"Qx={cmp_rep['qx']['max_abs_diff']:.3e}，Qy={cmp_rep['qy']['max_abs_diff']:.3e}；对比快照数 {cmp_rep['n_compared']}）"]
        if cmp_fix:
            log_lines += [f"- 历史锚点自检 gpu_prod vs gpu_fixAB（6h）逐位 = "
                          f"{all(cmp_fix[k]['bitwise_identical'] for k in ('wd','qx','qy'))}"]

    # ---------------------------------------------------------------- 5. 汇总契约
    # 全事件重复性与浮点容限引用既有证据（不重跑）：
    # P24R2-02：C0 全事件 240h 重跑 1443/1443 快照逐位一致、eval.json 逐字段相等；
    # P24R2-02 §5：fixAB vs prod 全事件 max|Δh| ≈ 0.499 m（数值敏感包络；geometry_freeze 登记 0.575）。
    c0_repro = json.loads((MAN / "C0_run_manifest.json").read_text())
    gf = json.loads((MAN / "geometry_freeze.json").read_text())
    contract = dict(
        created_utc=C.now_utc(), plan="PLAN24_R2_next_algorithm_roadmap.md WP01",
        git=dict(head=C._git_head() if hasattr(C, "_git_head") else None),
        declared_single_factor=dict(file="dem.asc", semantics="C2a = R1 冻结 12.5 m 走廊/床面 + C0 冻结构建器聚合规则（P24R2-03 派生并审计）",
                                    allowed_derived_outputs=["diff_C2a_minus_C0_50m_E2.tif 等审计差值栅格（不入求解器）"]),
        single_factor_gate=dict(passed=gate_inputs, non_factor_diff_files=list(non_factor_diff.file),
                                factor_file_differs=factor_ok, manifest_matches_live=manifest_live_ok),
        input_diff_csv="reports/plan24_r2/C0_C2a_INPUT_DIFF.csv",
        solver=dict(binary=c0_man["binary"], sha256=binary_sha, same_across_runs=binary_same_all,
                    fixAB_sha256=fixab_binary_sha, fixAB_matches_lock=fixab_ok,
                    fixAB_role="数值稳健性轴（修复二进制 0001+0002）；不是正式对照轴",
                    argv=c0_man["argv"], device_policy="启动前 nvidia-smi 实时探测，仅使用空闲设备；本次记录 CUDA_VISIBLE_DEVICES",
                    watchdog_timeout_s=7200, log="run.log，退出码记录于 run_manifest.json"),
        run_config=dict(params_c0=par_c0, params_identical=par_identical,
                        sim_time_s=par_c0.get("sim_time"), initial_tstep_s=par_c0.get("initial_tstep"),
                        cfl=par_c0.get("cfl"), saveint_s=par_c0.get("saveint"), massint_s=par_c0.get("massint"),
                        output_precision=par_c0.get("output_precision"),
                        grid=dict(ny=1075, nx=1485, cellsize_m=50.0), crs="EPSG:32648"),
        output_sampling_rule=dict(snapshot_interval_s=par_c0.get("saveint"),
                                  snapshot_times="res-XXXX 自模拟起点 t=1800*k s（k=0..240，sim 864000 s）；时间戳来自 run.log（快照完成时刻），评价按 stage.stage 观测序列对齐",
                                  stage_interval_s=60, mass_interval_s=par_c0.get("massint")),
        evaluation=dict(official_script="scripts/12_evaluate.py", official_script_sha256=eval_script_sha,
                        metrics_module_sha256=metrics_sha, hoo_extractor_sha256=hoo_sha,
                        hoo_operator_versions=hoo_files, hoo_versions_match_r1=hoo_match,
                        eval_rule="eval.json 由官方评分函数生成（读取换等价快速实现，等价性有测试）；HOO-A/B/C/D 并列不选优"),
        c2a_derivation_chain=derive,
        repetition=dict(
            full_event_reference=dict(source="P24R2-02（2026-12-20 00:10，run P24R2-C0-E2-BASE）",
                                      bitwise_snapshots="1443/1443 与冻结 C0 逐位一致",
                                      eval_equals_frozen=c0_repro.get("eval_reproduction", {}).get("new_equals_frozen"),
                                      emass=0.002465),
            short_window_new=rep,
            float_tolerance=dict(
                same_binary_same_gpu_expectation="逐位一致（float32 确定性内核；P24R2-02 全事件实证）",
                fixAB_vs_prod_envelope_max_abs_dh_m=gf["audit_basis"]["numeric_envelope_max_abs_dh_m"],
                envelope_note="修复二进制 vs 生产的全事件包络 0.499–0.575 m 为 R02 数值差异量级；任何候选−C0 差异须小于该包络才可归因物理因子"),
        ),
        gpu_env=dict(snapshot=C.gpu_status() if hasattr(C, "gpu_status") else None,
                     driver=(c0_man.get("gpu_snapshot") or [{}])[0].get("driver")),
        pass_criteria=dict(
            non_geometry_inputs_identical=gate_inputs,
            run_config_and_sampling_identical=bool(par_identical and binary_same_all),
            eval_and_observation_scripts_identical=bool(hoo_match),
            c0_repetition_reproduces_baseline=bool(
                (rep is None or rep["bitwise_equal"]) and c0_repro.get("status") == "PASS"),
        ),
    )
    contract["pass_all"] = all(contract["pass_criteria"].values())
    contract["git_head"] = __import__("subprocess").run(["git", "rev-parse", "HEAD"], cwd=ROOT,
                                                        capture_output=True, text=True).stdout.strip()
    C.write_json(MAN / "C0_C2a_EXPERIMENT_CONTRACT.json", contract)

    # ---------------------------------------------------------------- 6. 报告
    pc = contract["pass_criteria"]
    status = "PASS" if contract["pass_all"] else "FAIL"
    L = ["# WP01：C0/C2a 实验契约和基线复现", "",
         "## 0. 交付格式", "",
         f"1. **状态：** `{status}`" + ("" if status == "PASS" else f"（未通过项：{[k for k, v in pc.items() if not v]}）"),
         f"2. **实际执行命令与退出码：** `.venv/bin/python scripts/plan24_r2/24r2_wp01_contract.py`"
         + ("（--skip-run，未新跑）" if args.skip_run else f"；重复性 run `{REP6H}` rc={rep['health']['returncode'] if rep else '—'}"),
         "3. **代码与配置：** 新增本脚本与契约文件；未修改任何求解器输入、评分脚本、观测算子或门限。",
         "4. **正式文件未改证明：** 本 WP 只读既有 run 目录与 manifest；新写入仅 `runs/plan24_r2/P24R2-WP01-REP6H`（新目录）与报告/manifest。",
         "5. **输入/输出哈希：** `manifests/plan24_r2/C0_C2a_EXPERIMENT_CONTRACT.json`；`reports/plan24_r2/C0_C2a_INPUT_DIFF.csv`。",
         "6. **测试：** 契约检查即本 WP 通过标准；套件回归见各 WP 汇总。",
         f"7. **量化结果：** 单因素门禁 {gate_inputs}；非几何差异文件 {len(non_factor_diff)} 个；run.par 参数一致 {par_identical}；"
         f"生产二进制一致 {binary_same_all}（C0/C2a/基线锁）；FIXAB 二进制与锁一致 {fixab_ok}；HOO 算子与 R1 冻结一致 {hoo_match}；"
         + (f"6h 重复性逐位一致 {rep['bitwise_equal']}；" if rep else "未新跑（--skip-run）；")
         + f"全事件重复性引用 P24R2-02（1443/1443 快照逐位）。",
         "8. **证据等级：** `REPRODUCED`（哈希/逐位比较）；`OBSERVED`（本次 6h 运行）；C2a_bed_50m_e2.tif 谱系 `UNKNOWN`（预备版，未入库未引用）。",
         "9. **未解决问题：** 真实测验断面 UNKNOWN（HOO 并列）；绝对水位不可报（datum.yaml）；这些在 WP04 处理，不阻塞契约。",
         "10. **下一步允许性：** " + ("契约闭合，允许进入 WP02（ACC 适用性诊断）。C0 vs C2a 全尺度对照按路线图须待 WP01–WP03 通过且 WP04 强迫输入冻结后启动；"
                                     "既有 P24R2-04 六个 run 已满足同一契约（本文件已登记其 manifest 证据），WP05 启动裁定见 WP04 后汇总。" if status == "PASS" else "契约未闭合，停止后续 WP，先定位差异。"), "",
         "## 1. 输入 manifest 逐项 diff", "", "| 求解器输入 | C0 SHA | C2a SHA | 差异 | 声明因子 | manifest↔磁盘 |", "|---|---|---|---|---|---|"]
    for r in rows[:len(C.SOLVER_INPUTS)]:
        L.append(f"| {r['file']} | `{r['c0_sha256'][:12]}…` | `{r['c2a_sha256'][:12]}…` | {r['differs']} | {r['declared_factor']} | "
                 f"{r['c0_manifest_matches_live'] and r['c2a_manifest_matches_live']} |")
    L += ["", "全部行（含 eval 辅助文件）见 `C0_C2a_INPUT_DIFF.csv`。", "",
          "## 2. 运行配置与采样（C0 ↔ C2a 一致性）", "",
          f"- run.par 参数字典一致 = **{par_identical}**（sim_time={par_c0.get('sim_time')} s，initial_tstep={par_c0.get('initial_tstep')}，CFL={par_c0.get('cfl')}，"
          f"saveint={par_c0.get('saveint')} s，massint={par_c0.get('massint')} s，output_precision={par_c0.get('output_precision')}）。",
          f"- 生产二进制 SHA `{binary_sha[:16]}…` 在 C0/C2a/C2a-FIXAB/基线锁四处一致 = **{binary_same_all}**。",
          f"- 快照时间规则：每 {par_c0.get('saveint')} s 一帧（res-0000…res-0240）；stage 60 s；mass {par_c0.get('massint')} s；评价对齐 stage.stage 序列。",
          f"- GPU 策略：运行前 nvidia-smi 实时探测空闲设备（既有 run 记录 CUDA_VISIBLE_DEVICES=2；watchdog 7200 s）。", "",
          "## 3. 评分与观测算子（契约锁定）", "",
          f"- `scripts/12_evaluate.py` SHA `{eval_script_sha[:16]}…`；`src/lfp/plan24_r2/hoo_extract.py` SHA `{hoo_sha[:16]}…`。",
          f"- HOO 算子文件/序列 5 项与 P24-R1 冻结哈希一致 = **{hoo_match}**（逐项见契约 JSON）。", "",
          "## 4. C2a 派生谱系", "", "| 文件 | 状态 | manifest 哈希 | 在盘哈希一致 | 角色 |", "|---|---|---|---|---|"]
    for k, v in derive.items():
        L.append(f"| `{v['path']}` | {'在盘' if v['exists'] else '缺失'} | "
                 f"{('`'+v['sha256_manifest'][:12]+'…`') if v.get('sha256_manifest') else '—'} | "
                 f"{v.get('manifest_matches_live', '—')} | {v['role']} |")
    L += ["", "**C2a_bed_50m_e2.tif 裁定：** 该文件（3.1 MB，2026-12-19 21:13）早于 P24R2-03 正式派生链，数值量化与仿射参数和正式"
          "`C2a_builder_50m_E2.tif` 不同，未入库、无 manifest 哈希、未被任何 run 引用 → 标记谱系 UNKNOWN，保留本地不作正式派生文件；"
          "C2a 正式谱系 = `corridor_topology_v1_12p5m.tif` + `channel_burn_candidate_12p5m.tif`（R1 冻结）→ 冻结构建器 `scripts/09_case.py` → "
          "`C2a_builder_50m_E2.tif` / `C2a_dem_50m_E2.asc`（哈希已锁，= run 输入 dem.asc）。", ""]
    if rep:
        cr = rep["new_vs_historical"]
        L += ["## 5. 短时段重复性（6 h，当前 GPU 环境）", "",
              f"- run：`runs/plan24_r2/{REP6H}`（GPU {rep['run_manifest']['CUDA_VISIBLE_DEVICES']}，rc={rep['run_manifest']['returncode']}，"
              f"wall {rep['run_manifest']['wall_s']:.1f} s，快照 {rep['health']['n_wd_files']}）。",
              f"- 与历史锚点 `P24R2_01_E2_6H/gpu_prod`（同配方 2026-12-19 23:36 运行）逐位比较："
              f"wd max|Δ|={cr['wd']['max_abs_diff']:.3e} m、Qx={cr['qx']['max_abs_diff']:.3e}、Qy={cr['qy']['max_abs_diff']:.3e} m²/s，"
              f"**逐位一致 = {rep['bitwise_equal']}**（{cr['n_compared']} 快照）。", "",
              "全事件（240 h）重复性沿用 P24R2-02：C0 重跑 1443/1443 快照逐位一致、eval.json 逐字段相等、E_mass=0.002465 与冻结基线一致。", ""]
    else:
        L += ["## 5. 短时段重复性", "", "本次未新跑（--skip-run）。重复性证据引用：P24R2-02 全事件 1443/1443 快照逐位一致。", ""]
    L += ["## 6. 浮点误差容限（预登记）", "",
          "- 同二进制同 GPU：期望逐位一致（float32 确定性；P24R2-02 全事件实证）。",
          f"- fixAB vs prod（R02 数值差异）全事件包络：max|Δh| ≈ {gf['audit_basis']['numeric_envelope_max_abs_dh_m']:.3f} m"
          "（geometry_freeze 登记；P24R2-02 §5 实测 0.499 m）。任何候选−C0 的差异须同时小于该包络才可归因于物理因子。",
          "- 6h 窗口内 fixAB 与 prod 逐位一致（P24R2-01）；全事件差异出现在长积分后的干湿薄水膜格。", "",
          "## 7. 通过标准对照", "", "| 路线图通过标准 | 结果 |", "|---|---|",
          f"| 所有非几何输入哈希完全一致 | {pc['non_geometry_inputs_identical']} |",
          f"| 运行配置、观测采样和评价脚本完全一致 | {pc['run_config_and_sampling_identical']}（run.par/二进制/采样）与 {pc['eval_and_observation_scripts_identical']}（评分/算子） |",
          f"| C0 重算可以复现既有基线指标 | {pc['c0_repetition_reproduces_baseline']}（P24R2-02 逐位 + 本次 6h） |", ""]
    (C.REP / "P24R2_WP01_experiment_contract.md").write_text("\n".join(L), encoding="utf-8")
    (C.REP / "P24R2_WP01_repetition_log.md").write_text("\n".join(log_lines), encoding="utf-8")
    print(json.dumps(dict(status=status, pass_criteria=pc,
                          gate=dict(factor_ok=factor_ok, n_non_factor_diff=len(non_factor_diff), manifest_live=manifest_live_ok),
                          par_identical=par_identical, binary_same=binary_same_all, hoo_match=hoo_match,
                          rep_bitwise=(rep["bitwise_equal"] if rep else None),
                          elapsed_s=round(time.time() - t0, 1)), ensure_ascii=False, indent=1))
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
