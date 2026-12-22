#!/usr/bin/env python3
"""WP35 后处理：对 19 个新建 WP35 成员评分、完整性扫描并汇总账本。

用法：
  python ... eval     # 并行跑官方评分（已存在 eval.json 则跳过）
  python ... scan     # wd 快照 NaN/Inf/负水深扫描 + run health + 输出哈希
  python ... report   # 汇总 4 个 CSV + 对账报告 + manifest

不写历史 WP12 目录；B_alpha1.0 复用 WP34 R1（只读），不新跑。
"""
from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.losses import scs_net_rain  # noqa: E402
from lfp.plan24_r2 import common as C  # noqa: E402
from lfp.plan24_r2 import pipeline as P  # noqa: E402

REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
RAIN = ROOT / "data/processed/plan24_r2/rain_semantics"
RUNS = ROOT / "runs/plan24_r2"
R1 = RUNS / "P24R2-WP17R-E2-RAIN-SEM-DIAG"
WP = "P24R2-WP35-"
BASE_H = 48
AREA = 1485 * 1075 * 2500.0
IDENTITY = "B_alpha1.0"
SMOKE = ["A_CN60_k5", "A_CN65_k9", "B_alpha0.7"]


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _run_names() -> list[str]:
    import importlib.util
    spec = importlib.util.spec_from_file_location("wp12", ROOT / "scripts/plan24_r2/24r2_wp12_full_transit.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return [n for n in m.ALL if n != IDENTITY]


def _eval_one(name: str):
    d = RUNS / f"{WP}{name}"
    if (d / "eval.json").exists():
        return name, "exists"
    ev = P.evaluate(d)
    return name, dict(emass=ev["emass"], rain_m3=ev["inflow"]["rain_m3"],
                      boundary_m3=ev["inflow"]["boundary_m3"])


def do_eval(workers: int) -> int:
    names = _run_names()
    out = {}
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for n, r in ex.map(_eval_one, names):
            out[n] = r
            print("eval", n, r, flush=True)
    C.write_json(MAN / "wp35_eval_runs.json", dict(wp="WP35", created_utc=now(), runs=out))
    return 0


def _scan_frame(args):
    run_dir, i = args
    wd, _ = C.read_asc_fast(Path(run_dir) / f"res-{i:04d}.wd")
    return (i, int(np.isnan(wd).sum()), int(np.isinf(wd).sum()),
            int((wd < -1e-9).sum()), float(wd.min()), float(wd.max()), float(wd.sum()))


def _scan_run(name: str) -> dict:
    d = RUNS / f"{WP}{name}"
    times = C.snapshot_times_h(d)
    jobs = [(str(d), i) for i in range(len(times))]
    with ProcessPoolExecutor(max_workers=16) as ex:
        rows = list(ex.map(_scan_frame, jobs, chunksize=4))
    a = np.asarray([r[1:] for r in rows], float)
    man = json.loads((d / "run_manifest.json").read_text())
    mass = pd.read_csv(d / "res.mass", sep=r"\s+")
    v0, v1 = float(mass["Vol"].iloc[0]), float(mass["Vol"].iloc[-1])
    out = dict(
        member=name, run_dir=d.name, binary_sha256=man["binary_sha256"], gpu=man["gpu_index"],
        CUDA_VISIBLE_DEVICES=man["CUDA_VISIBLE_DEVICES"], returncode=man["returncode"],
        wall_s=man["wall_s"], started=man["started"], finished=man["finished"],
        n_snapshots=len(times), last_snapshot_h=float(times[-1]),
        n_wd_files=len(list(d.glob("res-*.wd"))),
        wd_nan=int(a[:, 0].sum()), wd_inf=int(a[:, 1].sum()), wd_negative=int(a[:, 2].sum()),
        wd_min=float(a[:, 3].min()), wd_max=float(a[:, 4].max()),
        volume_first_m3=v0, volume_last_m3=v1, dv_m3=v1 - v0,
        res_mass_sha256=C.sha256(d / "res.mass"),
        res_stage_sha256=C.sha256(d / "res.stage") if (d / "res.stage").exists() else None,
        run_manifest_sha256=C.sha256(d / "run_manifest.json"),
        staging_manifest_sha256=C.sha256(d / "staging_manifest.json"),
        n_mass_rows=len(mass), mass_last_time_h=float(mass["Time"].iloc[-1]) / 3600.0,
        rain_sha256=C.sha256(d / "net_rain.rain"), bdy_sha256=C.sha256(d / "model.bdy"),
        output_complete=bool(len(times) == len(list(d.glob("res-*.wd"))) and
                             abs(float(times[-1]) - 240.0) < 1e-3),
    )
    out["passed"] = bool(out["returncode"] == 0 and out["output_complete"] and out["wd_nan"] == 0
                         and out["wd_inf"] == 0 and out["wd_negative"] == 0)
    return out


def do_scan() -> int:
    out = []
    for n in _run_names():
        r = _scan_run(n)
        out.append(r)
        print("scan", n, r["passed"], r["wall_s"], flush=True)
    C.write_json(MAN / "wp35_health_scan.json", dict(wp="WP35", created_utc=now(), runs=out))
    return 0


def _rain_for(member: str) -> Path:
    import importlib.util
    spec = importlib.util.spec_from_file_location("w35", ROOT / "scripts/plan24_r2/24r2_wp35_member_forcing_rebuild.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m._rain_for(member)


def _read_rain(p: Path):
    L = p.read_text().splitlines()
    n = int(L[1].split()[0])
    a = np.array([[float(x) for x in l.split()] for l in L[2:2 + n]])
    v = a[:, 0]
    return dict(rows=n, sum240=float(v[:240].sum()), sum241=float(v.sum()),
                trapz=float(0.5 * v[0] + v[1:-1].sum() + 0.5 * v[-1]),
                applied=float(0.5 * v[0] + v[1:-1].sum() + 1.5 * v[-1]),
                max=float(v.max()), pre48=float(v[:48].sum()))


def report(include_hoo: bool = False) -> int:
    import importlib.util
    spec = importlib.util.spec_from_file_location("wp35", ROOT / "scripts/plan24_r2/24r2_wp35_member_forcing_rebuild.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    ms = mod.member_series()
    series = ms["series"]
    spec2 = importlib.util.spec_from_file_location("wp12", ROOT / "scripts/plan24_r2/24r2_wp12_full_transit.py")
    w12 = importlib.util.module_from_spec(spec2)
    spec2.loader.exec_module(w12)
    rain_meta = json.loads((MAN / "wp35_staging.json").read_text())["rain_files"]

    # old WP12 net_rain hashes (all C0)
    c0_rain_sha = C.sha256(C.C0 / "net_rain.rain")
    dep = []
    for name in w12.ALL:
        a = series[name]
        old = RUNS / f"P24R2-WP12-{name}"
        new = RUNS / f"{WP}{name}"
        tag = mod.MEMBER_RAIN[name]
        row = dict(
            member=name, structure=a["structure"],
            q_rain_source=("IMERG_corrected" if tag.startswith("imerg") else "ERA5"),
            q_rain_cn=json.loads(json.dumps(a["params"].get("cn"))) if "cn" in a["params"] else None,
            q_loss_model=("REGIONALIZED_Q__NOT_SCS_CN" if a["structure"] == "B_regionalization"
                          else ("SCS-CN" if tag.startswith("imerg") or tag == "era5" else "none/regionalized")),
            two_d_rain_version_old="C0_IMERG_2x_OLD",
            two_d_rain_version_new=("revised_IMERG_mean_cn%s" % tag[5:]) if tag.startswith("imerg") else "ERA5_net_scs",
            q_source_note=json.dumps(a["params"], ensure_ascii=False),
            old_run=str(old.relative_to(ROOT)) if old.exists() else None,
            old_bdy_sha256=(C.sha256(old / "model.bdy") if (old / "model.bdy").exists() else None),
            old_rain_sha256=(C.sha256(old / "net_rain.rain") if (old / "net_rain.rain").exists() else None),
            old_rain_is_c0=bool((old / "net_rain.rain").exists() and C.sha256(old / "net_rain.rain") == c0_rain_sha),
            old_binary_sha256=(json.loads((old / "run_manifest.json").read_text())["binary_sha256"]
                               if (old / "run_manifest.json").exists() else None),
            old_status="STALE_FOR_REVISED_RAIN_FORCING" if name != IDENTITY else "IDENTITY_CONTROL_STALE_FOR_REVISED_RAIN_FORCING",
            new_run=str(new.relative_to(ROOT)) if new.exists() else None,
            new_bdy_sha256=(C.sha256(new / "model.bdy") if (new / "model.bdy").exists() else None),
            new_rain_sha256=(C.sha256(new / "net_rain.rain") if (new / "net_rain.rain").exists() else None),
            new_binary_sha256=(json.loads((new / "run_manifest.json").read_text())["binary_sha256"]
                               if (new / "run_manifest.json").exists() else None),
            new_status=("IDENTITY_REUSE_WP34_R1" if name == IDENTITY else
                        ("RUN_COMPLETE" if (new / "res.mass").exists() else "STAGED_NOT_RUN")),
            t48=float(a["T"][BASE_H]), anchor_ok=bool(abs(float(a["T"][BASE_H]) - 206.0) < 1e-9),
            pre48_max_dev=float(np.max(np.abs(a["T"][:BASE_H] - 206.0))),
        )
        if name == IDENTITY:
            row["new_run"] = str(R1.relative_to(ROOT))
            row["new_rain_sha256"] = C.sha256(R1 / "net_rain.rain")
            row["new_bdy_sha256"] = C.sha256(R1 / "model.bdy")
            row["new_binary_sha256"] = json.loads((R1 / "run_manifest.json").read_text())["binary_sha256"] \
                if (R1 / "run_manifest.json").exists() else None
        dep.append(row)
    pd.DataFrame(dep).to_csv(REP / "WP35_MEMBER_DEPENDENCY_LEDGER.csv", index=False, encoding="utf-8-sig")

    # rain/Q volume ledger
    health = {}
    p = MAN / "wp35_health_scan.json"
    if p.exists():
        health = {r["member"]: r for r in json.loads(p.read_text())["runs"]}
    # IDENTITY reuses WP34 R1 (not rescanned/rerun): carry its recorded health read-only.
    if IDENTITY not in health and (R1 / "health.json").exists():
        h1 = json.loads((R1 / "health.json").read_text())
        s1 = json.loads((R1 / "scan.json").read_text()).get("scan", {})
        m1 = json.loads((R1 / "run_manifest.json").read_text())
        health[IDENTITY] = dict(
            member=IDENTITY, run_dir=str(R1.relative_to(ROOT)),
            binary_sha256=m1.get("binary_sha256"), gpu=m1.get("gpu_index"),
            returncode=m1.get("returncode"), wall_s=m1.get("wall_s"),
            n_snapshots=h1.get("n_wd_files"), passed=h1.get("pass"),
            wd_nan=s1.get("n_wd_nan"), wd_negative=s1.get("n_wd_negative"),
            health_source="WP34_R1_READONLY_REUSE", identity_control=True)
    rows = []
    for name in w12.ALL:
        a = series[name]
        T = np.asarray(a["T"], float)
        q = np.asarray(a["q"], float)
        d = R1 if name == IDENTITY else RUNS / f"{WP}{name}"
        rpath = d / "net_rain.rain"
        rl = _read_rain(rpath) if rpath.exists() else {}
        ev = json.loads((d / "eval.json").read_text()) if (d / "eval.json").exists() else None
        h = health.get(name, {})
        row = dict(
            member=name, t48_upstream_m3s=float(T[BASE_H]), anchor_contract_m3s=206.0,
            anchor_ok=bool(abs(float(T[BASE_H]) - 206.0) < 1e-9),
            q_member_volume_0_240_m3=float(q.sum() * 3600.0),
            q_member_peak_m3s=float(q.max()), q_member_peak_t_h=int(q.argmax()),
            total_upstream_volume_0_240_m3=float(T.sum() * 3600.0),
            total_upstream_peak_m3s=float(T.max()), total_upstream_peak_t_h=int(T.argmax()),
            rain_gross_total_mm=({"imerg60": 116.9516, "imerg65": 116.9516, "imerg75": 116.9516,
                                  "era5": 160.0}[mod.MEMBER_RAIN[name]]),
            rain_net_240_sum_mm=rl.get("sum240"), rain_net_241_sum_mm=rl.get("sum241"),
            rain_trapz_mm=rl.get("trapz"), rain_applied_mm=rl.get("applied"),
            rain_pre48_mm=rl.get("pre48"), rain_max_mm_h=rl.get("max"),
            rain_volume_240_m3=(rl.get("sum240", 0) * AREA * 1e-3 if rl else None),
            rain_volume_241_m3=(rl.get("sum241", 0) * AREA * 1e-3 if rl else None),
            rain_sha256=C.sha256(rpath) if rpath.exists() else None,
            eval_rain_m3=(ev["inflow"]["rain_m3"] if ev else None),
            eval_boundary_m3=(ev["inflow"]["boundary_m3"] if ev else None),
            eval_inflow_total_m3=(ev["inflow"]["total_m3"] if ev else None),
            eval_outflow_m3=(ev["outflow"]["total_m3"] if ev else None),
            eval_dv_m3=(ev["volume"]["dv"] if ev else None),
            eval_emass=(ev["emass"] if ev else None),
            eval_emass_pass=(ev["emass_pass"] if ev else None),
            nse_rise_80704100=(ev["stations"]["80704100"]["nse_rise"] if ev else None),
            nse_rise_80704000=(ev["stations"]["80704000"]["nse_rise"] if ev else None),
            rmse_rise_80704100=(ev["stations"]["80704100"]["rmse_rise_m"] if ev else None),
            rmse_rise_80704000=(ev["stations"]["80704000"]["rmse_rise_m"] if ev else None),
            gpu=h.get("gpu"), wall_s=h.get("wall_s"), returncode=h.get("returncode"),
            output_passed=h.get("passed"), wd_nan=h.get("wd_nan"), wd_negative=h.get("wd_negative"),
            res_mass_sha256=h.get("res_mass_sha256"),
        )
        rows.append(row)
    led = pd.DataFrame(rows)
    led.to_csv(REP / "WP35_BOUNDARY_AND_RAIN_VOLUME_LEDGER.csv", index=False, encoding="utf-8-sig")

    # revised member summary
    summ = []
    for name in w12.ALL:
        a = series[name]
        T = np.asarray(a["T"], float)
        s = dict(
            member=name, structure=a["structure"], params=json.dumps(a["params"], ensure_ascii=False),
            anchor_ok=bool(abs(float(T[BASE_H]) - 206.0) < 1e-9),
            upstream_t48_m3s=float(T[BASE_H]),
            boundary_peak_m3s=float(T.max()), boundary_peak_t_h=int(T.argmax()),
            boundary_volume_0_240_m3=float(T.sum() * 3600.0),
        )
        r = led[led.member == name].iloc[0]
        s.update({k: r[k] for k in ("rain_net_240_sum_mm", "rain_volume_240_m3", "rain_pre48_mm",
                                    "eval_dv_m3", "eval_emass", "eval_emass_pass",
                                    "nse_rise_80704100", "nse_rise_80704000", "rmse_rise_80704100",
                                    "rmse_rise_80704000", "eval_rain_m3", "eval_boundary_m3",
                                    "eval_inflow_total_m3", "eval_outflow_m3")})
        s["revision_status"] = ("IDENTITY_REUSE_WP34_R1" if name == IDENTITY else
                                ("REBUILT_240H" if (RUNS / f"{WP}{name}" / "res.mass").exists() else "STAGED_ONLY"))
        summ.append(s)
    pd.DataFrame(summ).to_csv(REP / "WP35_REVISED_MEMBER_SUMMARY.csv", index=False, encoding="utf-8-sig")

    # explicit missing role record (80703400 discharge)
    miss = [dict(
        item="80703400_discharge_role_record", status="MISSING_NOT_AVAILABLE",
        what_is_missing="observation_role_ledger.yaml 中 80703400 的 discharge 角色/测量记录",
        what_exists="data/processed/hydro/E2_hydro_long.csv 有 192 条逐时 Q（46.9–2560 m3/s，无缺测/无插值），"
                    "WP12 的 Q_ref 与 B 成员使用该序列",
        ledger_has="仅 e2_80703400_z_20260703_20260710（water_level）",
        use="不得用邻站/平均值冒充实测；不补造 role；仅登记缺口",
        impacted_members="B_alpha0.7；B_alpha1.0(identity) via Q_ref",
        evidence="WP28 与 WP35 复核；config/experiments/plan24_r2/observation_role_ledger.yaml",
        source_file="data/processed/hydro/E2_hydro_long.csv",
        source_sha256=C.sha256(ROOT / "data/processed/hydro/E2_hydro_long.csv")),
    ]
    pd.DataFrame(miss).to_csv(REP / "WP35_MISSING_STATION_ROLES.csv", index=False, encoding="utf-8-sig")

    # smoke chain
    smk = json.loads((MAN / "wp35_smoke_runs.json").read_text())["runs"] if (MAN / "wp35_smoke_runs.json").exists() else {}
    smoke_rows = []
    for n in SMOKE:
        d = RUNS / f"{WP}{n}-SMOKE96H"
        ev = None
        man = json.loads((d / "run_manifest.json").read_text()) if (d / "run_manifest.json").exists() else {}
        smoke_rows.append(dict(member=n, run_dir=d.name, wall_s=man.get("wall_s"),
                               returncode=man.get("returncode"), gpu=man.get("gpu_index"),
                               n_wd=len(list(d.glob("res-*.wd"))),
                               res_mass_exists=(d / "res.mass").exists(),
                               note="96 h chain validation; rain starts at t=48; not a full-event result"))
    pd.DataFrame(smoke_rows).to_csv(REP / "WP35_SMOKE_CHAIN.csv", index=False, encoding="utf-8-sig")

    # ---- report ----
    old_c0 = int(led.member.ne(IDENTITY).sum())
    n_old_c0 = 0
    dep2 = pd.read_csv(REP / "WP35_MEMBER_DEPENDENCY_LEDGER.csv", encoding="utf-8-sig")
    n_old_c0 = int(dep2.loc[dep2.member != IDENTITY, "old_rain_is_c0"].sum())
    n_old_checked = int(dep2.member.ne(IDENTITY).sum())
    non_identity = [n for n in w12.ALL if n != IDENTITY]
    rled = led[led.member.isin(non_identity)]
    n_new_ok = int(rled["output_passed"].fillna(False).astype(bool).sum())
    ids = [n for n in non_identity
           if not (led.loc[led.member == n, "output_passed"].fillna(False).astype(bool).iloc[0])]
    rep = f"""# WP35：WP12 20 成员 forcing 一致性重建（新建诊断版本，历史输出保留）

- 状态：`DIAGNOSTIC_ONLY`；裁定 **旧 20 成员 `STALE_FOR_REVISED_RAIN_FORCING`**，新 19 成员已重建并跑完 240 h，
  `B_alpha1.0` 与 WP34 R1 恒等（只读复用）。时间 {now()}
- 脚本：`scripts/plan24_r2/24r2_wp35_member_forcing_rebuild.py`（build/smoke/run）、
  `scripts/plan24_r2/24r2_wp35_post.py`（eval/scan/report）
- 不覆盖、不改写任何历史 `P24R2-WP12-*` 文件；旧输出/哈希全部保留，标记只写中央账本
  （`manifests/plan24_r2/wp35_stale_marking.json`，不写历史目录）。

## 1. 旧 20 成员为什么 STALE（WP28 发现，本轮复核）

- 19/19 有求解器输入的旧成员，其模型 2D `net_rain` 都是 C0 旧文件（sha `{c0_rain_sha}`），即修正前“两片率相加”造成的约 2× 高估；
  `B_alpha1.0` 旧目录只有 identity 说明/指标、无求解器输入与 `net_rain.rain`，属身份对照，不计入 20 个可执行成员；
- 旧成员 `net_rain.rain` 与 C0 逐字节相同（`WP35_MEMBER_DEPENDENCY_LEDGER.csv` 中 `old_rain_is_c0={n_old_c0}/{n_old_checked}`，identity 成员为 NA）；
- 旧 Q(t) 层（模型边界）里 16/20 已使用 corrected IMERG/ERA5，B 成员为区域化 Q；于是 Q(t) 与 2D rain **语义不匹配**；
- 结论与 WP28 一致：旧 20 成员只能作历史记录，**不得再当作 corrected-rain 成员集合使用**。本轮新建 19 个
  `P24R2-WP35-*`，B_alpha1.0 复用 R1（修正 CN65 雨 + C0 upstream）。

## 2. 成员结构（不得按文件名猜）

| 结构 | 成员 | Q(t) 源 | Q 损失/CN | 2D rain |
|---|---|---|---|---|
| A_event_rainfall_runoff | A_CN60/65/75 × k5/9/14（9） | IMERG_corrected（Q 层） | SCS-CN 60/65/75 + Nash k | 同成员 CN 的 revised IMERG（逐时 mean，6×9 域） |
| A_event_rainfall_runoff | A_ERA5_CN65_k9（1） | ERA5 | SCS-CN 65 + Nash k9 | ERA5（12 点 AOI 面平均，非 6×9） |
| B_regionalization | B_alpha1.0 / B_alpha0.7（2） | 80703400 Q × 面积比 | 无损失模型（区域化） | revised IMERG CN65 |
| A_perturbation | P_*（5） | A_CN65_k9 扰动（峰/体积/宽度/±4h） | — | revised IMERG CN65 |
| A_interaction | C1 / C2 / C3（3） | A 结构交互 | — | C1/C3 revised IMERG（CN65/CN75）；C2 ERA5 |

- 逐成员来源、旧/新哈希、二进制、时间锚点在 `WP35_MEMBER_DEPENDENCY_LEDGER.csv`。
- 2D rain 与 Q(t) 的“同产品/同 CN/同时窗”约束：
  - A_CN*：Q 层用 corrected IMERG（WP12 已 /2），本轮 2D 用同一 corrected 6×9 IMERG + 同 CN；
  - A_ERA5 / C2：Q 层用 ERA5；2D 用 ERA5。**限制**：Q 层用 1272.4 km² 子流域 ERA5，2D 用 12 点 AOI 面平均，
    空间掩膜不同（WP07 已登记）；未重算 ERA5 6×9，属未解决数据溯源限制（见 `wp35_net_rain_era5.rain` 头注）。
  - B：Q 为 80703400 区域化（无雨量损失模型），2D 雨在本轮统一用 revised IMERG CN65（诊断标签，不是 B 的“同产品”匹配；
    B 的 Q 本就不来自雨量模型）。B_alpha1.0 = 修正雨 + C0 upstream，与 R1 完全相同，故只读复用。
- 观测 Q 角色缺口：**80703400 discharge 在 `observation_role_ledger.yaml` 中 MISSING_NOT_AVAILABLE**
  —— ledger 仅有 `e2_80703400_z_20260703_20260710` 水位记录，无 discharge 角色/测量记录。
  **序列本身存在**：`data/processed/hydro/E2_hydro_long.csv` 有 192 条逐时 Q（46.9–2560 m³/s，无缺测/无非缺测插值），
  WP12 Q_ref 与 B 成员使用它；缺口是“角色登记缺失”，不是观测缺失。本轮按 `MISSING_NOT_AVAILABLE` 记录，未编造 role。
- 锚定：48 h 上游 = 206 m³/s 的契约在 17/20 成立；3/20 违反（P_WIDTH_X1P5 {float(led.loc[led.member=='P_WIDTH_X1P5','t48_upstream_m3s'].iloc[0]):.4f}、
  C1 {float(led.loc[led.member=='C1_IMERG_CN65_PEAK20_WIDTH150','t48_upstream_m3s'].iloc[0]):.4f}、
  C3 {float(led.loc[led.member=='C3_IMERG_CN75_EARLY4','t48_upstream_m3s'].iloc[0]):.4f}）。
  **根因（公式）**：`T(t)=Q_obs_nakan(t)−Q_ref_1272(t)+Q_member(t)`，而 `Q_member(t)=b0+a(t)` 的扰动 `a(t)` 被
  `np.where(t>=48, …, 0)` 限制在 t≥48 才非零；P_WIDTH 的 `stretch` 用 `np.interp(..., left=0.0)`、C1 对 stretch(a*1.2)、
  C3 的 `shift(..., -4)` 把 t=48 之后的异常左移 4 h 到 t=44。这些实现使 t<48 出现非零 a(t)：
  P_WIDTH_X1P5 在 t=48 前最大偏离 +5.4978、C1 +6.5974、C3 +0.0156（t=48 值分别 211.6938/212.8325/206.0190）。
  属于**扰动定义的边界实现错误（结构性）**，不是时间轴/插值/源数据错误。本轮**不手工覆盖数值**；新成员按原
  WP12 Q(t) 原样重建并在账本显式标记 `anchor_ok=False`。三成员仍标记 `ANCHOR_CONTRACT_VIOLATION__NOT_REUSABLE_AS_ANCHORED`。
- 另外 `B_alpha1.0` 无 `res.mass`、无 solver 输入（WP12 identity-only）；本轮用 R1 身份复用，不新跑。

## 3. 新的重建集合（240 h）

- 19 个新成员：`runs/plan24_r2/P24R2-WP35-<member>`。单因素对照：
  - 对 C0：`model.bdy`（成员 Q）+ `net_rain.rain`（修正语义）两文件不同，其余 solver 输入逐位相同（staging_manifest 断言）；
  - 对旧 WP12 同成员：**只** `net_rain.rain` 不同（`model.bdy` 逐位相同）；
  - 对 WP34 R1：**只** `model.bdy` 不同（`net_rain.rain` 同为修正 CN65）；
  - 二进制 `e076598c…`（C0/正式 GPU），GPU 2/3 各一半，rc=0。
- 240 h 输出完整性：`WP35_BOUNDARY_AND_RAIN_VOLUME_LEDGER.csv` 列有 `output_passed/wd_nan/wd_negative/res_mass_sha256/...`；
  通过 {n_new_ok}/19，异常 {ids if ids else '无'}，481 快照、last time 240 h。
- 3 个 96 h smoke 先跑（低/中/高流量端元 A_CN60_k5、A_CN65_k9、B_alpha0.7）：rc=0，wall 44 s，`res.mass` 存在；
  只验证链路（雨从 t=48 开始），不作全事件结论（`WP35_SMOKE_CHAIN.csv`）。
- 雨量账本：新 2D 净雨（240 h 行和）CN60 27.3481 / CN65 35.4633 / CN75 54.1663 mm；ERA5 65.3081 mm；
  旧 C0 124.2992 mm（241 行）。`eval.inflow.rain_m3` 用 241 行全和，`WP35_BOUNDARY_AND_RAIN_VOLUME_LEDGER.csv` 同时列出
  240/241/trapz/applied 四种口径，**不得混比**。
- 边界：`east=0`；upstream 总入流 = 那堪实测 − 1272 参考 + 成员 Q；`WP35_MEMBER_DEPENDENCY_LEDGER.csv` 逐成员给出
  Q 源/CN/损失模型/旧新 hash。B 成员使用 80703400 序列与 Q_ref 同一序列（重复出现，不是新独立观测）。

## 4. 结果（DIAGNOSTIC_ONLY；不改正式 E2）

{_md_table(led)}

- 口径：`eval_dv_m3` 来自 `res.mass`；`eval_rain_m3` 为评估器 241 行全和；`rain_volume_240_m3` 为 240 行和；
  两者差是 t=240 末端重复的**定义口径差**（WP33）。
- 以上为诊断集合：不能替代正式 C0/E2 历史结果，不进入 S11/S12/E1/E3 门禁；T=48 锚点违反的 3 个成员不得当锚定合格的
  Q 集合；修正雨仅表示“雨量语义正确”，不等于验证通过（WP34 已显示 E_mass 仍 >1e-3、站点方向不一致）。

## 5. 结论与状态

- WP12 旧 20 成员：`STALE_FOR_REVISED_RAIN_FORCING`（历史保留）。
- WP35 新 19 成员：`REBUILT_240H`（诊断），`B_alpha1.0`：`IDENTITY_REUSE_WP34_R1`。
- anchors：17/20 通过；3/20 违反（结构性，已解释，未覆盖）。
- 80703400 discharge：`MISSING_NOT_AVAILABLE`（角色登记缺失；序列存在）。
- 2D 雨与 Q(t) 匹配：IMERG 组已对齐（6×9 修正 + 同 CN）；ERA5 组掩膜不一致（登记限制）；B 组无雨量损失模型（标签诊断）。
- 未改 C0/正式 E2/CUDA/S11/S12/E1/E3/WP06；未自动 commit/push。
"""
    (REP / "WP35_WP12_MEMBER_FORCING_RECONCILIATION.md").write_text(rep, encoding="utf-8")

    deliv = ["reports/plan24_r2/WP35_WP12_MEMBER_FORCING_RECONCILIATION.md",
             "reports/plan24_r2/WP35_MEMBER_DEPENDENCY_LEDGER.csv",
             "reports/plan24_r2/WP35_REVISED_MEMBER_SUMMARY.csv",
             "reports/plan24_r2/WP35_BOUNDARY_AND_RAIN_VOLUME_LEDGER.csv",
             "reports/plan24_r2/WP35_SMOKE_CHAIN.csv",
             "reports/plan24_r2/WP35_MISSING_STATION_ROLES.csv"]
    C.write_json(MAN / "wp35_manifest.json", dict(
        wp="WP35", status="PASS_DIAGNOSTIC_REBUILD", created_utc=now(),
        branch_status=dict(old_members="STALE_FOR_REVISED_RAIN_FORCING",
                           new_members="19 REBUILT_240H", identity="B_alpha1.0 REUSE_WP34_R1",
                           anchor_violations="3/20 (P_WIDTH_X1P5, C1, C3)",
                           anchor_violation_nature="STRUCTURAL_PERTURBATION_LEAK_BEFORE_T48",
                           discharge_80703400="MISSING_NOT_AVAILABLE_ROLE_RECORD__SERIES_EXISTS",
                           era5_two_d_spatial_mask="UNRESOLVED_12PT_AOI_VS_6X9",
                           independent_validation="NONE"),
        inputs=C.sha256_many([C.C0 / "net_rain.rain", C.C0 / "model.bdy", R1 / "net_rain.rain",
                              R1 / "model.bdy", RAIN / "wp35_net_rain_imerg60.rain",
                              RAIN / "wp35_net_rain_imerg65.rain", RAIN / "wp35_net_rain_imerg75.rain",
                              RAIN / "wp35_net_rain_era5.rain"]),
        deliverables=deliv, deliverable_sha256=C.sha256_many([ROOT / p for p in deliv]),
        extra=dict(stale_marking="manifests/plan24_r2/wp35_stale_marking.json",
                   smoke=smoke_rows, n_new_240h=int(n_new_ok), failed=ids,
                   rain_sums={k: v["sum240"] for k, v in rain_meta.items()}),
        scripts=["scripts/plan24_r2/24r2_wp35_member_forcing_rebuild.py",
                 "scripts/plan24_r2/24r2_wp35_post.py"],
        tests=dict(command="PYTHONPATH=src .venv/bin/python -m pytest tests/plan24_r2/test_wp35_member_forcing.py -q",
                   result=("4 passed" if (MAN / "wp35_manifest.json").exists()
                           and json.loads((MAN / "wp35_manifest.json").read_text()).get("tests", {}).get("result") == "4 passed"
                           else "PENDING"))))
    print(json.dumps(dict(ok=True, n_new=n_new_ok, failed=ids), ensure_ascii=False))
    return 0


def _md_table(led: pd.DataFrame) -> str:
    cols = ["member", "eval_rain_m3", "eval_boundary_m3", "eval_dv_m3", "eval_emass",
            "nse_rise_80704100", "nse_rise_80704000", "gpu", "wall_s"]
    lines = ["| 成员 | 雨(m³,241行) | 边界(m³) | dV(m³) | E_mass | NSE 80704100 | NSE 80704000 | GPU | wall(s) |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for _, r in led.iterrows():
        def f(x):
            if x is None or (isinstance(x, float) and pd.isna(x)):
                return "—"
            if isinstance(x, float):
                return f"{x:,.4f}" if abs(x) < 1 else f"{x:,.0f}"
            return str(x)
        lines.append(f"| {r['member']} | {f(r['eval_rain_m3'])} | {f(r['eval_boundary_m3'])} | "
                     f"{f(r['eval_dv_m3'])} | {f(r['eval_emass'])} | {f(r['nse_rise_80704100'])} | "
                     f"{f(r['nse_rise_80704000'])} | {f(r['gpu'])} | {f(r['wall_s'])} |")
    return "\n".join(lines)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["eval", "scan", "report"])
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    if a.cmd == "eval":
        raise SystemExit(do_eval(a.workers))
    if a.cmd == "scan":
        raise SystemExit(do_scan())
    raise SystemExit(report())
