"""WP33 IMERG 时间支持/单位与 LISFLOOD rain-on-grid 语义测试（只读）。"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
C0 = ROOT / "runs/plan24_r2/P24R2-C0-E2-BASE"
CFG = ROOT / "config/experiments/plan24_r2/precipitation_forcing_contract_v2.yaml"


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def test_wp33_raw_time_support_and_units():
    df = pd.read_csv(REP / "WP33_IMERG_FILE_TIME_SUPPORT.csv", encoding="utf-8-sig")
    assert len(df) == 593 + 545
    for ev, n_used in [("E2", 576), ("E1", 528)]:
        d = df[df.event == ev]
        assert len(d) == (593 if ev == "E2" else 545)
        assert set(d.units) == {"mm/hr"}
        assert set(d.time_interval) == {"HALF_HOUR"}
        assert set(d.product_version) == {"07B"}
        assert set(d.algorithm_id) == {"3IMERGHH"}
        assert (d.half_hour_s == 1800).all()
        assert (d.grid_time_epoch == d.bnds_start).all()
        assert (d.bnds_end - d.bnds_start == 1800).all()
        assert d.in_window.sum() == n_used
    # 窗口内按小时恰好两片
    for ev, n_h in [("E2", 288), ("E1", 264)]:
        d = df[(df.event == ev) & df.in_window]
        starts = pd.to_datetime(d.start_utc)
        per_hour = starts.dt.floor("h").value_counts()
        assert len(per_hour) == n_h and (per_hour == 2).all()


def test_wp33_daily_crosscheck_complete_days_match():
    ck = pd.read_csv(REP / "WP33_IMERG_DAILY_CROSSCHECK.csv", encoding="utf-8-sig")
    for ev, n in [("E2", 11), ("E1", 7), ("E2_EARLY_TEST", 1)]:
        d = ck[(ck.event == ev) & (ck.status == "COMPLETE_MATCH")]
        assert len(d) == n, (ev, len(d))
        assert d.diff_mm.abs().max() < 1e-4
    partial = ck[ck.status == "PARTIAL_WINDOW_DAY"]
    assert len(partial) > 0 and (partial.n_halfhour < 48).all()
    # 半个小时的 depth = rate * 0.5 h：20260704 Late 完整日为 30.2064 mm
    row = ck[(ck.event == "E2_EARLY_TEST") & (ck.day_utc == "2026-07-04")].iloc[0]
    assert abs(row.halfhour_mm - 30.2064) < 1e-3


def test_wp33_known_solution_units_close():
    ks = pd.read_csv(REP / "WP33_RAIN_KNOWN_SOLUTION_TESTS.csv", encoding="utf-8-sig")
    assert len(ks) == 21
    assert set(ks.solver) == {"CPU", "GPU"}
    valid = ks[ks.contract_compliant]
    assert len(valid) == 15
    assert valid.relative_error_pct.abs().max() < 0.2
    # K1 三个尺度、CPU/GPU 均闭合
    k1 = valid[valid.test_id.str.startswith("K1_")]
    assert len(k1) == 6
    assert (k1.relative_error_pct.abs() < 0.01).all()
    # K8：0.5*4+0.5*16 = 10 mm -> 2500 m3
    k8 = ks[ks.test_id.str.contains("K8")]
    assert len(k8) == 2 and (k8.expected_volume_m3 == 2500.0).all()
    assert (k8.observed_final_volume_m3.between(2495, 2500)).all()
    # GPU rain 列不可用；CPU 可用
    assert (~ks[ks.solver == "GPU"].rain_column_usable).all()
    assert ks[ks.solver == "CPU"].rain_column_usable.all()
    # 契约违反：K4（末 knot 早于 sim end）、K5/K6（首 knot>0）
    bad = ks[~ks.contract_compliant]
    assert set(bad.test_id) == {"K4_10x10_CPU", "K4_10x10_GPU", "K5_10x10_CPU",
                               "K5_10x10_GPU", "K6_10x10_CPU", "K6_10x10_GPU"}
    assert (bad[bad.solver == "GPU"].relative_error_pct.abs() > 20).all()


def test_wp33_scs_discretization_and_cn_source():
    e2 = pd.read_csv(REP / "WP17R_RAIN_DIFF_SUMMARY.csv")
    row = e2[e2.scope == "C0_6x9_0_240"].iloc[0]
    assert abs(row.old_mm - 233.9031) < 0.01 and abs(row.new_mm - 116.9516) < 0.01
    # 修正后 CN=100 也不到观测净雨 136.5 -> CN65 不可当已验证
    cn = pd.read_csv(REP / "WP33_SCSCN_CN_SENSITIVITY.csv")
    e2cn = cn[cn.event == "E2"].set_index("cn")
    assert abs(e2cn.loc[100, "net_scs_mm"] - 123.5923) < 0.01
    assert (e2cn.net_scs_mm < 136.5).all()
    assert abs(e2cn.loc[65, "net_scs_mm"] - 39.7491) < 0.01
    # 时间离散：hourly 与 half-hour 累积式一致
    scs = (REP / "WP33_SCSCN_TEMPORAL_DISCRETIZATION.md").read_text()
    assert "123.592293" in scs and "390.889905" in scs
    assert "39.749071" in scs
    assert "BLOCKED_SEMANTICS" in scs


def test_wp33_solver_path_and_no_double_loss():
    p = (REP / "WP33_SOLVER_RAIN_INPUT_PATH.md").read_text()
    for needle in ["input.cpp:", "boundary.cpp:", "infevap.cpp:", "Rainfall_uniform.h:",
                   "cuda_acc_solver.cu:", "row+1 >= num_rows_timeseries",
                   "convert rainfall rate from mm/hr to m/second"]:
        assert needle in p, needle
    par = (C0 / "run.par").read_text()
    for k in ["infiltration", "evaporation", "routing"]:
        assert k not in par
    assert "rainfall\tnet_rain.rain" in par
    # C0 净雨 hash 未改；C0 雨量体积与文件 241 行和一致
    assert _sha(C0 / "net_rain.rain") == "6e20d61d1a6f04b1615e2786b615745a71aa070a5f3465634094fafd665f9341"
    m = json.loads((MAN / "wp33_manifest.json").read_text())
    c0 = m["evidence"]["c0_ledger"]
    assert c0["c0_file_rows_match_eval"] is True
    assert c0["corr_file_rows_match_eval"] is True
    assert c0["c0_net_file_rows"] == 241


def test_wp33_contract_and_manifest():
    y = CFG.read_text()
    assert 'rain_file_units: mm/hr' in y
    assert "first_knot_must_be_zero: true" in y
    assert "last_knot_must_be_at_or_after_sim_time: true" in y
    assert "BLOCKED_SEMANTICS" in y
    assert 'max_known_solution_relative_error_pct: 0.2' in y
    m = json.loads((MAN / "wp33_manifest.json").read_text())
    assert m["status"] == "PASS" and m["diagnostic_only"] is True
    assert m["branch_status"]["RATE_SEMANTICS_CORRECTED"] == "PASS"
    assert m["branch_status"]["CN65_RUNOFF_TRANSFORM"] == "BLOCKED_SEMANTICS"
    assert m["known_solution_tests"]["n"] == 21
    assert m["known_solution_tests"]["n_contract_compliant"] == 15
    assert m["known_solution_tests"]["n_contract_violations"] == 6
    assert m["known_solution_tests"]["max_relative_error_pct"] < 0.2
    for p, h in m["deliverables"].items():
        assert _sha(ROOT / p) == h, p
    g = m["formal_guard"]
    assert g["S11"].startswith("FAIL") and g["S12"] == "LOCKED"
    assert g["E3"] == "NOT_OPEN" and g["E1"] == "shadow_only"
    assert g["c0_modified"] is False
    assert m["no_destructive_actions"] is True
