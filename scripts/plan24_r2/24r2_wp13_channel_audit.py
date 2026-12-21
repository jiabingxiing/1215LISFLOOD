#!/usr/bin/env python3
"""WP13.2：channel representation 源码与运行时能力审计（只读）。

只读审计（不修改任何 source 文件，不运行 solver）：
1. 版本/commit/构建/解析器/CUDA ACC 分支；
2. `subgrid_channel`（源码关键词 SGC*）与 `supergrid_channel_1d`（riverfile）两种能力的
   存在性、入口、运行路径（CPU / CUDA）；
3. C0 的 50 m DEM / 河槽 burn-in 是否与独立 channel representation 冲突。

产物：
- manifests/plan24_r2/P24R2_WP13_channel_audit.json
- reports/plan24_r2/WP13_SOURCE_CAPABILITY_MATRIX.csv

用法: .venv/bin/python scripts/plan24_r2/24r2_wp13_channel_audit.py
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

MODEL = ROOT / "models/lisflood-fp-8.3"
SRC = MODEL / "source"
CUDASRC = SRC / "cuda"
C0 = C.RUNS / "P24R2-C0-E2-BASE"
OUT_JSON = C.MAN / "P24R2_WP13_channel_audit.json"
OUT_CSV = C.REP / "WP13_SOURCE_CAPABILITY_MATRIX.csv"

# 两种能力必须显式区分命名
SUBGRID_TOKENS = ["SGC_enable", "SGCwidth", "SGCbank", "SGCbed", "SGCn", "SGCchan",
                  "SGCchanprams", "SGCc", "SGCm", "SGCs", "SGCcat_area",
                  "SGCmanningfile", "SGCdirnfile", "SGCbfh_mode", "SGCA_mode",
                  "SGCvoutput", "SGCd8", "SGCp"]
ONED_TOKENS = ["riverfile", "ChannelPresent", "ChannelQ", "ChanMask",
               "ChannelSegments", "ch_start_h", "ChannelVol", "LoadRiver"]


def _rq(pat: str, paths: list[Path]) -> list[str]:
    """在 paths 中做正则搜索，返回 `relpath:lineno: text`（只保留前 ~4 处）。"""
    out = []
    for p in paths:
        try:
            txt = p.read_text(errors="ignore")
        except Exception:
            continue
        for i, line in enumerate(txt.splitlines(), 1):
            if re.search(pat, line):
                out.append(f"{p.relative_to(MODEL)}:{i}: {line.strip()[:200]}")
                break
    return out


def _count(pat: str, paths: list[Path]) -> int:
    n = 0
    for p in paths:
        try:
            n += len(re.findall(pat, p.read_text(errors="ignore")))
        except Exception:
            pass
    return n


def _strip_comments(t: str) -> str:
    """去掉 /* */ 块注释和 // 行注释，只留可执行代码（保守判别 CUDA 是否真调用）。"""
    t = re.sub(r"/\*.*?\*/", "", t, flags=re.S)
    return "\n".join(line.split("//")[0] for line in t.splitlines())


def _count_active(pat: str, paths: list[Path]) -> int:
    n = 0
    for p in paths:
        try:
            n += len(re.findall(pat, _strip_comments(p.read_text(errors="ignore"))))
        except Exception:
            pass
    return n


def main() -> int:
    t0 = time.time()
    all_src = sorted(list(SRC.rglob("*.cpp")) + list(SRC.rglob("*.h")) + list(SRC.rglob("*.cu")) +
                     list(SRC.rglob("*.cuh")))
    cuda_src = sorted(list(CUDASRC.rglob("*.cu")) + list(CUDASRC.rglob("*.cuh")) +
                      list(CUDASRC.rglob("*.cpp")) + list(CUDASRC.rglob("*.h")))
    cpu_src = [p for p in all_src if "cuda" not in p.parts]

    def git(cmd):
        try:
            return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=60).stdout.strip()
        except Exception:
            return ""

    head = git(["git", "rev-parse", "HEAD"])
    branch = git(["git", "rev-parse", "--abbrev-ref", "HEAD"])

    # 版本
    vh = (SRC / "VersionHistory.h").read_text(errors="ignore")
    m = re.search(r'#define\s+LF_Release\s+"([^"]+)"', vh)
    release = m.group(1) if m else None
    vmaj = re.search(r"#define\s+LF_VersionMajor\s+(\d+)", vh)
    vmin = re.search(r"#define\s+LF_VersionMinor\s+(\d+)", vh)
    vinc = re.search(r"#define\s+LF_VersionInc\s+(\d+)", vh)
    version = ".".join(x.group(1) for x in (vmaj, vmin, vinc) if x)

    # 构建配置
    def cmake_kv(path: Path):
        kv = {}
        if path.exists():
            for line in path.read_text(errors="ignore").splitlines():
                if ":" in line and not line.startswith("//"):
                    k, _, v = line.partition(":")
                    kv[k] = v.strip("= ")
        return kv

    cache = cmake_kv(MODEL / "build/CMakeCache.txt")
    cache_cpu = cmake_kv(MODEL / "build-cpu/CMakeCache.txt")

    # 计数矩阵
    rows = []

    def add(sym: str, family: str, what: str, n_all: int, n_cuda: int, ev: str):
        rows.append(dict(symbol=sym, family=family, what=what, n_source=n_all,
                         n_cuda_source=n_cuda, evidence=ev[:300]))

    for tok in SUBGRID_TOKENS:
        add(tok, "subgrid_channel", "sub-grid channel 输入/参数关键词", _count(tok, all_src),
            _count(tok, cuda_src), "; ".join(_rq(tok, all_src)[:2]))
    for tok in ONED_TOKENS:
        add(tok, "supergrid_channel_1d", "1D super-grid channel 关键词", _count(tok, all_src),
            _count(tok, cuda_src), "; ".join(_rq(tok, all_src)[:2]))

    # 关键调度入口（file:line）
    dispatch = {}
    for pat, label in [
        (r"if \(Statesptr->SGC == ON\) // SGC output", "lisflood_sgc_dispatch"),
        (r"if \(Statesptr->SGC == ON\) LoadSGC\(", "load_sgc_call"),
        (r"if \(Statesptr->cuda == ON\)", "cuda_branch_start"),
        (r"cuda only available for acc, fv1, fv2 and dg2 solvers", "cuda_branch_else"),
        (r"if \(SimStates\.SGC == ON\)", "simstate_sgc"),
        (r"SGC_enable", "parser_sgc_enable"),
        (r"if \(.*ChannelPresent", "channel_present"),
        (r"void SGC_hotstart", "sgc_hotstart"),
    ]:
        hits = _rq(pat, all_src)[:3]
        dispatch[label] = hits

    # CUDA 源码是否出现任何 channel 关键词（去注释后的可执行代码口径）
    cuda_hits = {tok: _count(tok, cuda_src) for tok in SUBGRID_TOKENS[:6] + ONED_TOKENS}
    cuda_channel_any = sum(cuda_hits.values())
    cuda_active = {tok: _count_active(tok, cuda_src)
                   for tok in SUBGRID_TOKENS + ONED_TOKENS + ["SGC"]}
    cuda_channel_active_any = sum(cuda_active.values())

    # C0 run.par 是否含 channel 关键词
    rp = (C0 / "run.par").read_text(errors="ignore").lower()
    c0_has_sgc = any(x.lower() in rp for x in SUBGRID_TOKENS)
    c0_has_river = ("riverfile" in rp) or ("channelpresent" in rp)

    # C0 DEM 的 burn-in 描述（来自 manifest 的 bed_aggregation，只读）
    c0man = json.loads((C0 / "manifest.json").read_text())
    bed_agg = c0man.get("bed_aggregation", {})
    burn = bool(bed_agg)

    audit = {
        "wp": "WP13", "created_utc": C.now_utc(), "mode": "read_only_source_audit",
        "repo": {"branch": branch, "head": head,
                 "model_dir": str(MODEL.relative_to(ROOT))},
        "version": {"release": release, "numeric": version,
                    "note": "VersionHistory.h: LF_Release 8.3; LF_Version 8.1.0 (version defines not bumped)"},
        "builds": {
            "prod_binary": str(C.SOLVER_PROD.relative_to(ROOT)),
            "prod_sha256": C.sha256(C.SOLVER_PROD), "prod_size": C.SOLVER_PROD.stat().st_size,
            "cpu_binary": str(C.SOLVER_CPU.relative_to(ROOT)),
            "cpu_sha256": C.sha256(C.SOLVER_CPU), "cpu_size": C.SOLVER_CPU.stat().st_size,
            "prod_cuda_compiler": cache.get("CMAKE_CUDA_COMPILER"),
            "prod_cuda_arch": cache.get("CMAKE_CUDA_ARCHITECTURES"),
            "cpu_cuda_compiler": cache_cpu.get("CMAKE_CUDA_COMPILER"),
            "n_cuda_source_files": len(cuda_src), "n_source_files": len(all_src),
        },
        "counts": {r["symbol"]: {"n_source": r["n_source"], "n_cuda_source": r["n_cuda_source"]}
                   for r in rows},
        "dispatch": dispatch,
        "cuda_channel_any": cuda_channel_any,
        "cuda_channel_active_any": cuda_channel_active_any,
        "cuda_active_counts": cuda_active,
        "c0": {"run_par_has_sgc_keyword": c0_has_sgc, "run_par_has_riverfile": c0_has_river,
               "bed_aggregation": bed_agg.get("method", ""),
               "c0_dem_has_burn_in": burn},
    }
    C.write_json(OUT_JSON, audit)
    pd.DataFrame(rows).to_csv(OUT_CSV, index=False)

    print(json.dumps({"release": release, "version": version,
                      "n_src": len(all_src), "n_cuda": len(cuda_src),
                      "cuda_channel_any": cuda_channel_any,
                      "c0_sgc": c0_has_sgc, "c0_river": c0_has_river},
                     ensure_ascii=False))
    print("wall_s", round(time.time() - t0, 2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
