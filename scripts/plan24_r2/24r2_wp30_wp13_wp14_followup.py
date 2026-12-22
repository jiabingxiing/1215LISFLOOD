#!/usr/bin/env python3
"""WP30 / P6：WP13 河道架构 + WP14 阻力闭合 的离线后续（只读汇总，不跑新模型）。"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
CAT = ROOT / "data_catalog/plan24_r2"


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def main():
    sp = pd.read_csv(REP / "WP14_PATTERN_FAMILY_SPLIT.csv")
    # summarize family-level from raw csv
    fam = sp.groupby("family", as_index=False)[["n_rows", "n_pass"]].sum()
    fam["pass_rate"] = (fam.n_pass / fam.n_rows).round(3)
    fam.to_csv(REP / "WP30_WP14_PATTERN_FAMILY_SUMMARY.csv", index=False, encoding="utf-8-sig")
    sp.to_csv(REP / "WP30_WP14_PATTERN_FAMILY_DETAIL.csv", index=False, encoding="utf-8-sig")

    w13 = pd.read_csv(REP / "WP13_LOCAL_ARCH_RESULTS.csv")
    # summary by arch: mean/median verr; count rc0
    a = w13.groupby("arch").agg(n=("rc", "size"), rc0=("rc", lambda x: int((x == 0).sum())),
                                verr_median=("verr_rel", "median"), h_mid_max=("h_mid_max_m", "median")).reset_index()
    a.to_csv(REP / "WP30_WP13_BY_ARCH_SUMMARY.csv", index=False, encoding="utf-8-sig")

    # param uncertainty counts
    cp = pd.read_csv(CAT / "channel_section_parameter_ranges.csv")
    nvalid = int((cp.get("valid").astype(str).str.lower() == "true").sum()) if "valid" in cp else len(cp)
    conf = cp["confidence_tier"].value_counts().to_dict() if "confidence_tier" in cp else {}

    # text
    famtxt = "\n".join(f"| {r.family} | {int(r.n_rows)} | {int(r.n_pass)} | {r.pass_rate} |" for r in fam.itertuples())
    srtxt = "\n".join(f"| {r.family} | {r.scenario} | {int(r.n_rows)} | {int(r.n_pass)} | {r.best_variant} |" for r in sp.itertuples())

    txt = f"""# WP30 / P6：WP13 河道架构 + WP14 阻力闭合的离线后续（只读汇总）

- 状态：`READONLY_SYNTHESIS__NO_NEW_RUNS__DIAGNOSTIC_ONLY`；时间 {now()}
- 只汇总既有 WP13/WP14（无新模型、无新 run），核实的可执行前置门仍关闭。

## 1. WP14 pattern-family split 的解释（这是 P6 的首要问题）

`WP14_PATTERN_FAMILY_SPLIT.csv`（19 个 scenario 聚合）→ `WP30_WP14_PATTERN_FAMILY_SUMMARY.csv`：

| family | n_rows | n_pass | pass_rate |
|---|---:|---:|---:|
{famtxt}

逐 scenario：`WP30_WP14_PATTERN_FAMILY_DETAIL.csv`：
| family | scenario | n_rows | n_pass | best_variant |
|---|---|---:|---:|---|
{srtxt}

- 结论：**train 14/15 高，validation 10/21 掉到 ~48%，holdout 1/8（12.5%）几乎全败**（SER 0/6, ANGLE_A45 0/2, MOSAIC 1/2）。
  同条带附近角度的 validation 不泛化到未见过的斜向 45°/串联/棋盘结构。
  → 不能拿 train/validation 的 pass 声称泛化；证明必须过的 **预先注册 holdout** 才能谈。
- **M1 对角闭合不采用**（θ=45° 丢 |T_xy|/T_xx=23.1%）。**M2 数学性质（19/19 或 12/12）通过 ≠ 水动力 holdout 通过**。
  当前 holdout 1/8 说明需要 M4 或显式 subgrid path/channel。**M2/M4 未获准实装**（不得改 CUDA）。
- 若继续：先 C++ 离线参考算子 → 局部 GPU 原型 → 才可能申请正式 CUDA；缺一不可。

## 2. WP13 channel architecture 后续（离线/局部）

- WP13 已证：`subgrid_channel` 与 `supergrid_channel_1d` 均 **CPU-only**（CUDA 源码去注释后 channel 0 词），
  109 断面全部 `confidence_tier={conf}`（无实测断面）；84 个 50 m 局部算例 rc0=**{int((w13.rc==0).sum())}/{len(w13)}**。
- **参数未识别**：断面几何是 `remote_sensing_width__dem_derived_bed` → 以区间/集合表示，不写成真实断面；
  在参数未识别前**不得**移植到正式 GPU 模型。
- 下一步只允许局部原型：比 A(η)/P(η)/K(η)/储水/河洪交换/数值稳定性，尤其 `supergrid_channel_1d` 的 confluence 局部爆
  值已标 INVALID；`subgrid_channel` 的 `is_large` 分支未覆盖（不要当全流域能力）。
- 汇总（`WP30_WP13_BY_ARCH_SUMMARY.csv`）：arch median verr_rel 等。
| arch | n | rc0 | verr_median | h_mid_median |
|---|---:|---:|---:|---:|
"""
    for r in a.itertuples():
        txt += f"| {r.arch} | {int(r.n)} | {int(r.rc0)} | {r.verr_median:.6g} | {r.h_mid_max:.3f} |\n"
    txt += f"""
## 3. 不允许的动作（硬边界）

- 未改 CUDA / 未改 `models/lisflood-fp-8.3/source/**`；未改 C0/正式输入/评分；
  S11 FAIL、S12 LOCKED、E1 shadow、E3 NOT_OPEN、WP06 GATE_NOT_PASSED 未变。
- 没有新 run（`WP13_LOCAL_ARCH_RESULTS.csv` 84 行为既有）；无新的全尺度 SGC/1D 矩阵。
"""
    (REP / "WP30_WP13_WP14_OFFLINE_FOLLOWUP.md").write_text(txt, encoding="utf-8")

    outs = ["reports/plan24_r2/WP30_WP13_WP14_OFFLINE_FOLLOWUP.md",
            "reports/plan24_r2/WP30_WP14_PATTERN_FAMILY_SUMMARY.csv",
            "reports/plan24_r2/WP30_WP14_PATTERN_FAMILY_DETAIL.csv",
            "reports/plan24_r2/WP30_WP13_BY_ARCH_SUMMARY.csv",
            "scripts/plan24_r2/24r2_wp30_wp13_wp14_followup.py"]
    man = dict(wp="WP30", created_utc=now(), status="READONLY_SYNTHESIS__DIAGNOSTIC_ONLY",
               outputs={p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in outs if (ROOT / p).exists()})
    (MAN / "wp30_manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
    print("WP30 done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
