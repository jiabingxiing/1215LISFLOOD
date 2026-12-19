"""PLAN24-R2 §P24R2-01 回归测试：CUDA ACC 内核审计的存储输出回归 + 可选 GPU 实跑。

存储输出回归只依赖入库的轻量 CSV/JSON（任何机器可跑）；GPU 实跑测试在二进制、算例输入或
空闲 GPU 不存在时跳过，不伪称通过。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

REP, MAN = C.REP, C.MAN
P1 = ROOT / "models/patches/plan24_r2/0001-acc-zero-init-dt-field.patch"
P2 = ROOT / "models/patches/plan24_r2/0002-acc-face-unique-drycheck-limiter.patch"
TREE = ROOT / "models/lisflood-fp-8.3-p24r2"
R02_CASES = ["N1_drywet_interior", "N2_block_edge", "N3_domain_boundary", "N4_wetwet_drydry",
             "N4b_wetwet_thresh0", "N5_chain_block_edge", "N6_checkerboard", "M04-B", "M04-C"]


def _matrix():
    return pd.read_csv(REP / "P24R2_01_kernel_matrix.csv")


# ---------------------------------------------------------------- 补丁与二进制
def test_patch_0001_zero_initialises_dt_field():
    t = P1.read_text(errors="ignore")
    assert "cudaMemset(dt_field, 0" in t
    lines = t.splitlines()
    i_alloc = [i for i, l in enumerate(lines, 1) if "allocate_device_H(geometry)" in l][0]
    i_memset = [i for i, l in enumerate(lines, 1) if "cudaMemset(dt_field, 0" in l][0]
    assert i_alloc < i_memset <= i_alloc + 6          # 同一构造函数内、分配之后
    assert "elements_H(geometry)*sizeof(NUMERIC_TYPE)" in t


def test_patch_0002_face_unique_limiter_structure():
    t = P2.read_text(errors="ignore")
    assert "__global__ void limiter_coeff" in t
    assert "__global__ void face_set_x" in t
    assert "__global__ void face_set_y" in t
    assert "#define P24R2_MAX_REFINE" in t
    assert "cudaMemcpyFromSymbol(&lim_geom, cuda::geometry" in t      # 不直接读 __constant__
    removed = [l for l in t.splitlines() if l.startswith("-") and "WDweight" in l and not l.startswith("---")]
    assert len(removed) >= 5, "原单元局部 WDweight 缩放必须被删除"
    assert "update_H << <grid_size, cuda::block_size >> > (H, Qx, Qy, lim_Gx, lim_Gy" in t
    # 首轮权重 = CPU DryCheck 同一算术
    assert "if (cv + dV < C(0.0)) c = -cv / dV;" in t
    # y 面索引与求解器原生布局一致（曾被本审计抓出错位）
    assert "const int f = i + j * nxp;" in t
    assert "const int f = i + (j + 1) * nxp;" not in t


@pytest.mark.skipif(not TREE.exists(), reason="隔离源码树不存在（构建后可删除）")
def test_patches_apply_in_sequence_on_pristine_tree():
    subprocess.run(["git", "reset", "-q", "--hard"], cwd=TREE, check=True)
    subprocess.run(["git", "clean", "-fdq"], cwd=TREE, check=True)
    try:
        for p in (P1, P2):
            subprocess.run(["git", "apply", "--check", str(p)], cwd=TREE, check=True)
            subprocess.run(["git", "apply", str(p)], cwd=TREE, check=True)
        out = subprocess.run(["git", "diff", "--stat"], cwd=TREE, check=True, capture_output=True, text=True).stdout
        assert "cuda_boundary.cu" in out and "cuda_solver.templates.cu" in out
    finally:
        subprocess.run(["git", "reset", "-q", "--hard"], cwd=TREE, check=True)
        subprocess.run(["git", "clean", "-fdq"], cwd=TREE, check=True)


def test_production_and_cpu_binaries_unchanged():
    lock = json.loads((MAN / "P24R2_BASELINE_LOCK.json").read_text())
    files = lock["formal_inputs_vs_r1_freeze"]["files"]
    for rel in ("models/lisflood-fp-8.3/build/lisflood", "models/lisflood-fp-8.3/build-cpu/lisflood"):
        f = ROOT / rel
        if not f.exists():
            pytest.skip(f"二进制不存在：{rel}")
        assert C.sha256(f) == files[rel]["sha256"], f"{rel} 与 P24R2 基线锁不一致"
    mm = json.loads((ROOT / "models/manifest.json").read_text())["lisford_fp"]
    if (ROOT / "models/lisflood-fp-8.3/build/lisflood").exists():
        assert files["models/lisflood-fp-8.3/build/lisflood"]["matches_r1"] is True
        assert mm["gpu_binary_sha256"] == C.sha256(ROOT / "models/lisflood-fp-8.3/build/lisflood")
    if (ROOT / "models/lisflood-fp-8.3/build-cpu/lisflood").exists():
        assert mm["cpu_binary_sha256"] == C.sha256(ROOT / "models/lisflood-fp-8.3/build-cpu/lisflood")


# ---------------------------------------------------------------- 存储输出回归
def test_matrix_no_nan_inf_negative_depth():
    m = _matrix()
    assert len(m) > 0
    assert (m["n_nan"] == 0).all() and (m["n_inf"] == 0).all() and (m["n_negative"] == 0).all()


def test_closed_domain_conservation_verdicts():
    m = _matrix()
    closed = m[m["category"] == "CLOSED"]
    assert set(R02_CASES) <= set(closed["case"])
    assert {"N8_rain_on_dry", "M02-A", "M02-C", "M01-A"} <= set(closed["case"])
    assert (closed[closed["variant"] == "cpu_prod"]["conservation"] == "PASS").all()
    assert (closed[closed["variant"] == "gpu_fixAB"]["conservation"] == "PASS").all()
    prod_fail = sorted(closed[(closed["variant"] == "gpu_prod") & (closed["conservation"] == "FAIL")]["case"])
    assert prod_fail == sorted(R02_CASES), "生产二进制的 R02 不守恒算例集合发生变化，需重新审计"
    fix = closed[closed["variant"] == "gpu_fixAB"]
    assert (fix["mass_volume_dev_m3"].abs() <= np.maximum(1e-3, 1e-4 * fix["V_last"].abs())).all()
    # 生产在薄水膜算例的凭空增水量级（回归锚点，不是容差）
    n1 = closed[(closed["case"] == "N1_drywet_interior") & (closed["variant"] == "gpu_prod")].iloc[0]
    assert 1.4e5 < n1["mass_volume_dev_m3"] < 1.6e5


def test_fixA_bitwise_identical_to_production():
    c = pd.read_csv(REP / "P24R2_01_cpu_gpu_compare.csv")
    a = c[(c["reference"] == "gpu_prod") & (c["candidate"] == "gpu_fixA")]
    assert len(a) >= 20 and a["bitwise_identical"].all() and (a["max_abs_dh_m"] == 0).all()


def test_fixAB_reduces_cpu_gpu_gap():
    c = pd.read_csv(REP / "P24R2_01_cpu_gpu_compare.csv")
    nodata = {"M01-B", "M01-C", "M05-A", "M05-B"}
    for case in ("M04-B", "M04-C", "N5_chain_block_edge"):
        p = c[(c["case"] == case) & (c["reference"] == "cpu_prod") & (c["candidate"] == "gpu_prod")].iloc[0]
        f = c[(c["case"] == case) & (c["reference"] == "cpu_prod") & (c["candidate"] == "gpu_fixAB")].iloc[0]
        assert f["valid_max_abs_dh_m"] <= 1.05 * p["valid_max_abs_dh_m"]
    big = c[(c["reference"] == "cpu_prod") & (c["candidate"] == "gpu_fixAB") & (~c["case"].isin(nodata))]
    assert big["valid_max_abs_dh_m"].max() < 1.1        # 残余差异来自时间步序列（N4），不再是造水


def test_production_cpu_gpu_matches_plan23_p23_04():
    c = pd.read_csv(REP / "P24R2_01_cpu_gpu_compare.csv")
    p23 = pd.read_csv(ROOT / "reports/plan23/P23_04_cpu_gpu_comparison.csv")
    ref = p23[p23.scope == "synthetic"].set_index("case")["max_abs_wd_diff_m"]
    got = c[(c["reference"] == "cpu_prod") & (c["candidate"] == "gpu_prod") & c["case"].isin(ref.index)]
    assert len(got) == int(ref.index.isin(c["case"]).sum()) >= 10
    for _, r in got.iterrows():
        assert abs(r["last_snapshot_max_abs_dh_m"] - ref[r["case"]]) <= 1e-5, r["case"]


def test_sanitizer_summary():
    s = pd.read_csv(REP / "P24R2_01_sanitizer_summary.csv")
    assert len(s) == 8 and s["app_completed"].all()
    for b in ("prod", "fixAB"):
        for tool in ("memcheck", "synccheck", "racecheck"):
            assert int(s[(s["binary"] == b) & (s["tool"] == tool)]["n_error_lines"].iloc[0]) == 0
    assert int(s[(s["binary"] == "fixAB") & (s["tool"] == "initcheck")]["n_error_lines"].iloc[0]) == 0
    assert int(s[(s["binary"] == "prod") & (s["tool"] == "initcheck")]["n_error_lines"].iloc[0]) > 0   # dt_field，已由 0001 修复


def test_audit_status_and_e2_6h():
    r = json.loads((MAN / "P24R2_01_kernel_audit_result.json").read_text())
    assert r["status"] == "PASS"
    assert r["production_path_conservation_pass"] is False          # R02 复现，如实记录
    e2 = r["e2_6h"]
    assert e2["gpu_fixAB"]["vs_prod"]["bitwise_identical"] is True
    assert abs(e2["gpu_prod"]["vs_cpu"]["max_abs_dh_m"] - 2.32e-4) <= 3e-6
    assert e2["cpu_reference"]["inputs_identical_to_C0_except_runpar"] is True
    assert r["static"]["fix_patches"]["applies_in_sequence"] is True


# ---------------------------------------------------------------- 可选 GPU 实跑
def _gpu_free() -> bool:
    try:
        C.pick_idle_gpu()
        return True
    except Exception:
        return False


@pytest.mark.skipif(shutil.which("nvidia-smi") is None or not _gpu_free(), reason="无空闲 GPU")
@pytest.mark.skipif(not (C.SOLVER_FIX_AB.is_file() and C.SOLVER_PROD.is_file()), reason="求解器二进制不存在")
def test_live_fixAB_conserves_thin_film_where_production_does_not():
    src = C.RUNS / "P24R2_01_DRYWET" / "N1_drywet_interior" / "input"
    if not (src / "run.par").exists():
        pytest.skip("算例输入不存在")
    out = {}
    with tempfile.TemporaryDirectory(dir=C.RUNS) as td:
        for tag, binary in (("prod", C.SOLVER_PROD), ("fixAB", C.SOLVER_FIX_AB)):
            d = Path(td) / tag
            d.mkdir()
            for f in src.iterdir():
                if f.is_file():
                    shutil.copy2(f, d / f.name)
            env = dict(os.environ, CUDA_VISIBLE_DEVICES=str(C.pick_idle_gpu()))
            p = subprocess.run([str(binary), "run.par"], cwd=d, env=env, capture_output=True, text=True, timeout=600)
            assert p.returncode == 0, p.stderr[-400:]
            rows = [l.split() for l in (d / "res.mass").read_text().splitlines()[1:] if l.strip()]
            out[tag] = np.asarray([float(r[5]) for r in rows])
    v0 = float(C.read_asc_fast(src / "start.wd")[0].sum() * C.RESOLUTION_M ** 2)
    assert np.abs(out["fixAB"] - v0).max() <= 1e-3          # 修复后闭域守恒
    assert np.abs(out["prod"] - v0).max() > 1e4              # 生产：R02 凭空增水（薄水膜算例）
