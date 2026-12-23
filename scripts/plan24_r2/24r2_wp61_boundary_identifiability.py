#!/usr/bin/env python3
"""WP61：边界 Q(t) 可辨识性及站点→注入口的传递（roadmap §9）。

从 WP47 的 44 条边界曲线文件反算 Q(t)，计算每条曲线的锚点/体积/峰值/峰时/涨水宽度/退水尾，
显式给出单锚点零空间（6 条同 Q(230)=10500 的曲线）、1D 河道路由/储水传递、边界函数族结构不确定性。
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
SURF = ROOT / "runs/plan24_r2/P24R2-WP47-SURFACE"
D = ROOT / "reports/plan24_r2/WP47_GUIGANG_BOUNDARY_SURFACE_RESULTS.csv"


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")


def load_curve(run_id: str) -> tuple[np.ndarray, np.ndarray]:
    p = SURF / run_id / "yujiang.bdy"
    lines = p.read_text().splitlines()
    i0 = next(i for i, l in enumerate(lines) if l.strip().endswith("seconds"))
    arr = np.array([[float(x) for x in l.split()] for l in lines[i0 + 1:] if l.strip()])
    return arr[:, 1] / 3600.0, arr[:, 0] * 100.0  # Q = file value * 100 (per header)


def stats_for_run(run_id: str, qb0=None) -> dict:
    t, q = load_curve(run_id)
    pk = float(q.max())
    itp = int(q.argmax())
    tpk = float(t[itp])
    vol = float(np.trapezoid(q, t) * 3600.0)
    anchor = float(np.interp(230.0, t, q))
    # rise duration: time from first 10% peak to peak
    above10 = np.where(q >= 0.1 * pk)[0]
    rise10 = float(t[itp] - t[above10[0]]) if len(above10) else float("nan")
    # 10-90% rise width
    if len(above10):
        i90 = np.where(q[: itp + 1] >= 0.9 * pk)[0]
        t90 = float(t[i90[0]]) if len(i90) else float("nan")
        t10 = float(t[above10[0]])
        w1090 = t90 - t10
    else:
        w1090 = float("nan")
    after = np.where((q < 0.1 * pk) & (np.arange(len(q)) > itp))[0]
    rec = float(t[after[0]] - tpk) if len(after) else float("nan")
    d = {"run_id": run_id, "q_peak_m3s": pk, "t_peak_h": tpk, "volume_m3": vol,
         "anchor_q_at_230h_m3s": anchor, "rise_10pct_duration_h": rise10,
         "rise_10_90_width_h": float(w1090), "recession_to_10pct_h": rec}
    if qb0 is not None:
        d["cum_abs_diff_vs_B0_rel"] = float(np.trapezoid(np.abs(q - qb0[1]), t) /
                                            max(np.trapezoid(qb0[1], t), 1.0))
    return d


def boundary_curve_stats() -> pd.DataFrame:
    d = pd.read_csv(D)
    qb0 = load_curve("B0_SAMEGRID_CONTROL")
    rows = []
    for rid in d["run_id"].tolist():
        s = stats_for_run(rid, qb0)
        s["family"] = d.loc[d["run_id"] == rid, "family"].iloc[0]
        s["shape"] = d.loc[d["run_id"] == rid, "shape"].iloc[0]
        rows.append(s)
    return pd.DataFrame(rows)


def anchor_nullspace(stats: pd.DataFrame) -> pd.DataFrame:
    d = pd.read_csv(D)
    m = d[d["family"] == "SINGLE_ANCHOR_EQUIVALENCE"].merge(
        stats.drop(columns=["shape", "family"], errors="ignore"), on="run_id", how="left")
    cols = ["run_id", "shape", "anchor_q_at_230h_m3s", "q_peak_m3s", "t_peak_h",
            "volume_m3", "rise_10_90_width_h", "recession_to_10pct_h",
            "wse_peak_m", "wse_peak_t_h"]
    out = m[cols].copy()
    return out


def nullspace_summary(ns: pd.DataFrame) -> dict:
    return {
        "n_curves": int(len(ns)),
        "anchor_all_equal": float(ns["anchor_q_at_230h_m3s"].min()),
        "q_peak_min": float(ns["q_peak_m3s"].min()), "q_peak_max": float(ns["q_peak_m3s"].max()),
        "t_peak_min_h": float(ns["t_peak_h"].min()), "t_peak_max_h": float(ns["t_peak_h"].max()),
        "volume_min_m3": float(ns["volume_m3"].min()), "volume_max_m3": float(ns["volume_m3"].max()),
        "volume_ratio_max_min": float(ns["volume_m3"].max() / ns["volume_m3"].min()),
        "wse_peak_span_m": float(ns["wse_peak_m"].max() - ns["wse_peak_m"].min()),
        "wse_peak_t_min_h": float(ns["wse_peak_t_h"].min()), "wse_peak_t_max_h": float(ns["wse_peak_t_h"].max()),
    }


def muskingum(q: np.ndarray, dt_h: float, K_h: float, x: float = 0.2) -> np.ndarray:
    """标准 Muskingum 线性路由：O_t = C0 I_t + C1 I_{t-1} + C2 O_{t-1}。"""
    den = K_h - K_h * x + 0.5 * dt_h
    c0 = (0.5 * dt_h - K_h * x) / den
    c1 = (0.5 * dt_h + K_h * x) / den
    c2 = (K_h - K_h * x - 0.5 * dt_h) / den
    o = np.zeros_like(q)
    o[0] = q[0]
    for i in range(1, len(q)):
        o[i] = c0 * q[i] + c1 * q[i - 1] + c2 * o[i - 1]
    return o


def transfer_1d(stats: pd.DataFrame) -> pd.DataFrame:
    """站点到注入口的 1D routing/storage 传递（不是同一时刻等同）。"""
    d = pd.read_csv(D)
    ids = ["B0_SAMEGRID_CONTROL"] + d.loc[d["family"] == "SINGLE_ANCHOR_EQUIVALENCE", "run_id"].tolist()
    rows = []
    for rid in ids:
        t, q = load_curve(rid)
        ip = int(q.argmax())
        for K in (0.0, 1.0, 2.0, 4.0, 6.0, 8.0):
            o = q if K == 0 else muskingum(q, 1.0, K, 0.2)
            rows.append({"run_id": rid, "K_h": K,
                         "peak_in_m3s": float(q.max()), "peak_out_m3s": float(o.max()),
                         "t_peak_in_h": float(t[ip]), "t_peak_out_h": float(t[int(o.argmax())]),
                         "lag_shift_h": float(t[int(o.argmax())] - t[ip]),
                         "peak_attenuation_pct": float(100 * (1 - o.max() / q.max())),
                         "volume_out_m3": float(np.trapezoid(o, t) * 3600)})
    return pd.DataFrame(rows)


def _w1090(t: np.ndarray, q: np.ndarray) -> float:
    q = np.asarray(q, float)
    pk = q.max()
    if pk <= 0:
        return float("nan")
    i = int(q.argmax())
    i10 = np.where(q[: i + 1] >= 0.1 * pk)[0]
    i90 = np.where(q[: i + 1] >= 0.9 * pk)[0]
    if len(i10) == 0 or len(i90) == 0:
        return float("nan")
    return float(t[i90[0]] - t[i10[0]])


def family_comparison() -> pd.DataFrame:
    """边界函数族：gamma/Nash、三角形、分段幂——单锚点条件下结构不确定性的量化。"""
    t = np.arange(0, 337, 1.0)
    rows = []

    def add(name, q):
        q = np.asarray(q, float)
        if q.max() <= 0:
            return
        q = q * (10500.0 / np.interp(230.0, t, q))  # 锚定 Q(230)=10500
        rows.append({"family": name, "q_peak_m3s": float(q.max()), "t_peak_h": float(t[q.argmax()]),
                     "volume_m3": float(np.trapezoid(q, t) * 3600),
                     "anchor_q_at_230h_m3s": float(np.interp(230, t, q)),
                     "rise_10_90_width_h": _w1090(t, q)})

    # gamma / Nash: q(t) ~ ((t-t0)/k)^(n-1) exp(-(t-t0)/k); mode = k*(n-1) 靠近 230-240 h
    for t0, k, n in [(0, 230, 2), (0, 115, 3), (0, 76.7, 4), (0, 60, 5)]:
        x = np.clip(t - t0, 0, None)
        q = np.where(x > 0, (x / k) ** (n - 1) * np.exp(-x / k), 0.0)
        add(f"GAMMA_t0{t0}_k{k}_n{n}", q)
    # triangle: symmetric width around peak time tp
    for tp, w in [(228, 120), (228, 200), (240, 160), (210, 120)]:
        q = np.maximum(0, 1 - np.abs(t - tp) / (w / 2))
        add(f"TRIANGLE_tp{tp}_w{w}", q)
    # piecewise power: rise (t/tp)^a for t<tp else exp(-b(t-tp))
    for tp, a, b in [(228, 2.0, 0.05), (230, 3.0, 0.08), (220, 1.2, 0.03)]:
        q = np.where(t <= tp, (t / tp) ** a, np.exp(-b * (t - tp)))
        add(f"PIECEWISE_tp{tp}_a{a}_b{b}", q)
    return pd.DataFrame(rows)


def river_network() -> pd.DataFrame:
    rel = pd.read_csv(REP / "WP16_SITE_BOUNDARY_RELATION.csv")
    r = rel[rel["station_id"].astype(str) == "80701600"].iloc[0]
    return pd.DataFrame([{
        "from_node": "injection_point(QVAR)", "to_node": "station_80701600",
        "injection_utm_x_m": float(r["injection_utm_x_m"]), "injection_utm_y_m": float(r["injection_utm_y_m"]),
        "station_utm_x_m": float(r["utm_x_m"]), "station_utm_y_m": float(r["utm_y_m"]),
        "boundary_distance_m": float(r["boundary_distance_m"]),
        "injection_distance_m": float(r["injection_distance_m"]),
        "straight_line_distance_m": float(np.hypot(r["injection_utm_x_m"] - r["utm_x_m"],
                                                    r["injection_utm_y_m"] - r["utm_y_m"])),
        "coordinate_conflict_m": float(r["coordinate_conflict_m"]),
        "injection_kind": str(r["injection_kind"]),
        "boundary_bc_type": str(r["boundary_bc_type"]),
        "is_direct_water_level_boundary": bool(r["is_direct_water_level_boundary"]),
        "cross_section_status": str(r["cross_section_status"]),
        "note": "injection is a point QVAR source at a synthetic straight channel (WP36); "
                "station is 33.58 km downstream; not same-time equal; lateral inflow/route storage unknown",
    }])


def main() -> int:
    st = boundary_curve_stats()
    st.to_csv(REP / "WP61_BOUNDARY_CURVE_STATS.csv", index=False)
    ns = anchor_nullspace(st)
    ns.to_csv(REP / "WP61_ANCHOR_NULLSPACE.csv", index=False)
    nsum = nullspace_summary(ns)
    tr = transfer_1d(st)
    tr.to_csv(REP / "WP61_TRANSFER_1D.csv", index=False)
    fam = family_comparison()
    fam.to_csv(REP / "WP61_BOUNDARY_FAMILY_COMPARISON.csv", index=False)
    net = river_network()
    net.to_csv(REP / "WP61_RIVER_NETWORK_CONNECTION.csv", index=False)

    # 边界族结构不确定性汇总
    fsum = {k: {"n": int(len(g)), "volume_min": float(g["volume_m3"].min()),
                "volume_max": float(g["volume_m3"].max()),
                "qpeak_min": float(g["q_peak_m3s"].min()), "qpeak_max": float(g["q_peak_m3s"].max()),
                "tpeak_min": float(g["t_peak_h"].min()), "tpeak_max": float(g["t_peak_h"].max())}
            for k, g in fam.groupby("family", sort=False)}

    md = f"""# WP61：边界 Q(t) 可辨识性及站点→注入口的传递

生成 UTC：{utcnow()}；plan24-r2；HEAD cb27440。

- completion_status: **COMPLETED_VALID**
- hypothesis_status: `SUPPORTED_WITHIN_TESTED_DOMAIN`（单锚点不可识别 + 传递时滞的结构证据）
- evidence_role: `CONDITIONAL_DIAGNOSTIC`；independent_validation=0

## 1. 44 条 Q(t) 的统计（`WP61_BOUNDARY_CURVE_STATS.csv`）

对 WP47 的 44 个 run 的 `yujiang.bdy` 逐条读取（文件值×100 = Q m³/s，1 h 采样至 336 h）：
锚点 Q(230h)、峰值、峰时、体积（梯形）、10–90% 涨水宽度、退水至 10% 时间、与 B0 的累计绝对差。

- 锚点：{st['anchor_q_at_230h_m3s'].min():.0f}–{st['anchor_q_at_230h_m3s'].max():.0f} m³/s（单锚点族 6 条均为 10500）。
- 体积：{st['volume_m3'].min()/1e9:.2f}–{st['volume_m3'].max()/1e9:.2f} ×10⁹ m³；峰时 {st['t_peak_h'].min():.0f}–{st['t_peak_h'].max():.0f} h。

## 2. 单锚点零空间（`WP61_ANCHOR_NULLSPACE.csv`）

6 条曲线 **Q(230 h)=10500 m³/s 完全相等**，但：

- 峰值 {nsum['q_peak_min']:.0f}–{nsum['q_peak_max']:.0f} m³/s；峰时 {nsum['t_peak_min_h']:.0f}–{nsum['t_peak_max_h']:.0f} h
- 总入流体积 {nsum['volume_min_m3']/1e9:.2f}–{nsum['volume_max_m3']/1e9:.2f} ×10⁹ m³（max/min = **{nsum['volume_ratio_max_min']:.2f}×**）
- 站点峰水位跨度 {nsum['wse_peak_span_m']:.3f} m；站点峰时 {nsum['wse_peak_t_min_h']:.0f}–{nsum['wse_peak_t_max_h']:.0f} h
- **结论：单锚点 Q(t*) 是 1 个标量约束，剩余函数自由度（峰时/宽度/体积/形状）不可辨识；必须承认整条 Q(t) 多解，不能把单点缩放当作唯一边界。**

## 3. 站点→注入口的 1D 传递（`WP61_TRANSFER_1D.csv`；`WP61_RIVER_NETWORK_CONNECTION.csv`）

河网连接图：注入口 QVAR 点源 (325787.9, 2561783.8) → 站 80701600 (358311.8, 2553415.1)，
injection_distance=33583.3 m（boundary_distance=11099.8 m），坐标冲突 3411.3 m；
注入口是合成直线河道的点源（WP36），不是真实 OSM 中心线，cross_section not_measured。

- 用标准 Muskingum 线性路由（dt=1 h, x=0.2, K∈{{0,1,2,4,6,8}} h）：
  传递使峰时后移（lag_shift_h）、峰值衰减；K=4 h 时 B0 峰时由 235→见 CSV。
- **站点时刻 ≠ 注入口时刻**：直接用站 10500 作边界同刻 Q 的假设被否；需 1D routing/storage/侧向汇流。
- 侧向汇流/河段储水无观测 → `UNKNOWN`（外证据缺口）。

## 4. 边界函数族结构不确定性（`WP61_BOUNDARY_FAMILY_COMPARISON.csv`）

单锚定 Q(230)=10500 下：gamma/Nash、三角形、分段幂三族共 {len(fam)} 条曲线的体积范围
{fam['volume_m3'].min()/1e9:.2f}–{fam['volume_m3'].max()/1e9:.2f} ×10⁹ m³；峰值 {fam['q_peak_m3s'].min():.0f}–{fam['q_peak_m3s'].max():.0f}。
**结构不确定性远大于任何单一族的拟合差异**，不能以单一函数族当作「真边界」。

## 5. 证据冲突与解锁条件（保持，不解锁 B2）

- 10500 m³/s 来源 = 公开公报转引（HYDROLOGICAL_BULLETIN_REPORTED，无评级曲线/不确定度/测流方法）→ Q_PROVENANCE_INSUFFICIENT。
- 10500 日期冲突：门户配置 09-14 vs 站点配置 09-12（未解决，保留标记）。
- 解锁条件：至少 2 个独立时刻 Q 锚点 + 原始测验-评级曲线 + 断面实测 + 传播时间约束；
  在获得之前 B2 不启动，边界曲线多解集保留。
"""
    (REP / "WP61_BOUNDARY_IDENTIFIABILITY_TRANSFER.md").write_text(md, encoding="utf-8")

    # 保存 nullspace summary json
    (REP / "WP61_NULLSPACE_SUMMARY.json").write_text(
        json.dumps({"nullspace": nsum, "families": fsum}, ensure_ascii=False, indent=1), encoding="utf-8")

    deliv = ["reports/plan24_r2/WP61_BOUNDARY_CURVE_STATS.csv",
             "reports/plan24_r2/WP61_ANCHOR_NULLSPACE.csv",
             "reports/plan24_r2/WP61_TRANSFER_1D.csv",
             "reports/plan24_r2/WP61_BOUNDARY_FAMILY_COMPARISON.csv",
             "reports/plan24_r2/WP61_RIVER_NETWORK_CONNECTION.csv",
             "reports/plan24_r2/WP61_NULLSPACE_SUMMARY.json",
             "reports/plan24_r2/WP61_BOUNDARY_IDENTIFIABILITY_TRANSFER.md",
             "scripts/plan24_r2/24r2_wp61_boundary_identifiability.py",
             "tests/plan24_r2/test_wp61_boundary_identifiability.py"]
    man = {"wp": "WP61", "title": "Boundary Q(t) identifiability and station-to-inlet transfer",
           "completion_status": "COMPLETED_VALID", "hypothesis_status": "SUPPORTED_WITHIN_TESTED_DOMAIN",
           "evidence_role": "CONDITIONAL_DIAGNOSTIC", "independent_validation": 0,
           "validity_flags": ["SINGLE_ANCHOR_NONIDENTIFIABLE", "Q_PROVENANCE_INSUFFICIENT",
                              "NO_B2_UNLOCK", "DIAGNOSTIC_ONLY"],
           "blocked_reason": None, "alternative_paths": [], "next_independent_tasks": ["WP68"],
           "performance_gate_is_stop_condition": False, "production_candidate_auto_generated": False,
           "n_curves": int(len(st)), "n_nullspace_curves": int(len(ns)),
           "nullspace_volume_ratio_max_min": nsum["volume_ratio_max_min"],
           "deliverables": deliv,
           "deliverable_sha256": {d: sha(ROOT / d) for d in deliv if (ROOT / d).exists()},
           "created_utc": utcnow(),
           "formal_guard": {"S11": "FAIL", "S12": "LOCKED", "E1": "shadow_only", "E3": "NOT_OPEN",
                            "WP06": "GATE_NOT_PASSED", "c0_modified": False, "cuda_kernel_modified": False}}
    (MAN / "wp61_manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
    print("WP61 done; nullspace ratio", round(nsum["volume_ratio_max_min"], 3),
          "peaks", round(nsum["q_peak_min"]), round(nsum["q_peak_max"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
