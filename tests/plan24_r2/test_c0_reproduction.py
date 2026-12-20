"""PLAN24-R2 §P24R2-02 回归测试：E2 C0 基线重现（存储输出回归 + 可选运行目录检查）。

只依赖入库的轻量 manifest/CSV（任何机器可跑）；需要 `runs/` 下大文件的检查在文件不存在时跳过，不伪称通过。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

REP, MAN = C.REP, C.MAN
RUN_PROD = "P24R2-C0-E2-BASE"
RUN_FIXAB = "P24R2-C0-E2-BASE-FIXAB"
OFFICIAL = {"80704000_HOO_A_OFFICIAL_WINDOW__HOO-A": "80704000", "80704100_HOO_A_OFFICIAL_WINDOW__HOO-A": "80704100"}


def _man() -> dict:
    return json.loads((MAN / "C0_run_manifest.json").read_text())


def _skip_unless(*paths: Path):
    for p in paths:
        if not p.exists():
            pytest.skip(f"缺少 {p}")


# ---------------------------------------------------------------- 状态与门禁
def test_status_pass_and_all_checks():
    m = _man()
    assert m["status"] == "PASS"
    assert all(m["checks"].values()), m["checks"]
    assert set(m["checks"]) >= {"config_ledger_all_pass", "hoo_versions_match_r1", "runs_healthy", "eval_equals_frozen",
                                "bitwise_equals_frozen", "official_script_equals_fast_eval", "fast_reader_bitwise_equal",
                                "no_nan_inf_negative"}


def test_config_ledger_and_input_hashes_match_r1_freeze():
    cfg = _man()["config_ledger"]
    assert cfg["all_pass"] and all(cfg["checks"].values())
    assert len(cfg["input_hashes"]) == 8
    assert all(v["matches_r1_freeze"] for v in cfg["input_hashes"].values())


def test_hoo_operator_versions_match_r1():
    hv = _man()["hoo_versions"]
    assert hv["all_match_r1"]
    assert all(v["matches"] for k, v in hv.items() if isinstance(v, dict) and "path" in v)


# ---------------------------------------------------------------- 逐位复现
def test_new_c0_equals_frozen_c0_bitwise():
    b = _man()["bitwise"]
    s = b["new_vs_frozen_snapshot_files"]
    assert s["n"] == s["n_equal"] == 1443 and s["aggregate_equal"] is True
    assert all(b["new_vs_frozen_small_files"].values()), b["new_vs_frozen_small_files"]
    dig = json.loads((MAN / "P24R2_02_C0_frozen_outputs_digest.json").read_text())
    assert dig["n_files"] == 1443


def test_frozen_c0_directory_not_written():
    """冻结 C0 目录只读：不得留有本阶段新建的文件（输出摘要改存 manifests/）。"""
    assert not (C.C0 / "outputs_digest.json").exists()
    assert (MAN / "P24R2_02_C0_frozen_outputs_digest.json").exists()


def test_eval_equals_frozen_eval_json():
    m = _man()
    assert m["eval_reproduction"]["new_equals_frozen"] is True
    _skip_unless(C.C0 / "eval.json")
    frozen = json.loads((C.C0 / "eval.json").read_text())
    assert frozen["emass"] == m["eval_prod"]["emass"]


# ---------------------------------------------------------------- 正式门禁口径未改
def test_official_metrics_and_gate_not_relabelled():
    e = _man()["eval_prod"]
    assert e["emass"] > 1e-3 and e["emass_pass"] is False          # S11 仍 FAIL
    assert e["emass"] == pytest.approx(0.002465, abs=2e-6)
    s = e["stations"]
    assert s["80704000"]["nse_rise"] == pytest.approx(0.8755, abs=2e-4)
    assert s["80704000"]["rmse_rise_m"] == pytest.approx(1.2348, abs=2e-3)
    assert s["80704000"]["peak_timing_h"] == pytest.approx(1.47, abs=0.02)
    assert s["80704100"]["nse_rise"] == pytest.approx(0.8700, abs=2e-4)
    assert s["80704100"]["rmse_rise_m"] == pytest.approx(1.0103, abs=2e-3)
    assert s["80704100"]["peak_timing_h"] == pytest.approx(8.05, abs=0.02)
    assert s["80704100"]["gate"] == {"nse_rise": True, "rmse_rise_m": False, "peak_timing_h": False}


def test_official_script_equals_fast_eval_and_reader_equivalence():
    m = _man()
    assert all(v["equals_fast_eval"] for v in m["official_script"].values())
    assert all(v["returncode"] == 0 for v in m["official_script"].values())
    assert all(v["all_bitwise_equal"] for v in m["fast_reader_equivalence"].values())


def test_no_nan_inf_negative_depth():
    sc = _man()["scans"]
    for r in (RUN_PROD, RUN_FIXAB):
        assert sc[r]["n_wd_nan"] == 0 and sc[r]["n_wd_inf"] == 0 and sc[r]["n_wd_negative"] == 0
        assert sc[r]["n_snapshots"] == 481


# ---------------------------------------------------------------- 修复二进制的角色
def test_fixab_is_robustness_not_physical_factor():
    m = _man()
    assert "数值稳健性" in m["fixab_role"] and "不是物理因子" in m["fixab_role"]
    fx = m["bitwise"]["fixab_vs_prod_snapshot_files"]
    assert fx["n"] == 1443 and fx["n_equal"] <= fx["n"]
    assert m["fixab_vs_prod"]["n_compared"] == 13 and set(m["fixab_vs_prod"]) >= {"wd", "qx", "qy"}
    # 全事件内 C0-FIXAB 与 C0 的差别必须如实记录（P24R2-01 的 6 h 窗口逐位一致不能外推到 240 h）
    same = fx["aggregate_equal"] and m["fixab_vs_prod"]["wd"]["bitwise_identical"]
    if not same:
        assert m["fixab_vs_prod"]["wd"]["max_abs_diff"] > 0


def test_inundation_stats_are_descriptive():
    sc = _man()["scans"][RUN_PROD]
    assert "不得表述为已由范围观测验证" in sc["note"]
    assert sc["thresholds_m"] == [0.1, 0.3, 0.5]


# ---------------------------------------------------------------- 账本
def test_boundary_ledger_reproduces_official_emass_and_identity():
    led = pd.read_csv(REP / "P24R2_02_boundary_ledger_prod.csv")
    e = _man()["eval_prod"]
    assert led.emass_cum.iloc[-1] == pytest.approx(e["emass"], rel=2e-3)
    assert np.allclose(led.dV_m3, led.Qin_cum_m3 + led.Rain_cum_m3 - led.Qout_cum_m3 + led.residual_m3)
    assert led.Qin_cum_m3.iloc[-1] == pytest.approx(e["inflow"]["boundary_m3"], rel=1e-3)
    assert led.Rain_cum_m3.iloc[-1] == pytest.approx(e["inflow"]["rain_m3"], rel=1e-3)
    assert led.Qout_cum_m3.iloc[-1] == pytest.approx(e["outflow"]["total_m3"], rel=1e-3)


# ---------------------------------------------------------------- HOO
def test_hoo_metrics_valid_and_same_official_convention():
    """HOO-A 与官方评分同口径；全部候选有数值（曾因时间单位错误全为 NaN）。"""
    m = _man()
    for tag in ("prod", "fixAB"):
        mm = pd.read_csv(REP / f"P24R2_02_hoo_metrics_{tag}.csv", dtype={"station_id": str, "candidate_id": str})
        assert len(mm) == 40
        assert mm[["nse_rise", "rmse_m", "peak_timing_h"]].notna().all().all()
        assert (mm.status == "evaluated").all()
        a = mm[mm.candidate_id.isin(OFFICIAL)].set_index("candidate_id")
        e = m["eval_prod"] if tag == "prod" else m["eval_fixAB"]
        for cid, sid in OFFICIAL.items():
            assert a.loc[cid, "station_id"] == sid
            assert a.loc[cid, "nse_rise"] == pytest.approx(e["stations"][sid]["nse_rise"], abs=3e-4)
            assert a.loc[cid, "rmse_m"] == pytest.approx(e["stations"][sid]["rmse_rise_m"], abs=3e-4)
        cs = pd.read_csv(REP / f"P24R2_02_hoo_class_summary_{tag}.csv")
        assert len(cs) == 12 and (cs.n > 0).all()          # 3 站 × A/B/C/D 全部并列报告，不选优


def test_hoo_time_is_hours_since_simulation_start():
    d = C.RUNS / RUN_PROD / "hoo"
    _skip_unless(d / "hoo_station_timeseries.parquet", d / "hoo_manifest.json")
    man = json.loads((d / "hoo_manifest.json").read_text())
    assert "hours since simulation start" in man["time_base"]
    st = pd.read_parquet(d / "hoo_station_timeseries.parquet", columns=["t_h"])
    assert st.t_h.max() == pytest.approx(240.0, abs=0.1) and st.t_h.min() < 0.01


def test_q_peak_table_covers_ningming_sections():
    qp = pd.read_csv(REP / "P24R2_02_hoo_qpeak_prod.csv", dtype={"geometry_id": str, "station_id": str})
    assert len(qp) == 12
    assert (qp.geometry_id.str.contains("LEG")).sum() == 6            # 宁明 2 腿 × (本断面/上下游 1 km)
    assert (qp.geometry_id.str.contains("80704100_NEAREST")).sum() == 3         # 县城站最近断面 × 3
    assert (qp.geometry_id.str.contains("80703500_CONFIG_SECTION")).sum() == 3  # 下游边界断面，仅诊断
    assert qp.Q_peak_m3s.notna().all() and (qp.Q_peak_m3s > 0).all()
    assert (qp.q_provenance != "").all()                    # 观测 Q 来源未核实的标注必须保留
