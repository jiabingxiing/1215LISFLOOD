"""WP54 E3 封存预注册测试（只读核验承诺记录，绝不修改它）。"""
import copy
import hashlib
import importlib
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/plan24_r2"))
m54 = importlib.import_module("24r2_wp54_e3_sealed_preregistration")


def test_commitment_record_valid_and_canonical_recompute():
    rec_path = ROOT / "manifests/plan24_r2/e3_sealed_commitment_record.json"
    rec = json.loads(rec_path.read_text())
    raw = json.dumps(rec["commitment_payload"], ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    assert hashlib.sha256(raw).hexdigest() == rec["commitment_sha256"]
    chk = m54.verify_seal(rec_path)
    assert chk["valid"] and chk["commit_match"] and chk["files_ok"]


def test_seal_detects_any_payload_change():
    rec = json.loads((ROOT / "manifests/plan24_r2/e3_sealed_commitment_record.json").read_text())
    p = copy.deepcopy(rec["commitment_payload"])
    p["allow_e3_execution"] = True
    bad = hashlib.sha256(json.dumps(p, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    assert bad != rec["commitment_sha256"]


def test_e3_stays_not_open_and_guardrails():
    import yaml as _y
    cfg23 = _y.safe_load((ROOT / "config/plan23.yaml").read_text())
    assert cfg23["allow_e1_execution"] is False
    for mp in sorted((ROOT / "manifests/plan24_r2").glob("wp*_manifest.json")):
        m = json.loads(mp.read_text())
        fg = m.get("formal_guard") or m.get("guardrails") or {}
        if "E3" in fg:
            assert fg["E3"] == "NOT_OPEN", mp.name
    man54 = json.loads((ROOT / "manifests/plan24_r2/wp54_manifest.json").read_text())
    sys.path.insert(0, str(ROOT / "src"))
    from lfp.plan24_r2.completion import validate_manifest_fields
    assert validate_manifest_fields(man54) == []
    assert man54["independent_validation"] == 0 and man54["formal_guard"]["E3"] == "NOT_OPEN"
