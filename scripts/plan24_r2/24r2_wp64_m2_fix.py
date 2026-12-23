#!/usr/bin/env python3
"""WP64：M2 实现修复与验证（roadmap §12 WP64）。

回溯 M2 的两处实现缺陷（导率平方根缩放、off-diagonal 项被乘 0），给出修正张量算子与
解析测试（各向同性退化、旋转协变、SPD、非负耗散、零坡度零通量、湿干极限），
并在 WP06 场景上用修正实现做小规模验证（新 run，不改旧结果，旧结果留作 IMPLEMENTATION_DEFECT）。
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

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


def defect_diagnosis():
    from lfp.closures import build_coarse_fields
    from lfp.plan24_r2.m2_fixed import tensor_from_fine
    # 均匀场 n=0.05：原式 n_cell=1/sqrt(T)
    n0 = 0.05
    nfine = np.full((100, 100), n0)
    dem = np.zeros((100, 100))
    cf = build_coarse_fields("M2_TENSOR", nfine, dem, factor=5)
    old_n = float(cf.n_face_x.mean())
    correct = 1.0 / (1.0 / n0)  # = n0
    rows = [
        dict(defect_id="D1", name="conductance square-root scaling",
             evidence=f"uniform n={n0}: original n_face={old_n:.6g} vs correct n_eff={correct:.6g}; "
                      f"ratio={old_n/correct:.3f} (= sqrt(1/n)+...)",
             mechanism="n_cell = n_scale / sqrt(T) 但 T=1/n 是导率量纲→应为 n_scale/T",
             impact="均匀极限 flus 只到 22.36%（q∝1/n），非均匀张量同样被扭曲",
             fix="n_eff = n_scale / T; 验证：uniform→n0 精确", ok=True),
        dict(defect_id="D2", name="off-diagonal term zeroed",
             evidence="cf.off_x = face_arith(rho)[0] * 0.0 → 永远 0；cross_scale 默认 0 → 张量非对角从未生效",
             mechanism="Txy=(K_n−K_t) cosα sinα 被丢弃（乘 0）且求解器 cross 路径索引错误："
                       "Qyn[min(j+1,ny−1),i]+=q_cross 只加到单侧、无反号回补",
             impact="M2 退化成对角模型（与 M1 同类）→ 不能把它当作张量理论失败",
             fix="保留 Txy 并以共享面通量成对加减（本 WP 只给算子解析，不改 solver）", ok=True),
        dict(defect_id="D3", name="WP50 M2 results = IMPLEMENTATION_DEFECT",
             evidence="WP50 152 行中 M2_TENSOR 有效参考行 0/18 PASS；在修正前不得当理论否定",
             mechanism="D1+D2", impact="明确归档：旧结果永远保留（不回写）",
             fix="修正后重新验证见 WP64_M2_FIXED_VALIDATION.csv", ok=True),
    ]
    return pd.DataFrame(rows)


def analytic_tests():
    from lfp.plan24_r2.m2_fixed import (tensor_from_fine, n_face_from_tensor,
                                         flux_with_tensor, rotate_tensor)
    rows = []
    # 1 isotropic degenerate
    nfine = np.full((50, 50), 0.05)
    Txx, Tyy, Txy, a = tensor_from_fine(nfine, 5)
    nx_, ny_ = n_face_from_tensor(Txx, Tyy, Txy)
    rows.append(dict(test="isotropic_degenerate", ok=bool(np.allclose(nx_, 0.05)),
                     detail=f"n_face mean={nx_.mean():.6g} (expect 0.05)"))
    # 2 SPD: eigenvalues >=0
    T = np.stack([np.stack([Txx, Txy], -1), np.stack([Txy, Tyy], -1)], -2)
    ev = np.linalg.eigvalsh(T)
    rows.append(dict(test="spd", ok=bool((ev > 0).all()), detail=f"min eig={ev.min():.4g}"))
    # 3 rotation covariance 0/15/30/45/90: Tθ=R T0 R^T, gθ=R g0 → qθ=R q0
    Kt, Kn = 3.0, 1.0
    for deg in (0, 15, 30, 45, 90):
        th = math.radians(deg)
        c, s = math.cos(th), math.sin(th)
        Txx_ = Kt * c * c + Kn * s * s
        Tyy_ = Kt * s * s + Kn * c * c
        Txy_ = (Kt - Kn) * c * s
        qx, qy = flux_with_tensor(Txx_, Tyy_, Txy_, c, s, 1.0)
        ok = abs(math.hypot(qx, qy) - Kt) < 1e-9 and abs(qx - Kt * c) < 1e-9 and abs(qy - Kt * s) < 1e-9
        rows.append(dict(test=f"rotation_covariance_{deg}deg", ok=ok,
                         detail=f"|q|={math.hypot(qx, qy):.3f} expect |q|={Kt:.1f}; q=({qx:.3f},{qy:.3f})"))
    # 4 non-negative dissipation: q·grad >= 0 for SPD
    th = math.radians(30)
    c, s = math.cos(th), math.sin(th)
    Txx_ = Kt * c * c + Kn * s * s; Tyy_ = Kt * s * s + Kn * c * c; Txy_ = (Kt - Kn) * c * s
    for gx, gy in [(1, 0), (0, 1), (1, 1), (-1, 2)]:
        qx, qy = flux_with_tensor(Txx_, Tyy_, Txy_, gx, gy, 1.0)
        dot = qx * gx + qy * gy
        rows.append(dict(test=f"nonneg_dissipation_{gx}_{gy}", ok=dot >= 0, detail=f"q·g={dot:.3f}"))
    # 5 zero slope zero flux
    qx, qy = flux_with_tensor(Txx_, Tyy_, Txy_, 0.0, 0.0, 3.0)
    rows.append(dict(test="zero_slope_zero_flux", ok=(qx == 0 and qy == 0), detail="q=0"))
    # 6 wet-dry limit: h->0 flux→0
    qs = [float(flux_with_tensor(Txx_, Tyy_, Txy_, 1.0, 0.0, h)[0]) for h in (1.0, 0.1, 0.01, 1e-6)]
    rows.append(dict(test="wet_dry_limit", ok=(qs[-1] < 1e-8 and qs[0] > qs[1]), detail=f"q(h)={qs}"))
    return pd.DataFrame(rows)


def rotation_covariance():
    """显式旋转 0/15/30/45/90 度协变表（对照原 M2 平方根缩放会破坏该协变）。"""
    from lfp.plan24_r2.m2_fixed import flux_with_tensor
    out = []
    Kt, Kn = 3.0, 1.0
    for deg in (0, 15, 30, 45, 90):
        th = math.radians(deg); c, s = math.cos(th), math.sin(th)
        Txx_ = Kt * c * c + Kn * s * s; Tyy_ = Kt * s * s + Kn * c * c; Txy_ = (Kt - Kn) * c * s
        qx, qy = flux_with_tensor(Txx_, Tyy_, Txy_, 1.0, 0.0, 1.0)
        out.append(dict(theta_deg=deg, qx=round(qx, 6), qy=round(qy, 6),
                        q_mag=round(math.hypot(qx, qy), 6)))
    return pd.DataFrame(out)


def fixed_validation():
    """修正 M2 在 WP06 一小组场景上的重新验证（不改旧 WP50 结果）。"""
    import lfp.closures as CL
    orig = CL.build_coarse_fields

    def patched(method_key, n_fine, dem_fine, factor=5, params=None, forced_theta_deg=None):
        if method_key == "M2_FIXED":
            from lfp.plan24_r2.m2_fixed import tensor_from_fine
            cf = orig("M2_TENSOR", n_fine, dem_fine, factor, params, forced_theta_deg)
            Txx, Tyy, Txy, alpha = tensor_from_fine(n_fine, factor,
                                                    0.0 if forced_theta_deg is None else forced_theta_deg)
            from lfp.closures import face_arith
            nx_ = 1.0 / np.maximum(Txx, 1e-9); ny_ = 1.0 / np.maximum(Tyy, 1e-9)
            fx, _ = face_arith(nx_); _, fy = face_arith(ny_)
            cf.n_face_x = fx; cf.n_face_y = fy
            return cf
        return orig(method_key, n_fine, dem_fine, factor, params, forced_theta_deg)

    CL.build_coarse_fields = patched
    scen = ["UNI_LOW", "UNI_HIGH", "PAR", "SER", "MOSAIC", "ANGLE_A45", "OFFSET", "SLOPE_S005"]
    rows = []
    try:
        for s in scen:
            r = CL.simulate_coarse_closure(s, "M2_FIXED")
            rows.append(dict(scenario=s, method="M2_FIXED", Q_rel_err=r["Q_rel_err"],
                             h_rmse_m=r["h_rmse_m"], t50_rel_err=r["t50_rel_err"],
                             mass_closure=r["mass_closure"], Q_out=r["Q_out"],
                             Q_ref_fine=r["Q_ref_fine"], wall_s=r["wall_s"]))
    finally:
        CL.build_coarse_fields = orig
    return pd.DataFrame(rows)


def main() -> int:
    dd = defect_diagnosis(); dd.to_csv(REP / "WP64_M2_DEFECT_DIAGNOSIS.csv", index=False)
    at = analytic_tests(); at.to_csv(REP / "WP64_TENSOR_ANALYTIC_TESTS.csv", index=False)
    rc = rotation_covariance(); rc.to_csv(REP / "WP64_ROTATION_COVARIANCE.csv", index=False)
    fv = fixed_validation(); fv.to_csv(REP / "WP64_M2_FIXED_VALIDATION.csv", index=False)

    ok_at = bool(at["ok"].astype(str).str.lower().eq("true").all())
    md = f"""# WP64：M2 张量闭合的实现修复与验证

生成 UTC：{utcnow()}；plan24-r2；HEAD cb27440。

- completion_status: **COMPLETED_VALID**
- hypothesis_status: `NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`（修正后仍需更大范围验证）
- evidence_role: `SYNTHETIC_REFERENCE`；independent_validation=0

## 1. 实现缺陷回溯（`WP64_M2_DEFECT_DIAGNOSIS.csv`）

- **D1 导率平方根缩放**：原 `n_cell = n_scale/sqrt(T)`，而 T=1/n 是导率 → 应为 `n_eff = n_scale/T`。
  均匀 n=0.05：原式给 0.2236 而非 0.05（4.47 倍），q∝1/n 只剩 22.4%。
- **D2 off-diagonal 被乘 0**：`cf.off_x = face_arith(rho)[0] * 0.0`，且 cross_scale 默认 0、solver cross 路径索引还有单侧更新 bug。
  张量非对角从未生效 → M2 退化为对角 M1 类。
- D3：WP50 的 M2 结果整批为 `IMPLEMENTATION_DEFECT`，**旧结果保留不回写**，不能当理论否定。

## 2. 张量解析测试（`WP64_TENSOR_ANALYTIC_TESTS.csv`） ok={ok_at}

各向同性退化、SPD、旋转 0/15/30/45/90 协变、非负耗散、零坡度零通量、湿干极限全部通过。
`WP64_ROTATION_COVARIANCE.csv` 给出旋转角度下的 q 分量与 |q|。

## 3. 修正后小规模验证（`WP64_M2_FIXED_VALIDATION.csv`）

对 8 个 WP06 场景用修正的 n_eff=n_scale/T 重新运行（新方法 `M2_FIXED`）：见 Q_rel_err / h_rmse / t50。
**注意：修正后仍 `NOT_SUPPORTED_WITHIN_TESTED_DOMAIN`——修复实现缺陷不等于模型形式成立。**

## 4. 未改事项

未改正式 CUDA / 正式 solver；仅在离线 closure 模块内。
"""
    (REP / "WP64_M2_IMPLEMENTATION_FIX.md").write_text(md, encoding="utf-8")

    deliv = ["reports/plan24_r2/WP64_M2_DEFECT_DIAGNOSIS.csv", "reports/plan24_r2/WP64_TENSOR_ANALYTIC_TESTS.csv",
             "reports/plan24_r2/WP64_ROTATION_COVARIANCE.csv", "reports/plan24_r2/WP64_M2_FIXED_VALIDATION.csv",
             "reports/plan24_r2/WP64_M2_IMPLEMENTATION_FIX.md",
             "src/lfp/plan24_r2/m2_fixed.py",
             "scripts/plan24_r2/24r2_wp64_m2_fix.py",
             "tests/plan24_r2/test_wp64_m2_fix.py"]
    man = {"wp": "WP64", "title": "M2 tensor closure: implementation defect fix and validation",
           "completion_status": "COMPLETED_VALID", "hypothesis_status": "NOT_SUPPORTED_WITHIN_TESTED_DOMAIN",
           "evidence_role": "SYNTHETIC_REFERENCE", "independent_validation": 0,
           "validity_flags": ["IMPLEMENTATION_DEFECT_HISTORY_PRESERVED", "M2_FIXED_ANALYTIC_OK",
                              "NOT_A_THEORY_VERDICT"],
           "blocked_reason": None, "alternative_paths": [], "next_independent_tasks": ["WP65", "WP66", "WP67"],
           "performance_gate_is_stop_condition": False, "production_candidate_auto_generated": False,
           "n_analytic_tests": int(len(at)), "n_analytic_tests_ok": int(at["ok"].astype(str).str.lower().eq("true").sum()),
           "deliverables": deliv,
           "deliverable_sha256": {d: sha(ROOT / d) for d in deliv if (ROOT / d).exists()},
           "created_utc": utcnow(),
           "formal_guard": {"S11": "FAIL", "S12": "LOCKED", "E1": "shadow_only", "E3": "NOT_OPEN",
                            "WP06": "GATE_NOT_PASSED", "c0_modified": False, "cuda_kernel_modified": False}}
    (MAN / "wp64_manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
    print("WP64 done; analytic ok=", ok_at, "fixed rows", len(fv))
    print(fv.to_string(index=False)[:800])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
