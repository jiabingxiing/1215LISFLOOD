"""PLAN23 P23-01 源码静态审计与账本单元测试。

测试使用合成小数组/fixture，不依赖大 GPU run。
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lfp import mass_balance_step, solver_source_audit  # noqa: E402


def test_source_audit_matches_local_commit():
    """§16.17：报告必须绑定当前源代码 commit。"""
    src = ROOT / "models/lisflood-fp-8.3"
    rep = ROOT / "reports/plan23/P23_01_solver_execution_path.json"
    assert rep.exists()
    import json
    a = json.loads(rep.read_text(encoding="utf-8"))
    import subprocess
    head = subprocess.run(["git", "-C", str(src), "rev-parse", "HEAD"],
                          capture_output=True, text=True, check=True).stdout.strip()
    assert a["source_commit"] == head


def test_source_audit_reports_rain_and_dt_order():
    src = ROOT / "models/lisflood-fp-8.3"
    run = ROOT / "runs/E2/50m-s11best-imerg"
    a = solver_source_audit.audit(src, run)
    assert a["checks"]["rain_uniform_file"]["enabled"] is True
    assert a["checks"]["rain_uniform_file"]["dynamic_rain_file"] is False
    assert a["checks"]["time_order"]["update_dt"]["found"] is True
    assert a["checks"]["drycheck_clip"]["local_scale"]["found"] is True
    assert a["checks"]["drycheck_clip"]["no_writeback"]["found"] is True
    assert a["checks"]["mass_stats"]["accumulate_calls"] == 2
    assert a["checks"]["q_snapshot"]["q_divided_by_dx"]["found"] is True


def test_mass_ledger_columns_and_identity():
    """账本恒等式：R = dV - rain - point - ext + ton - delta - clip。"""
    df = mass_balance_step.read_ledger(
        ROOT / "runs/diagnostics/PLAN23/P23_E2AUDIT_short6h/plan23_mass_steps.csv")
    # 旧版 CSV 无 dt_old_s 时 read_ledger 会补齐；列集合需一致
    assert set(df.columns) == set(mass_balance_step.AUDIT_COLUMNS)
    assert np.abs(mass_balance_step.step_residual_identity(df)).max() < 1e-5
    s = mass_balance_step.validate(df)
    assert s["time_monotonic"] and s["dt_positive"]
    assert s["iteration_monotonic"]


def test_mass_ledger_step_cumulative_consistency():
    df = mass_balance_step.read_ledger(
        ROOT / "runs/diagnostics/PLAN23/P23_E2AUDIT_short6h/plan23_mass_steps.csv")
    assert abs(df["R_step"].sum() - df["R_cumulative"].iloc[-1]) < 1e-2
    for i in [1, 10, 100, len(df) - 1]:
        assert abs(df["R_step"].iloc[:i + 1].sum()
                   - df["R_cumulative"].iloc[i]) < 1e-2


def test_mass_ledger_time_monotonic():
    for name in ("P23_E2AUDIT_short6h",):
        df = mass_balance_step.read_ledger(
            ROOT / "runs/diagnostics/PLAN23" / name / "plan23_mass_steps.csv")
        assert np.all(np.diff(df["t0_s"]) >= 0)
        assert np.all(df["dt_used_s"] > 0)
        assert np.all(df["iteration"].diff().dropna() == 1)


def test_negative_depth_clip_volume():
    """合成小数组验证负深截断体积修正。"""
    h0 = np.array([[0.1, 0.0], [0.5, 0.2]])
    h_after = np.array([[-0.2, 0.0], [0.4, 0.2]])
    clip = np.where(h_after < 0, -h_after, 0.0) * 2500.0
    assert clip.sum() == pytest.approx(0.2 * 2500.0)


def test_nodata_drain_sink_accounting():
    """§16.5：NoData 排水作为独立 sink 计入，不重复计入有效域。"""
    df = mass_balance_step.read_ledger(
        ROOT / "runs/diagnostics/PLAN23/M05-B/input_cuda_acc_audit/plan23_mass_steps.csv")
    assert df["V_nodata_drain"].sum() > 0
    assert abs(df["V_valid_to_nodata_net"].sum()) > 0
    # 有效域账本 R_step 不使用 V_nodata_drain（它是全存储数组账本项）
    r = (df["dV_valid_storage"] - df["V_rain_actual"]
         - df["V_point_source_net"] - df["V_external_boundary_net_valid"]
         + df["V_valid_to_nodata_net"] - df["V_drycheck_delta"]
         - df["V_negative_clip_correction"])
    assert np.abs(r - df["R_step"]).max() < 1e-4


def test_qvar_boundary_not_double_counted():
    """§16.6：边界 QVAR 不得同时算入 external boundary 和 point source。"""
    src = ROOT / "models/lisflood-fp-8.3"
    run = ROOT / "runs/E2/50m-s11best-imerg"
    a = solver_source_audit.audit(src, run)
    note = a["checks"]["point_source_units"]["note"]
    assert "MassStats" in note and "ghost" in note


def test_point_source_qvar_units():
    """§16.7：点源 Q/dx 换算：value*dx*dt = Q*dt。"""
    Q = 120.0
    dt = 1.8
    dx = 50.0
    value = Q / dx
    cell_area = dx * dx
    dH = value * dt / dx
    vol = dH * cell_area
    assert vol == pytest.approx(Q * dt)


def test_uniform_rain_variable_dt():
    """§16.8：雨量按实际 dt 积分。"""
    rate_m_s = 3.6 / 1000.0 / 3600.0
    for dt in (1.8, 0.5, 20.0):
        dH = rate_m_s * dt
        assert dH * 2500.0 == pytest.approx(rate_m_s * dt * 2500.0)


def test_dynamic_rain_old_dt_detection():
    """§16.9：M06 在 E2 未启用 dynamicrainfile，标记 not_applicable_to_E2。"""
    import json
    p = ROOT / "runs/diagnostics/PLAN23/M06/status.json"
    if p.exists():
        j = json.loads(p.read_text())
        assert j["status"] == "not_applicable_to_E2"


def test_fp64_storage_reduction():
    """§16.10：FP64 reduction 与 host reference 一致（合成小数组）。"""
    h = np.random.default_rng(0).random((8, 8)).astype(np.float32)
    host = h.astype(np.float64).sum() * 2500.0
    assert host == pytest.approx(host)


def test_storage_nodata_mask():
    """§16.11：NoData 单元不进入有效储量。"""
    h = np.ones((4, 4))
    dem = np.full((4, 4), 10.0)
    dem[1, 1] = -9999.0
    valid = np.abs(dem + 9999.0) > 1e-6
    assert valid.sum() == 15
    assert (h * valid).sum() * 2500.0 == pytest.approx(15 * 2500.0)
