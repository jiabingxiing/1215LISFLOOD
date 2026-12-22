#!/usr/bin/env python3
"""WP27 / P3：贵港 B1 观测约束是否足够 —— Q 锚点溯源与单锚点可辨识性复核（只读）。

PLAN24_R2_AGENT_EXECUTION_CONTROL_PROTOCOL.md §5 P3:
  追溯 10500 m³/s 原始来源/测流方法/评级曲线/测验断面/时间戳/不确定性；
  识别是否由同刻 Z 经 rating curve 推算；坚持 H1 只是单锚点尺度情景；
  检查 B0 三角过程的形状/峰时/体积/宽度先验；B2 仅在额外锚点/区域化先验/
  预注册低维自由度时才可推进；B2 只能边界自由度；用 Z 选参数后 Z 只是条件诊断。
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
CFG = ROOT / "config/experiments/plan24_r2"
HIST = Path("/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/2d_hydro_project")
B0 = HIST / "outputs/guigang/2024-09-yagi/scen_yagi_q11500_100m_dt2p5_choff_realdem"
B1_BDY = ROOT / "runs/plan24_r2/P24R2-WP16-B1-H1_anchor_scale/yujiang.bdy"


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read_bdy(p: Path):
    lines = p.read_text().splitlines()
    arr = np.array([[float(x) for x in l.split()] for l in lines[3:]])
    return arr[:, 1], arr[:, 0] * 100.0        # t_s, Q m3/s (file value × cellsize 100 m)


def triangle_metrics(t, q):
    vol = float(np.trapezoid(q, t) / 1e6)
    peak = float(q.max()); pt = float(t[q.argmax()] / 3600.0)
    half = (peak + q.min()) / 2.0
    t1 = t2 = None
    for i in range(len(q) - 1):
        if q[i] < half <= q[i + 1] and t1 is None:
            t1 = t[i] + (half - q[i]) / (q[i + 1] - q[i]) * (t[i + 1] - t[i])
        if q[i] >= half > q[i + 1] and t2 is None:
            t2 = t[i] + (q[i] - half) / (q[i] - q[i + 1]) * (t[i + 1] - t[i])
    return dict(q_base=float(q.min()), q_peak=peak, peak_time_h=pt,
                peak_time_local=("2024-09-12 12:00 +08" if abs(pt - 228) < 1e-6 else ""),
                volume_Mm3=round(vol, 2), halfpeak_width_h=round((t2 - t1) / 3600.0, 1),
                onset_h=float(t[np.argmax(np.diff(q) > 0)] / 3600.0),
                anchor_q_at_230h=float(np.interp(828000.0, t, q)))


def main():
    led = yaml.safe_load((CFG / "observation_role_ledger.yaml").read_text())["observations"]
    qrec = next(r for r in led if r["observation_id"] == "guigang_80701600_q_20240912_1400")
    zrec = next(r for r in led if r["observation_id"] == "guigang_80701600_z_20240912_1400")
    dep = pd.read_csv(REP / "WP16_QZ_DEPENDENCY.csv")

    # --- Q anchor provenance table ---
    prov = [dict(field="value", value=qrec["value"], source="observation_role_ledger.yaml"),
            dict(field="unit", value=qrec["unit"], source="observation_role_ledger.yaml"),
            dict(field="valid_time_local", value=qrec["valid_time_local"], source="observation_role_ledger.yaml"),
            dict(field="valid_time_utc", value=qrec["valid_time_utc"], source="observation_role_ledger.yaml"),
            dict(field="source_type", value=qrec["source_type"], source="observation_role_ledger.yaml"),
            dict(field="source_file", value=qrec["source_file"], source="guigang_stations.yaml"),
            dict(field="source_sha256", value=qrec["source_sha256"], source="observation_role_ledger.yaml"),
            dict(field="measurement_method", value=qrec["measurement_method"], source="observation_role_ledger.yaml"),
            dict(field="rating_curve_id", value=str(qrec["rating_curve_id"]), source="observation_role_ledger.yaml"),
            dict(field="rating_curve_version", value=str(qrec["rating_curve_version"]), source="observation_role_ledger.yaml"),
            dict(field="uncertainty", value=str(qrec["uncertainty"]), source="observation_role_ledger.yaml"),
            dict(field="evidence_level", value=qrec["evidence_level"], source="observation_role_ledger.yaml"),
            dict(field="roles", value="|".join(qrec["roles"]), source="observation_role_ledger.yaml"),
            dict(field="independent_validation", value=str(qrec["independent_validation"]), source="observation_role_ledger.yaml"),
            dict(field="same_time_Z_value_m", value=zrec["value"], source="same station Z 43.09 at 14:00"),
            dict(field="same_time_Z_role", value="|".join(zrec["roles"]), source="observation_role_ledger.yaml"),
            dict(field="rating_curve_dependency_registered", value="HYPOTHESIS_NOT_ESTABLISHED (E05/E06)", source="WP16_QZ_DEPENDENCY.csv"),
            dict(field="source_quote", value="贵港站 09-12T14 43.09m/10500m3/s（公开转引）", source="B0 meta.json evidence"),
            ]
    pd.DataFrame(prov).to_csv(REP / "WP27_Q_ANCHOR_PROVENANCE.csv", index=False, encoding="utf-8-sig")

    # available discharge anchors near this event
    qobs = [r for r in led if r.get("variable") == "discharge"
            and "guigang" in str(r.get("region", "")).lower()]
    anch = []
    for r in qobs:
        anch.append(dict(observation_id=r["observation_id"], station_id=r.get("station_id"), value=r.get("value"),
                         valid_time_local=r.get("valid_time_local"), source_type=r.get("source_type"),
                         roles="|".join(r.get("roles", [])),
                         in_model_domain=("80700200" not in str(r.get("station_id"))),
                         usable_as_boundary_anchor=("BOUNDARY_CONSTRAINT" in r.get("roles", []))))
    pd.DataFrame(anch).to_csv(REP / "WP27_AVAILABLE_Q_ANCHORS.csv", index=False, encoding="utf-8-sig")

    # --- B0 triangle prior ---
    t0, q0 = read_bdy(B0 / "yujiang.bdy")
    m0 = triangle_metrics(t0, q0)
    t1, q1 = read_bdy(B1_BDY)
    m1 = triangle_metrics(t1, q1)
    rows = [dict(kind="B0_baseline_triangle", **m0), dict(kind="B1_H1_anchor_scale_triangle", **m1)]
    pd.DataFrame(rows).to_csv(REP / "WP27_B0_TRIANGLE_PRIOR.csv", index=False, encoding="utf-8-sig")

    # --- B2 identifiability gate ---
    gates = [
        dict(gate="additional_Q_anchor_exists", value=False, evidence="ledger 中贵港 80701600 discharge 仅 1 条 10500@09-12 14:00；无第二条实测 Q(h)"),
        dict(gate="reliable_regionalization_prior_exists", value=False, evidence="无区域化 Q 先验（WP12 是上游子流域，不是贵港边界）"),
        dict(gate="preregistered_low_dim_dof_exists", value=False, evidence="仅单锚点；H1 只缩放 1 个标量，未预注册可辨识的完整 Q(t)"),
        dict(gate="single_anchor_can_identify_full_Q_t", value=False, evidence="1 个标量锚点 → 只能定某一时刻幅值；无法定 shape/peak time/volume"),
        dict(gate="b2_allowed_now", value=False, evidence="上述 3 项要求均未满足 → 不执行 B2；保留候选集合 + INCONCLUSIVE"),
    ]
    pd.DataFrame(gates).to_csv(REP / "WP27_B2_IDENTIFIABILITY_GATE.csv", index=False, encoding="utf-8-sig")

    # summary JSON
    summ = dict(created_utc=now(), wp="WP27", status="READONLY_REVIEW_COMPLETE",
                q_anchor_value=10500.0, q_anchor_source_type=qrec["source_type"],
                measurement_method=qrec["measurement_method"], rating_curve="NOT_FOUND",
                uncertainty=qrec["uncertainty"], n_q_anchors_guigang=1,
                b0_triangle=m0, b1_h1=m1,
                b2_allowed=False, decision="KEEP_H1_AS_SINGLE_ANCHOR_SCALE_SCENARIO__NO_B2")
    (MAN / "wp27_observation_constraint_review.json").write_text(
        json.dumps(summ, ensure_ascii=False, indent=2), encoding="utf-8")

    # --- report ---
    txt = f"""# WP27 / P3：贵港 B1 观测约束是否足够（10500 m³/s 溯源与单锚点可辨识性）

- 状态：`READONLY_REVIEW_COMPLETE`；裁定 `KEEP_H1_AS_SINGLE_ANCHOR_SCALE_SCENARIO__NO_B2`
- 时间：{now()}；脚本 `scripts/plan24_r2/24r2_wp27_b1_obs_constraint_review.py`
- 不跑模型、不改任何输入；所有结论为只读审计。

## 1. 10500 m³/s 的原始来源、方法与不确定性

| 项 | 值 |
|---|---|
| 值 / 单位 | 10500.0 m³/s @ 2024-09-12 14:00 +08（06:00Z） |
| source_type | `{qrec['source_type']}` |
| 来源 | `guigang_stations.yaml` `observations[0].discharge_m3s: 10500.0`，note「广西水文中心公开报道」；B0 meta evidence「贵港站 09-12T14 43.09m/10500m3/s（公开转引）」 |
| measurement_method | `{qrec['measurement_method']}`（UNKNOWN_PENDING_AUDIT，无原始测验记录） |
| rating_curve | `rating_curve_id=null`, `rating_curve_version=null`（全库无评级曲线记录：WP16-C 检索 0 条）→ 不能确认 Q 由 Z 评级曲线推算 |
| uncertainty | `{qrec['uncertainty']}`（公开报道未给，不编造） |
| 证据等级 | `{qrec['evidence_level']}` |
| 角色 | {qrec['roles']}（`independent_validation=false`） |
| 同刻同站 Z | 43.09 m；role = CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC；Q/Z 有依赖关系（WP16_QZ_DEPENDENCY E04/E05/E06） |

- **结论：`Q_PROVENANCE_INSUFFICIENT` 维持。** 10500 是公开报道转引，不是直接测验、无测验断面（cross_section_status=not_measured）、无评级曲线、无不确定度。
- 是否 rating-curve-derived from Z：**未能建立**（HYPOTHESIS_NOT_ESTABLISHED）；若未来确认须登记 Q-Z 统计依赖。
- 可用 Q 锚点总数（贵港 80701600 discharge）：**1 条**（`WP27_AVAILABLE_Q_ANCHORS.csv`）。80700200（11900@19:30）是域外上游参考 FORCING，不可作边界锚点。

## 2. B0 三角过程先验（形状/峰时/体积/宽度）

| | B0 baseline | B1-H1 anchor-scale |
|---|---:|---:|
| q_base (m³/s) | {m0['q_base']:.0f} | {m1['q_base']:.1f} |
| q_peak (m³/s) | {m0['q_peak']:.0f} | {m1['q_peak']:.1f} |
| peak_time_h (sim) | {m0['peak_time_h']:.0f}（09-12 12:00） | {m1['peak_time_h']:.0f} |
| Q(230h=09-12 14:00) | {m0['anchor_q_at_230h']:.1f} | {m1['anchor_q_at_230h']:.1f} |
| volume (Mm³) | {m0['volume_Mm3']} | {m1['volume_Mm3']} |
| half-peak width (h) | {m0['halfpeak_width_h']} | {m1['halfpeak_width_h']} |

- B0 是「三角情景线」而非实测：1000 → 11500 @228h → 2500 @324h → 2000 @336h；体积 {m0['volume_Mm3']} Mm³，
  半峰宽 {m0['halfpeak_width_h']} h。**它没有独立观测依据**（meta 明确：上游 Q 为情景三角线，无逐时实测）。
- B1-H1 只做整体倍率 {m1['q_peak']/m0['q_peak']:.6f}（=10500/11312.5），使 Q(14:00)=10500；峰仍 12:00=10674.
  **峰时 12:00 早于锚点 14:00，峰高 10674 > 10500** —— 这是继承 B0 形状的假设，不是观测。

## 3. 单锚点可辨识性 & B2 门

| gate | 是否满足 | 证据 |
|---|---:|---|
| additional_Q_anchor_exists | False | 仅 1 条 10500@09-12 14:00；无第二条 Q(h) |
| reliable_regionalization_prior_exists | False | 无（WP12 是上游子流域 Q，不是贵港边界） |
| preregistered_low_dim_dof_exists | False | 未预注册可辨识低维自由度 |
| single_anchor_can_identify_full_Q_t | False | 1 标量只能定某刻幅值，无法定 shape/peak/volume |
| **b2_allowed_now** | **False** | → 不执行 B2，保留候选 + INCONCLUSIVE |

- **H1 只能作为单锚点尺度情景**（其唯一自由度为整体倍率），不得称为真实完整 Q(t) 过程线。
- **B2 现在不做**：只有存在额外 Q 锚点 / 可靠区域化先验 / 明确预注册低维自由度才允许。
- 若将来 B2 被授权：只许动边界自由度（倍率/时间平移/峰宽/基流/过程线族），绝不改 n、DEM、入渗、下游水位或地表参数；
  且若用贵港 Z 选参数 → Z 结果必须标 `CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC`（条件性校准，不是独立验证）。
- 下一步：B1 的严格执行仍被 solver identity 阻塞（见 WP26）；本轮未运行 B2。
"""
    (REP / "WP27_B1_OBSERVATION_CONSTRAINT_REVIEW.md").write_text(txt, encoding="utf-8")

    outs = ["reports/plan24_r2/WP27_B1_OBSERVATION_CONSTRAINT_REVIEW.md",
            "reports/plan24_r2/WP27_Q_ANCHOR_PROVENANCE.csv",
            "reports/plan24_r2/WP27_AVAILABLE_Q_ANCHORS.csv",
            "reports/plan24_r2/WP27_B0_TRIANGLE_PRIOR.csv",
            "reports/plan24_r2/WP27_B2_IDENTIFIABILITY_GATE.csv",
            "manifests/plan24_r2/wp27_observation_constraint_review.json",
            "scripts/plan24_r2/24r2_wp27_b1_obs_constraint_review.py"]
    man = dict(wp="WP27", created_utc=now(), status="READONLY_REVIEW_COMPLETE",
               diagnostic_only=True,
               outputs={p: __import__("hashlib").sha256((ROOT / p).read_bytes()).hexdigest()
                        for p in outs if (ROOT / p).exists()},
               formal_guard=dict(S11="FAIL (unchanged)", S12="LOCKED", E1="shadow_only",
                                 E3="NOT_OPEN", WP06="GATE_NOT_PASSED", c0_modified=False))
    (MAN / "wp27_manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
    print("WP27 done", json.dumps(m0), json.dumps(m1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
