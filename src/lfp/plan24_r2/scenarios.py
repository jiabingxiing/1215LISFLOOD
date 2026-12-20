"""PLAN24-R2：候选算例矩阵（预注册登记表驱动）与统一后处理链。

每个 run_id 走同一函数链：暂存（单因素哈希门禁）→ 在空闲 GPU 上串行运行 → 健康检查 → 正式评分（快速实现 + 原样脚本）
→ 全快照扫描 → 输出摘要 → HOO 序列/指标 → 宁明—县城河段量。各步带缓存：结果已存在且来源哈希一致则跳过。
`CASES` 必须与 `manifests/plan24_r2/P24R2_experiment_registry.json` 一致（`check_registry`）。
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import common as C
from . import pipeline as P

ROOT = C.ROOT
GEOM = "data/derived/plan24_r2/geometry"
ROUGH = "data/derived/plan24_r2/roughness"
CASES: dict[str, dict] = {
    "P24R2-C0-E2-BASE": dict(label="C0", binary="prod", factor=None, replacement=None, wp="P24R2-02",
                             role="C0 基线（冻结输入原样）"),
    "P24R2-C0-E2-BASE-FIXAB": dict(label="C0", binary="fixAB", factor=None, replacement=None, wp="P24R2-02",
                                   role="C0 数值稳健性（修复二进制）"),
    "P24R2-C2-E2-GEOM": dict(label="C2", binary="prod", factor="dem.asc", replacement=f"{GEOM}/C2_R1frozen_dem_50m_E2.asc", wp="P24R2-04",
                             role="几何：R1 冻结拓扑候选 50 m（partitioned 聚合）原样"),
    "P24R2-C2-E2-GEOM-FIXAB": dict(label="C2", binary="fixAB", factor="dem.asc", replacement=f"{GEOM}/C2_R1frozen_dem_50m_E2.asc", wp="P24R2-04",
                                   role="几何：同上，修复二进制稳健性"),
    "P24R2-C2A-E2-GEOM": dict(label="C2a", binary="prod", factor="dem.asc", replacement=f"{GEOM}/C2a_dem_50m_E2.asc", wp="P24R2-04",
                              role="几何：R1 候选走廊 12.5 m + C0 同一构建器聚合规则（新版本 C2a，P24R2-03 审计）= 单因素"),
    "P24R2-C2A-E2-GEOM-FIXAB": dict(label="C2a", binary="fixAB", factor="dem.asc", replacement=f"{GEOM}/C2a_dem_50m_E2.asc", wp="P24R2-04",
                                    role="几何：同上，修复二进制稳健性"),
    "P24R2-R1-E2-CLCD": dict(label="R1", binary="prod", factor="manning.asc", replacement=f"{ROUGH}/R1_CLCD_n.asc", wp="P24R2-10",
                             role="糙率：CLCD 面积分数等效 n（harmonic 主方法；几何=C0 冻结）"),
    "P24R2-R2-E2-ESRI": dict(label="R2", binary="prod", factor="manning.asc", replacement=f"{ROUGH}/R2_ESRI_n.asc", wp="P24R2-10",
                             role="糙率：Esri 面积分数等效 n（同上）"),
    "P24R2-R3-E2-FUSION": dict(label="R3", binary="prod", factor="manning.asc", replacement=f"{ROUGH}/R3_FUSION_n.asc", wp="P24R2-10",
                               role="糙率：CLCD×Esri 语义融合（P24R2-09 预注册条件触发后生成）"),
    "P24R2-R1-E2-CLCD-FIXAB": dict(label="R1", binary="fixAB", factor="manning.asc", replacement=f"{ROUGH}/R1_CLCD_n.asc", wp="P24R2-10",
                                   role="糙率：同 R1，修复二进制稳健性"),
    "P24R2-R2-E2-ESRI-FIXAB": dict(label="R2", binary="fixAB", factor="manning.asc", replacement=f"{ROUGH}/R2_ESRI_n.asc", wp="P24R2-10",
                                   role="糙率：同 R2，修复二进制稳健性"),
}
BINARIES = dict(prod=C.SOLVER_PROD, fixAB=C.SOLVER_FIX_AB)
REGISTRY = C.MAN / "P24R2_experiment_registry.json"


def check_registry() -> dict:
    reg = json.loads(REGISTRY.read_text())
    known = {r["run_id"] for r in reg["runs"]} | set(reg.get("numerical_robustness", {}).get("run_ids", []))
    missing = sorted(set(CASES) - known)
    return dict(registered=not missing, missing=missing, n_registry=len(known), n_cases=len(CASES))


def case_table() -> pd.DataFrame:
    return pd.DataFrame([dict(run_id=k, **v) for k, v in CASES.items()])


def ensure(run_id: str, gpu: int | None = None, do_run: bool = True, reach: dict | None = None, n_proc: int = 12,
           verbose: bool = True) -> dict | None:
    """完成（或复用）一个算例的全部后处理；未运行时返回 None。reach = `reach.build_reach_definition()` 的结果。"""
    from . import hoo_extract as H
    from . import reach as R
    spec = CASES[run_id]
    d = C.RUNS / run_id
    binary = BINARIES[spec["binary"]]
    repl = ROOT / spec["replacement"] if spec["replacement"] else None
    if not (d / "staging_manifest.json").exists():
        P.run_case(run_id, spec["factor"], repl, binary, gpu=gpu, do_run=do_run,
                   meta=dict(wp=spec["wp"], label=spec["label"], binary=spec["binary"], role=spec["role"]))
    elif do_run and not (d / "run_manifest.json").exists():
        g = C.pick_idle_gpu() if gpu is None else gpu
        man = C.run_solver(d, binary, gpu=g, log="run.log", argv_tail=["-v", "run.par"])
        man.update(run_id=run_id, meta=dict(wp=spec["wp"], label=spec["label"], binary=spec["binary"], role=spec["role"]))
        C.write_json(d / "run_manifest.json", man)
    if not (d / "run_manifest.json").exists():
        return None
    steps = {}
    steps["health"] = C.check_run_health(d)
    if not (d / "eval.json").exists():
        P.evaluate(d)
        steps["eval"] = "computed"
    if not (d / "eval_official.json").exists():
        P.official_script_raw(d)
        steps["official"] = "computed"
    sf = d / "scan.json"
    if not sf.exists():
        sc = P.scan(d, max_workers=n_proc)
        C.write_json(sf, dict(scan=sc))
        steps["scan"] = "computed"
    if not (d / "outputs_digest.json").exists():
        C.write_json(d / "outputs_digest.json", P.outputs_digest(d))
        steps["digest"] = "computed"
    if not H.up_to_date(d / "hoo"):
        H.extract(d, d / "hoo", n_proc=n_proc)
        steps["hoo"] = "computed"
    if reach is not None:
        rm = d / "derived" / "reach_manifest.json"
        key = dict(definition_sha256=reach["definition_sha256"], reach_py_sha256=C.sha256(Path(R.__file__)))
        cur = json.loads(rm.read_text()) if rm.exists() else {}
        if any(cur.get(k) != v for k, v in key.items()) or not (d / "derived" / "reach_sections.parquet").exists():
            res = R.extract(d, reach["rch"]["pts"], reach["rch"]["secs"], reach["rch"]["masks"], reach["grid"], C.read_asc_fast(d / "dem.asc")[0],
                            reach["channel"], reach["grid"].dx, C.snapshot_times_h(d), n_proc=n_proc, faces=reach["faces"])
            sec = pd.concat(res["series"], ignore_index=True)
            sec.to_parquet(d / "derived" / "reach_sections.parquet", index=False)
            res["ledger"].to_parquet(d / "derived" / "reach_ledger.parquet", index=False)
            C.write_json(rm, dict(**key, n_frames=int(len(res["ledger"])), n_section_rows=int(len(sec)), created_utc=C.now_utc()))
            steps["reach"] = "computed"
    if verbose:
        print(f"[{run_id}] done; computed this call: {steps or 'none (cached)'}", flush=True)
    return dict(run_id=run_id, dir=d, computed=steps)


def load(run_id: str) -> dict:
    """读取一个已完成算例的全部结果（只读）。"""
    from . import hoo_extract as H
    d = C.RUNS / run_id
    out = dict(run_id=run_id, dir=d, spec=CASES[run_id],
               eval=json.loads((d / "eval.json").read_text()),
               scan=json.loads((d / "scan.json").read_text())["scan"],
               run_manifest=json.loads((d / "run_manifest.json").read_text()),
               staging=json.loads((d / "staging_manifest.json").read_text()))
    st, fl = H.load(d / "hoo")
    out["hoo_stage"], out["hoo_flux"] = st, fl
    out["hoo_metrics"], out["hoo_qpeak"] = H.metrics(st, fl)
    led = d / "derived" / "reach_ledger.parquet"
    if led.exists():
        out["reach_ledger"] = pd.read_parquet(led)
        out["reach_sections"] = pd.read_parquet(d / "derived" / "reach_sections.parquet")
    return out
