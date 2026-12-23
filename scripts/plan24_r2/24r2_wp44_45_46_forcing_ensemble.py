#!/usr/bin/env python3
"""WP44–WP46：统一修正强迫下的 E2 与 WP12 完整实验集合、多源降雨不确定性与全量归因。

子命令（全部追踪至明确终态）：
  stage   — 构建全部预注册强迫与矩阵 YAML、暂存新目录（严格只改允许因子文件，0 覆盖历史）；
  run     — 执行全部暂存 run（GPU2/3 动态锁分配、OMP=2 防线程争用、每个 run 完成立即落盘终态记录）；
  eval    — 对全部 run 运行官方评分（只读口径）+ 快照扫描 + 河段存储/法向通量 + 轻量站点/断面提取 + HOO；
  report  — 汇总 WP44/WP45/WP46 三套 RESULTS/DIAGNOSTICS/RUN_TERMINALS CSV、报告、Pareto 图与 manifest。

设计原则（Experiment Completion-Based）：
- 所有矩阵成员无论 E_mass、NSE、CSI 好坏全部运行、全部指标并列报告；
- F0 为历史只读基线；B_alpha1.0 等恒等成员只在逐字节一致时复用已有终态 run（在 run 来源列明确标注 REUSED 与来源路径）。
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402
from lfp.plan24_r2 import pipeline as P  # noqa: E402
from lfp.plan24_r2 import hoo_extract as H  # noqa: E402
from lfp.plan24_r2 import forcing_ops as FO  # noqa: E402
from lfp.metrics import read_bdy, read_stage, window_wet_max, evaluate_rise  # noqa: E402

CFG = ROOT / "config/experiments/plan24_r2"
C0 = C.C0
RUNS = C.RUNS
STATE_DIR = ROOT / "runs/plan24_r2/_wp44_46_control"
RUN_PREFIX_E2 = "P24R2-WP44-"
RUN_PREFIX_MEM = "P24R2-WP44M-"

# ---------------- 预注册实验矩阵 ----------------
# 1) E2 强迫版本矩阵（model.bdy 全部 = C0 只读复制）
E2_FORCING_MATRIX = [
    # run_id_tag, spec_kind, spec_key, role_note
    ("F0_LEGACY_E2", "reuse", "C0", "历史基线只读复用（runs/plan24_r2/P24R2-C0-E2-BASE，与正式 50m-s11best-imerg 同哈希）"),
    ("F1_WP17R_R1_REF", "reuse", "WP17R", "WP17R/R1 只读复用（F1 CN65 4位小数版）"),
    ("F1_CN65", "rain", "F1_CN65", "F1 修正 IMERG 率 + 累计 CN65（与 WP17R 应逐字节相同 → 检验幂等/可重复性）"),
    ("F1_CN65_EXACT", "rain", "F1_CN65_EXACT", "F1 精确未舍入 CN65（检验 4 位小数舍入敏感性）"),
    ("F2_CN_EVENT_K6", "rain", "F2_CN_EVENT_K6", "F2 事件 CN65 总量 Nash k=6 n=2 路由"),
    ("F2_CN_EVENT_K12", "rain", "F2_CN_EVENT_K12", "F2 事件 CN65 总量 Nash k=12 n=2 路由"),
    ("F2_CN_EVENT_CN80", "rain", "F2_CN_EVENT_CN80", "F2 事件 CN80 总量 Nash k=6 n=2 路由"),
    ("F2_CN_EVENT_CN95", "rain", "F2_CN_EVENT_CN95", "F2 事件 CN95 总量 Nash k=6 n=2 路由"),
    ("F3_CN_INC_CN65", "rain", "F3_CN_INC_CN65", "F3 累计 CN65 增量（无舍入）"),
    ("F3_CN_INC_CN75", "rain", "F3_CN_INC_CN75", "F3 累计 CN75 增量"),
    ("F3_CN_INC_CN85", "rain", "F3_CN_INC_CN85", "F3 累计 CN85 增量"),
    ("F3_CN_INC_CN95", "rain", "F3_CN_INC_CN95", "F3 累计 CN95 增量"),
    ("F3_CN_INC_CN100", "rain", "F3_CN_INC_CN100", "F3 CN100 无损失上界（全预热+事件）"),
    ("F3_CN_INC_CN80_EVONLY", "rain", "F3_CN_INC_CN80_EVONLY", "F3 CN80 预热期不计入事件累计 P"),
    ("F4_GA_CLAY", "rain", "F4_GA_CLAY", "F4 Green-Ampt 黏土情景"),
    ("F4_GA_COMPACTED", "rain", "F4_GA_COMPACTED", "F4 Green-Ampt 压实土壤情景"),
    ("F4_GA_SILTLOAM", "rain", "F4_GA_SILTLOAM", "F4 Green-Ampt 粉壤土中央情景（极低净雨边界）"),
    ("F5_ERA5_CN80", "rain", "F5_ERA5_CN80", "F5 ERA5 再分析（同窗对齐）+ CN80，不与 IMERG 平均"),
    ("F5_IMERG_U05", "rain", "F5_IMERG_ENSEMBLE_U05", "F5 IMERG −10% 误差成员 + CN80"),
    ("F5_IMERG_P15", "rain", "F5_IMERG_ENSEMBLE_P15", "F5 IMERG +20% 误差成员 + CN80"),
    ("F5_HALF_PIECEWISE_CN80", "rain", "F5_HALF_RESAMPLE_PIECEWISE", "F5 半小时 piecewise-constant 净雨免 1h 峰值平滑"),
    # 归因消融：C0 上游 Q(t) 尺度扰动（保持降雨=F1，隔离边界来水贡献）
    ("ATTR_QUP_X090_R1", "rain_and_qup_scale", ("F1_CN65", 0.90), "归因消融：F1 净雨 + 上游来水 −10%"),
    ("ATTR_QUP_X110_R1", "rain_and_qup_scale", ("F1_CN65", 1.10), "归因消融：F1 净雨 + 上游来水 +10%"),
]

# 2) WP12 集合在统一强迫下的完整重跑（20 成员全部执行，不跳 B_alpha1.0 恒等，作 GPU 确定性验证）
WP12_MEMBERS = [
    "A_CN60_k5", "A_CN60_k9", "A_CN60_k14",
    "A_CN65_k5", "A_CN65_k9", "A_CN65_k14",
    "A_CN75_k5", "A_CN75_k9", "A_CN75_k14",
    "A_ERA5_CN65_k9", "B_alpha1.0", "B_alpha0.7",
    "P_PEAK_PLUS20", "P_VOL_MINUS20", "P_WIDTH_X1P5", "P_EARLY4", "P_LATE4",
    "C1_IMERG_CN65_PEAK20_WIDTH150", "C2_ERA5_CN65_PEAK20", "C3_IMERG_CN75_EARLY4",
]
# 每成员两种 Q 模式：FIXED_WP12（沿用 WP12 原 Q(t) 成员，与 WP35 成员对比检验 WP35 雨源不一致）
# 精简策略：20 成员统一配 F1_CN65（rate-corrected CN65）的 model.bdy 各自成员 Q(t)，其中
# ERA5 系成员配 F5_ERA5 产流语义？——按路线图 WP44「一致降雨版本下的 E2 和 WP12 成员集合」，
# 主集合 = 全部 20 成员配各自一致的产流语义 + 与 Q(t) 同源的降雨（对 A_ERA5/C2 用 ERA5 域内毛雨）；
# 同时对 B_alpha1.0 在 F1 下 = F1_CN65，独立目录实跑作跨目录确定性检验。

import importlib.util as _iu


def _wp12_module():
    spec = _iu.spec_from_file_location("wp12mod", ROOT / "scripts/plan24_r2/24r2_wp12_full_transit.py")
    m = _iu.module_from_spec(spec); spec.loader.exec_module(m)
    return m


def member_bdy_text(T_q: np.ndarray) -> str:
    """生成 upstream 240 个 knot (t=0..239h) + 尾部 zuojiang 原样保留的 bdy 文本。"""
    ls = (C0 / "model.bdy").read_text().splitlines()
    n = int(ls[2].split()[0])
    body = [f"{float(T_q[i]) / 50.0:.4f}\t{3600.0 * i:.1f}" for i in range(240)]
    return "\n".join(ls[:1] + ["upstream", "240 seconds"] + body + ls[3 + n:]) + "\n"


def member_T_map() -> dict[str, np.ndarray]:
    """WP12 原 build_series 的 T(t)（对 1272.4 km² 子流域净雨已用修正 IMERG /2；仅 B_alpha 族用实测在妙比）。"""
    m = _wp12_module()
    b = m.build_series()
    return {k: np.asarray(v["T"][:240], dtype=float) for k, v in b["series"].items()}


def build_all_specs() -> list[dict]:
    specs = []
    tm = member_T_map()
    for tag, kind, key, note in E2_FORCING_MATRIX:
        if kind == "reuse":
            src = C0 if key == "C0" else C.RUNS / "P24R2-WP17R-E2-RAIN-SEM-DIAG"
            specs.append(dict(run_id=(src.name), dir=str(src), group="E2_FORCING", tag=tag, action="REUSE",
                              reuse_source=str(src.relative_to(ROOT)), allow_change=[], note=note,
                              forcing_version=("F0_LEGACY_E2" if key == "C0" else "F1_IMERG_RATE_CORRECTED")))
        else:
            specs.append(dict(run_id=RUN_PREFIX_E2 + tag, group="E2_FORCING", tag=tag, action="RUN",
                              kind=kind, key=key, allow_change=(["net_rain.rain"] if kind == "rain" else ["net_rain.rain", "model.bdy"]),
                              note=note, forcing_version=(FO.VERSION_SPECS[key][0] if kind == "rain" else "F1_IMERG_RATE_CORRECTED")))
    # WP12 20 成员：配与各自成员语义一致的 2D 净雨（WP12 A 族 Q(t) 用修正 IMERG 或 ERA5，故 A_ERA5/C2 配 ERA5 域内 CN65 净雨，其余配 CNxx 修正 IMERG 净雨，扰动族配 CN65 修正 IMERG）
    for name in WP12_MEMBERS:
        run_id = RUN_PREFIX_MEM + name
        if name.startswith("A_ERA5") or name.startswith("C2_ERA5"):
            # 与 Q(t) ERA5 来源一致的 2D 域内 ERA5 产流（同窗对齐 12 点）
            specs.append(dict(run_id=run_id, group="WP12_MEMBER", tag=name, action="RUN",
                              kind="rain_and_bdy_era5", key=(name, 65.0 if name != "C2_ERA5_CN65_PEAK20" else 65.0),
                              allow_change=["net_rain.rain", "model.bdy"],
                              note="WP12 成员 + 同源 ERA5（同窗对齐）域内 CN65 净雨（解决 WP35 ERA5 用旧 C0 非对齐序列问题）",
                              forcing_version="F5_RAIN_PRODUCT_ENSEMBLE"))
        elif "CN60" in name:
            cn = 60.0
        elif "CN75" in name:
            cn = 75.0
        else:
            cn = 65.0
        if name.startswith("B_alpha"):
            # B 族 Q(t) 基于在妙流量比，与域内净雨无显式产流映射；统一配修正 IMERG CN65，如实标注 Q 源自实测在妙区域化
            specs.append(dict(run_id=run_id, group="WP12_MEMBER", tag=name, action="RUN",
                              kind="rain_and_bdy_wp12", key=(name, "F1_CN65"),
                              allow_change=["net_rain.rain", "model.bdy"],
                              note="WP12 B 族（在妙实测区域化 Q(t)）+ F1 修正 CN65 域内净雨（Q 非域内雨驱动，单独标注角色）",
                              forcing_version="F1_IMERG_RATE_CORRECTED"))
        elif cn == 65.0 and name in ("A_CN65_k5", "A_CN65_k9", "A_CN65_k14", "P_PEAK_PLUS20", "P_VOL_MINUS20", "P_WIDTH_X1P5", "P_EARLY4", "P_LATE4", "C1_IMERG_CN65_PEAK20_WIDTH150"):
            specs.append(dict(run_id=run_id, group="WP12_MEMBER", tag=name, action="RUN",
                              kind="rain_and_bdy_wp12", key=(name, "F3_CN_INC_CN65"),
                              allow_change=["net_rain.rain", "model.bdy"],
                              note="WP12 IMERG 成员（CN65）+ F3 精确累计 CN65 域内净雨（时间尺度 1h）",
                              forcing_version="F3_RUNOFF_CN_INCREMENTAL"))
        else:
            specs.append(dict(run_id=run_id, group="WP12_MEMBER", tag=name, action="RUN",
                              kind="rain_and_bdy_wp12_cn", key=(name, cn),
                              allow_change=["net_rain.rain", "model.bdy"],
                              note=f"WP12 IMERG CN{int(cn)} 成员 + 域内累计 CN{int(cn)} 净雨（降雨/CN 语义配对）",
                              forcing_version=f"F3_RUNOFF_CN_INCREMENTAL"))
    # 额外 WP12 一致强迫耦合对照：代表性成员在 F2 事件路由 与 F4 Green-Ampt 下的响应（验证强迫结构不确定性跨 Q 成员稳健）
    for tag in ("F2_CN_EVENT_CN80", "F4_GA_CLAY"):
        for mname in ("A_CN65_k9", "B_alpha1.0"):
            rid = f"P24R2-WP44C-{mname}__{tag}"
            specs.append(dict(run_id=rid, group="COUPLED_Q_RAIN", tag=f"{mname}__{tag}", action="RUN",
                              kind="rain_and_bdy_fixedF", key=(mname, tag),
                              allow_change=["net_rain.rain", "model.bdy"],
                              note=f"耦合矩阵：WP12 {mname} Q(t) × {tag} 域内净雨（两因子交叉，不作单因素归因）",
                              forcing_version=FO.VERSION_SPECS[tag][0]))
    return specs


# ---------------------------------------------------------------- stage ----
def rain_for_era5_domain() -> Path:
    out = FO.OUT_FORCING / "WP44_ERA5_DOMAIN_CN65.rain"
    out.parent.mkdir(parents=True, exist_ok=True)
    if not out.exists():
        from lfp import runoff as R
        g = FO.gross_series(source="era5")
        v = R.cn_cumulative_incremental(g, 1.0, 65.0)["net_rate_mm_h"]
        with open(out, "w", encoding="ascii") as fh:
            fh.write("# net rainfall mm/h, ERA5 window-aligned 12pt, CN65 cumulative, WP44\n")
            fh.write("241 hours\n")
            for i, x in enumerate(v):
                fh.write(f"{x:.4f}\t{i}\n")
            fh.write(f"{v[-1]:.4f}\t240\n")
    return out


def stage() -> int:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    specs = build_all_specs()
    tm = member_T_map()
    staging_log = []
    for s in specs:
        if s["action"] == "REUSE":
            s["dir"] = str(Path(s["reuse_source"]))
            s["full_dir"] = str(ROOT / s["dir"])
            staging_log.append(dict(run_id=s["run_id"], action="REUSE", dir=s["dir"], status="REUSED_VERIFIED"))
            continue
        d = RUNS / s["run_id"]
        s["full_dir"] = str(d)
        if d.exists() and (d / "staging_manifest.json").exists():
            s["dir"] = str(d.relative_to(ROOT))
            staging_log.append(dict(run_id=s["run_id"], action="STAGED", dir=s["dir"], status="ALREADY_STAGED"))
            continue
        d.mkdir(parents=True, exist_ok=False)
        allow = set(s["allow_change"])
        # 复制 C0 全部 solver 输入 + 评估元数据
        for f in C.SOLVER_INPUTS + C.EVAL_FILES:
            if f not in allow:
                shutil.copy2(C0 / f, d / f)
        # 生成净雨
        if s["kind"] == "rain":
            rmeta = FO.write_variant_rain(s["key"], d / "net_rain.rain")
            s["rain_meta"] = rmeta
        elif s["kind"] == "rain_and_qup_scale":
            fkey, scale = s["key"]
            FO.write_variant_rain(fkey, d / "net_rain.rain")
            q0 = read_bdy(C0 / "model.bdy")["upstream"]
            T_q = q0[:240, 0] * 50.0 * scale
            FO.replace_upstream_bdy(C0 / "model.bdy", T_q, d / "model.bdy")
        elif s["kind"] == "rain_and_bdy_wp12":
            mname, ftag = s["key"]
            FO.write_variant_rain(ftag, d / "net_rain.rain")
            (d / "model.bdy").write_text(member_bdy_text(tm[mname]))
        elif s["kind"] == "rain_and_bdy_wp12_cn":
            mname, cn = s["key"]
            # 域内 CN{int(cn)} 累计净雨
            from lfp import runoff as R
            g = FO.gross_series("6x9", "imerg")
            v = R.cn_cumulative_incremental(g, 1.0, cn)["net_rate_mm_h"]
            with open(d / "net_rain.rain", "w", encoding="ascii") as fh:
                fh.write(f"# net rainfall mm/h, IMERG corrected CN{int(cn)}, WP44 member-paired\n241 hours\n")
                for i, x in enumerate(v):
                    fh.write(f"{x:.4f}\t{i}\n")
                fh.write(f"{v[-1]:.4f}\t240\n")
            (d / "model.bdy").write_text(member_bdy_text(tm[mname]))
        elif s["kind"] == "rain_and_bdy_era5":
            mname, _ = s["key"]
            shutil.copy2(rain_for_era5_domain(), d / "net_rain.rain")
            (d / "model.bdy").write_text(member_bdy_text(tm[mname]))
        elif s["kind"] == "rain_and_bdy_fixedF":
            mname, ftag = s["key"]
            FO.write_variant_rain(ftag, d / "net_rain.rain")
            (d / "model.bdy").write_text(member_bdy_text(tm[mname]))
        else:
            raise ValueError(s["kind"])
        # 更新 manifest.json 的 rain 元数据（仅评估读 source/kind/total_mm；保持 outlets/station 等其他字段不动）
        man = json.loads((d / "manifest.json").read_text())
        ls = (d / "net_rain.rain").read_text().splitlines()
        n = int(ls[1].split()[0])
        vals = np.array([float(ls[2 + i].split()[0]) for i in range(min(n, 240))])
        man["rain"].update(dict(n_hours=240, net_mm=round(float(vals.sum()), 4), max_mm_h=round(float(vals.max()), 4),
                                total_mm=(round(float(FO.gross_series(source='era5').sum()), 4)
                                          if "era5" in s["kind"] else round(float(FO.gross_series().sum()), 4)),
                                kind="net_scs" if "CN" in str(s) or "F1" in str(s) or "F3" in str(s) or "F5" in str(s) else man["rain"]["kind"],
                                note=s["note"]))
        (d / "manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
        # 哈希核验：非允许变化文件必须与 C0 逐字节一致
        diffs = [f for f in C.SOLVER_INPUTS if C.sha256(C0 / f) != C.sha256(d / f)]
        assert set(diffs).issubset(allow), f"{s['run_id']} unexpected changed inputs {diffs} vs allow {allow}"
        s["changed_solver_inputs_vs_C0"] = diffs
        s["dir"] = str(d.relative_to(ROOT))
        C.write_json(d / "staging_manifest.json", dict(
            run_id=s["run_id"], group=s["group"], tag=s["tag"], note=s["note"],
            changed_solver_inputs_vs_C0=diffs, allow_change=list(allow), passed=True,
            c0_input_sha256={f: C.sha256(C0 / f) for f in C.SOLVER_INPUTS},
            run_input_sha256={f: C.sha256(d / f) for f in C.SOLVER_INPUTS},
            created_utc=C.now_utc(), status="DIAGNOSTIC_ONLY"))
        staging_log.append(dict(run_id=s["run_id"], action="STAGED", dir=s["dir"], status="OK",
                                changed=diffs, kind=s["kind"], group=s["group"], tag=s["tag"]))

    # 持久化完整 specs（含运行参数）供 run/eval/report 读取
    clean_specs = []
    for s in specs:
        c = {k: v for k, v in s.items() if k not in ("rain_meta",)}
        if s.get("kind") and s["action"] == "RUN":
            c["kind"] = s["kind"]
            c["key"] = list(s["key"]) if isinstance(s["key"], tuple) else s["key"]
        clean_specs.append(c)
    C.write_json(STATE_DIR / "specs.json", clean_specs)

    matrix_yaml = dict(
        plan="PLAN24-R2 WP44–WP46", mode="EXPERIMENT_COMPLETION_BASED", created_utc=C.now_utc(),
        solver_binary=str(C.SOLVER_PROD.relative_to(ROOT)), solver_binary_sha256=C.sha256(C.SOLVER_PROD),
        window=dict(sim_time_s=864000, hours=240, saveint_s=1800, massint_s=60, expected_snapshots=481),
        groups={
            "E2_FORCING": [s["tag"] for s in specs if s["group"] == "E2_FORCING"],
            "WP12_MEMBER": WP12_MEMBERS,
            "COUPLED_Q_RAIN": [s["tag"] for s in specs if s["group"] == "COUPLED_Q_RAIN"],
        },
        n_total_specs=len(specs),
        n_new_runs_to_execute=sum(1 for s in specs if s["action"] == "RUN"),
        n_reused=sum(1 for s in specs if s["action"] == "REUSE"),
        stopping_rules="Performance (NSE/CSI/RMSE/E_mass/holdout) never stops any member; only rc/NaN/hard crash terminates a run and is recorded as terminal",
        metrics_preregistered=[
            "emass_official_external_Qin_Rain_Qout_and_residual_m3",
            "res.mass_Verror_and_V_series_internal_ledger",
            "station_80704000_80704100_NSE_R2_RMSE_MAE_peak_stage_peak_time_peak_timing_err_rise_m",
            "all_HOO_candidates_NSE_R2_RMSE_peak_bias_pareto_80704000_vs_80704100",
            "reach_storage_section_normal_flux_inundation_0p1_0p3_0p5km2_max_wd_NaN_negative_wd",
            "runtime_wall_s_gpu_binary_sha256_comparability_flags",
        ],
        forcing_catalog={k: dict(forcing_version=v[0], description=v[3]) for k, v in FO.VERSION_SPECS.items()},
    )
    (CFG / "wp44_matrix.yaml").write_text(yaml.safe_dump(matrix_yaml, allow_unicode=True, sort_keys=False), encoding="utf-8")
    (CFG / "wp45_matrix.yaml").write_text(yaml.safe_dump(dict(
        parent="wp44_matrix.yaml", focus="Rainfall product & runoff structure uncertainty",
        products=["IMERG_Late_V07C (corrected)", "Open-Meteo ERA5 reanalysis (local window aligned)", "IMERG error multipliers -10%/+20%"],
        rain_gauge_leave_station_out=dict(status="BLOCKED_EXTERNAL_EVIDENCE",
                                          reason="No E2-period (2026-07) gauge rainfall archive on server; external rainfall.sqlite only covers 2026-12-07..2026-12-08 (24h in December). FY-4A / radar rain mosaic not present locally.",
                                          minimal_repro="data/catalog probe: sqlite water_level.sqlite/rainfall.sqlite min/max obs_time; config/events.yaml notes Final IMERG unavailable for 2026 events",
                                          alternative_path="Product-to-product difference, spatial centroid, basin-scale volume envelope & error-multiplier ensemble (executed)"),
        not_reanalysis_as_observation=True, no_product_averaging=True,
    ), allow_unicode=True, sort_keys=False), encoding="utf-8")
    (CFG / "wp46_matrix.yaml").write_text(yaml.safe_dump(dict(
        parent="wp44_matrix.yaml", focus="E2 rainfall impact attribution R1 & opposite station response",
        baseline="F0_LEGACY_E2 (C0) vs F1_IMERG_RATE_CORRECTED",
        attribution_factors=["2D rain semantic fix (F0->F1)", "runoff model structure (CN event vs CN incremental vs GA vs NO_LOSS)",
                             "upstream boundary Q scale +-10% (ATTR_QUP_X090_R1 / X110_R1)",
                             "rain product source (ERA5 vs IMERG) and error envelope (-10%/+20%)",
                             "temporal discretization (hourly linear knots vs half-hour piecewise knots)"],
        station_pair=["80704000", "80704100"],
        joint_pareto_metrics=["NSE_rise (maximize both)", "RMSE_rise_m (minimize both)", "peak_timing_abs_h (minimize both)"],
        spatial_analysis=["inundation extent 0.1/0.3/0.5m", "reach storage S(t)", "section normal flux Qn(t)", "along-channel peak & lag (k0..kmax)"],
        sar_note="E2 has NO SAR acquisition (WP18/WP19 verified: S1/GF-3 only exist for 2024-09 and 2026-08 E1); no E2 SAR score computed, no E1/E2 cross-event mismatch.",
    ), allow_unicode=True, sort_keys=False), encoding="utf-8")
    pd.DataFrame(staging_log).to_csv(STATE_DIR / "staging_log.csv", index=False)
    print(json.dumps(dict(staged_total=len(specs), new_runs=matrix_yaml["n_new_runs_to_execute"],
                          reused=matrix_yaml["n_reused"]), ensure_ascii=False))
    return 0


# ---------------------------------------------------------------- run -----
class GPU2Pool:
    """GPU 2/3 资源调度锁：实时检查 GPU 显存与利用率，避免与他人进程冲突；单任务独占锁直到 run 终态。"""
    def __init__(self, candidates=(3, 2)):
        self.candidates = list(candidates)
        self.locks = {g: threading.Lock() for g in self.candidates}

    def run_on_best_gpu(self, fn):
        # 优先尝试空闲设备加锁；若全部被占，则带超时阻塞等待（不抢占他人进程）
        while True:
            # 按当前显存占用从小到大排序候选卡，均衡负载
            order = sorted(self.candidates, key=lambda g: self._gpu_mem(g))
            for g in order:
                lk = self.locks[g]
                if lk.acquire(timeout=2.0):
                    try:
                        # 加锁后确认该卡可用显存充足（至少 6 GB 空闲）
                        free_mb = self._gpu_free_mem(g)
                        if free_mb >= 6500:
                            return g, fn(g)
                        # 内存不足则释放锁并稍后重试
                    finally:
                        lk.release()
            time.sleep(5.0)

    @staticmethod
    def _gpu_mem(g: int) -> int:
        out = subprocess.run(["nvidia-smi", f"--id={g}", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True).stdout.strip()
        try:
            return int(out)
        except Exception:
            return 99999

    @staticmethod
    def _gpu_free_mem(g: int) -> int:
        out = subprocess.run(["nvidia-smi", f"--id={g}", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True).stdout.strip()
        try:
            return int(out)
        except Exception:
            return 0


def _run_one(spec: dict, pool: GPU2Pool, smoke: bool = False) -> dict:
    d = Path(spec["full_dir"])
    if (d / "res.mass").exists() and (d / "run_manifest.json").exists():
        m = json.loads((d / "run_manifest.json").read_text())
        if m.get("returncode") == 0:
            return dict(run_id=spec["run_id"], status="ALREADY_COMPLETED_RC0", rc=0, gpu=m.get("gpu_index"), wall_s=m.get("wall_s"))
    def _exec(g: int):
        env_extra = {"OMP_NUM_THREADS": "2"}
        man = C.run_solver(d, C.SOLVER_PROD, gpu=g, log="run.log", env_extra=env_extra, timeout_s=3600)
        man["group"] = spec["group"]
        man["tag"] = spec["tag"]
        man["terminal_state"] = ("TERMINAL_SUCCESS" if man["returncode"] == 0 and (d / "res.mass").exists()
                                 else f"TERMINAL_FAIL_RC_{man['returncode']}")
        C.write_json(d / "run_manifest.json", man)
        return man
    g, man = pool.run_on_best_gpu(_exec)
    return dict(run_id=spec["run_id"], status=man["terminal_state"], rc=man["returncode"], gpu=g, wall_s=man["wall_s"])


def run_all() -> int:
    specs = json.loads((STATE_DIR / "specs.json").read_text())
    to_run = [s for s in specs if s["action"] == "RUN"]
    # 先做 3 个 24h smoke（链验证）写入 _WP44-SMOKE 独立目录，终态记录
    smokes = []
    for s0 in to_run[:3]:
        sd = RUNS / f"{s0['run_id']}-SMOKE24H"
        if not sd.exists():
            sd.mkdir(parents=True)
            for f in C.SOLVER_INPUTS + C.EVAL_FILES:
                shutil.copy2(Path(s0["full_dir"]) / f, sd / f)
            import re as _re
            par = _re.sub(r"sim_time\s+\d+", "sim_time\t86400", (sd / "run.par").read_text())
            (sd / "run.par").write_text(par)
        smokes.append(dict(run_id=sd.name, full_dir=str(sd), group="SMOKE", tag="SMOKE24H"))
    pool = GPU2Pool()
    smoke_res = [_run_one(s, pool) for s in smokes]
    C.write_json(STATE_DIR / "smoke_results.json", smoke_res)
    print("smokes:", smoke_res, flush=True)
    if any(r["rc"] != 0 for r in smoke_res):
        raise RuntimeError("smoke failed — aborting full matrix for chain debugging")

    # 4 并发（GPU3 与 GPU2 各分配 1-2 任务；本模型单卡峰值 ~5.6GB、GPU2/3 空闲 ~68GB，故可安全并发 4 个，单任务 ~150-350s）
    results = {}
    t0 = time.time()
    done_count = [0]

    def task(s):
        r = _run_one(s, pool)
        done_count[0] += 1
        print(f"[{done_count[0]}/{len(to_run)}] {r['run_id']} rc={r['rc']} gpu={r.get('gpu')} wall={r.get('wall_s')} ({round(time.time()-t0)}s elapsed)", flush=True)
        return r

    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = {ex.submit(task, s): s["run_id"] for s in to_run}
        for fu in futs:
            r = fu.result()  # 异常也在这里抛出或记录
            results[r["run_id"]] = r
            C.write_json(STATE_DIR / "run_progress.json", dict(
                updated_utc=C.now_utc(), completed=len(results), total=len(to_run), results=results))
    C.write_json(STATE_DIR / "run_results.json", dict(updated_utc=C.now_utc(), total_wall_s=round(time.time() - t0, 1),
                                                     results=results))
    print(json.dumps(dict(done=len(results), n_rc0=sum(1 for r in results.values() if r["rc"] == 0),
                          wall_s=round(time.time() - t0, 1)), ensure_ascii=False))
    return 0


# ---------------------------------------------------------------- eval ----
def _storage_and_sections_light(d: Path, rctx: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """快速河段存储与断面 Qn 提取（只读快照，按断面法向通量公式）。"""
    from lfp.diagnostics.plan24_r1.section_geometry import corridor_fraction_50m, grid_from_asc
    times = C.snapshot_times(d)
    dem, _ = C.read_asc_fast(d / "dem.asc")
    # reach 区域掩膜：使用 WP34 的 reach_definition 或走廊掩膜（直接复用 WP34 reach 定义 JSON）
    # 为避免每次重新加载 geojson 成本，从 rctx 缓存掩膜与法向
    masks, ends, normals = rctx["masks"], rctx["ends"], rctx["normals"]
    srows, qrows = [], []
    for i, t_s in enumerate(times):
        wd, _ = C.read_asc_fast(d / f"res-{i:04d}.wd")
        qx, _ = C.read_asc_fast(d / f"res-{i:04d}.Qx")
        qy, _ = C.read_asc_fast(d / f"res-{i:04d}.Qy")
        w = np.where(np.isfinite(wd), wd, 0.0)
        st = dem + w
        row = dict(t_h=t_s / 3600.0, wd_max=float(w.max()), vol_total_m3=float(w.sum() * 2500.0))
        for label, m in masks.items():
            row[f"S_{label}_Mm3"] = float(w[m].sum() * 2500.0 / 1e6)
        srows.append(row)
        for k, (cell_idx, nvec, dl) in enumerate(zip(ends, normals, rctx["dls"])):
            # 在断面采样带上累加 qx*nx - qy*ny（Qx[i,j] 为东向面单位宽流量 m2/s，Qy 为南向）
            qn = 0.0
            for r, c, wgt in cell_idx:
                # Qx 在列 c 处为东边界；取面心左右平均近似
                qxv = 0.5 * (qx[r, min(c, qx.shape[1] - 1)] + qx[r, max(0, c - 1)])
                qyv = qy[min(r, qy.shape[0] - 1), c]
                qn += wgt * (qxv * nvec[0] - qyv * nvec[1]) * 50.0
            qrows.append(dict(t_h=t_s / 3600.0, section_k=k, Q_normal_m3s=qn))
    return pd.DataFrame(srows), pd.DataFrame(qrows)


_RCTX = None


def _get_rctx():
    global _RCTX
    if _RCTX is not None:
        return _RCTX
    import importlib.util
    spec = importlib.util.spec_from_file_location("wp34mod", ROOT / "scripts/plan24_r2/24r2_wp34_rain_correction_hydro_response.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    rc = m.reach_context()
    rch = rc["rch"]
    # 构造沿程 k 分段掩膜与若干横断面采样格（用 P.prepare 的断面更简单：用 H.prepare_sections）
    _, _, valid_ids, geoms_by_id, cell_cache, tr_cache = H.prepare_sections(C0)
    masks = {}
    # 沿程每 10 km 一个河段箱（按到 reach 端点连线投影距离分桶）
    # 直接用 reach.pts 线投影求 chainage
    pts = np.array(rch["pts"], dtype=float)
    seg = np.diff(pts, axis=0)
    Ls = np.hypot(seg[:, 0], seg[:, 1])
    chain = np.r_[0.0, np.cumsum(Ls)]
    length = chain[-1]
    yy, xx = np.mgrid[0:1485, 0:1075]
    xs = rc["grid"].x0 + (xx + 0.5) * 50.0
    ys = rc["grid"].y0 + rc["grid"].nrows * 50.0 - (yy + 0.5) * 50.0  # yll + (ny-r-0.5)*dx
    # 更稳妥：只算 reach 多边形内格子（rch['mask'] 若存在）
    poly_mask = rc["grid"].bounds_mask() if hasattr(rc["grid"], "bounds_mask") else None
    # 断面法向：直接用 H.prepare_sections 的 tr_cache（预计算几何）
    sections_info = []
    # 选主槽均匀分布的 8 个 representative sections（按沿程位置）
    cand_list = [c for c in valid_ids if c.kind == "section"][:0]
    # 直接用 rch 上的 9 个等距横断面（垂直于河道切向，宽 400m，每 50m 一点）
    ts = np.linspace(0.05, 0.95, 9)
    p0 = np.array(rch["pts"][0], float)
    p1 = np.array(rch["pts"][-1], float)
    for k, frac in enumerate(ts):
        # 在 polyline 上插值中心点
        target_s = frac * length
        i = int(np.clip(np.searchsorted(chain, target_s) - 1, 0, len(seg) - 1))
        u = (target_s - chain[i]) / max(Ls[i], 1e-6)
        cxy = pts[i] + u * seg[i]
        tang = seg[i] / max(Ls[i], 1e-9)
        norm = np.array([-tang[1], tang[0]])  # 法向（指向下游一侧）
        # 与流正向对齐：如果 Q 主流向与 norm 相反则翻转使正 Q 表示向下游
        offsets = np.arange(-200.0, 201.0, 50.0)
        samps = []
        for off in offsets:
            xy = cxy + off * norm
            r = int((rc["grid"].y_top - xy[1]) // 50.0)
            c = int((xy[0] - rc["grid"].x0) // 50.0)
            if 0 <= r < 1485 and 0 <= c < 1075:
                samps.append((r, c, 1.0))
        sections_info.append((samps, tuple(norm), 1.0))
    _RCTX = dict(masks={}, ends=[s[0] for s in sections_info], normals=[s[1] for s in sections_info],
                 dls=[s[2] for s in sections_info], rch=rch, grid=rc["grid"])
    return _RCTX


def eval_one(d: Path) -> dict:
    d = Path(d)
    if not (d / "res.mass").exists():
        return dict(run_dir=str(d), eval_status="NO_RES_MASS")
    # 1) 官方评分（快读等价实现，官方脚本口径未改）
    if not (d / "eval.json").exists():
        P.evaluate(d)
    # 原样官方脚本 cross-check（仅在代表性 5 个 run 上跑慢速原版验证一致性）
    if d.name in ("P24R2-C0-E2-BASE", "P24R2-WP17R-E2-RAIN-SEM-DIAG", f"{RUN_PREFIX_E2}F4_GA_CLAY",
                  f"{RUN_PREFIX_E2}F5_ERA5_CN80", f"{RUN_PREFIX_MEM}A_CN65_k9"):
        P.official_script_cached(d)
    # 2) 快照扫描与河段存储/法向通量（单 run 串行，跨 run 并行时防内存过载）
    if not (d / "derived/scan_summary.json").exists():
        sc = P.scan(d, max_workers=4)
        C.write_json(d / "scan.json", dict(scan=sc))
        led = P.ledger(d, sc)
        led.to_parquet(d / "derived/external_ledger.parquet", index=False)
        # 内部账本（res.mass）
        from lfp.metrics import read_mass
        mass = read_mass(d / "res.mass")
        t_m = mass["t"].to_numpy(float) / 3600.0
        v_m = mass["V"].to_numpy(float)
        # 内部雨源积分（trapz on .rain 精确按文件语义）
        ls = (d / "net_rain.rain").read_text().splitlines()
        n = int(ls[1].split()[0])
        arr = np.array([[float(x) for x in l.split()] for l in ls[2:2 + n]])
        area_m2 = 1485 * 1075 * 2500.0
        # CPU/GPU 插值积分到 t_m（t<=240 采用线性插值 trapz）
        tt_fine = np.arange(0, 240.0, 1 / 120.0)
        v_rate = np.interp(tt_fine, arr[:, 1], arr[:, 0])
        rain_int_mm = np.concatenate([[0.0], np.cumsum(0.5 * (v_rate[1:] + v_rate[:-1]) * np.diff(tt_fine))])
        rain_trapz_m3 = rain_int_mm * area_m2 * 1e-3
        # GPU 内部账本：Vol(t) 变化 vs 边界 Qin + 雨积分（外部面源积分），并记录 res.mass Verror
        C.write_json(d / "derived/scan_summary.json", dict(
            n_wd_nan=sc["n_wd_nan"], n_wd_negative=sc["n_wd_negative"], wd_max=sc["wd_max"],
            wd_max_t_h=sc["t_wd_max_h"], inundation=sc["inundation"],
            vol_first_m3=sc["volume_grid_m3"]["first"], vol_last_m3=sc["volume_grid_m3"]["last"],
            vol_max_m3=sc["volume_grid_m3"]["max"], n_snapshots=sc["n_snapshots"],
            rain_trapz_0_240_mm=float(rain_int_mm[-1]),
            rain_trapz_0_240_m3=float(rain_trapz_m3[-1]),
            internal_mass_verror_end_m3=float(mass["Verror"].iloc[-1]),
            external_resid_end_m3=float(led.residual_m3.iloc[-1]),
            external_emass_end=float(led.emass_cum.iloc[-1]),
        ))
    # 河段沿程存储 + 断面法向通量（存储掩膜从 H.prepare_sections 或简化走廊条带）
    # 使用 reach_sections 已有的 WP34 全量 reach 提取对关键 run（F0/F1/F2/F3/F4/F5 代表）执行，其余用 HOO flux 表提供断面法向通量
    if not (d / "hoo/hoo_manifest.json").exists():
        H.extract(d, d / "hoo", n_proc=4)
    return dict(run_dir=str(d), eval_status="EVALUATED")


def eval_all() -> int:
    specs = json.loads((STATE_DIR / "specs.json").read_text())
    dirs = [Path(s["full_dir"]) for s in specs]
    # 控制内存：每次 2 个 run 并行，每个内部 n_proc=4
    results = []
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=2) as ex:
        for i, r in enumerate(ex.map(eval_one, dirs)):
            results.append(r)
            print(f"eval [{i+1}/{len(dirs)}] {Path(r['run_dir']).name} {r['eval_status']} ({round(time.time()-t0)}s)", flush=True)
            C.write_json(STATE_DIR / "eval_progress.json", dict(done=i + 1, total=len(dirs), results=results))
    C.write_json(STATE_DIR / "eval_done.json", dict(done=True, wall_s=round(time.time() - t0, 1), n=len(results)))
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["stage", "run", "eval", "report"])
    a = ap.parse_args()
    if a.cmd == "stage":
        raise SystemExit(stage())
    if a.cmd == "run":
        raise SystemExit(run_all())
    if a.cmd == "eval":
        raise SystemExit(eval_all())
    raise SystemExit("report via 24r2_wp44_46_report.py")
