"""PLAN22 配置与门禁校验辅助。

- `load_plan22_config`: 读取 config/plan22.yaml；`REQUIRED`/缺失基线哈希直接报错；
- `baseline_hashes_valid`: 校验基线 manifest 中的 input_hashes 完整且与实际文件一致；
- `e1_allowed`: 只有 S11 门禁通过（reports/plan22/P22_10_S11_gate.json 的 pass=true）才允许生成 E1 case。
"""
from __future__ import annotations

import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def load_plan22_config(path: str | Path | None = None) -> dict:
    p = Path(path) if path else ROOT / "config/plan22.yaml"
    cfg = yaml.safe_load(open(p, encoding="utf-8"))
    base = cfg.get("baseline", {})
    if not base.get("run_id") or str(base.get("run_id")).upper() == "REQUIRED":
        raise ValueError("PLAN22 配置缺少 baseline.run_id")
    if not base.get("manifest"):
        raise ValueError("PLAN22 配置缺少 baseline.manifest")
    if not base.get("solver_binary_sha256") or \
            str(base.get("solver_binary_sha256")).upper() == "REQUIRED":
        raise ValueError("PLAN22 配置缺少 baseline.solver_binary_sha256")
    # manifest 必须存在且含 input_hashes
    mp = Path(base["manifest"])
    if not mp.is_absolute():
        mp = ROOT / mp
    if not mp.exists():
        raise ValueError(f"PLAN22 基线 manifest 不存在: {mp}")
    m = json.loads(mp.read_text(encoding="utf-8"))
    hashes = m.get("input_hashes") or {}
    if not hashes:
        raise ValueError("PLAN22 基线 manifest 缺少 input_hashes")
    if m.get("stop_condition_triggered"):
        raise ValueError("PLAN22 基线冻结触发停止条件，禁止运行")
    return cfg


def baseline_hashes_valid(manifest_path: str | Path,
                          check_files: bool = True) -> bool:
    """校验基线 manifest 中每个 input_hashes 文件存在且 SHA256 一致。"""
    from .io import sha256
    mp = Path(manifest_path)
    if not mp.is_absolute():
        mp = ROOT / mp
    m = json.loads(mp.read_text(encoding="utf-8"))
    hashes = m.get("input_hashes") or {}
    if not hashes:
        return False
    for rel, h in hashes.items():
        fp = Path(rel)
        if not fp.is_absolute():
            fp = ROOT / rel
        if not fp.exists():
            return False
        if check_files and sha256(fp) != h:
            return False
    return True


def e1_allowed(gate_json: str | Path | None = None) -> bool:
    """S11 未通过时拒绝生成 E1 case。"""
    p = Path(gate_json) if gate_json else ROOT / "reports/plan22/P22_10_S11_gate.json"
    if not p.exists():
        return False
    try:
        g = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return False
    return bool(g.get("pass")) and bool(g.get("s11_pass"))


def rain_allowed_mask(upa_km2, boundary_upa_km2: float) -> np.ndarray:
    """局地降雨掩膜：upa ≥ 边界站汇水面积的上游汇水区不得重复施加降雨。

    上游 QVAR 已包含该汇水区的径流；仅对域内局地汇水区（upa < boundary_upa）
    施加净雨。返回布尔掩膜（True = 允许降雨）。
    """
    import numpy as np
    return np.asarray(upa_km2) < float(boundary_upa_km2)


def check_no_overwrite(run_dir) -> None:
    """目标 run 目录已有结果文件（res.mass 等）时拒绝覆盖。"""
    from pathlib import Path
    d = Path(run_dir)
    for name in ("res.mass", "res.stage", "eval.json"):
        if (d / name).exists():
            raise FileExistsError(f"拒绝覆盖已有结果: {d / name}")
