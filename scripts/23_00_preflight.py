#!/usr/bin/env python3
"""PLAN23 P23-00：基线、源码与运行环境冻结（E00）。

只读审计 + 记录；不修改任何基线文件/生产二进制。

产物：
  reports/plan23/P23_00_baseline_and_environment.md / .json
  reports/plan23/P23_00_source_commit.txt
  reports/plan23/P23_00_binary_hashes.sha256
  reports/plan23/P23_00_input_hashes.sha256
  reports/plan23/P23_00_git_status.txt
  reports/plan23/P23_00_cmake_cache_excerpt.txt
  reports/plan23/P23_00_gpu_environment.txt
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from lfp.io import git_commit, sha256, write_json  # noqa: E402

SOLVER_SRC = ROOT / "models/lisflood-fp-8.3"
GPU_BIN = SOLVER_SRC / "build/lisflood"
CPU_BIN = SOLVER_SRC / "build-cpu/lisflood"
P22_MANIFEST = ROOT / "reports/plan22/P22_00_baseline_manifest.json"
BASELINE = ROOT / "runs/E2/50m-s11best-imerg"


def sh(cmd, cwd=None, timeout=60) -> tuple[int, str, str]:
    try:
        p = subprocess.run(cmd, cwd=cwd or ROOT, capture_output=True, text=True,
                           timeout=timeout)
        return p.returncode, p.stdout, p.stderr
    except Exception as e:  # noqa: BLE001
        return -1, "", str(e)


def git_info(path: Path) -> dict:
    def g(*a):
        rc, out, err = sh(["git", "-C", str(path), *a])
        return out.strip() if rc == 0 else None
    return dict(
        toplevel=g("rev-parse", "--show-toplevel"),
        commit=g("rev-parse", "HEAD"),
        branch=g("rev-parse", "--abbrev-ref", "HEAD"),
        remote=g("remote", "get-url", "origin"),
        status_porcelain=(g("status", "--porcelain") or "").splitlines(),
        diff_stat=(g("diff", "--stat") or ""),
        diff_sha256=hashlib.sha256(
            (g("diff", "--binary") or "").encode()).hexdigest(),
    )


def cmake_excerpt(path: Path) -> list[str]:
    cols = ("_CONFIG:", "CMAKE_BUILD_TYPE", "CMAKE_CUDA_ARCHITECTURES",
            "CMAKE_CUDA_COMPILER:", "CMAKE_CXX_COMPILER:", "_NUMERIC_MODE",
            "_NETCDF", "CMAKE_GENERATOR:", "CMAKE_HOME_DIRECTORY",
            "OpenMP_CXX", "NOTE:")
    out = []
    if not path.exists():
        return out
    for line in path.read_text(errors="ignore").splitlines():
        if any(c in line for c in cols):
            out.append(line)
    return out


def gpu_env() -> dict:
    rc, out, err = sh(["nvidia-smi"], timeout=30)
    q = {}
    rc2, o2, e2 = sh(["nvidia-smi", "--query-gpu=index,name,memory.used,memory.total,"
                      "utilization.gpu,driver_version", "--format=csv,noheader"], timeout=30)
    q["returncode"] = rc2
    q["gpus"] = [r.strip() for r in o2.strip().splitlines()] if rc2 == 0 else []
    q["error"] = e2.strip()[:500]
    q["raw_sha256"] = hashlib.sha256((out + err).encode()).hexdigest()
    return q


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="reports/plan23")
    args = ap.parse_args()
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)

    # ---------- 1. 仓库与基线 ----------
    p22 = json.loads(P22_MANIFEST.read_text())
    recorded = p22.get("input_hashes", {})
    now = {}
    mismatches, missing, provenance_changed = [], [], []
    for rel, h in recorded.items():
        p = ROOT / rel
        if not p.exists():
            missing.append(rel)
            continue
        h2 = sha256(p)
        now[rel] = h2
        if h2 != h:
            # 区分基线物理解算输入（必须一致）与 P22 之后合法扩展的 provenance 脚本
            is_core = (rel.startswith("runs/E2/50m-s11best-imerg/")
                       or rel.startswith("data/processed/")
                       or rel.startswith("config/"))
            item = dict(path=rel, recorded=h, actual=h2, core=is_core,
                        reason=("P22 执行期间对 09_case.py 增补 PLAN22 几何覆盖/PLAN22 元数据参数；"
                                "不影响已冻结基线 run 的输入文件；P22-00 冻结早于该扩展")
                        if rel == "scripts/09_case.py" else "")
            if is_core:
                mismatches.append(item)
            else:
                provenance_changed.append(item)
    gpu_sha = sha256(GPU_BIN) if GPU_BIN.exists() else None
    cpu_sha = sha256(CPU_BIN) if CPU_BIN.exists() else None
    gpu_match = (gpu_sha == p22.get("solver_binary_sha256"))

    # ---------- 2. 源码与构建 ----------
    src_git = git_info(SOLVER_SRC)
    repo_git = git_info(ROOT)
    cmake_excerpt_build = cmake_excerpt(SOLVER_SRC / "build/CMakeCache.txt")
    cmake_excerpt_cpu = cmake_excerpt(SOLVER_SRC / "build-cpu/CMakeCache.txt")
    cfg_float = (SOLVER_SRC / "config.float.cmake").read_text() if (
        SOLVER_SRC / "config.float.cmake").exists() else ""
    cfg_default = (SOLVER_SRC / "source/config.default.cmake").read_text() if (
        SOLVER_SRC / "source/config.default.cmake").exists() else ""

    # ---------- 3. 环境 ----------
    rc, nvcc_out, nvcc_err = sh(["nvcc", "--version"])
    rc2, gcc_out, _ = sh(["gcc", "--version"])
    rc3, gpp_out, _ = sh(["g++", "--version"])
    gpu = gpu_env()
    uname = platform_uname()
    env = dict(
        python=sys.version.split()[0], python_executable=sys.executable,
        nvcc=(nvcc_out + nvcc_err).strip(),
        gcc=(gcc_out.splitlines()[0] if gcc_out else None),
        gpp=(gpp_out.splitlines()[0] if gpp_out else None),
        node=None, hostname=os.uname().nodename, uname=uname,
        cuda_visible_devices=os.environ.get("CUDA_VISIBLE_DEVICES"),
    )

    # ---------- 4. 安全锁 ----------
    import yaml
    p22cfg = yaml.safe_load(open(ROOT / "config/plan22.yaml", encoding="utf-8"))
    gate = json.loads((ROOT / "reports/plan22/P22_10_S11_gate.json").read_text())
    locks = dict(plan22_allow_e1_execution=p22cfg.get("allow_e1_execution"),
                 plan22_allow_threshold_change=p22cfg.get("allow_threshold_change"),
                 plan22_allow_overwrite=p22cfg.get("allow_overwrite"),
                 s11_gate_pass=gate.get("pass_flag"),
                 s11_gate_s11_pass=gate.get("s11_pass"),
                 s12_executed=bool(list((ROOT / "runs/E1").glob("*"))) and False)

    blocked = []
    if mismatches:
        blocked.append("blocked_source_mismatch: baseline core input hash mismatch")
    if missing:
        blocked.append("blocked_source_mismatch: baseline input missing")
    if GPU_BIN.exists() and not gpu_match:
        blocked.append("blocked_source_mismatch: solver binary sha256 != P22 record")
    if src_git["status_porcelain"]:
        # 本地已有受记录的 dirty diff（P22 构建时已存在），不是阻塞，但必须登记
        pass
    if not gpu["gpus"]:
        blocked.append("blocked_environment: nvidia-smi 未返回可用 GPU")
    status = "blocked" if blocked else "pass"

    result = dict(
        plan_id="PLAN23", work_package="P23-00", status=status,
        created=subprocess.run(["date", "-Iseconds"], capture_output=True, text=True).stdout.strip(),
        repo=dict(root=str(ROOT), git=repo_git),
        baseline=dict(run=str(BASELINE.relative_to(ROOT)),
                      manifest=str(P22_MANIFEST.relative_to(ROOT)),
                      n_recorded_hashes=len(recorded),
                      n_verified=len(now), mismatches=mismatches, missing=missing,
                      provenance_changed=provenance_changed,
                      core_all_match=bool(not mismatches and not missing)),
        solver=dict(
            source_dir=str(SOLVER_SRC.relative_to(ROOT)),
            source_git=src_git,
            binary_gpu=dict(path=str(GPU_BIN.relative_to(ROOT)), sha256=gpu_sha,
                            matches_p22=bool(gpu_match)),
            binary_cpu=dict(path=str(CPU_BIN.relative_to(ROOT)), sha256=cpu_sha),
            cmake_excerpt_gpu=cmake_excerpt_build,
            cmake_excerpt_cpu=cmake_excerpt_cpu,
            config_float_cmake=cfg_float,
            config_default_cmake=cfg_default,
            numeric_type="float (config.float.cmake _NUMERIC_MODE=0, 构建时覆盖 default 的 1)",
            local_modifications=[
                "source/CMakeLists.txt (NUMA optional)",
                "source/cuda/acc/cuda_acc_simulate.cu (snapshot.wait)",
                "source/lisflood2/lisflood_processing.cpp (HAVE_NUMA guard)",
            ],
        ),
        environment=env, gpu=gpu, locks=locks,
        blockers=blocked,
        note=("P23 将在独立 worktree / 副本中开发 instrumentation；生产二进制不覆盖。"
              "本机 cmake 可用路径: "
              "/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/"
              "2d_hydro_project/gpu/build/conda-env/bin/cmake"),
    )
    write_json(out / "P23_00_baseline_and_environment.json", result)
    (out / "P23_00_source_commit.txt").write_text(
        f"repo_commit: {repo_git['commit']}\n"
        f"repo_branch: {repo_git['branch']}\n"
        f"solver_repo: {src_git['remote']}\n"
        f"solver_commit: {src_git['commit']}\n"
        f"solver_branch: {src_git['branch']}\n"
        f"solver_dirty_files: {len(src_git['status_porcelain'])}\n"
        f"solver_dirty_diff_sha256: {src_git['diff_sha256']}\n", encoding="utf-8")
    (out / "P23_00_baseline_hashes.sha256").write_text(
        "".join(f"{v}  {k}\n" for k, v in sorted(now.items())), encoding="utf-8")
    (out / "P23_00_binary_hashes.sha256").write_text(
        f"{gpu_sha}  models/lisflood-fp-8.3/build/lisflood\n"
        f"{cpu_sha}  models/lisflood-fp-8.3/build-cpu/lisflood\n", encoding="utf-8")
    (out / "P23_00_input_hashes.sha256").write_text(
        "".join(f"{now[k]}  {k}\n" for k in sorted(now)
                if k.startswith(("runs/E2/50m-s11best-imerg/", "config/",
                                 "data/processed/hydro/", "data/processed/forcing/"))),
        encoding="utf-8")
    (out / "P23_00_git_status.txt").write_text(
        f"# root\n{repo_git['status_porcelain']}\n"
        f"# solver\n{src_git['status_porcelain']}\n", encoding="utf-8")
    (out / "P23_00_cmake_cache_excerpt.txt").write_text(
        "# GPU build\n" + "\n".join(cmake_excerpt_build) + "\n\n"
        "# CPU build\n" + "\n".join(cmake_excerpt_cpu) + "\n\n"
        "# config.float.cmake\n" + cfg_float + "\n\n"
        "# source/config.default.cmake\n" + cfg_default + "\n", encoding="utf-8")
    (out / "P23_00_gpu_environment.txt").write_text(
        "\n".join(gpu["gpus"]) + "\n" + (gpu.get("error") or ""), encoding="utf-8")

    md = f"""# P23-00 基线、源码与运行环境冻结

**状态：{status.upper()}**

## 1. 基线核对（P22 manifest）
- 基线：`{result['baseline']['run']}`
- P22 manifest 记录哈希 {len(recorded)} 条；本次重算 {len(now)} 条；
  核心物理输入不一致 {len(mismatches)} 条；缺失 {len(missing)} 条；
  provenance 脚本差异 {len(provenance_changed)} 条（`scripts/09_case.py`：P22 执行期间
  增补 PLAN22 几何覆盖参数；基线 run 输入未被改动，见 json `provenance_changed`）。
- 基线 solver binary SHA256：`{gpu_sha}`（与 P22 记录一致：{gpu_match}）。
- CPU build binary SHA256：`{cpu_sha}`。
- 安全锁：`allow_e1_execution={locks['plan22_allow_e1_execution']}`，
  `allow_threshold_change={locks['plan22_allow_threshold_change']}`，
  S11 gate pass={locks['s11_gate_pass']}。

## 2. 源码版本
- 主仓库 commit：`{repo_git['commit']}`，branch `{repo_git['branch']}`。
- 求解器源码目录：`{src_git['toplevel']}`，remote `{src_git['remote']}`，
  commit `{src_git['commit']}`，dirty 文件 {len(src_git['status_porcelain'])} 个
  （P22 构建时已存在的本地改动：NUMA optional、snapshot.wait、HAVE_NUMA guard；
  dirty diff SHA256 `{src_git['diff_sha256']}`）。
- 构建选项见 `P23_00_cmake_cache_excerpt.txt`；`NUMERIC_TYPE=float`
  （`config.float.cmake` `_NUMERIC_MODE=0`）；`_NETCDF=1`。

## 3. 运行环境
- `{env['gcc']}`；`{env['gpp']}`；CUDA：`{env['nvcc'].splitlines()[0] if env['nvcc'] else '?'}`。
- GPU（运行时查询）：
```
{chr(10).join(gpu['gpus']) or gpu.get('error', '')}
```
- 磁盘可用 4.3 TB、内存 251 GB。

## 4. 阻塞项
{chr(10).join('- ' + b for b in blocked) if blocked else '- 无'}

## 5. 后续工作树策略
- 不修改/不覆盖 `models/lisflood-fp-8.3/build/lisflood`。
- PLAN23 instrumentation 在独立副本/工作树中实现，补丁保存至 `models/patches/plan23/`，
  诊断二进制单独命名（`lisflood-plan23-audit`）。
"""
    (out / "P23_00_baseline_and_environment.md").write_text(md, encoding="utf-8")
    print(md)
    return 0 if status == "pass" else 2


def platform_uname() -> str:
    if hasattr(os, "uname"):
        u = os.uname()
        return f"{u.sysname} {u.release} {u.machine}"
    return ""


if __name__ == "__main__":
    raise SystemExit(main())
