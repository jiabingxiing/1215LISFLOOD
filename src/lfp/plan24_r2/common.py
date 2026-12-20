"""PLAN24-R2 公共工具：哈希、GPU 实时探测、求解器运行、单因素暂存门禁、评估入口。

约定（与 PLAN24-R2 §1/§5 一致）：
* 正式输入只读；任何候选只写入 runs/plan24_r2/<RUN_ID>/ 独立目录；
* 单因素门禁：除“允许变化的文件”外，所有求解器输入的 SHA-256 必须与 C0 冻结基线逐位一致；
* 求解器运行串行；启动前读取 nvidia-smi，只使用实时空闲设备，不终止他人进程。
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
RUNS = ROOT / "runs/plan24_r2"
FIG = ROOT / "figures/plan24_r2"
DATA = ROOT / "data/processed/plan24_r2"

C0 = ROOT / "runs/E2/50m-s11best-imerg"            # 冻结 E2 C0 基线（只读）
SOLVER_PROD = ROOT / "models/lisflood-fp-8.3/build/lisflood"
SOLVER_CPU = ROOT / "models/lisflood-fp-8.3/build-cpu/lisflood"
SOLVER_AUDIT = ROOT / "models/build-plan23-cuda-acc-audit/lisflood"
SOLVER_FIX_A = ROOT / "models/build-plan24r2-acc-A/lisflood"     # +0001 零初始化 dt_field
SOLVER_FIX_AB = ROOT / "models/build-plan24r2-acc-AB/lisflood"   # +0002 逐面唯一 limiter

# 求解器实际读取的输入（run.par 引用）；manifest.json/stage_probes.json 供评估脚本使用
SOLVER_INPUTS = ["dem.asc", "manning.asc", "start.wd", "model.bci", "model.bdy",
                 "net_rain.rain", "run.par", "stage.stage"]
EVAL_FILES = ["manifest.json", "stage_probes.json"]
RESOLUTION_M = 50.0


# ---------------------------------------------------------------- 哈希 / JSON
def sha256(path: Path | str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def sha256_many(paths) -> dict[str, str | None]:
    out = {}
    for p in paths:
        p = Path(p)
        out[str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p)] = (
            sha256(p) if p.is_file() else None)
    return out


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=_json_default),
                    encoding="utf-8")


def _json_default(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, Path):
        return str(o)
    raise TypeError(f"not serialisable: {type(o)}")


def sh(cmd: list[str] | str, cwd: Path | None = None) -> tuple[int, str]:
    p = subprocess.run(cmd, cwd=cwd or ROOT, shell=isinstance(cmd, str),
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return p.returncode, p.stdout.decode("utf-8", "replace").strip()


# ---------------------------------------------------------------- Git / 环境
def git_state() -> dict:
    out = {}
    for k, cmd in [("branch", "git rev-parse --abbrev-ref HEAD"),
                   ("head", "git rev-parse HEAD"),
                   ("master", "git rev-parse master"),
                   ("origin_master", "git rev-parse origin/master"),
                   ("plan24_r1", "git rev-parse plan24-r1"),
                   ("origin_plan24_r1", "git rev-parse origin/plan24-r1")]:
        out[k] = sh(cmd)[1]
    out["r1_is_ancestor_of_head"] = sh("git merge-base --is-ancestor origin/plan24-r1 HEAD")[0] == 0
    rc, log = sh("git log --oneline --decorate -8")
    out["log"] = log
    out["status_short"] = sh("git status --short --branch")[1]
    return out


def env_versions() -> dict:
    libs = {}
    for m in ["numpy", "scipy", "pandas", "rasterio", "geopandas", "shapely", "pyproj",
              "matplotlib", "yaml", "pyarrow", "numba", "pytest"]:
        try:
            libs[m] = __import__(m).__version__
        except Exception:  # pragma: no cover
            libs[m] = None
    return dict(python=sys.version.split()[0], platform=sys.platform,
                nvcc=sh("nvcc --version | tail -1")[1], libraries=libs)


# ---------------------------------------------------------------- GPU
def gpu_status() -> list[dict]:
    """实时读取 nvidia-smi（不照抄历史）。"""
    q = ("nvidia-smi --query-gpu=index,uuid,name,memory.used,memory.total,utilization.gpu,"
         "driver_version --format=csv,noheader,nounits")
    rc, txt = sh(q)
    gpus = []
    if rc != 0:
        return gpus
    for line in txt.splitlines():
        p = [x.strip() for x in line.split(",")]
        gpus.append(dict(index=int(p[0]), uuid=p[1], name=p[2], mem_used_mib=int(p[3]),
                         mem_total_mib=int(p[4]), util_pct=int(p[5]), driver=p[6]))
    return gpus


def gpu_processes() -> list[str]:
    rc, txt = sh("nvidia-smi --query-compute-apps=gpu_uuid,pid,process_name,used_memory "
                 "--format=csv,noheader")
    return txt.splitlines() if rc == 0 else []


def pick_idle_gpu(prefer: list[int] | None = None, max_mem_mib: int = 2000,
                  max_util: int = 10) -> int:
    """返回实时空闲设备序号；候选不空闲则抛错（不排队、不杀进程）。"""
    gpus = {g["index"]: g for g in gpu_status()}
    for idx in (prefer or [2, 3]):
        g = gpus.get(idx)
        if g and g["mem_used_mib"] <= max_mem_mib and g["util_pct"] <= max_util:
            return idx
    raise RuntimeError(f"无空闲 GPU（候选 {prefer}）：{gpus}")


# ---------------------------------------------------------------- 求解器运行
def snapshot_times(run_dir: Path) -> np.ndarray:
    ts = []
    for line in (run_dir / "run.log").read_text(errors="ignore").splitlines():
        m = re.search(r"Writing snapshot at t=([0-9.]+)", line)
        if m:
            ts.append(float(m.group(1)))
    return np.asarray(ts, float)


def snapshot_times_h(run_dir: Path) -> np.ndarray:
    """快照时刻（小时，自模拟起点）；求解器日志的 t 为秒。"""
    return snapshot_times(run_dir) / 3600.0


def run_solver(run_dir: Path, binary: Path, gpu: int | None = 2, log: str = "run.log",
               env_extra: dict | None = None, argv_tail: list[str] | None = None,
               timeout_s: float | None = 7200) -> dict:
    """串行运行一次求解器；目录已有 res.mass 即拒绝覆盖；写 run_manifest.json。"""
    run_dir = Path(run_dir)
    if (run_dir / "res.mass").exists():
        raise FileExistsError(f"已有 res.mass，拒绝覆盖：{run_dir}")
    env = dict(os.environ)
    if gpu is not None:
        env["CUDA_VISIBLE_DEVICES"] = str(gpu)
    env.update(env_extra or {})
    cmd = [str(binary)] + (argv_tail if argv_tail is not None else ["-v", "run.par"])
    gpus = gpu_status()
    t0 = time.time()
    with open(run_dir / log, "w") as f:
        p = subprocess.run(cmd, cwd=run_dir, env=env, stdout=f, stderr=subprocess.STDOUT,
                           timeout=timeout_s)
    wall = time.time() - t0
    man = dict(run_dir=str(run_dir.relative_to(ROOT)), binary=str(Path(binary).relative_to(ROOT))
               if Path(binary).is_relative_to(ROOT) else str(binary),
               binary_sha256=sha256(binary), argv=cmd, cwd=str(run_dir),
               CUDA_VISIBLE_DEVICES=env.get("CUDA_VISIBLE_DEVICES"),
               env_extra=env_extra or {}, gpu_index=gpu,
               gpu_snapshot=[g for g in gpus if g["index"] == gpu] if gpu is not None else gpus,
               returncode=p.returncode, wall_s=round(wall, 2),
               started=datetime.fromtimestamp(t0).isoformat(timespec="seconds"),
               finished=datetime.fromtimestamp(t0 + wall).isoformat(timespec="seconds"),
               solver_input_sha256=sha256_many([run_dir / f for f in SOLVER_INPUTS]))
    write_json(run_dir / "run_manifest.json", man)
    return man


def check_run_health(run_dir: Path, wd_glob: str = "res-*.wd") -> dict:
    """日志/退出码/NaN/Inf/负水深/快照完整性检查（只读）。"""
    run_dir = Path(run_dir)
    man = json.loads((run_dir / "run_manifest.json").read_text())
    rc = man["returncode"]
    log = (run_dir / "run.log").read_text(errors="ignore")
    n_nan_log = len(re.findall(r"\bnan\b", log, flags=re.I))
    n_inf_log = len(re.findall(r"\binf\b", log, flags=re.I))
    times = snapshot_times(run_dir)
    n_snap = len(times)
    n_files = len(list(run_dir.glob(wd_glob)))
    out = dict(returncode=rc, n_snapshots_logged=n_snap, n_wd_files=n_files,
               snapshots_complete=(n_snap == n_files and n_snap > 0),
               sim_time_target_s=float(re.search(r"^sim_time\s+(\S+)", (run_dir / "run.par").read_text(), re.M).group(1)),
               last_snapshot_s=float(times[-1]) if n_snap else None,
               nan_tokens_in_log=n_nan_log, inf_tokens_in_log=n_inf_log,
               res_mass_exists=(run_dir / "res.mass").exists(),
               res_stage_exists=(run_dir / "res.stage").exists())
    out["pass"] = bool(rc == 0 and out["snapshots_complete"] and out["res_mass_exists"]
                       and out["last_snapshot_s"] is not None
                       and out["last_snapshot_s"] >= out["sim_time_target_s"] - 1.0)
    return out


def read_asc_fast(path: Path) -> tuple[np.ndarray, dict]:
    """与 lfp.metrics.read_asc_plain 等价的快速读取（同一 strtod 语义）。"""
    hdr: dict[str, float] = {}
    with open(path, "rb") as f:
        for _ in range(6):
            k, v = f.readline().decode("ascii").split()
            hdr[k.lower()] = float(v)
        arr = np.fromstring(f.read().decode("ascii"), sep=" ", dtype=np.float64)
    return arr.reshape(int(hdr["nrows"]), int(hdr["ncols"])), hdr


def scan_snapshots(run_dir: Path, max_workers: int = 16) -> dict:
    """逐快照 NaN/Inf/负水深/最小最大水深 + 边缘面通量和（并行只读）。"""
    from concurrent.futures import ProcessPoolExecutor
    run_dir = Path(run_dir)
    times = snapshot_times(run_dir)

    def one(i: int):
        wd, _ = read_asc_fast(run_dir / f"res-{i:04d}.wd")
        qx, _ = read_asc_fast(run_dir / f"res-{i:04d}.Qx")
        qy, _ = read_asc_fast(run_dir / f"res-{i:04d}.Qy")
        return (i, int(np.isnan(wd).sum()), int(np.isinf(wd).sum()), int((wd < -1e-9).sum()),
                float(wd.min()), float(wd.max()), float(wd.sum()),
                float(qy[0, :].sum()), float(qy[-1, :].sum()),
                float(qx[:, 0].sum()), float(qx[:, -1].sum()))

    with ProcessPoolExecutor(max_workers=max_workers) as ex:
        rows = list(ex.map(one, range(len(times)), chunksize=8))
    rows.sort()
    a = np.asarray([r[1:] for r in rows], float)
    return dict(
        n_snapshots=len(rows),
        n_wd_nan=int(a[:, 0].sum()), n_wd_inf=int(a[:, 1].sum()), n_wd_negative=int(a[:, 2].sum()),
        wd_min_global=float(a[:, 3].min()), wd_max_global=float(a[:, 4].max()),
        volume_from_wd_m3=dict(first=float(a[0, 5] * RESOLUTION_M ** 2),
                               last=float(a[-1, 5] * RESOLUTION_M ** 2),
                               min=float(a[:, 5].min() * RESOLUTION_M ** 2),
                               max=float(a[:, 5].max() * RESOLUTION_M ** 2)),
        boundary_unit_flux_m2s=dict(
            north=a[:, 6].tolist(), south=a[:, 7].tolist(), west=a[:, 8].tolist(),
            east=a[:, 9].tolist()),
        times_s=times.tolist())


# ---------------------------------------------------------------- 单因素暂存门禁
def stage_single_factor(run_dir: Path, factor_file: str | None, replacement: Path | None,
                        src: Path = C0, extra_files: list[str] | None = None) -> dict:
    """把 C0 的求解器输入复制到新目录，仅替换 factor_file；其余输入哈希必须逐位一致。

    factor_file=None 表示纯复现（C0 输入原样复制，全部必须一致）。
    run_dir 已存在且非空则拒绝。返回 {file: {c0_sha256, run_sha256, identical, is_factor}}。
    """
    run_dir = Path(run_dir)
    if run_dir.exists() and any(run_dir.iterdir()):
        raise FileExistsError(f"目录非空，拒绝复用：{run_dir}")
    if factor_file is not None:
        assert replacement is not None and Path(replacement).is_file(), replacement
        assert factor_file in SOLVER_INPUTS, factor_file
    run_dir.mkdir(parents=True, exist_ok=True)
    for f in SOLVER_INPUTS + EVAL_FILES + (extra_files or []):
        if f == factor_file:
            continue
        shutil.copy2(src / f, run_dir / f)
    if factor_file is not None:
        shutil.copy2(replacement, run_dir / factor_file)
    rep = {}
    for f in SOLVER_INPUTS:
        a, b = sha256(src / f), sha256(run_dir / f)
        rep[f] = dict(c0_sha256=a, run_sha256=b, identical=(a == b), is_factor=(f == factor_file))
    bad = [f for f, r in rep.items() if r["identical"] == (f == factor_file)]
    if bad:  # 非因子文件必须一致；因子文件必须不同
        raise AssertionError(f"单因素门禁失败：{bad}")
    return dict(files=rep, factor_file=factor_file,
                replacement=(str(replacement) if replacement is not None else None),
                replacement_sha256=(sha256(replacement) if replacement is not None else None),
                all_other_inputs_identical=True,
                passed=True)


# ---------------------------------------------------------------- 正式评估入口
def load_official_evaluate():
    """导入 scripts/12_evaluate.py（项目正式评分脚本），仅把 ASCII 读取换成等价快速实现。"""
    spec = importlib.util.spec_from_file_location("lfp_official_evaluate",
                                                  ROOT / "scripts/12_evaluate.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.read_asc_plain = read_asc_fast      # 同一解析语义；数值等价性由测试保证
    return mod


def verify_fast_reader_equivalence(run_dir: Path, n: int = 6) -> dict:
    """抽检快速读取与 numpy.loadtxt 逐位一致（证明评估口径未被改变）。"""
    sys.path.insert(0, str(ROOT / "src"))
    from lfp.metrics import read_asc_plain
    idx = np.linspace(0, len(snapshot_times(run_dir)) - 1, n).astype(int)
    out = {}
    for i in idx:
        for suf in (".wd", ".Qx", ".Qy"):
            p = Path(run_dir) / f"res-{i:04d}{suf}"
            a, _ = read_asc_plain(p)
            b, _ = read_asc_fast(p)
            out[p.name] = bool(a.shape == b.shape and np.array_equal(a, b))
    return dict(n_files=len(out), all_bitwise_equal=all(out.values()), detail=out)


def outputs_hash(run_dir: Path, files: list[str] | None = None) -> dict:
    files = files or ["res.stage", "res.mass", "res.max", "res.inittm", "res.totaltm",
                      "res.maxtm"]
    return sha256_many([Path(run_dir) / f for f in files if (Path(run_dir) / f).exists()])


def compare_outputs(run_a: Path, run_b: Path, n_compare: int | None = None) -> dict:
    """两次运行的 wd 快照/Qx/Qy 逐位与数值对比（a 为参照，b 为候选）。"""
    ta, tb = snapshot_times(run_a), snapshot_times(run_b)
    n = min(len(ta), len(tb)) if n_compare is None else min(len(ta), len(tb), n_compare)
    idx = list(range(n)) if n_compare is not None else list(range(0, n, max(1, n // 12))) + [n - 1]
    res = dict(n_snapshots_a=len(ta), n_snapshots_b=len(tb), n_compared=len(set(idx)),
               times_equal=bool(np.array_equal(ta[:n], tb[:n])), wd={}, qx={}, qy={})
    for key, suf in (("wd", ".wd"), ("qx", ".Qx"), ("qy", ".Qy")):
        mx, nb, nbit = 0.0, 0, 0
        for i in sorted(set(idx)):
            a, _ = read_asc_fast(run_a / f"res-{i:04d}{suf}")
            b, _ = read_asc_fast(run_b / f"res-{i:04d}{suf}")
            d = np.abs(a - b)
            mx = max(mx, float(d.max()) if d.size else 0.0)
            nb += int((d > 0).sum())
            nbit += int(a.size)
        res[key] = dict(max_abs_diff=mx, n_cells_diff=nb, n_cells_compared=nbit,
                        bitwise_identical=(nb == 0))
    return res
