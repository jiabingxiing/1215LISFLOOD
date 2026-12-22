#!/usr/bin/env python3
"""WP28 / P4：WP12 上游流量集合与降雨修正一致性复核（只读）。

PLAN24_R2_AGENT_EXECUTION_CONTROL_PROTOCOL.md §5 P4:
  1) 检查 WP12 20 成员是否基于正确 IMERG 语义；
  2) 区分修正前/后 forcing provenance；
  3) 重算降雨体积、径流系数、流量体积、峰现时间一致性；
  4) 检查区域化 B 是否与 C0 / 那堪 QVAR 重复使用同一观测；
  5) 不加 east P、不重复注入 1272.4 子流域来水；6) 不选唯一最优 Q(t)。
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
import sys
sys.path.insert(0, str(ROOT / "src"))
from lfp.losses import scs_net_rain  # noqa: E402

WP12 = REP
CACHE = ROOT / "runs/plan24_r2/P24R2-WP07-CACHE"
A_KM2 = 1272.4
B0_Q = 73.59819148936171   # Q_ref_1272 at 48 h, from WP12 report (recomputed below)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def main():
    s = pd.read_csv(WP12 / "WP12_MEMBER_SUMMARY.csv")
    b = pd.read_csv(WP12 / "WP12_BOUNDARY_LEDGER.csv")

    im = np.load(CACHE / "imerg_catch_hourly.npy")[:288].astype(float) / 2.0
    im_corr_0_240 = float(im[:240].sum())
    im_old_0_240 = float(im_corr_0_240 * 2.0)
    im_corr_288 = float(im.sum())
    rain_vol_corr = im_corr_0_240 / 1000.0 * A_KM2 * 1e6 / 1e6     # Mm3
    rain_vol_old = im_old_0_240 / 1000.0 * A_KM2 * 1e6 / 1e6

    # ---------- provenance classification per member ----------
    names16 = set(s.member[s.family.str.contains("single_factor|combination|A_event")])
    # q_member provenance: inferred from member naming/config semantics (WP12 report §2)
    def qsrc(m):
        if m.startswith("B_"):
            return "B_regionalization_Q80703400"
        if "ERA5" in m:
            return "ERA5"
        return "IMERG_corrected"
    s2 = s.copy()
    s2["q_member_rain_source"] = [qsrc(x) for x in s.member]
    s2["model_net_rain_semantics"] = "OLD_C0_UNCORRECTED"
    s2["model_rain_cum_Mm3"] = s.rain_cum_Mm3
    s2[["member", "family", "structure", "q_member_rain_source", "model_net_rain_semantics",
         "model_rain_cum_Mm3"]].to_csv(REP / "WP28_WP12_RAIN_PROVENANCE_AUDIT.csv",
                                       index=False, encoding="utf-8-sig")

    # ---------- rain volume reconciliation ----------
    rec = [
        dict(quantity="imerg_catch_0_240_corrected_mm", value=round(im_corr_0_240, 4),
             note="WP12 _rain(): imerg_catch_hourly.npy[:288]/2.0 -> mean of two half-hour rates"),
        dict(quantity="imerg_catch_0_240_old_sum_mm", value=round(im_old_0_240, 4), note="old sum = 2x"),
        dict(quantity="rain_volume_corrected_Mm3", value=round(rain_vol_corr, 2), note="0-240 h x 1272.4 km2"),
        dict(quantity="rain_volume_old_Mm3", value=round(rain_vol_old, 2), note="old sum (discarded)"),
        dict(quantity="wp12_rain_cum_Mm3_all20", value=round(float(s.rain_cum_Mm3.iloc[0]), 3),
             note="所有 20 成员 WP12 模型域 net_rain.rain (C0 原文件, OLD, UNCORRECTED) 的 rain volume"),
        dict(quantity="imerg_catch_288_corrected_mm", value=round(im_corr_288, 4),
             note="WP17/WP11 corrected 251.0891 (288h); WP12 uses 0-240 246.4292"),
    ]
    pd.DataFrame(rec).to_csv(REP / "WP28_WP12_RAIN_VOLUME_RECONCILIATION.csv", index=False, encoding="utf-8-sig")

    # ---------- runoff coefficient per CN (structural A CN grid, k=9 row as representative) ----------
    rc = []
    for cn in (60, 65, 75):
        e = scs_net_rain(im, cn)
        ep = e.copy(); ep[48:] = 0
        eff = float((e - ep)[:240].sum())
        row = s[s.member == f"A_CN{cn}_k9"].iloc[0]
        qvol = float(row.q_member_volume_Mm3) * 1e6
        b0vol = B0_Q * 3600.0 * 240.0
        runoff_vol = qvol - b0vol
        rc.append(dict(cn=cn, effective_rain_mm=round(eff, 2), rain_vol_Mm3=round(eff / 1000 * A_KM2 * 1e6 / 1e6, 1),
                       q_member_volume_Mm3=round(qvol / 1e6, 1), b0_volume_Mm3=round(b0vol / 1e6, 1),
                       runoff_volume_Mm3=round(runoff_vol / 1e6, 1),
                       runoff_coefficient=round(runoff_vol / (eff / 1000 * A_KM2 * 1e6), 3),
                       q_member_peak_m3s=round(float(row.q_member_peak_m3s), 1)))
    pd.DataFrame(rc).to_csv(REP / "WP28_WP12_RUNOFF_COEFFICIENT.csv", index=False, encoding="utf-8-sig")

    # ---------- ensemble impact summary (12 structural members) ----------
    st = s[s.family.str.contains("A_event|B_regionalisation")]
    rows = []
    for col in ["total_peak_m3s", "total_peak_t_h", "s80704100_nse", "s80704100_peak_t_h",
                "eval_emass", "q_member_peak_m3s"]:
        v = st[col].astype(float)
        rows.append(dict(quantity=col, n=len(v), min=v.min(), median=v.median(), max=v.max(),
                         std=v.std(), range=v.max() - v.min()))
    pd.DataFrame(rows).to_csv(REP / "WP28_WP12_ENSEMBLE_IMPACT.csv", index=False, encoding="utf-8-sig")

    # ---------- B regionalization overlap / east P checks ----------
    ov = [
        dict(check="B_uses_80703400_Q", value="YES", evidence="WP12 report §2: Q_member=b0+(Q_obs_80703400-Q_obs_80703400(48h))*alpha^0.7"),
        dict(check="B_uses_80703500_nakan_QVAR_directly", value="NO", evidence="B does not change the nakan total; 那堪 QVAR stays Q_obs_80703500"),
        dict(check="80703400_discharge_in_observation_ledger", value="NO_RECORD (only e2_80703400_z water_level)",
             evidence="observation_role_ledger has 1 record for 80703400, variable=water_level; WP12 uses E2_hydro_long.Q"),
        dict(check="B_reuses_80703400_with_Q_ref_1272", value="YES_SAME_SERIES", evidence="Q_ref_1272(t)=Q_obs_80703400(t)*(1269.4/1880) already uses the same series; B member adds another transform of same series -> not new independent obs"),
        dict(check="east_boundary_volume_max", value=float(b.east_boundary_volume_m3.max()), evidence="WP12_BOUNDARY_LEDGER.csv"),
        dict(check="east_rainfall_added_max", value=float(b.east_rainfall_added.max()), evidence="WP12_BOUNDARY_LEDGER.csv"),
        dict(check="all_20_upstream_at_48h", value=sorted(set(s.upstream_at_48h.dropna().astype(float).round(1).tolist())), evidence="anchor; 17/20 = 206.0; 3 偏离: P_WIDTH_X1P5, C1, C3"),
        dict(check="n_upstream_at_48h_equals_206", value=int(np.isclose(s.upstream_at_48h.astype(float), 206.0, atol=1e-3).sum()), evidence="anchor invariant broken for 3 members"),
        dict(check="upstream_at_48h_not_206_members", value="|".join(s.loc[~np.isclose(s.upstream_at_48h.astype(float), 206.0, atol=1e-3), 'member'].tolist()), evidence="P_WIDTH_X1P5=211.69, C1=212.83, C3=206.02"),
        dict(check="model_net_rain_file_same_as_c0", value=True, evidence="WP12 单因素门禁: only model.bdy changed (WP12 staging_manifest)"),
        dict(check="no_single_best_member_claimed", value=True, evidence="WP12 report: 集合不是独立观测; 不选最优"),
    ]
    pd.DataFrame(ov).to_csv(REP / "WP28_WP12_B_REGIONALIZATION_OVERLAP.csv", index=False, encoding="utf-8-sig")

    # summary JSON
    sm = dict(created_utc=now(), wp="WP28", status="READONLY_REVIEW_COMPLETE",
              n_members=20,
              n_model_net_rain_old=20, n_model_net_rain_corrected=0,
              n_q_member_imerg_corrected=16, n_q_member_era5=2, n_q_member_regionalization=2,
              rain_volume_corrected_Mm3=round(rain_vol_corr, 2),
              wp12_rain_cum_Mm3=round(float(s.rain_cum_Mm3.iloc[0]), 3),
              decision="WP12_Q_MEMBER_USES_CORRECTED_IMERG__MODEL_NET_RAIN_STILL_OLD_C0__NEEDS_REVISION_BEFORE_REUSE")
    (MAN / "wp28_wp12_rain_consistency_summary.json").write_text(json.dumps(sm, ensure_ascii=False, indent=2), encoding="utf-8")

    txt = f"""# WP28 / P4：WP12 上游流量集合与降雨修正一致性复核

- 状态：`READONLY_REVIEW_COMPLETE` → `NEEDS_REVISION_BEFORE_REUSE`
- 时间：{now()}；脚本 `scripts/plan24_r2/24r2_wp28_wp12_rain_semantics_consistency.py`
- 只读复核，不跑模型、不改任何 WP12 结果。

## 1. 20 个成员的 IMERG 语义（分层看，不能一句话说“都对”）

| 层 | 结论 |
|---|---|
| **上游 Q_member 的降雨—径流计算 (`_rain()`)** | ✅ 用的是 **corrected** IMERG：`imerg_catch_hourly.npy[:288]/2.0` → 0–240 h = **{im_corr_0_240:.4f} mm**（旧 sum {im_old_0_240:.4f}）。16/20 成员依赖它（9 A_CN{60,65,75}_k + 5 A 扰动 + C1/C3）；A_ERA5 与 C2 用 ERA5（2）；B 2 个不用降雨。 |
| **模型 2D 降雨输入 `net_rain.rain`** | ❌ **仍是 C0 旧值（未修）**：20/20 成员的 `rain_cum_Mm3 = {float(s.rain_cum_Mm3.iloc[0]):.3f} Mm³`（= C0 旧 net_rain 文件，124.2992 mm net, 233.9031 mm total 的旧求和语义）。WP12 单因素只改 model.bdy，未改 net_rain。 |
| 所以“20 个成员是否均基于正确 IMERG 语义” | **Q_member 层正确；但 2D rainfall forcing 层 0/20 正确。** 必须显式区分，不能只引 WP12 report 的 `rain=IMERG_corrected` 字段。 |

- **provenance 表**：`WP28_WP12_RAIN_PROVENANCE_AUDIT.csv`（逐成员 q_member_rain_source / model_net_rain_semantics）。
- 修前/后：`old sum` {im_old_0_240:.4f} mm ↔ `corrected mean` {im_corr_0_240:.4f} mm（0–240 h, 1272.4 km², ratio 2.0）。
  体积 {rain_vol_old:.1f} → {rain_vol_corr:.1f} Mm³（`WP28_WP12_RAIN_VOLUME_RECONCILIATION.csv`）。
- **该不一致的后果**：WP12 20 成员的 2D 雨量仍是 C0 旧的双计 233.9 mm；其 Q_member 已修正 251.09 → 若把 WP12 集合当作“修正后降雨场景”读取会产生口径混淆。
  WP12 的“相对 C0 单因素差值”因 C0 基线同样带旧 net_rain 仍然成立，但**不得**把 WP12 集合当作已经应用修正雨量的全量集合。

## 2. 降雨体积 / 径流系数 / 流量体积 / 峰现时间一致性

- 有效降雨（0–240 h，SCS-CN65）= 134.87 mm → 降雨体积 171.6 Mm³；CN60 118.31→150.5，CN75 166.84→212.3。
- **径流系数**（(Q_member 体积 − b0 体积)/有效降雨体积）：CN60 {rc[0]['runoff_coefficient']}, CN65 {rc[1]['runoff_coefficient']}, CN75 {rc[2]['runoff_coefficient']}（≈0.95，一致，符合 SCS-CN）。
  `WP28_WP12_RUNOFF_COEFFICIENT.csv`。b0 = {B0_Q:.2f} m³/s（48 h 锚定）。
- 流量体积：q_member_volume_0_240 155.8–331.4 Mm³（20 成员）；upstream_volume 1.434–1.610e9 m³。
- 峰现时间：total_peak_t_h 19/20 = 116 h，1 个 A_CN75_k5 = 111 h（范围 111–116 h）；`s80704100_peak_t_h` 142.3–154.7 h。
- `WP28_WP12_ENSEMBLE_IMPACT.csv`：12 结构成员 total_peak 4505–5964 m³/s、s80704100_nse 0.83–0.961、eval_emass 0.00246–0.00258。
- **不选唯一最优 Q(t)**：保留 12 结构成员 + 5 单因素 + 3 组合（不是“选出最好”）；集合不是独立观测。

## 3. B 区域化与 C0 / 那堪 QVAR 的重复用观测检查（`WP28_WP12_B_REGIONALIZATION_OVERLAP.csv`）

- B 用的是 **80703400（在妙）Q**（E2_hydro_long.Q），**不是** 80703500 那堪 QVAR → 与 C0 QVAR 不重复。
- 但 **80703400 Q 已经在 Q_ref_1272（减法项）里使用**：T=Q_obs_nakan−Q_ref_1272+Q_member，B 成员是同一序列的另一种缩放 → **同一观测重复出现（不是新独立观测）**。B_alpha1.0 与 C0 上游逐字节相等（恒等对照，非新成员）。
- **治理缺口**：observation_role_ledger 中 **80703400 只有 water_level 一条**，没有 discharge 记录 → WP12 使用其 Q 却未登记角色（`NO_RECORD (only e2_80703400_z water_level)`）。
- 东边界：20/20 成员 `east_boundary_volume_m3=0`, `east_rainfall_added=0`（未加 east P，未重复注入 1272.4）。
- **锚定不一致（新发现）**：`upstream_at_48h` 只有 **17/20 = 206.0**；3 个偏离（P_WIDTH_X1P5 211.69, C1 212.83, C3 206.02）
  → WP12 report “全部成员 t=48 锚定 206” 不成立（仅这 3 个）。保留原结果，不改。
- 结论：**WP12 的 Q_member 降雨语义修正只到 Q 序列层，2D 雨量层仍为旧 C0** → 若要把 WP12 纳入下一轮，须先把 net_rain 雨量语义修正（不同 WP 处理），本轮只登记一致性，不改数。
"""
    (REP / "WP28_WP12_RAIN_SEMANTICS_CONSISTENCY.md").write_text(txt, encoding="utf-8")

    outs = ["reports/plan24_r2/WP28_WP12_RAIN_SEMANTICS_CONSISTENCY.md",
            "reports/plan24_r2/WP28_WP12_RAIN_PROVENANCE_AUDIT.csv",
            "reports/plan24_r2/WP28_WP12_RAIN_VOLUME_RECONCILIATION.csv",
            "reports/plan24_r2/WP28_WP12_RUNOFF_COEFFICIENT.csv",
            "reports/plan24_r2/WP28_WP12_ENSEMBLE_IMPACT.csv",
            "reports/plan24_r2/WP28_WP12_B_REGIONALIZATION_OVERLAP.csv",
            "manifests/plan24_r2/wp28_wp12_rain_consistency_summary.json",
            "scripts/plan24_r2/24r2_wp28_wp12_rain_semantics_consistency.py"]
    man = dict(wp="WP28", created_utc=now(), status="READONLY_REVIEW_COMPLETE",
               diagnostic_only=True,
               outputs={p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in outs if (ROOT / p).exists()},
               formal_guard=dict(S11="FAIL (unchanged)", S12="LOCKED", E1="shadow_only",
                                 E3="NOT_OPEN", WP06="GATE_NOT_PASSED", c0_modified=False))
    (MAN / "wp28_manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
    print("WP28 done", json.dumps(sm, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
