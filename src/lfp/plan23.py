"""PLAN23 配置、安全锁与诊断运行目录辅助（diagnostic_only）。

PLAN23 不允许放宽正式门限、不允许进入 S12/E1、不允许改写正式 S11 gate。
本模块只读配置并校验安全字段；不会修改任何正式门禁文件。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]

REQUIRED_LOCKS = {
    "mode": "diagnostic_only",
    "allow_threshold_change": False,
    "allow_formal_s11_promotion": False,
    "allow_e1_execution": False,
    "allow_s12_execution": False,
    "allow_overwrite": False,
}


def load_plan23_config(path: str | Path | None = None) -> dict:
    p = Path(path) if path else ROOT / "config/plan23.yaml"
    if not p.is_absolute():
        p = ROOT / p
    cfg = yaml.safe_load(p.read_text(encoding="utf-8"))
    for k, v in REQUIRED_LOCKS.items():
        if k not in cfg:
            raise ValueError(f"config/plan23.yaml 缺少安全字段 {k}")
        if cfg[k] != v:
            raise ValueError(f"安全字段 {k}={cfg[k]!r} 不允许修改（必须为 {v!r}）")
    if not cfg.get("baseline", {}).get("run_id"):
        raise ValueError("config/plan23.yaml 缺少 baseline.run_id")
    return cfg


def validate_diagnostic_dir(run_dir: str | Path) -> Path:
    """拒绝覆盖：目标目录已存在任何结果文件时抛错。"""
    d = Path(run_dir)
    if not d.is_absolute():
        d = ROOT / d
    for name in ("res.mass", "res.stage", "eval.json", "plan23_mass_steps.csv"):
        if (d / name).exists():
            raise FileExistsError(f"拒绝覆盖已有结果: {d / name}")
    return d


def validate_run_id(run_id: str) -> bool:
    """PLAN23 §17.1 run_id：禁止 best/final/production 等正式候选命名。"""
    # P23_<case>_<solver>[_<solver>]_<hash8>_<timestamp>：允许 solver 含一个
    # 可选段（如 cuda_acc），但时间戳必须为 8–14 位数字。
    if not re.match(r"^P23_[A-Za-z0-9]+(_[A-Za-z0-9]+){2,3}_[0-9]{8,14}$",
                    run_id):
        return False
    low = run_id.lower()
    return not any(w in low for w in ("best", "final", "production", "formal"))


def formal_gate_paths() -> list[Path]:
    return [ROOT / "reports/plan22/P22_10_S11_gate.json",
            ROOT / "config/plan22.yaml",
            ROOT / "config/plan23.yaml"]


def assert_not_formal_gate(path: str | Path) -> None:
    """diagnostic_only 产物不得写入正式 S11 gate / plan22 配置。"""
    p = Path(path)
    if not p.is_absolute():
        p = ROOT / p
    p = p.resolve()
    for formal in formal_gate_paths():
        fp = formal.resolve()
        if p == fp:
            raise PermissionError(f"PLAN23 diagnostic_only 产物不能写入正式门禁: {p}")
    if p.name.upper().startswith("P22_10_S11_GATE"):
        raise PermissionError(f"PLAN23 不能改写正式 S11 gate: {p}")


def load_p22_gate_state(gate_json: str | Path | None = None) -> dict:
    """读取（只读）P22 正式门禁，用于报告而不修改。"""
    p = Path(gate_json) if gate_json else ROOT / "reports/plan22/P22_10_S11_gate.json"
    if not p.is_absolute():
        p = ROOT / p
    if not p.exists():
        return {"exists": False}
    g = json.loads(p.read_text(encoding="utf-8"))
    return {"exists": True, "s11_pass": bool(g.get("s11_pass")),
            "pass": bool(g.get("pass_flag")),
            "allow_s12": bool(g.get("allow_s12"))}
