"""PLAN24 P24-01 公共工具：路径、哈希、manifest、只写 plan24 目录。

所有 P24-01 脚本只读取正式输入，输出限制在 reports/plan24、
data/processed/plan24、figures/plan24，不写 config 或既有正式结果。
"""
from __future__ import annotations

import hashlib
import json
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
OUT_DATA = ROOT / "data/processed/plan24"
OUT_REPORTS = ROOT / "reports/plan24"
OUT_FIGURES = ROOT / "figures/plan24"
ALLOWED_OUTPUT_ROOTS = (OUT_DATA, OUT_REPORTS, OUT_FIGURES)


def sha256_file(path: Path | str, buf: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(buf), b""):
            h.update(chunk)
    return h.hexdigest()


def md5_file(path: Path | str, buf: int = 1 << 20) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(buf), b""):
            h.update(chunk)
    return h.hexdigest()


def git_commit() -> str:
    try:
        return subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True, stderr=subprocess.DEVNULL
        ).strip()
    except Exception:
        return "unknown"


def git_status() -> str:
    try:
        return subprocess.check_output(
            ["git", "-C", str(ROOT), "status", "--porcelain"], text=True, stderr=subprocess.DEVNULL
        ).strip()
    except Exception:
        return "unknown"


def command_line() -> str:
    return " ".join([sys.executable, *sys.argv])


def _record(path: Path | str) -> dict:
    p = Path(path)
    if not p.exists():
        return {"path": str(p), "exists": False}
    return {"path": str(p), "exists": True, "size_bytes": p.stat().st_size,
            "sha256": sha256_file(p)}


def assert_plan24_output(path: Path | str) -> Path:
    p = Path(path).resolve()
    if not any(str(p).startswith(str(r.resolve()) + "/") for r in ALLOWED_OUTPUT_ROOTS):
        raise PermissionError(f"P24-01 输出必须位于 plan24 目录: {p}")
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def write_manifest(script: str, inputs: list[Path | str], outputs: list[Path | str],
                   manifest_path: Path | str, extra: dict | None = None,
                   input_records: list[dict] | None = None) -> None:
    """保存输入/输出哈希、代码版本、执行命令和 UTC/本地时间。"""
    mp = assert_plan24_output(manifest_path)
    script_path = ROOT / script
    obj = {
        "plan": "PLAN24-R1 P24-01",
        "script": script,
        "script_sha256": sha256_file(script_path) if script_path.exists() else "unknown",
        "command": command_line(),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "git_commit": git_commit(),
        "git_status_porcelain": git_status(),
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "created_local": datetime.now().astimezone().isoformat(timespec="seconds"),
        "inputs": input_records if input_records is not None else [_record(p) for p in inputs],
        "outputs": [_record(p) for p in outputs],
    }
    if extra:
        obj["extra"] = extra
    mp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def markdown_table(df: pd.DataFrame, cols: list[str] | None = None,
                   max_rows: int | None = None) -> str:
    """DataFrame -> markdown 表；None/空值写空字符串。"""
    if cols is not None:
        df = df[[c for c in cols if c in df.columns]]
    if max_rows is not None:
        df = df.head(max_rows)
    if len(df) == 0:
        return "_（无记录）_"

    def fmt(v):
        if v is None or (isinstance(v, float) and pd.isna(v)):
            return ""
        if isinstance(v, float):
            return f"{v:.4g}" if abs(v) < 1e5 else f"{v:.6g}"
        return str(v).replace("|", "\\|").replace("\n", " ")

    header = "| " + " | ".join(str(c) for c in df.columns) + " |"
    sep = "|" + "|".join("---" for _ in df.columns) + "|"
    rows = ["| " + " | ".join(fmt(v) for v in row) + " |" for row in df.itertuples(index=False, name=None)]
    return "\n".join([header, sep, *rows])
