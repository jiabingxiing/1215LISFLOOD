"""WP34 R0/R1/R2 单因素可比性与结果测试（只读）。"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def test_wp34_single_factor_comparability():
    c = json.loads((REP / "WP34_RUN_COMPARABILITY.json").read_text())
    assert set(c["comparisons"]) == {"R1", "R2_CN60", "R2_CN80", "R2_CN100"}
    for name, d in c["comparisons"].items():
        assert d["solver_inputs_differing"] == ["net_rain.rain"], name
        for k in ("binary_identical", "eval_script_identical", "run_par_identical",
                  "hoo_extractor_identical", "hoo_operator_identical",
                  "reach_definition_identical"):
            assert d[k] is True, (name, k)
    # 三个 R2 只有 net_rain 不同，彼此也同二进制
    runs = c["runs"]
    assert runs["R0"]["binary_sha256"] == runs["R1"]["binary_sha256"]
    assert all(runs[f"R2_{k}"]["binary_sha256"] == runs["R0"]["binary_sha256"] for k in ("CN60", "CN80", "CN100"))


def test_wp34_rain_and_mass_ledger():
    df = pd.read_csv(REP / "WP34_RAIN_AND_MASS_LEDGER.csv", encoding="utf-8-sig")
    assert len(df) == 5
    get = df.set_index("variant")
    r0 = get.loc["R0_LEGACY_E2_2X_RAIN"]
    r1 = get.loc["R1_RATE_CORRECTED_CN65"]
    assert abs(r0.rain_file_240_sum_mm - 124.2648) < 1e-3
    assert abs(r1.rain_file_240_sum_mm - 35.4633) < 1e-3
    assert r1.eval_rain_m3 < 0.3 * r0.eval_rain_m3
    assert abs(r0.eval_emass - 0.002465) < 1e-6
    assert abs(r1.eval_emass - 0.001636) < 1e-6
    # 241 行 vs 240 行定义分离（不得混比）
    assert (df.rain_file_241_sum_mm > df.rain_file_240_sum_mm).all()
    # R0 旧雨量比 R1 高 2×（同一 gross 口径）
    assert abs(r0.rain_file_240_sum_mm / r1.rain_file_240_sum_mm - 3.5034) < 0.01


def test_wp34_station_direction():
    df = pd.read_csv(REP / "WP34_R0_R1_METRIC_DELTA.csv", encoding="utf-8-sig")
    d = df.set_index(["group", "metric"])
    # 80704100 改善
    assert d.loc[("station_80704100", "nse_rise"), "delta"] > 0
    assert d.loc[("station_80704100", "rmse_rise_m"), "delta"] < 0
    # 80704000 变差（必须如实报告，不能只报改善）
    assert d.loc[("station_80704000", "nse_rise"), "delta"] < 0
    assert d.loc[("station_80704000", "rmse_rise_m"), "delta"] > 0
    # E_mass 未达门限
    assert d.loc[("emass", "emass"), "R1_corrected"] > 1e-3


def test_wp34_manifest_and_guard():
    m = json.loads((MAN / "wp34_manifest.json").read_text())
    assert m["status"] == "EXECUTED_DIAGNOSTIC" and m["diagnostic_only"] is True
    assert m["r2_is_unvalidated_sensitivity"] is True
    assert m["sar"] == "E2_SAR_NOT_AVAILABLE"
    g = m["formal_guard"]
    assert g["S11"].startswith("FAIL") and g["S12"] == "LOCKED"
    assert g["E3"] == "NOT_OPEN" and g["E1"] == "shadow_only"
    assert g["c0_modified"] is False and g["historical_e2_modified"] is False
    for p, h in m["deliverables"].items():
        assert _sha(ROOT / p) == h, p
    txt = (REP / "WP34_E2_RAIN_CORRECTION_HYDRO_RESPONSE.md").read_text()
    assert "未验证参数敏感性" in txt
    assert "不足以宣称" in txt
    assert "无独立" in txt
