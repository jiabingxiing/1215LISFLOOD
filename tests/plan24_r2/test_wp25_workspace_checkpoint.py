"""WP25 / P0 工作区保护 checkpoint 测试（只读）。"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAN = ROOT / "manifests/plan24_r2/wp25_workspace_checkpoint_manifest.json"
REP = ROOT / "reports/plan24_r2/WP25_WORKSPACE_CHECKPOINT.md"


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def test_wp25_manifest_exists_and_shape():
    assert MAN.exists() and REP.exists()
    m = json.loads(MAN.read_text())
    assert m["wp"] == "WP25" and m["kind"] == "WORKSPACE_CHECKPOINT"
    assert m["branch"] == "plan24-r2"
    assert m["head"] == m["origin_plan24_r2"] == "bfc4435537a9442bf0367732ae083a2bb51fff00"
    assert m["master"].startswith("a61a244")
    assert m["head_equals_origin_plan24_r2"] is True
    assert m["master_ahead_behind_head"] == {"master_only": 0, "head_only": 36}
    assert m["git_diff_check"] == ""
    assert m["status_counts"]["total"] == len(m["files"]) == 64
    assert m["status_counts"]["tracked_modified"] == 2
    assert m["total_bytes"] == sum(f["bytes"] or 0 for f in m["files"])
    assert m["no_destructive_actions"] is True


def test_wp25_manifest_hashes_and_modified_pair():
    m = json.loads(MAN.read_text())
    rows = {f["path"]: f for f in m["files"]}
    for f in m["files"]:
        assert isinstance(f["sha256"], str) and len(f["sha256"]) == 64
    mods = sorted(k for k, v in rows.items() if v["status"].strip() == "M")
    assert mods == ["reports/plan24_r2/P24R2_DECISION_LOG.md", "reports/plan24_r2/STATUS.md"]
    for k in mods:
        assert rows[k].get("head_sha256") and rows[k]["head_sha256"] != rows[k]["sha256"]
    # 未改动的协议文件：manifest 快照哈希 == 当前文件哈希（同一文件未改）
    f = rows["PLAN24_R2_AGENT_EXECUTION_CONTROL_PROTOCOL.md"]
    assert f["sha256"] == _sha(ROOT / "PLAN24_R2_AGENT_EXECUTION_CONTROL_PROTOCOL.md")
    # 快照在 capture 时覆盖全部 62 个未跟踪文件
    assert sum(1 for v in rows.values() if v["status"].strip() == "??") == 62


def test_wp25_report_mentions_protection():
    t = REP.read_text()
    for s in ["reset", "clean", "stash", "commit", "push", "未覆盖"]:
        assert s in t
    assert "bfc4435" in t and "a61a244" in t
