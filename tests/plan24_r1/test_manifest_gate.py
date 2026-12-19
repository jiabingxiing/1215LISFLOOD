"""PLAN24-R1 §10.5 manifest / hash / 正式文件不可变 / 门禁隔离（8 项）与 E1 shadow 协议测试。

这些测试只读正式输入；任何写入都只发生在 plan24_r1 专属目录。
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lfp.diagnostics.plan24_r1.manifest import (  # noqa: E402
    ALLOWED, FORMAL_PATHS, GATE_ISOLATION, assert_not_formal,
    assert_plan24r1_output, sha256_file, write_manifest,
)

REP = ROOT / "reports/plan24_r1"
MAN = REP / "manifests"


def _manifests():
    return sorted(MAN.glob("*.json"))


def test_gate_isolation_defaults_exact():
    expect = {
        "plan": "PLAN24-R1", "diagnostic_only": True, "shadow_diagnostic": True,
        "formal_s11_gate_modified": False, "formal_s12_unlocked": False,
        "e1_used_for_parameter_tuning": False, "official_dem_overwritten": False,
        "official_config_overwritten": False,
    }
    assert GATE_ISOLATION == expect
    # §6 的每一条都必须出现在默认字段中
    for k in ("plan", "diagnostic_only", "shadow_diagnostic",
              "formal_s11_gate_modified", "formal_s12_unlocked",
              "e1_used_for_parameter_tuning", "official_dem_overwritten",
              "official_config_overwritten"):
        assert k in GATE_ISOLATION


def test_every_manifest_has_gate_fields_and_hashes():
    ms = _manifests()
    assert len(ms) >= 1
    for p in ms:
        obj = json.loads(p.read_text(encoding="utf-8"))
        for k, v in GATE_ISOLATION.items():
            assert obj.get(k) == v, f"{p.name}: {k}={obj.get(k)!r} != {v!r}"
        assert "script" in obj and "script_sha256" in obj
        assert "git_commit" in obj and obj["git_commit"] not in ("", None)
        assert "outputs" in obj and isinstance(obj["outputs"], list)
        assert obj.get("gate_isolation") == GATE_ISOLATION
        # 输出路径必须位于允许目录
        for o in obj["outputs"]:
            assert o["exists"], f"{p.name}: 缺输出 {o['path']}"


def test_actual_output_paths_are_inside_allowed_dirs():
    for p in _manifests():
        obj = json.loads(p.read_text(encoding="utf-8"))
        for o in obj["outputs"]:
            rp = (ROOT / o["path"]).resolve()
            assert any(str(rp).startswith(str(a.resolve()) + "/") or str(rp) == str(a.resolve())
                       for a in ALLOWED), f"输出越界: {rp}"


def test_formal_paths_rejected_for_writes():
    for rel in FORMAL_PATHS:
        with pytest.raises(PermissionError):
            assert_not_formal(ROOT / rel / "x.txt" if not (ROOT / rel).suffix else ROOT / rel)
    # 正式配置与 E2/E1 根目录都不允许写
    with pytest.raises(PermissionError):
        assert_not_formal(ROOT / "config/plan22.yaml")
    with pytest.raises(PermissionError):
        assert_not_formal(ROOT / "runs/E2/50m-s11best-imerg/dem.asc")
    with pytest.raises(PermissionError):
        assert_not_formal(ROOT / "runs/E1/50m-base-imerg/start.wd")
    # 但 plan24_r1 路径允许
    assert_plan24r1_output(REP / "x.md")
    assert_plan24r1_output(ROOT / "data/derived/plan24_r1/x.tif")


def test_allow_e1_lock_unchanged():
    import yaml
    cfg = yaml.safe_load((ROOT / "config/plan22.yaml").read_text(encoding="utf-8"))
    assert cfg.get("allow_e1_execution") is False
    src = (ROOT / "src/lfp/plan22.py").read_text(encoding="utf-8")
    assert "def e1_allowed" in src
    # 影子运行目录存在或不存在都不解锁
    assert (ROOT / "runs/diagnostics/PLAN24-R1/E1_SHADOW_BASELINE").exists()


def test_formal_hashes_match_p24r1_00_freeze():
    frozen = json.loads((REP / "P24R1_00_manifest.json").read_text(encoding="utf-8"))
    # 00 manifest 里记录了正式输入哈希；逐项重算并与冻结值比较
    files = {}
    for key in ("inputs", "outputs"):
        for rec in frozen.get(key, []):
            if isinstance(rec, dict) and rec.get("exists"):
                files[rec["path"]] = rec["sha256"]
    targets = {k: v for k, v in files.items()
               if k.startswith(("data/processed/terrain/", "data/processed/channel/",
                                "config/"))}
    assert targets, "00 manifest 未记录正式输入哈希"
    for rel, h in targets.items():
        p = ROOT / rel
        assert p.exists(), rel
        assert sha256_file(p) == h, f"正式输入被修改: {rel}"


def test_s11_gate_json_unchanged():
    p = ROOT / "reports/plan22/P22_10_S11_gate.json"
    obj = json.loads(p.read_text(encoding="utf-8"))
    # 不得被改成 PASS
    txt = p.read_text(encoding="utf-8")
    assert obj.get("allow_s12") is False
    assert obj.get("e_mass") == 0.002465
    assert obj.get("e_mass_pass") is False
    assert "S11 未通过" in obj.get("decision", "")
    import yaml
    cfg = yaml.safe_load((ROOT / "config/experiments/plan24_r1/shadow_run.yaml")
                         .read_text(encoding="utf-8"))
    assert cfg.get("diagnostic_only") is True
    assert cfg.get("shadow_diagnostic") is True
    assert cfg["frozen"]["e2_params"]["n_c"] == 0.03
    assert cfg["frozen"]["e2_params"]["k_f"] == 0.8
    assert cfg["frozen"]["e2_params"]["dscale"] == 0.75
    assert cfg["frozen"]["solver_binary_sha256"] == sha256_file(
        ROOT / cfg["frozen"]["solver_binary"])


def test_write_manifest_refuses_formal_target_and_records_hash(tmp_path):
    # 写入正式目录被拒绝
    with pytest.raises(PermissionError):
        write_manifest("scripts/plan24_r1/24r1_00_inventory.py", [], [],
                       ROOT / "config/plan22.yaml")
    # 写入 plan24_r1 目录并自动记录脚本哈希、库版本
    mp = ROOT / "reports/plan24_r1/manifests/_pytest_manifest.json"
    write_manifest("scripts/plan24_r1/24r1_00_inventory.py", [], [], mp,
                   extra={"unit_test": True})
    try:
        obj = json.loads(mp.read_text(encoding="utf-8"))
        assert obj["extra"]["unit_test"] is True
        assert obj["script_sha256"] == sha256_file(
            ROOT / "scripts/plan24_r1/24r1_00_inventory.py")
        assert obj["libraries"]["numpy"] != "missing"
        assert obj["gate_isolation"] == GATE_ISOLATION
    finally:
        mp.unlink(missing_ok=True)


def test_e1_shadow_protocol_and_run_manifest_are_diagnostic_only():
    proto = (REP / "P24R1_06_E1_shadow_protocol.md").read_text(encoding="utf-8")
    assert "SHADOW_DIAGNOSTIC" in proto
    assert "±6 h" in proto and "不是观测精度" in proto
    m = json.loads((REP / "P24R1_06_E1_shadow_run_manifest.json").read_text(encoding="utf-8"))
    for k, v in GATE_ISOLATION.items():
        assert m[k] == v
    assert m["run_mode"] == "E1_SHADOW_DIAGNOSTIC"
    assert m["time_window"]["selection_of_best_csi_time"] is False
    assert m["time_window"]["window_is_not_precision"] is True
    assert m["e1_used_for_parameter_tuning"] is False
    assert m["frozen_params"]["n_c"] == 0.03
    assert m["solver_binary_sha256"] == sha256_file(ROOT / m["solver_binary"])
    # 正式 E1 目录未被写入
    assert not (ROOT / "runs/E1/50m-base-imerg/res.mass").exists()
    # 影子输出在 diagnostics 独立目录
    assert (ROOT / m["run"]).is_relative_to(ROOT / "runs/diagnostics/PLAN24-R1")


def test_e1_full_baseline_meets_plan_5_both_conditions():
    """PLAN §P24R1-06 第 5 条：E1 shadow baseline 必须同时满足冻结 E2 参数与原始地形。"""
    m = json.loads((REP / "P24R1_06_E1_full_baseline_manifest.json")
                   .read_text(encoding="utf-8"))
    cls = m["baseline_classification"]
    assert cls["this_run"] == "FROZEN_E2_PARAMS_PLUS_ORIGINAL_TERRAIN_BASELINE"
    assert cls["meets_frozen_e2_params"] is True
    assert cls["meets_original_e1_terrain"] is True
    assert cls["meets_original_e1_builder_aggregation"] is True
    run_dir = ROOT / m["run"]
    assert run_dir.is_relative_to(ROOT / "runs/diagnostics/PLAN24-R1")
    # 参数写入 case manifest（不重复在分析 manifest 顶层），两者均需一致
    cm = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    assert cm["params"]["n_c"] == 0.03 and cm["params"]["k_f"] == 0.8
    assert cm["params"]["dscale"] == 0.75
    assert cm["initial_condition"].startswith("原始 E1 start.wd")
    for f in ("dem.asc", "manning.asc", "model.bci", "model.bdy", "start.wd",
              "run.par", "run.log", "res.mass", "run_manifest.json"):
        assert (run_dir / f).exists(), f
    # 原始初场/边界/降雨未被替换
    for f in ("start.wd", "model.bci", "model.bdy", "net_rain.rain"):
        assert sha256_file(run_dir / f) == sha256_file(
            ROOT / "runs/E1/50m-base-imerg" / f), f
    assert not (ROOT / "runs/E1/50m-base-imerg/res.mass").exists()
    # 另外两个运行明确标为各缺一项，不得冒充完整基线
    s = json.loads((REP / "P24R1_06_E1_shadow_run_manifest.json")
                   .read_text(encoding="utf-8"))
    assert s["baseline_classification"]["this_run"] == "FROZEN_PARAM_DIAGNOSTIC_BASELINE"
    assert s["baseline_classification"]["meets_original_e1_terrain"] is False
    assert s["baseline_classification"]["terrain_diff_vs_original"]["dem_cells_different"] > 0
    assert s["baseline_classification"]["terrain_diff_vs_original"]["manning_cells_different"] > 0
    r = json.loads((REP / "P24R1_06_E1_original_replay_manifest.json")
                   .read_text(encoding="utf-8"))
    assert r["baseline_classification"]["this_run"] == "ORIGINAL_CASE_REPLAY_DIAGNOSTIC"
    assert r["baseline_classification"]["meets_frozen_e2_params"] is False
    # 报告里必须有完整 baseline 的注明
    rep = (REP / "P24R1_06_E1_full_baseline.md").read_text(encoding="utf-8")
    assert "SHADOW_DIAGNOSTIC" in rep
    assert "冻结 E2 参数" in rep and "原始" in rep
    # 只差初场的 spinup 对照：参数/地形相同，初场不同；不得冒充原始初场
    sp = json.loads((REP / "P24R1_06_E1_full_spinbase_manifest.json")
                    .read_text(encoding="utf-8"))
    assert sp["baseline_classification"]["this_run"] == (
        "FROZEN_E2_PARAMS_PLUS_ORIGINAL_TERRAIN_SPINUP_BASELINE")
    assert sp["baseline_classification"]["meets_frozen_e2_params"] is True
    assert sp["baseline_classification"]["meets_original_e1_terrain"] is True
    assert sp["baseline_classification"]["meets_original_e1_spinup"] is False
    assert sp["baseline_classification"]["spinup_used"] is True
    # 同一参数/地形：case manifest 的 params 一致
    cm2 = json.loads((ROOT / sp["run"] / "manifest.json").read_text(encoding="utf-8"))
    assert cm2["params"] == cm["params"]
    # 预热用例 run 目录存在
    for f in ("dem.asc", "manning.asc", "start.wd", "run.par", "res.mass",
              "run_manifest.json"):
        assert (ROOT / sp["run"] / f).exists(), f


def test_e1_time_window_metrics_cover_thresholds_and_common_valid_area():
    met = pd.read_csv(REP / "P24R1_06_E1_time_window_metrics.csv")
    assert set(met["depth_threshold_m"].astype(float)) == {0.05, 0.1, 0.15, 0.3}
    assert set(met["gf3_class_threshold"]) == {"conservative", "primary", "permissive"}
    assert set(met["observed"]) == {"0824_water", "new_water"}
    assert met["offset_h"].min() == -6 and met["offset_h"].max() == 6
    assert met["candidate_local"].nunique() == 13
    # 只在共同有效区：有效格数小于模型格数，且固定不随时间变化
    summ = pd.read_csv(REP / "P24R1_06_E1_time_window_summary.csv")
    assert len(summ) > 0
    m = json.loads((REP / "P24R1_06_E1_shadow_run_manifest.json").read_text(encoding="utf-8"))
    assert m["gf3_masks"]["model_valid_cells"] > 0
    assert m["gf3_masks"]["model_valid_cells"] < 1075 * 658
    assert m["gf3_masks"]["classification_thresholds"] == [
        "conservative", "primary", "permissive"]
