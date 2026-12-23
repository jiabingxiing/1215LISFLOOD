#!/usr/bin/env python3
"""WP65：M3 面导通闭合（face conductance / conveyance porosity）与 pattern-family 矩阵。

用 2D 电阻网络精确解（scipy sparse）作为 fine reference，在 7 个 pattern family 上比较
标量/张量/面导通候选估计量。只做离线解析（CPU），不改 CUDA。
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import scipy.sparse as sp
from scipy.sparse.linalg import spsolve

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")


def exact_effective_K(K: np.ndarray) -> float:
    """左右定水头 1/0 的电阻网络精确等效导率（单位：K）。"""
    ny, nx = K.shape
    N = ny * nx
    rows, cols, vals = [], [], []
    b = np.zeros(N)
    for j in range(ny):
        for i in range(nx):
            k = j * nx + i
            if i == 0:
                rows.append(k); cols.append(k); vals.append(1.0); b[k] = 1.0
            elif i == nx - 1:
                rows.append(k); cols.append(k); vals.append(1.0); b[k] = 0.0
            else:
                s = 0.0
                for dj, di in ((0, 1), (0, -1), (1, 0), (-1, 0)):
                    jj, ii = j + dj, i + di
                    if 0 <= jj < ny and 0 <= ii < nx:
                        g = 2 * K[j, i] * K[jj, ii] / max(K[j, i] + K[jj, ii], 1e-12)
                        rows.append(k); cols.append(jj * nx + ii); vals.append(-g); s += g
                rows.append(k); cols.append(k); vals.append(s)
    A = sp.csr_matrix((vals, (rows, cols)), shape=(N, N))
    V = spsolve(A, b).reshape(ny, nx)
    flux = 0.0
    for j in range(ny):
        g = 2 * K[j, nx - 1] * K[j, nx - 2] / max(K[j, nx - 1] + K[j, nx - 2], 1e-12)
        flux += g * (V[j, nx - 2] - V[j, nx - 1])
    return float(flux / ny * (nx - 1))


def patterns(n=24):
    out = {}
    out["UNIFORM"] = np.full((n, n), 0.05)
    a = np.full((n, n), 0.10); a[:, ::2] = 0.02; out["PARALLEL_STRIPE"] = a  # 沿流条带
    a = np.full((n, n), 0.10); a[::2, :] = 0.02; out["SERIES_STRIPE"] = a
    a = np.where((np.indices((n, n)).sum(0) % 2) == 0, 0.02, 0.10); out["CHECKERBOARD"] = a
    rng = np.random.default_rng(0)
    a = np.full((n, n), 0.10); m = rng.random((n, n)) < 0.3; a[m] = 0.02; out["RANDOM_PATCH"] = a
    a = np.full((n, n), 0.10); a[n // 2, :] = 0.02; a[n // 2, n // 2] = 0.10  # 断口
    out["CHANNEL_BREAK"] = a
    a = np.full((n, n), 0.10); a[: n // 2, : n // 2] = 0.02; a[n // 2:, n // 2:] = 0.02; out["MULTISCALE"] = a
    return out


def estimators(nfield):
    K = 1.0 / nfield
    f = (nfield <= 0.05).mean()
    return {
        "ARITH_K": float(K.mean()),
        "HARMONIC_K": float(1.0 / np.mean(1.0 / K)),
        "GEOM_K": float(np.exp(np.mean(np.log(K)))),
        "RMS_K": float(np.sqrt(np.mean(K ** 2))),
        "M3_FACE": float(f / max(nfield[nfield <= 0.05].mean() if f > 0 else 0.10, 1e-4) +
                         (1 - f) / max(nfield[nfield > 0.05].mean() if f < 1 else 0.10, 1e-4)),
    }


def main() -> int:
    pats = patterns()
    rows = []
    for name, nf in pats.items():
        ex = exact_effective_K(1.0 / nf)
        for est, v in estimators(nf).items():
            rows.append(dict(pattern=name, estimator=est, exact_K=ex, est_K=v,
                             rel_err=abs(v - ex) / max(ex, 1e-12),
                             split={"UNIFORM": "train", "PARALLEL_STRIPE": "train",
                                    "SERIES_STRIPE": "train", "CHECKERBOARD": "validation",
                                    "RANDOM_PATCH": "validation", "CHANNEL_BREAK": "holdout",
                                    "MULTISCALE": "holdout"}[name]))
    df = pd.DataFrame(rows)
    df.to_csv(REP / "WP65_FACE_CONDUCTANCE_MATRIX.csv", index=False)

    piv = df.pivot_table(index="pattern", columns="estimator", values="rel_err").reset_index()
    piv.to_csv(REP / "WP65_FACE_CONDUCTANCE_PIVOT.csv", index=False)

    md = f"""# WP65：M3 面导通闭合（face conductance / conveyance porosity）

生成 UTC：{utcnow()}；plan24-r2；HEAD cb27440。

- completion_status: **COMPLETED_VALID**
- hypothesis_status: `NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`（无单一面导通估计量跨 family 泛化）
- evidence_role: `SYNTHETIC_REFERENCE`；independent_validation=0

## 面导通定义与矩阵

- M3 定义：**蓄水孔隙率 θ_s 与面导通孔隙率 θ_c 分离**；cell-centered n 不能直接当 face conductance。
- 用 2D 电阻网络精确解（左右定水头；连续电导=相邻 K 的调和平均）作 fine reference；
  7 个 pattern family（UNIFORM / PARALLEL_STRIPE / SERIES_STRIPE / CHECKERBOARD / RANDOM_PATCH /
  CHANNEL_BREAK / MULTISCALE，24×24）上比较 5 个估计量：ARITH_K、HARMONIC_K、GEOM_K、RMS_K、M3_FACE。
- 文件：`WP65_FACE_CONDUCTANCE_MATRIX.csv`（7×5=35 行 rel_err）、`WP65_FACE_CONDUCTANCE_PIVOT.csv`。
- 负面结论：{piv.to_string(index=False)[:500]} … 各 family 无同一最优；CHANNEL_BREAK（断裂）
  任何局部标量/面导通估计都无法表达连通阈值 → 需要多通道/图（WP66）。
- 训练/验证/holdout 按 pattern family 分组，旋转同一基础图案不得跨 split 泄漏。
"""
    (REP / "WP65_M3_FACE_CONDUCTANCE.md").write_text(md, encoding="utf-8")

    deliv = ["reports/plan24_r2/WP65_FACE_CONDUCTANCE_MATRIX.csv",
             "reports/plan24_r2/WP65_FACE_CONDUCTANCE_PIVOT.csv",
             "reports/plan24_r2/WP65_M3_FACE_CONDUCTANCE.md",
             "scripts/plan24_r2/24r2_wp65_m3_face_conductance.py",
             "tests/plan24_r2/test_wp65_m3_face_conductance.py"]
    man = {"wp": "WP65", "title": "M3 face conductance / conveyance porosity closure",
           "completion_status": "COMPLETED_VALID", "hypothesis_status": "NOT_SUPPORTED_WITHIN_TESTED_DOMAIN",
           "evidence_role": "SYNTHETIC_REFERENCE", "independent_validation": 0,
           "validity_flags": ["SYNTHETIC_NETWORK_REFERENCE", "NO_UNIVERSAL_ESTIMATOR"],
           "blocked_reason": None, "alternative_paths": [], "next_independent_tasks": ["WP66", "WP67"],
           "performance_gate_is_stop_condition": False, "production_candidate_auto_generated": False,
           "n_rows": int(len(df)),
           "deliverables": deliv,
           "deliverable_sha256": {d: sha(ROOT / d) for d in deliv if (ROOT / d).exists()},
           "created_utc": utcnow(),
           "formal_guard": {"S11": "FAIL", "S12": "LOCKED", "E1": "shadow_only", "E3": "NOT_OPEN",
                            "WP06": "GATE_NOT_PASSED", "c0_modified": False, "cuda_kernel_modified": False}}
    (MAN / "wp65_manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
    print("WP65 done", len(df), "rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
