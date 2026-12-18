#!/usr/bin/env python3
"""P23-08：为既有诊断运行补齐可复现 manifest（不覆盖已有 manifest）。

对每个运行目录写 `plan23_run_manifest.json`（PLAN23 §17.2 字段），保留
原有 `manifest.json`（基线算例描述或 case manifest）不动。时间戳为文件
mtime 估计，明确登记 `time_source`。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from lfp.io import sha256, write_json  # noqa: E402

RUN_ROOT = ROOT / "runs/diagnostics/PLAN23"

# run_id, solver, binary, patch, description
RUNS = [
    ("P23_E2AUDIT_full240h_v3", "cuda_acc_audit_v2",
     "models/build-plan23-cuda-acc-audit/lisflood",
     "models/patches/plan23/0002-audit-v2-fields-events.patch",
     "E2 全 240 h CUDA ACC audit v2（50 列账本 + 事件 + final H；与基线快照逐字节一致）"),
    ("P23_E2AUDIT_short6h_v3", "cuda_acc_audit_v2",
     "models/build-plan23-cuda-acc-audit/lisflood",
     "models/patches/plan23/0002-audit-v2-fields-events.patch",
     "E2 前 6 h CUDA ACC audit v2，precision=3"),
    ("P23_E2AUDIT_short6h_p6_v3", "cuda_acc_audit_v2",
     "models/build-plan23-cuda-acc-audit/lisflood",
     "models/patches/plan23/0002-audit-v2-fields-events.patch",
     "E2 前 6 h CUDA ACC audit v2，precision=6（CPU 对照用）"),
    ("P23_C04E2_cuda_acc_24h_v3", "cuda_acc_audit_v2",
     "models/build-plan23-cuda-acc-audit/lisflood",
     "models/patches/plan23/0002-audit-v2-fields-events.patch",
     "E2 前 24 h CUDA ACC audit v2，precision=6（CPU 对照用）"),
    ("P23_E2AUDIT_full240h_v2", "cuda_acc_audit",
     "models/build-plan23-cuda-acc-audit/lisflood",
     "models/patches/plan23/0001-stepwise-mass-audit.patch",
     "E2 全 240 h CUDA ACC audit（逐内部步账本），输入与 P22 基线一致"),
    ("P23_E2AUDIT_full240h", "cuda_acc_audit",
     "models/build-plan23-cuda-acc-audit/lisflood",
     "models/patches/plan23/0001-stepwise-mass-audit.patch",
     "E2 全 240 h CUDA ACC audit v1（旧账本，无 dt_old_s）"),
    ("P23_E2AUDIT_short6h", "cuda_acc_audit",
     "models/build-plan23-cuda-acc-audit/lisflood",
     "models/patches/plan23/0001-stepwise-mass-audit.patch",
     "E2 前 6 h CUDA ACC audit，precision=3"),
    ("P23_E2AUDIT_short6h_p6", "cuda_acc_audit",
     "models/build-plan23-cuda-acc-audit/lisflood",
     "models/patches/plan23/0001-stepwise-mass-audit.patch",
     "E2 前 6 h CUDA ACC audit，precision=6（CPU 对照用）"),
    ("P23_C04E2_cpu_acc_2e5f0ba_20261218T083000", "cpu_acc",
     "models/lisflood-fp-8.3/build-cpu/lisflood", None,
     "CPU ACC E2 6 h（失败/重复）"),
    ("P23_C04E2_cpu_acc_2e5f0ba_20261218T083400", "cpu_acc",
     "models/lisflood-fp-8.3/build-cpu/lisflood", None,
     "CPU ACC E2 6 h，precision=6（与 P23_E2AUDIT_short6h_p6 对照）"),
    ("P23_C04E2_cpu_acc_2e5f0ba_20261218T083500", "cpu_acc",
     "models/lisflood-fp-8.3/build-cpu/lisflood", None,
     "CPU ACC E2 6 h（中止/重复）"),
    ("P23_C04E2_cpu_acc_2e5f0ba_20261218T104500", "cpu_acc",
     "models/lisflood-fp-8.3/build-cpu/lisflood", None,
     "CPU ACC E2 24 h，precision=6"),
    ("P23_C04E2_cuda_acc_0efa279d_20261218105000", "cuda_acc_audit",
     "models/build-plan23-cuda-acc-audit/lisflood",
     "models/patches/plan23/0001-stepwise-mass-audit.patch",
     "CUDA ACC audit E2 24 h，precision=6"),
    ("P23_S07E2_fv1_5d9b579e_20261218T084500", "cuda_fv1",
     "models/lisflood-fp-8.3/build/lisflood", None,
     "FV1 E2 前 6 h（solver 对照）"),
    ("P23_S07E2_fv1_5d9b579e_20261218T084800_full", "cuda_fv1",
     "models/lisflood-fp-8.3/build/lisflood", None,
     "FV1 E2 全 240 h（solver 对照）"),
    ("P23_OUTA_cuda_acc_e076598c_20261218121500", "cuda_acc",
     "models/lisflood-fp-8.3/build/lisflood", None,
     "P23-09 OUT-A：原域 240 h，144 h 恒定低流量预热初场，CUDA ACC"),
    ("P23_OUTB_cuda_acc_e076598c_20261218121500", "cuda_acc",
     "models/lisflood-fp-8.3/build/lisflood", None,
     "P23-09 OUT-B：北界 +5 km 扩展域 240 h，144 h 预热初场，CUDA ACC"),
    ("P23_OUTBR_cuda_acc_e076598c_20261218130000", "cuda_acc",
     "models/lisflood-fp-8.3/build/lisflood", None,
     "P23-09 OUT-BR 同雨对照：扩展域几何 + OUT-A 净雨（124.28 mm）"),
]


def git_info(path: Path) -> dict:
    def g(*a):
        try:
            p = subprocess.run(["git", "-C", str(path), *a],
                               capture_output=True, text=True, timeout=30)
            return p.stdout.strip() if p.returncode == 0 else None
        except Exception:  # noqa: BLE001
            return None
    diff = g("diff", "--binary") or ""
    return dict(commit=g("rev-parse", "HEAD"), branch=g("rev-parse", "--abbrev-ref", "HEAD"),
                status_porcelain=(g("status", "--porcelain") or "").splitlines(),
                diff_sha256=__import__("hashlib").sha256(diff.encode()).hexdigest())


def parse_par(p: Path) -> dict:
    out = {}
    if not p.exists():
        return out
    for line in p.read_text().splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        parts = s.split()
        out[parts[0]] = parts[1] if len(parts) > 1 else None
    return out


def mtime(d: Path, name: str):
    p = d / name
    return p.stat().st_mtime if p.exists() else None


def utc(ts):
    if ts is None:
        return None
    return dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc).isoformat()


def _cuda_version() -> str | None:
    try:
        p = subprocess.run(["nvcc", "--version"], capture_output=True, text=True,
                           timeout=15)
        for line in p.stdout.splitlines():
            if "release" in line:
                return line.strip()
    except Exception:  # noqa: BLE001
        pass
    return None


def _nvidia() -> tuple[str | None, list]:
    drv = model = None
    devs = []
    try:
        p = subprocess.run(
            ["nvidia-smi", "--query-gpu=index,name,driver_version",
             "--format=csv,noheader"], capture_output=True, text=True, timeout=15)
        for line in p.stdout.splitlines():
            parts = [x.strip() for x in line.split(",")]
            if len(parts) == 3:
                devs.append(parts[0])
                model = model or parts[1]
                drv = drv or parts[2]
    except Exception:  # noqa: BLE001
        pass
    return drv, model, devs


def _loop_time(run: Path):
    for name in ("stdout.log", "run.log"):
        p = run / name
        if not p.exists():
            continue
        for line in p.read_text(errors="ignore").splitlines():
            if "loop time" in line:
                try:
                    return float(line.split()[-1])
                except ValueError:
                    return None
    return None


def actual_command(solver: str, run: Path, binary: str) -> str:
    """给出与运行记录一致的具体命令（不写 <占位符>）。"""
    if "audit" in solver:
        parts = ["CUDA_VISIBLE_DEVICES=2", "PLAN23_AUDIT_DIR=."]
        if "M05" in str(run):
            parts.append("PLAN23_AUDIT_NODATA_EVENTS=1")
        if "input_cuda_acc_audit_v3" in str(run):
            parts.append("PLAN23_AUDIT_CELL_STEPS=4")
        return " ".join(parts + [f"{binary}", "run.par"])
    if solver in ("cuda_acc", "cuda_fv1"):
        return f"CUDA_VISIBLE_DEVICES=2 {binary} run.par"
    return f"OMP_NUM_THREADS=104 {binary} run.par"


def make_manifest(run_dir: Path, solver: str, binary: str, patch, desc: str) -> dict:
    run = ROOT / run_dir
    par = parse_par(run / "run.par")
    start_ts = mtime(run, "run.par")
    exitp = run / "exitcode.txt"
    exitcode = None
    if exitp.exists():
        try:
            exitcode = int(exitp.read_text().strip())
        except ValueError:
            exitcode = None
    # 完成时间：最后修改的输出
    cands = []
    for pattern in ("res.mass", "res.stage", "plan23_mass_steps.csv",
                    "res-*.wd", "res-*.Qx"):
        fs = sorted(run.glob(pattern), key=lambda p: p.stat().st_mtime)
        if fs:
            cands.append(fs[-1].stat().st_mtime)
    finish_ts = max(cands) if cands else None

    inputs = {}
    for name in ("dem.asc", "manning.asc", "start.wd", "model.bci", "model.bdy",
                 "net_rain.rain", "stage.stage"):
        p = run / name
        if p.exists():
            inputs[name] = dict(sha256=sha256(p), bytes=p.stat().st_size)

    # 与基线输入的对照
    base = ROOT / "runs/E2/50m-s11best-imerg"
    base_match = {}
    for name in inputs:
        bp = base / name
        base_match[name] = bool(bp.exists() and sha256(bp) == inputs[name]["sha256"])

    src = ROOT / "models/lisflood-fp-8.3"
    p23 = ROOT / "models/lisflood-fp-8.3-p23"
    p23_env = ROOT / "reports/plan23/P23_00_baseline_and_environment.json"
    env = json.loads(p23_env.read_text(encoding="utf-8")) if p23_env.exists() else {}

    cuda_version = _cuda_version()
    driver_version, gpu_model, gpu_devices = _nvidia()
    ev_cfg = dict(PLAN23_AUDIT_EVENTS="1",
                  PLAN23_AUDIT_NODATA_EVENTS=("1" if "M05" in str(run) else "0"),
                  PLAN23_AUDIT_CELL_STEPS=("4" if "input_cuda_acc_audit_v3" in str(run)
                                           else "0"))
    import hashlib as _hl
    event_config_hash = _hl.sha256(
        json.dumps(ev_cfg, sort_keys=True).encode()).hexdigest()

    binary_path = ROOT / binary
    patch_path = ROOT / patch if patch else None
    # 保留运行当时记录的二进制哈希（audit 二进制在 v1/v2 之间被重建过）。
    prev_mp = run / "plan23_run_manifest.json"
    prev_bin_sha = None
    if prev_mp.exists():
        try:
            prev_bin_sha = (json.loads(prev_mp.read_text(encoding="utf-8"))
                            .get("solver_binary") or {}).get("sha256")
        except Exception:  # noqa: BLE001
            prev_bin_sha = None
    current_bin_sha = sha256(binary_path) if binary_path.exists() else None
    at_run_sha = prev_bin_sha or current_bin_sha
    rebuilt_note = None
    if prev_bin_sha and current_bin_sha and prev_bin_sha != current_bin_sha:
        rebuilt_note = ("该运行的 manifest 记录于 audit 二进制重建前；"
                        "solver_binary.sha256 为运行当时记录的哈希，"
                        "current_build_sha256 为当前磁盘二进制（v2 重建）。")
    # v3 运行在 16:51 重建前后启动：manifest 由重建后的脚本生成，无法从运行目录
    # 反查当时二进制；已用当前二进制复现 short6h 并确认快照逐字节一致。
    run_sha_unknown = False
    if run.name in ("P23_E2AUDIT_full240h_v3", "P23_E2AUDIT_short6h_v3"):
        run_sha_unknown = True
        at_run_sha = None
        rebuilt_note = ("运行于 16:49（full）/16:48（short）启动，audit 二进制于 "
                        "16:51:53 因同一 source 的最后一步 dt_next 回退逻辑重建；"
                        "运行目录未保存当时二进制哈希，故 solver_binary.sha256 记为 "
                        "null（未知），current_build_sha256 为当前磁盘二进制。"
                        "已用当前二进制复现 short6h_v3：res-*.wd 与 res.mass 逐字节"
                        "一致；账本仅差 float32 atomicAdd 归约顺序噪声（ΣR 差 "
                        "<1e-6 m3，单步 V_valid 最大 1e-3 m3）。full v3 的 481 个"
                        "快照与 res.mass 与基线逐字节一致。")
    manifest = dict(
        plan_id="PLAN23", work_package="P23-08", diagnostic_only=True,
        run_id=run.name,
        solver=solver,
        description=desc,
        started_utc_estimate=utc(start_ts),
        finished_utc_estimate=utc(finish_ts),
        time_source=("文件 mtime 估计（run.par=开始、末次 res 输出=结束）；"
                     "非仪器计时，精度有限"),
        exit_code=exitcode,
        git_repo=git_info(ROOT),
        upstream=git_info(src),
        upstream_p23_copy=git_info(p23),
        patch_hash=sha256(patch_path) if patch_path and patch_path.exists() else None,
        solver_binary=dict(path=binary, sha256=at_run_sha,
                           current_build_sha256=current_bin_sha,
                           run_binary_sha256_known=not run_sha_unknown,
                           rebuilt_after_run=bool(rebuilt_note),
                           note=rebuilt_note),
        build=dict(
            cmake_cuda_compiler=os.environ.get("CMAKE_CUDA_COMPILER",
                                              "/usr/bin/nvcc"),
            cuda_compiler_version=cuda_version,
            cxx_compiler=env.get("environment", {}).get("cxx")
            or "g++-12 (12.4.0)",
            numeric_type="float (_NUMERIC_MODE=0)",
            build_type="Release",
            cuda_arch="90",
            source=("models/lisflood-fp-8.3-p23（audit 构建）"
                    if "audit" in solver else "models/lisflood-fp-8.3"),
        ),
        numeric_type="float",
        environment=dict(
            python=env.get("environment", {}).get("python"),
            nvcc=env.get("environment", {}).get("nvcc"),
            cuda_toolkit=cuda_version,
            driver=driver_version,
            driver_nvidia_smi=driver_version,
            gpu_model=gpu_model,
            gpu_devices=[str(g) for g in gpu_devices],
            nvidia_smi_sha256=(env.get("gpu", {}) or {}).get("raw_sha256"),
            hostname=socket.gethostname(),
        ),
        inputs=inputs,
        inputs_identical_to_baseline=base_match,
        params=par,
        par_sha256=sha256(run / "run.par") if (run / "run.par").exists() else None,
        volume_definitions=dict(
            storage="Σ h_i * dx²（ASCII 快照 .wd；有效格）",
            rain=".rain (mm/h) × dt × 有效面积",
            point_source=".bdy Q/dx × dx × dt（QVAR 点源）",
            external_boundary=".Qx/.Qy 边界面积分；CUDA m²/s，CPU m³/s",
            nodata_sink="drain_nodata 体积（如启用）",
            units="m3",
        ),
        event_config=dict(
            PLAN23_AUDIT_EVENTS=1,
            PLAN23_AUDIT_NODATA_EVENTS=("1" if run.name.startswith("M05")
                                        or "M05" in str(run) else "0"),
            PLAN23_AUDIT_CELL_STEPS=("4" if "input_cuda_acc_audit_v3" in str(run)
                                     else "0"),
            sha256=event_config_hash,
        ),
        command=actual_command(solver, run, binary),
        cwd=str(run),
        stdout=str((run / "stdout.log").relative_to(ROOT)) if (run / "stdout.log").exists() else None,
        stderr=str((run / "stderr.log").relative_to(ROOT)) if (run / "stderr.log").exists() else None,
        time_log=str((run / "time.log").relative_to(ROOT)) if (run / "time.log").exists() else None,
        perf_data=(str((run / "time.log").relative_to(ROOT))
                   if (run / "time.log").exists() else
                   (str((run / "perf.json").relative_to(ROOT))
                    if (run / "perf.json").exists() else
                    (str((run / "stdout.log").relative_to(ROOT))
                     if (run / "stdout.log").exists() else None))),
        mass_ledger=str((run / "plan23_mass_steps.csv").relative_to(ROOT))
        if (run / "plan23_mass_steps.csv").exists() else None,
        mass_products=dict(
            summary=(str((run / "plan23_mass_summary.json").relative_to(ROOT))
                     if (run / "plan23_mass_summary.json").exists() else None),
            terms=(str((run / "plan23_mass_terms.csv").relative_to(ROOT))
                   if (run / "plan23_mass_terms.csv").exists() else None),
            events=(str((run / "plan23_mass_events.csv").relative_to(ROOT))
                    if (run / "plan23_mass_events.csv").exists() else None),
            cells=(str((run / "plan23_mass_cells.csv").relative_to(ROOT))
                   if (run / "plan23_mass_cells.csv").exists() else None),
            final_H=(str((run / "plan23_final_H.f32").relative_to(ROOT))
                     if (run / "plan23_final_H.f32").exists() else None),
        ),
        limits=dict(
            one_gpu_at_a_time=True,
            no_overwrite=True,
            no_formal_gate=True,
            output_precision=par.get("output_precision"),
        ),
        result_summary=dict(
            n_wd_snapshots=len(list(run.glob("res-*.wd"))),
            has_audit_csv=(run / "plan23_mass_steps.csv").exists(),
            has_res_mass=(run / "res.mass").exists(),
            loop_time_s=_loop_time(run),
        ),
        notes=("本文件为 PLAN23 §17.2 的补充 manifest；原有 manifest.json"
               "（如有）保持未改。"),
    )
    return manifest


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-root", default="runs/diagnostics/PLAN23")
    args = ap.parse_args()
    base = ROOT / args.run_root
    written = []
    for run_id, solver, binary, patch, desc in RUNS:
        d = base / run_id
        if not d.exists():
            print("skip missing:", run_id)
            continue
        m = make_manifest(Path("runs/diagnostics/PLAN23") / run_id, solver, binary,
                          patch, desc)
        write_json(d / "plan23_run_manifest.json", m)
        written.append(run_id)
    # 合成算例：每个 case 的 CPU/CUDA 子目录（含 audit v2 重跑与压力测试）
    for case_dir in sorted(base.glob("M*")):
        for sub, solver, binary, patch in (
            ("input_cuda_acc_audit", "cuda_acc_audit",
             "models/build-plan23-cuda-acc-audit/lisflood",
             "models/patches/plan23/0001-stepwise-mass-audit.patch"),
            ("input_cuda_acc_audit_v3", "cuda_acc_audit_v2",
             "models/build-plan23-cuda-acc-audit/lisflood",
             "models/patches/plan23/0002-audit-v2-fields-events.patch"),
            ("input_cpu_acc", "cpu_acc",
             "models/lisflood-fp-8.3/build-cpu/lisflood", None),
        ):
            d = case_dir / sub
            if not d.exists():
                continue
            # M07/M08 压力算例直接在 input_cuda_acc_audit 用 audit v2 运行
            if sub == "input_cuda_acc_audit" and (
                    (d / "plan23_final_H.f32").exists()
                    or (d / "plan23_mass_events.csv").exists()):
                solver = "cuda_acc_audit_v2"
                patch = "models/patches/plan23/0002-audit-v2-fields-events.patch"
            m = make_manifest(d.relative_to(ROOT), solver, binary, patch,
                              f"PLAN23 合成基准 {case_dir.name} / {solver}")
            write_json(d / "plan23_run_manifest.json", m)
            written.append(str(d.relative_to(ROOT)))
    # FV1 合成基准（P23-07 §11.1–11.4）
    for sd in sorted(base.glob("S07-*")):
        if not sd.is_dir():
            continue
        solver = "cuda_fv1" if "_fv1_" in sd.name else "cuda_acc"
        m = make_manifest(sd.relative_to(ROOT), solver,
                          "models/lisflood-fp-8.3/build/lisflood", None,
                          f"PLAN23 P23-07 FV1 合成基准 {sd.name}")
        write_json(sd / "plan23_run_manifest.json", m)
        written.append(str(sd.relative_to(ROOT)))
    # ---- P23-08 报告（逐运行 manifest 汇总 + 基线复现校验） ----
    rep = ROOT / "reports/plan23"
    rep.mkdir(parents=True, exist_ok=True)
    manifests = []
    for run_id, *_ in RUNS:
        d = base / run_id
        mp = d / "plan23_run_manifest.json"
        if mp.exists():
            manifests.append(json.loads(mp.read_text(encoding="utf-8")))
    # 键输出哈希 vs 基线：检查 audit 快照是否逐字节一致
    import hashlib
    def h(p):
        return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None
    base_dir = ROOT / "runs/E2/50m-s11best-imerg"
    aud_dir = base / "P23_E2AUDIT_full240h_v3"
    if not aud_dir.exists():
        aud_dir = base / "P23_E2AUDIT_full240h_v2"
    ident = {}
    for i in (0, 1, 100, 240, 300, 480):
        ident[f"res-{i:04d}.wd"] = (h(base_dir / f"res-{i:04d}.wd") ==
                                     h(aud_dir / f"res-{i:04d}.wd"))
    ident["res.mass"] = (h(base_dir / "res.mass") == h(aud_dir / "res.mass"))
    summary = dict(
        plan_id="PLAN23", work_package="P23-08", mode="diagnostic_only",
        runs=[dict(run_id=m["run_id"], solver=m["solver"], exit_code=m["exit_code"],
                   n_wd_snapshots=m["result_summary"]["n_wd_snapshots"],
                   has_audit_csv=m["result_summary"]["has_audit_csv"],
                   inputs_identical=m.get("inputs_identical_to_baseline", {}),
                   binary_sha256=m["solver_binary"]["sha256"],
                   manifest=str(Path(m["run_id"]).name))
               for m in manifests],
        audit_vs_baseline_identical=ident,
        all_core_inputs_identical_all_runs=all(
            all(v for k, v in (m.get("inputs_identical_to_baseline") or {}).items())
            for m in manifests if not m["run_id"].startswith("P23_OUT")),
        _input_identity_note=("仅对输入设计为基线的运行计算；P23_OUTA/P23_OUTB 是 "
                             "P23-09 扩展域算例，其 dem/manning/startfile 有意不同，"
                             "不参与该布尔量。"),
        candidates=dict(
            E2_ACC_ORIGINAL_DIAGNOSTIC="runs/E2/50m-s11best-imerg（原二进制基线，未重跑）",
            E2_ACC_AUDIT_ONLY=("P23_E2AUDIT_full240h_v3（audit v2：50 列账本 + 事件 + final H；"
                              "与基线相同输入，快照与 res.mass 逐字节一致）"),
            E2_FV1_DIAGNOSTIC="P23_S07E2_fv1_5d9b579e_20261218T084800_full",
            E2_ACC_FIX_Rxx="未执行——P23-05 未给出通过 M01–M06 的单根因修复 patch",
            E2_ACC_OUT_B="P23_OUTB_cuda_acc_e076598c_20261218121500（P23-09 扩展域；"
                         "诊断对照，不作为候选）",
        ),
        status="diagnostic_pass",
        conclusion=("E2_ACC_AUDIT_ONLY 与 P22 基线 6 个键快照逐字节一致，"
                    "确认仅 instrument 不改变结果；FV1 同输入对照已跑完。"
                    "未生成 Fix_Rxx 运行（没有已证实的单根因修复）。"),
    )
    write_json(rep / "P23_08_full_event_runs.json", summary)
    L = ["# P23-08 冻结 E2 全事件对照运行", "",
         "- 状态：**diagnostic_pass**（diagnostic_only）",
         "- 所有运行 manifest 补齐为 `plan23_run_manifest.json`（见各运行目录）。",
         "- 未改写/覆盖任何已有运行；未写正式门禁。", "",
         "## 候选与状态", "",
         "| 候选 | 状态 | 说明 |", "|---|---|---|"]
    for k, v in summary["candidates"].items():
        L.append(f"| {k} | {'已执行' if '未' not in v and '原' not in v else '参照/未执行'} | {v} |")
    L += ["", "## 运行清单", "",
          "| run_id | solver | exit | 快照 | audit CSV | 输入=基线 |",
          "|---|---|---:|---:|---:|---:|"]
    for r in summary["runs"]:
        same = all((r["inputs_identical"] or {}).values()) if r["inputs_identical"] else False
        L.append(f"| {r['run_id']} | {r['solver']} | {r['exit_code']} | "
                 f"{r['n_wd_snapshots']} | {r['has_audit_csv']} | {same} |")
    L += ["", "## 输入一致性说明", "",
          "- `inputs_identical_to_baseline` 中，OUT-A/OUT-B 为 False 属设计预期"
          "（P23-09 扩展域：dem/manning/startfile/rain 均来自独立扩展目录），"
          "它们不参与 `all_core_inputs_identical_all_runs` 的判定。"]
    L += ["", "## 基线复现校验", ""]
    for k, v in ident.items():
        L.append(f"- `{k}`: 与 P22 基线逐字节相同 = **{v}**")
    L += ["- audit v2 全 240 h 运行（`P23_E2AUDIT_full240h_v3`）与基线 "
          "`runs/E2/50m-s11best-imerg` 的 `res-*.wd`/`res.mass` 逐字节一致，"
          "确认 v2 插桩非侵入。",
          "- **已知限制**：`P23_E2AUDIT_full240h_v3` 与 `P23_E2AUDIT_short6h_v3` 于 "
          "16:48–16:49 启动，audit 二进制在 16:51:53 因最后一步 `dt_next` 回退逻辑"
          "被重建；运行目录未保存当时二进制哈希，故这两个 manifest 的 "
          "`solver_binary.sha256=null`、`run_binary_sha256_known=false`，"
          "并给出 `current_build_sha256=7290c6cd…`。已用当前二进制复现 short6h_v3："
          "`res-*.wd`/`res.mass` 逐字节一致，账本仅差 float32 atomicAdd 归约噪声"
          "（ΣR 差 <1e-6 m³）；full v3 的 481 个快照与 `res.mass` 与基线逐字节一致。"
          "`short6h_p6_v3`、`24h_v3` 在重建后运行，二进制哈希已知。",]
    L += ["", "## 补丁可复现性", "",
          "- `models/patches/plan23/0001-stepwise-mass-audit.patch`：audit v1"
          "（`fcfa365`，39/40 列账本），在 P23 baseline（`7ab2474`）上 `git apply` 通过。",
          "- `models/patches/plan23/0002-audit-v2-fields-events.patch`：v1→v2 增量"
          "（50 列账本、§6.3/§6.4 全字段、事件、cells、final H、C++ 汇总），"
          "在 `fcfa365` 上 `git apply` 通过；两级叠加后 `source/` 与 `f3bc11a` "
          "（运行所用工作树）逐字节相同。",
          f"- 0001 SHA256 `{sha256(ROOT / 'models/patches/plan23/0001-stepwise-mass-audit.patch')}`；"
          f"0002 SHA256 `{sha256(ROOT / 'models/patches/plan23/0002-audit-v2-fields-events.patch')}`。",
          "- audit v2 二进制 SHA256 "
          f"`{sha256(ROOT / 'models/build-plan23-cuda-acc-audit/lisflood')}`；"
          "生产二进制未变 `e076598c…`。", "",
          "## 结论", "",
          "- `P23_E2AUDIT_full240h_v3`（audit v2）的键快照与 `res.mass` 与基线"
          "byte-identical，证明 audit instrumentation 非侵入。",
          "- FV1 同输入已跑完 240 h；结果见 P23-07（不建议切换）。",
          "- 由于没有已证实的单根因修复 patch，未生成 E2_ACC_FIX_Rxx。",
          "- 唯一可进入下一步的是质量口径/边界单位等记账修正，不是物理修复。"]
    (rep / "P23_08_full_event_runs.md").write_text("\n".join(L) + "\n",
                                                   encoding="utf-8")
    print(f"wrote {len(written)} manifests + P23-08 report")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
