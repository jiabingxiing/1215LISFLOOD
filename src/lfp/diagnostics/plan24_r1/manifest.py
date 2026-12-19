"""PLAN24-R1 公共工具：路径、哈希、manifest、门禁隔离。

本轮所有输出限定在 plan24_r1 专属目录；任何正式输入（config/、runs/E2、runs/E1、
data/processed/{terrain,channel,hydro,forcing}、原始 GF-3/SWOT）一律只读。
"""
from __future__ import annotations

import hashlib
import json
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[4]
OUT_REPORTS = ROOT / "reports/plan24_r1"
OUT_DATA = ROOT / "data/processed/plan24_r1"
OUT_DERIVED = ROOT / "data/derived/plan24_r1"
OUT_FIGURES = ROOT / "figures/plan24_r1"
OUT_CONFIG = ROOT / "config/experiments/plan24_r1"
OUT_RUNS = ROOT / "runs/diagnostics/PLAN24-R1"
ALLOWED = (OUT_REPORTS, OUT_DATA, OUT_DERIVED, OUT_FIGURES, OUT_CONFIG, OUT_RUNS)

# 正式门禁隔离默认字段（每个 manifest 必须包含，见 PLAN24-R1 §6 P24R1-13）
GATE_ISOLATION = {
    "plan": "PLAN24-R1",
    "diagnostic_only": True,
    "shadow_diagnostic": True,
    "formal_s11_gate_modified": False,
    "formal_s12_unlocked": False,
    "e1_used_for_parameter_tuning": False,
    "official_dem_overwritten": False,
    "official_config_overwritten": False,
}

FORMAL_PATHS = {
    "config/plan22.yaml", "config/plan23.yaml", "config/sites.yaml",
    "config/channel.yaml", "config/grid.yaml", "config/boundary.yaml",
    "config/events.yaml", "config/roughness.yaml",
    "runs/E2/50m-s11best-imerg", "runs/E1/50m-base-imerg",
    "data/processed/terrain", "data/processed/channel",
    "reports/plan22/P22_10_S11_gate.json",
}


def sha256_file(path: Path | str, buf: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(buf), b""):
            h.update(chunk)
    return h.hexdigest()


def git_commit() -> str:
    try:
        return subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True,
            stderr=subprocess.DEVNULL).strip()
    except Exception:
        return "unknown"


def git_status() -> str:
    try:
        return subprocess.check_output(
            ["git", "-C", str(ROOT), "status", "--porcelain"], text=True,
            stderr=subprocess.DEVNULL).strip()
    except Exception:
        return "unknown"


def assert_plan24r1_output(path: Path | str) -> Path:
    p = Path(path).resolve()
    if not any(str(p) == str(r.resolve()) or str(p).startswith(str(r.resolve()) + "/")
               for r in ALLOWED):
        raise PermissionError(f"PLAN24-R1 输出必须位于 plan24_r1 专属目录: {p}")
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def assert_not_formal(path: Path | str) -> None:
    """拒绝写入正式输入/正式门禁产物（§0.2、§6 P24R1-13）。"""
    p = Path(path).resolve()
    for rel in FORMAL_PATHS:
        f = (ROOT / rel).resolve()
        if p == f or str(p).startswith(str(f) + "/"):
            raise PermissionError(f"PLAN24-R1 禁止改写正式路径: {p}")


def record_io(path: Path | str) -> dict:
    p = Path(path)
    if not p.exists():
        return {"path": str(p), "exists": False}
    return {"path": str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p),
            "exists": True, "size_bytes": p.stat().st_size, "sha256": sha256_file(p)}


def write_manifest(script: str, inputs: list, outputs: list, manifest_path: Path | str,
                   extra: dict | None = None, gate: dict | None = None,
                   input_records: list[dict] | None = None) -> None:
    mp = assert_plan24r1_output(manifest_path)
    sp = ROOT / script
    obj = dict(GATE_ISOLATION)
    if gate:
        obj.update(gate)
    obj.update({
        "script": script,
        "script_sha256": sha256_file(sp) if sp.exists() else "unknown",
        "command": " ".join([sys.executable, *sys.argv]),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "libraries": {m: _version(m) for m in
                      ("numpy", "scipy", "pandas", "rasterio", "geopandas",
                       "shapely", "pyproj", "matplotlib", "pyarrow")},
        "git_commit": git_commit(),
        "git_status_porcelain": git_status(),
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "created_local": datetime.now().astimezone().isoformat(timespec="seconds"),
        "inputs": input_records if input_records is not None
        else [record_io(p) for p in inputs],
        "outputs": [record_io(p) for p in outputs],
        "gate_isolation": dict(GATE_ISOLATION),
    })
    if extra:
        obj["extra"] = extra
    mp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def _version(mod: str) -> str:
    try:
        return __import__(mod).__version__
    except Exception:
        return "missing"


def load_config(name: str) -> dict:
    return yaml.safe_load((OUT_CONFIG / name).read_text(encoding="utf-8")) or {}


def md_table(rows: list[dict], cols: list[str] | None = None) -> str:
    if not rows:
        return "_（无记录）_"
    cols = cols or list(rows[0].keys())
    out = ["| " + " | ".join(cols) + " |",
           "|" + "|".join("---" for _ in cols) + "|"]
    for r in rows:
        vals = []
        for c in cols:
            v = r.get(c)
            if v is None:
                vals.append("")
            elif isinstance(v, float):
                vals.append(f"{v:.4g}")
            else:
                vals.append(str(v).replace("|", "\\|").replace("\n", " "))
        out.append("| " + " | ".join(vals) + " |")
    return "\n".join(out)
