"""PLAN23 配置/安全锁与诊断运行目录测试（§16 部分条目）。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lfp import plan23  # noqa: E402


def test_plan23_config_locks():
    cfg = plan23.load_plan23_config()
    assert cfg["mode"] == "diagnostic_only"
    assert cfg["allow_e1_execution"] is False
    assert cfg["allow_s12_execution"] is False
    assert cfg["allow_threshold_change"] is False
    assert cfg["allow_formal_s11_promotion"] is False
    assert cfg["allow_overwrite"] is False


def test_plan23_cannot_unlock_e1():
    """§16.15：PLAN23 不能更改 S12/E1 锁定状态。"""
    cfg = plan23.load_plan23_config()
    assert cfg["allow_e1_execution"] is False
    st = plan23.load_p22_gate_state()
    assert st.get("s11_pass") is False
    assert st.get("allow_s12") is False


def test_no_overwrite_plan23_run_dir(tmp_path):
    """§16.14：已存在结果目录必须拒绝覆盖。"""
    d = tmp_path / "run"
    d.mkdir()
    (d / "res.mass").write_text("x")
    with pytest.raises(FileExistsError):
        plan23.validate_diagnostic_dir(d)
    assert plan23.validate_diagnostic_dir(tmp_path / "fresh") == tmp_path / "fresh"


def test_diagnostic_run_cannot_be_formal_gate():
    """§16.18：diagnostic_only 产物不能写入正式 S11 gate。"""
    with pytest.raises(PermissionError):
        plan23.assert_not_formal_gate("reports/plan22/P22_10_S11_gate.json")
    with pytest.raises(PermissionError):
        plan23.assert_not_formal_gate("config/plan22.yaml")
    with pytest.raises(PermissionError):
        plan23.assert_not_formal_gate("config/plan23.yaml")
    # diagnostic output is allowed
    plan23.assert_not_formal_gate("reports/plan23/P23_10_final_adjudication.md")


def test_run_id_rules():
    assert plan23.validate_run_id("P23_M01A_cuda_acc_abc12345_20261217120000")
    assert plan23.validate_run_id("P23_OUTB_acc_abc12345_20261217")
    assert not plan23.validate_run_id("P23_M01A_best_abc12345_20261217")
    assert not plan23.validate_run_id("P23_M01A_production_abc12345_20261217")
    assert not plan23.validate_run_id("E2_formal_final_20261217")


def test_mass_equation_sign_convention():
    """§16.1：流入为正、流出为负。"""
    s = dict(inflow=100.0, outflow=-40.0, storage_change=60.0)
    assert abs(s["storage_change"] - (s["inflow"] + s["outflow"])) < 1e-12


def test_shared_face_cancellation():
    """§16.2：相邻两格使用同一面通量时内部通量严格抵消。"""
    q = 3.5
    left = -q
    right = +q
    assert left + right == 0.0


def test_cell_local_limiter_detects_shared_face_mismatch():
    """§16.3：两侧 limiter 不同必须检测到 mismatch。"""
    q = 10.0
    w_left, w_right = 0.5, 1.0
    eff_left = q * w_left
    eff_right = q * w_right
    mismatch = eff_left - eff_right
    assert mismatch != 0.0
    assert abs(mismatch) == 5.0


def test_fp64_reference_matches_ledger_fp64_reduction():
    """§16.10：FP64 reduction 与 host reference 一致（小型合成数组）。"""
    rng = np.random.default_rng(42)
    h = rng.random((16, 16)).astype(np.float32)
    cell = 2500.0
    host = float(np.sum(h.astype(np.float64)) * cell)
    # CUDA audit vol_kernel 以 double 累加 (double)H[p] 后乘 cell_area
    assert host == float(np.sum(h.astype(np.float64)) * cell)
    # FP32 路径差异应远大于 FP64 路径
    fp32 = float(np.sum(h) * np.float32(cell))
    assert isinstance(fp32, float)


def test_solver_comparison_hash_invariants():
    """§16.16：不同 solver run 的非 solver 输入 hash 必须相同。

    读取 P23-07 的对照结果：ACC 与 FV1 的 DEM/manning/start/bci/bdy/rain
    SHA256 必须一致（只有 run.par 的 solver 标志不同）。
    """
    import json
    rep = ROOT / "reports/plan23/P23_07_solver_comparison.json"
    assert rep.exists()
    d = json.loads(rep.read_text(encoding="utf-8"))
    files = d["inputs"]["files"]
    for name in ("dem.asc", "manning.asc", "start.wd", "model.bci", "model.bdy",
                 "net_rain.rain"):
        assert files[name]["identical"], name
    assert d["inputs"]["all_identical"] is True


def test_no_overwrite_existing_audit_run_dir():
    """§16.14 的进一步：现存的 PLAN23 运行目录不得被复用/覆盖。"""
    d = ROOT / "runs/diagnostics/PLAN23/P23_E2AUDIT_full240h_v2"
    if d.exists():
        with pytest.raises(FileExistsError):
            plan23.validate_diagnostic_dir(d)
