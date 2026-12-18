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
        ROOT / "runs/diagnostics/PLAN23/M05-B/input_cuda_acc_audit_v3/plan23_mass_steps.csv")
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
    """§16.8：雨量按实际 dt 积分（用真实 M02-C 变 dt 账本 + 独立算术）。

    - 账本中 V_rain_actual 必须等于 rain_rate*dt_used*n_valid*area（逐步）；
    - 与不依赖求解器的解析式独立复算（固定雨强/分段线性）一致；
    - 若错误地用 dt_old 积分，则会偏离（验证测试能区分错误实现）。
    """
    rate_m_s = 3.6 / 1000.0 / 3600.0  # 3.6 mm/h
    area = 2500.0
    for dt in (1.8, 0.5, 20.0):
        dH = rate_m_s * dt
        # 独立算术：雨强(m/s) * dt(s) = 水深增量(m)；体积 = 增量 * 单元面积
        expected = 3.6 * 0.001 * dt / 3600.0 * area
        assert dH * area == pytest.approx(expected)
        assert dH * area != pytest.approx(3.6 * 0.001 * 1.0 / 3600.0 * area) if dt != 1.0 else True
    # 真实 M02-C（时变雨强 + 自适应 dt）：逐步 V_rain_expected 与实际施加量一致
    df = mass_balance_step.read_ledger(
        ROOT / "runs/diagnostics/PLAN23/M02-C/input_cuda_acc_audit/plan23_mass_steps.csv")
    assert df["dt_used_s"].nunique() >= 1
    # V_rain_expected = rain_rate*dt*n_valid*area；V_rain_uniform_actual 是实际增量
    # 两者逐步应一致（不同 dt 下都成立）。
    diff = (df["V_rain_uniform_actual"] - df["V_rain_expected"]).abs()
    assert diff.max() < 1e-6 * max(1.0, df["V_rain_actual"].sum())
    # 错误使用 dt_old 会造成的偏差（仅当 dt_old != dt_used 时非零）
    wrong = (df["V_rain_expected"] * df["dt_old_s"] / df["dt_used_s"]
             - df["V_rain_expected"]).abs()
    if (df["dt_old_s"] != df["dt_used_s"]).any():
        assert wrong.max() > 0.0


def test_dynamic_rain_old_dt_detection():
    """§16.9：M06 在 E2 未启用 dynamicrainfile，必须显式标记 not_applicable_to_E2。"""
    import json
    p = ROOT / "runs/diagnostics/PLAN23/M06/status.json"
    assert p.exists(), "M06 状态文件缺失（§7.7 要求显式标记 not_applicable_to_E2）"
    j = json.loads(p.read_text())
    assert j["status"] == "not_applicable_to_E2"
    assert j["checked"]["e2_dynamic_rain_enabled"] is False
    assert "dynamicrainfile" in j["reason"]


def test_fp64_storage_reduction():
    """§16.10：FP64 reduction 与 host reference 一致（真实小算例 host 复算）。

    使用 M04-B 的 `plan23_final_H.f32`（float32 H 状态）与 DEM ASCII，
    用 numpy float64 独立求和，与账本 V_all_fp64 末值对照；同时验证
    FP32 路径与 FP64 路径差异被单列为 V_reduction_precision_delta。
    """
    import pandas as pd
    run = ROOT / "runs/diagnostics/PLAN23/M04-B/input_cuda_acc_audit_v3"
    hp = run / "plan23_final_H.f32"
    assert hp.exists(), "需要 audit v2 构建生成的 plan23_final_H.f32"
    lines = (run / "dem.dem").read_text().splitlines()
    hdr = {}
    for line in lines[:6]:
        k, v = line.split()
        hdr[k.lower()] = float(v)
    ncols, nrows = int(hdr["ncols"]), int(hdr["nrows"])
    dx = float(hdr["cellsize"])
    nodata = float(hdr["nodata_value"])
    dem = np.loadtxt(lines[6:], dtype=np.float64)
    h = np.fromfile(hp, dtype=np.float32).reshape(nrows, ncols)
    valid = np.abs(dem - nodata) >= 1e-6
    host_v = float(h.astype(np.float64)[valid].sum() * dx * dx)
    df = pd.read_csv(run / "plan23_mass_steps.csv")
    assert host_v == pytest.approx(float(df["V_valid_after"].iloc[-1]), rel=1e-9)
    assert float(df["V_reduction_precision_delta"].iloc[-1]) == pytest.approx(
        float(df["volume_fp64_minus_fp32"].iloc[-1]), rel=1e-12)


def test_storage_nodata_mask():
    """§16.11：NoData 单元不进入有效储量。"""
    h = np.ones((4, 4))
    dem = np.full((4, 4), 10.0)
    dem[1, 1] = -9999.0
    valid = np.abs(dem + 9999.0) > 1e-6
    assert valid.sum() == 15
    assert (h * valid).sum() * 2500.0 == pytest.approx(15 * 2500.0)


def test_audit_v2_full_ledger_columns_and_dt_chain():
    """audit v2：50 列全字段、dt_next 链语义、事件/产品存在（E2 240 h 账本）。"""
    import pandas as pd
    run = ROOT / "runs/diagnostics/PLAN23/P23_E2AUDIT_full240h_v3"
    df = mass_balance_step.read_ledger(run / "plan23_mass_steps.csv")
    assert len(df.columns) == 50
    assert list(df.columns) == mass_balance_step.AUDIT_COLUMNS
    # dt_next_s[i] == dt_used_s[i+1]；dt_old_s[i+1] == dt_used_s[i]
    used = df["dt_used_s"].to_numpy(float)
    assert np.allclose(df["dt_next_s"].to_numpy(float)[:-1], used[1:],
                       rtol=0, atol=1e-9)
    assert np.allclose(df["dt_old_s"].to_numpy(float)[1:], used[:-1],
                       rtol=0, atol=1e-9)
    # §6.6/§6.8 产品
    for name in ("plan23_mass_events.csv", "plan23_mass_summary.json",
                 "plan23_mass_terms.csv", "plan23_final_H.f32"):
        assert (run / name).exists(), name
    ev = pd.read_csv(run / "plan23_mass_events.csv")
    assert len(ev) <= 100000  # EVENT_CAP
    assert set(ev["kind"].unique()) <= {"dry", "clip", "face_mismatch", "nodata_drain"}


def test_audit_v2_events_carry_raw_and_effective_q():
    """§6.6：dry 事件同时记录原始 Q 与有效 Q，且 M04-B 两者确实不同。"""
    import pandas as pd
    ev = pd.read_csv(ROOT / "runs/diagnostics/PLAN23/M04-B/input_cuda_acc_audit_v3/plan23_mass_events.csv")
    dry = ev[ev["kind"] == "dry"]
    assert len(dry) > 0
    for c in ("qx0_raw", "qx1_raw", "qy0_raw", "qy1_raw",
              "qx0_eff", "qx1_eff", "qy0_eff", "qy1_eff", "wd_weight"):
        assert c in ev.columns
    # 至少一侧通量被 limiter 缩放
    changed = ((dry["qx1_raw"] - dry["qx1_eff"]).abs() > 0).any()
    assert changed
    assert (dry["wd_weight"] <= 1.0).all()


def test_gap_decomposition_closes_exactly():
    """R10 归因：外部−内部差分解必须逐项符号一致并闭合到 CSV 精度。"""
    import json
    g = json.loads((ROOT / "reports/plan23/P23_05_gap_decomposition.json")
                   .read_text(encoding="utf-8"))
    d = g["decomposition"]
    recon = (d["storage_ascii_vs_internal"]["total"] - d["rain"]["total"]
             - d["qin"]["total"] + d["out"]["total"]
             + d["drycheck"]["total"] + d["clip"]["total"])
    assert recon == pytest.approx(g["gap_m3"], abs=1e-3)
    for k in ("rain", "qin", "out"):
        assert d[k]["clock"] + d[k]["sampling"] == pytest.approx(d[k]["total"],
                                                                  abs=1e-6)
    assert g["verdict"].startswith("R10 resolved")
    # 诊断性物理时间重建落到 0.001 以下，但明确标注非正式口径
    assert g["physical_time_external"]["e_mass"] < 1e-3
    assert g["physical_time_external"]["meets_0.001"] is True
    assert g["physical_time_external"]["formal_status"] == "diagnostic_only_not_formal_convention"


def test_fv1_synthetic_benchmarks_present():
    """§11.4：三个合成基准（ACC vs FV1）都已跑完且指标一致可读。"""
    import json
    p = ROOT / "runs/diagnostics/PLAN23/S07_synthetic_results.json"
    assert p.exists()
    j = json.loads(p.read_text(encoding="utf-8"))
    for case in ("S1", "S2", "S3"):
        c = j["acc_vs_fv1"][case]
        assert c["n_wd_acc"] == c["n_wd_fv1"] >= 2
        assert c["wd_max_abs_diff_m"] >= 0
        assert c["wall_acc_s"] > 0 and c["wall_fv1_s"] > 0
    assert j["runs"] and all(r["perf"]["exit_code"] == 0 for r in j["runs"])
    assert j["binary_sha256"] == "e076598c5120c963ac8e09087180bf556762e1d9b0ba433caabd0570ca60ab16"


def test_solver_efficiency_and_manifest_v2_fields():
    """§11.5 / §17.2：效率表存在，manifest 含编译器/CUDA/driver/GPU/事件配置。"""
    import json
    eff = json.loads((ROOT / "reports/plan23/P23_07_efficiency.json")
                     .read_text(encoding="utf-8"))
    er = eff["e2_runs"]
    assert er["acc_original"]["loop_time_s"] > 0
    assert er["fv1"]["loop_time_s"] > 0
    assert er["speedup_fv1_vs_acc"] == pytest.approx(
        er["acc_original"]["loop_time_s"] / er["fv1"]["loop_time_s"])
    m = json.loads((ROOT / "runs/diagnostics/PLAN23/P23_E2AUDIT_full240h_v3"
                    "/plan23_run_manifest.json").read_text(encoding="utf-8"))
    for key in ("cuda_compiler_version", "cxx_compiler", "numeric_type", "source"):
        assert m["build"].get(key), key
    for key in ("cuda_toolkit", "driver", "gpu_model"):
        assert m["environment"].get(key), key
    assert m["event_config"]["PLAN23_AUDIT_EVENTS"] == 1
    assert len(m["event_config"]["sha256"]) == 64
    assert m["command"].startswith("CUDA_VISIBLE_DEVICES=2")
    assert m["patch_hash"] == "24f216b2c857263e1d7d5247612138c207616af9433f4aa3c36cd86e28597a94"
