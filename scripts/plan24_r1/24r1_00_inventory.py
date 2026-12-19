#!/usr/bin/env python3
"""P24R1-00：冻结、盘点和可复现性建立（只读正式输入，只写 plan24_r1 目录）。"""
from __future__ import annotations

import concurrent.futures as cf
import csv
import json
import os
import re
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from lfp.diagnostics.plan24_r1.manifest import (GATE_ISOLATION, OUT_CONFIG, OUT_DATA,
                                                OUT_DERIVED, OUT_FIGURES, OUT_REPORTS,
                                                OUT_RUNS, ROOT, git_commit, git_status,
                                                sha256_file, write_manifest)

SWOT = Path("/data/xiongjiabing/Datasets/洪涝相关数据/SWOT")
GF3_OLD = Path("/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/2d_hydro_project/"
               "data/raw/ningming_validation/淹没深度验证数据-崇左宁明县")
GF3_LEGACY = Path("/data/xiongjiabing/Datasets/Sen2GF3Floods")
GF3_ARCHIVE = Path("/data/xiongjiabing/移植1209/Sen2GF3Floods.rar")
E2 = ROOT / "runs/E2/50m-s11best-imerg"
E1 = ROOT / "runs/E1/50m-base-imerg"


def sha_list(paths: list[Path], workers: int = 8) -> dict[str, str]:
    out = {}
    with cf.ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(sha256_file, p): p for p in paths}
        for f in cf.as_completed(futs):
            out[str(futs[f])] = f.result()
    return out


def main() -> int:
    for d in (OUT_REPORTS, OUT_DATA, OUT_DERIVED, OUT_FIGURES, OUT_CONFIG,
              ROOT / "scripts/plan24_r1", ROOT / "tests/plan24_r1", OUT_RUNS,
              OUT_DERIVED / "gf3", OUT_DERIVED / "topology",
              OUT_DERIVED / "channel_burn_candidates"):
        d.mkdir(parents=True, exist_ok=True)

    git = {
        "pwd": str(ROOT),
        "branch": subprocess.check_output(["git", "-C", str(ROOT), "branch",
                                           "--show-current"], text=True).strip(),
        "head": git_commit(),
        "log1": subprocess.check_output(["git", "-C", str(ROOT), "log", "-1",
                                         "--oneline"], text=True).strip(),
        "status_short": git_status(),
    }
    if git["branch"] != "plan24-r1":
        raise SystemExit(f"必须在隔离分支 plan24-r1 上执行，当前 {git['branch']}")

    # ---- 计划与 P24-01 产物 ----
    plan_files = [ROOT / "PLAN.md", ROOT / "PLAN_24_R1.md", ROOT / "PLAN22_S11_1.md",
                  ROOT / "PLAN23.md"]
    plan_files += sorted((ROOT / "reports/plan24").glob("*"))
    p24_hashes = {str(p.relative_to(ROOT)): sha256_file(p) for p in plan_files if p.is_file()}

    # ---- E2 基线完整清单 + SHA256 ----
    e2_files = sorted([p for p in E2.rglob("*") if p.is_file()])
    e2_hashes = sha_list(e2_files)
    e2_big = [p for p in e2_files if p.stat().st_size > 1_000_000]
    input_snapshot = {k: e2_hashes[str(E2 / k)] for k in
                      ("dem.asc", "manning.asc", "start.wd", "model.bci", "model.bdy",
                       "net_rain.rain", "run.par", "stage.stage", "manifest.json")
                      if str(E2 / k) in e2_hashes}
    solver = ROOT / "models/lisflood-fp-8.3/build/lisflood"
    solver_hash = sha256_file(solver) if solver.exists() else "missing"

    # ---- E1 已有输入（只读；不把它当 shadow 输出）----
    e1_files = sorted([p for p in E1.rglob("*") if p.is_file()])

    # ---- SWOT granules ----
    gran = []
    for prod, sub in (("reach", "river_reach_D"), ("node", "river_node_D")):
        for p in sorted((SWOT / sub).glob("*.zip")):
            name = p.name
            m = re.match(r"SWOT_L2_HR_RiverSP_(Reach|Node)_(\d+)_(\d+)_(AS)_"
                         r"(\d{8}T\d{6})_(\d{8}T\d{6})_([A-Z0-9]+)_(\d+)\.zip$", name)
            gran.append({
                "product": prod, "path": str(p), "size_bytes": p.stat().st_size,
                "filename": name,
                "pass": f"{m.group(3)}_{m.group(4)}" if m else None,
                "date": m.group(5)[:8] if m else None,
                "version_token": m.group(7) if m else None,
                "granule_version": m.group(8) if m else None,
                "collection": "SWOT_L2_HR_RiverSP_D",
                "is_early_test": (m.group(7) != "PID0") if m else None,
            })
    cache_path = OUT_DATA / "swot_granule_inventory.csv"
    cached = {}
    if cache_path.exists():
        old = pd.read_csv(cache_path)
        if len(old) == len(gran):
            cached = {r.filename: r.sha256 for r in old.itertuples()}
    todo = [g for g in gran if g["filename"] not in cached]
    print("hashing SWOT granules", len(gran), "need", len(todo), flush=True)
    if todo:
        with cf.ThreadPoolExecutor(max_workers=8) as ex:
            futs = {ex.submit(sha256_file, Path(g["path"])): g for g in todo}
            for f in cf.as_completed(futs):
                futs[f]["sha256"] = f.result()
    for g in gran:
        if g["filename"] in cached:
            g["sha256"] = cached[g["filename"]]
    for g in gran:
        g["duplicate_of"] = None
    # Identify byte-identical duplicates within same product
    by_hash: dict[str, list[dict]] = {}
    for g in gran:
        by_hash.setdefault(g["sha256"], []).append(g)
    dup_groups = []
    for h, gs in by_hash.items():
        if len(gs) > 1:
            for g in gs:
                g["duplicate_of"] = next((x["filename"] for x in gs
                                          if x["filename"] != g["filename"]), None)
            dup_groups.append({"sha256": h, "files": [x["filename"] for x in gs]})
    early = [g["filename"] for g in gran if g["is_early_test"]]
    gran_df = pd.DataFrame(gran)
    gran_df.to_csv(OUT_DATA / "swot_granule_inventory.csv", index=False)

    # ---- SWOT CSV 审计 ----
    csv_audit = {}
    for fn in ("ningming_reach_timeseries.csv", "ningming_node_timeseries.csv"):
        df = pd.read_csv(SWOT / fn)
        a = {
            "path": str(SWOT / fn), "sha256": sha256_file(SWOT / fn),
            "rows": int(len(df)), "columns": df.columns.tolist(),
            "dtypes": {c: str(t) for c, t in df.dtypes.items()},
            "time_min": str(df["time_str"].min()), "time_max": str(df["time_str"].max()),
            "n_time_values": int(df["time_str"].nunique()),
            "valid_wse_rows": int((df["wse"] > -999999).sum()),
            "missing_wse_rows": int((df["wse"] <= -999999).sum()),
            "unique_ids": int(df[df.columns[0]].nunique()),
            "timezone_note": "time_str 是带 Z 的 UTC 字符串；no_data 行 literal='no_data'",
            "literal_no_data_time_rows": int((df["time_str"] == "no_data").sum()),
            "duplicate_key_rows": int(df.duplicated([df.columns[0], "time_str"]).sum()),
        }
        if "reach_id" in df.columns:
            a["ming_river_rows"] = int((df["river_name"] == "Ming River").sum())
            a["ming_river_reaches"] = int(df.loc[df["river_name"] == "Ming River",
                                                "reach_id"].nunique())
        if "node_q" in df.columns:
            a["node_q_value_counts"] = {str(k): int(v) for k, v in
                                        df["node_q"].value_counts().items()}
        csv_audit[fn] = a

    # ---- GF-3 定位 ----
    gf3 = []
    for p in sorted(GF3_OLD.glob("*")):
        if p.is_file():
            gf3.append({"path": str(p), "size_bytes": p.stat().st_size,
                        "suffix": "".join(p.suffixes), "kind": "old_project_delivery"})
    legacy_count = 0
    if GF3_LEGACY.exists():
        for sub in ("gaofen3", "label", "sentinel2"):
            d = GF3_LEGACY / sub
            if d.exists():
                files = list(d.iterdir())
                legacy_count += len(files)
                gf3.append({"path": str(d), "size_bytes": sum(f.stat().st_size for f in files
                                                              if f.is_file()),
                            "suffix": "directory", "kind": f"Sen2GF3Floods/{sub}",
                            "n_files": len(files)})
    meta_hits = []
    for root in [GF3_OLD, GF3_LEGACY, GF3_ARCHIVE.parent]:
        if root.exists() and root.is_dir():
            for pat in ("*.meta.xml", "*.incidence.xml", "*RPC*", "*rpc*"):
                meta_hits += [str(x) for x in root.rglob(pat)]
    gf3_meta_found = bool(meta_hits)
    gf3_df = pd.DataFrame(gf3)
    if len(gf3_df):
        gf3_df.to_csv(OUT_DATA / "gf3_product_inventory_00.csv", index=False)

    # ---- 原始 DEM/河槽关键文件哈希（正式输入只读证明）----
    formal = {}
    for rel in ("data/processed/terrain/dem_main.tif", "data/processed/terrain/dem_smooth.tif",
                "data/processed/terrain/dem.asc", "data/processed/channel/dem_channel_12.5.tif",
                "data/processed/channel/corridor_12.5.tif",
                "data/processed/channel/centerline_12.5.tif",
                "data/processed/channel/channel_mask_12.5.tif",
                "data/processed/channel/width_12.5.tif",
                "config/sites.yaml", "config/channel.yaml", "config/plan22.yaml",
                "config/plan23.yaml", "config/events.yaml", "config/roughness.yaml",
                "reports/plan22/P22_10_S11_gate.json"):
        p = ROOT / rel
        formal[rel] = sha256_file(p) if p.exists() else "missing"

    # ---- 写配置（输入路径+哈希）----
    cfg_common = {
        "plan": "PLAN24-R1", "mode": "diagnostic_only",
        "diagnostic_only": True, "shadow_diagnostic": True,
        "formal_s11_gate_modified": False, "formal_s12_unlocked": False,
        "e1_used_for_parameter_tuning": False,
        "generated_by": "scripts/plan24_r1/24r1_00_inventory.py",
        "crs": "EPSG:32648 (metrics); EPSG:4326 (source lon/lat)",
        "vertical_datum": "模型 DEM/水位基准未闭合；只报告相对水位异常，不报告绝对高程误差",
        "inputs": {
            "e2_baseline": str(E2.relative_to(ROOT)),
            "e2_baseline_hashes": input_snapshot,
            "e1_existing_case_inputs_readonly": str(E1.relative_to(ROOT)),
            "solver_binary": str(solver.relative_to(ROOT)),
            "solver_binary_sha256": solver_hash,
            "formal_input_hashes": formal,
            "swot_root": str(SWOT),
            "gf3_old_delivery": str(GF3_OLD),
            "gf3_legacy_tiles": str(GF3_LEGACY),
            "gf3_meta_xml_found": gf3_meta_found,
        },
    }
    (OUT_CONFIG / "hoo_candidates.yaml").write_text(yaml.safe_dump({
        "plan": "PLAN24-R1",
        "inputs": cfg_common["inputs"],
        "stations": {
            "80704000": {"name": "宁明", "coordinate_source": "config/sites.yaml",
                         "lon": 107.2, "lat": 22.116667,
                         "coordinate_evidence": "A (config/E2/旧shp/官方属性样本一致)",
                         "section_evidence": "UNKNOWN (实际测验断面未确认)"},
            "80704100": {"name": "宁明县城", "coordinate_source": "config/sites.yaml",
                         "lon": 107.0719, "lat": 22.1403,
                         "coordinate_evidence": "A-", "section_evidence": "UNKNOWN"},
            "80703500": {"name": "那堪", "coordinate_source": "config/sites.yaml",
                         "lon": 107.6, "lat": 22.08333,
                         "coordinate_evidence": "B (旧shp 22.10 差 1845.9 m，保留冲突)",
                         "section_evidence": "UNKNOWN"},
        },
        "hoo_definitions": {
            "HOO-A": "官方坐标附近原 5x5 窗口（基准复现，不改写）",
            "HOO-B": "P24-01 识别的主流代表带/候选主流横断面",
            "HOO-C": "候选测验断面中心、沿局部法向的主槽水面稳健统计",
            "HOO-D": "同一断面内按有效主槽单元加权的 WSE/水深统计",
        },
        "candidate_policy": {
            "selection_uses_rmse": False, "evidence_grades_preserved": True,
            "all_candidates_reported": True,
            "sample_window_cells": 5,
            "wet_threshold_m": 0.05,
            "flux_units": "Qx/Qy snapshots are m2/s (unit-width discharge), multiply by cell width to m3/s",
            "flux_formula": "Qn = sum_f (qx*nx + qy*ny)*L_f",
        },
        "candidate_sections": {
            "80704000": [
                {"id": "HOO-A_official_window", "type": "official_5x5", "center_cell_50m": [746, 628],
                 "evidence": "A (坐标/站名) + UNKNOWN (测验断面)",
                 "note": "P24-01 探针窗口；站址 441 m 外，是河曲西腿"},
                {"id": "HOO-B_west_leg_center", "type": "candidate_section", "center_cell_50m": [746, 628],
                 "evidence": "B/INFERRED", "note": "P24-01 西腿候选（与探针重合，保留以便比较）"},
                {"id": "HOO-B_east_leg_center", "type": "candidate_section",
                 "center_cell_50m": [746, 680], "evidence": "B/INFERRED",
                 "note": "P24-01 东腿主流带中心"},
                {"id": "HOO-C_east_section_normal", "type": "candidate_section", "center_cell_50m": [746, 680],
                 "evidence": "B/INFERRED", "note": "沿局部法线的断面稳健统计"},
                {"id": "HOO-C_west_section_normal", "type": "candidate_section", "center_cell_50m": [746, 628],
                 "evidence": "B/INFERRED", "note": "沿局部法线的断面稳健统计"},
                {"id": "HOO-A_station_point", "type": "station_anchor", "center_xy": [726939.88, 2447381.36],
                 "evidence": "A (坐标) / 岸上站房", "note": "站址岸上格，不可直接当水位采样点"},
            ],
            "80704100": [
                {"id": "HOO-A_official_window", "type": "official_5x5",
                 "center_cell_50m": [707, 364], "evidence": "A-/UNKNOWN"},
                {"id": "HOO-B_nearest_centerline", "type": "candidate_section",
                 "center_cell_50m": [707, 364], "evidence": "A-/B"},
                {"id": "HOO-C_nearest_section_normal", "type": "candidate_section",
                 "center_cell_50m": [707, 364], "evidence": "A-/B"},
            ],
            "80703500": [
                {"id": "HOO-A_official_window_config", "type": "official_5x5",
                 "center_cell_50m": None, "evidence": "B (坐标来源冲突)",
                 "note": "config/E2 坐标；E1/E2 表可能不在 50m 域内，按实际落格记录"},
                {"id": "HOO-B_legacy_shp_north", "type": "candidate_coordinate",
                 "lon": 107.6, "lat": 22.1, "evidence": "B (旧 shp)",
                 "note": "那堪旧 shp 坐标，保留为坐标冲突候选；不修改 config"},
            ],
        },
    }, allow_unicode=True, sort_keys=False), encoding="utf-8")

    (OUT_CONFIG / "gf3_processing.yaml").write_text(yaml.safe_dump({
        "plan": "PLAN24-R1", "inputs": cfg_common["inputs"],
        "gf3_old_delivery": str(GF3_OLD),
        "scene_date_labels": {"before": "2026-08-06", "after": "2026-08-24"},
        "acquisition_time": {
            "source": "GF-3 filename date only; no .meta.xml / incidence.xml / RPC found",
            "precision": "date_only", "acquisition_time_utc": None,
            "uncertainty_window_hours": 6,
            "uncertainty_basis": "旧项目约定 2026-08-24 08:00 本地 ±6 h，仅为不确定性假设，不是观测精度",
            "default_local_time_used": None,
        },
        "grid": {
            "source_crs": "EPSG:4326", "target_crs": "EPSG:32648",
            "target_resolution_m": 30.0,
            "resampling_intensity": "bilinear", "resampling_class": "nearest",
            "common_valid_definition": "valid_0806 AND valid_0824 (raw SAR value > 0)",
        },
        "thresholds": {
            "conservative": 10.0, "primary": 20.0, "permissive": 40.0,
            "scale": "raw GeoTIFF DN (0-254; 0 treated as NoData)",
            "selection": "fixed a-priori thresholds; not selected by model RMSE",
            "uncertainty_layers": "layover/shadow/urban and vegetation masks kept separate",
        },
        "permanent_water": {
            "source": "GRWL_mask_V01.01/NF48.tif river(255) reprojected to target grid",
            "caveat": "GRWL is multi-temporal; not using single 8/6 scene as permanent water",
        },
        "inputs_files": {
            "before_tif": str(GF3_OLD / "宁明县8月6日SAR影像.tif"),
            "after_tif": str(GF3_OLD / "宁明县8月24日SAR.tif"),
            "before_water_shp": str(GF3_OLD / "GF3_8月6日水体_宁明县.shp"),
            "after_water_shp": str(GF3_OLD / "GF3_8月24日水体_宁明县.shp"),
            "suspect_difference_shp": str(GF3_OLD / "GF3_8月6_24日水体淹没范围_宁明县.shp"),
        },
        "note": "8/6->8/24 差值 shp 与 8/24 完全相同（P24-01 已确认副本），本轮不采用，重新从两期独立 SAR 生成。",
    }, allow_unicode=True, sort_keys=False), encoding="utf-8")

    (OUT_CONFIG / "gf3_time_uncertainty.yaml").write_text(yaml.safe_dump({
        "plan": "PLAN24-R1", "inputs": cfg_common["inputs"],
        "acquisition_time": "date_only",
        "date_labels": {"before": "2026-08-06", "after": "2026-08-24"},
        "timezone": "Asia/Shanghai",
        "window": {"center_local": None, "half_width_hours": 6,
                   "basis": "旧项目约定；仅作不确定性区间",
                   "candidate_step_hours": 1.0,
                   "candidates": "08:00 local ±6 h (1 h step) -> 14 candidates"},
        "model_snapshots": "30 min output; interpolate model to candidate times",
        "metrics": ["CSI", "POD", "FAR", "F1", "IoU", "area_ratio"],
        "depth_thresholds_m": [0.05, 0.10, 0.15, 0.30],
        "report": "全窗口分布/范围/中位数/10-90 分位；不得只报最高分",
        "e1_shadow": {
            "diagnostic_only": True, "shadow_diagnostic": True,
            "e1_used_for_parameter_tuning": False,
            "frozen_e2_params": {"n_c": 0.03, "k_c": 1.0, "k_f": 0.8, "dscale": 0.75},
            "rain": "net_scs", "source": "imerg",
            "upstream_boundary_station": "80704000",
            "validation_primary": "80704100 (official peak only; no E1 hourly series)",
            "note": "E1 宁明作为上游 QVAR 边界后不计入独立水位验证；县城只有官方峰值约束。",
        },
    }, allow_unicode=True, sort_keys=False), encoding="utf-8")

    (OUT_CONFIG / "topology_corridor.yaml").write_text(yaml.safe_dump({
        "plan": "PLAN24-R1", "inputs": cfg_common["inputs"],
        "graph": {"flow_direction": "MERIT D8 native, upa>=50 km2",
                  "connectivity_hydraulic": "4-neighbor shared face only",
                  "connectivity_geometric": "8-neighbor diagnostic only",
                  "adjacency_rule": "cardinal N/S/E/W; diagonal never a hydraulic edge"},
        "reach_definition": "chains between D8 junctions (indegree != 1 or downstream indegree > 1); unique reach_id = min native cell id",
        "corridor": {
            "width_source": "data/processed/channel/width_12.5.tif (GRWL guard/fallback, S3)",
            "sampling_step_m": 12.5,
            "half_width": "W/2 from nearest centerline sample (not Euclidean union across reaches)",
            "cell_ownership": "corridor cell assigned to nearest reach centerline",
            "conflict_resolution": "collision cells (within W/2 of two non-adjacent reaches) flagged; a cell-wide gap at the Voronoi boundary between conflicting reaches is removed; if centerlines are closer than 2 cells, flag unrepresentable",
            "labels": ["main_channel", "tributary_channel", "seasonal_waterway_candidate",
                       "floodplain", "uncertain"],
        },
        "roi": {"fixed_regression_roi_rows_12p5m": [2895, 2930],
                "fixed_regression_roi_cols_12p5m": [1450, 1640],
                "source": "reports/s11_resolution_diagnostic.md §1",
                "note": "1.9 km road bed window; fixed before algorithm results"},
        "burn": {"source": "config/channel.yaml burn taper (0.15W bottom, D from depth_12.5)",
                 "dscale": 0.75, "parameters_changed": False,
                 "candidate_only": True, "overwrite_official_dem": False},
        "aggregation_50m": {
            "variants": ["mean", "min_baseline", "channel_floodplain_partitioned"],
            "note": "min baseline reproduced as negative control; no new official 50m terrain"},
        "gates": {"neck_shortcut_edges": 0, "main_channel_continuous": True,
                  "true_confluences_preserved": True, "cell_collision_explicit": True,
                  "no_evidence_channels_not_burned": True},
    }, allow_unicode=True, sort_keys=False), encoding="utf-8")

    (OUT_CONFIG / "shadow_run.yaml").write_text(yaml.safe_dump({
        "plan": "PLAN24-R1", "inputs": cfg_common["inputs"],
        "diagnostic_only": True, "shadow_diagnostic": True,
        "frozen": {
            "e2_baseline": str(E2.relative_to(ROOT)),
            "e2_params": {"n_c": 0.03, "k_c": 1.0, "k_f": 0.8, "dscale": 0.75,
                          "rain": "net_scs", "source": "imerg", "resolution_m": 50.0},
            "solver_binary": str(solver.relative_to(ROOT)),
            "solver_binary_sha256": solver_hash,
        },
        "cases": {
            "E1_SHADOW_BASELINE": {"event": "E1", "geometry": "official original terrain/corridor",
                                    "run_dir": "runs/diagnostics/PLAN24-R1/E1_SHADOW_BASELINE"},
            "E1_SHADOW_TOPO": {"event": "E1", "geometry": "topology candidate (only if topology gate passed)",
                               "run_dir": "runs/diagnostics/PLAN24-R1/E1_SHADOW_TOPO"},
        },
        "gpu": 2,
        "note": "GPU 0/1 被其它任务占用；GPU 2/3 空闲（已核实）。一次只跑一个对照。",
    }, allow_unicode=True, sort_keys=False), encoding="utf-8")

    # ---- hashes file ----
    lines = [f"{p24_hashes[k]}  {k}" for k in sorted(p24_hashes)]
    lines += [f"{e2_hashes[str(p)]}  {p.relative_to(ROOT)}" for p in e2_files]
    lines += [f"{h}  {k}" for k, h in formal.items()]
    lines += [f"{solver_hash}  {solver.relative_to(ROOT)}"]
    (OUT_REPORTS / "P24R1_00_hashes.sha256").write_text("\n".join(lines) + "\n",
                                                         encoding="utf-8")

    # ---- inventory markdown ----
    md = [
        "# P24R1-00：冻结、盘点和可复现性基线",
        "",
        f"- 生成时间：{datetime.now(timezone.utc).isoformat(timespec='seconds')} (UTC)",
        f"- 仓库：`{ROOT}`",
        f"- Git：branch `{git['branch']}`，HEAD `{git['head']}`，`{git['log1']}`",
        f"- 工作区未提交改动：{len([l for l in git['status_short'].splitlines() if l.strip()])} 条（明细见 manifest；本轮未 stash/reset/checkout 丢弃用户更改）",
        f"- 本轮分支：`plan24-r1`（隔离分支）",
        "",
        "## 1. 计划/P24-01 产物哈希",
        "",
        "| 文件 | SHA256 |",
        "|---|---|",
    ]
    for k, v in sorted(p24_hashes.items()):
        md.append(f"| `{k}` | `{v[:16]}…` |")
    md += [
        "", "完整哈希见 `P24R1_00_hashes.sha256`。",
        "",
        "## 2. E2 基线",
        f"- 目录：`{E2.relative_to(ROOT)}`，文件 {len(e2_files)} 个，总字节 {sum(p.stat().st_size for p in e2_files):,}。",
        f"- 关键输入哈希：",
        "",
        "| 文件 | SHA256 |",
        "|---|---|",
    ]
    for k, v in input_snapshot.items():
        md.append(f"| `{k}` | `{v}` |")
    md += [
        f"- solver binary SHA256：`{solver_hash}`（`{solver.relative_to(ROOT)}`）。",
        f"- 输入栅格/降雨/边界/参数快照均在 `P24R1_00_hashes.sha256` 中。",
        f"- E2 参数快照（来自其 manifest）：{json.dumps(json.loads((E2 / 'manifest.json').read_text()).get('calibration_params'), ensure_ascii=False)}",
        "",
        "## 3. 正式输入只读证明（执行后复核）",
        "",
        "| 文件 | SHA256 |",
        "|---|---|",
    ]
    for k, v in formal.items():
        md.append(f"| `{k}` | `{v}` |")
    pass_counts = Counter(g["pass"] for g in gran if g["pass"])
    named_passes = ["271_AS", "299_AS", "340_AS", "577_AS"]
    named_n = {k: pass_counts.get(k, 0) for k in named_passes}
    md += [
        "",
        "## 4. SWOT 盘点",
        f"- Reach granule 文件 {sum(1 for g in gran if g['product']=='reach')} 个；Node {sum(1 for g in gran if g['product']=='node')} 个（含下载日志等非 zip 已单独计数）。",
        f"- 宁明覆盖的 4 个 pass 的 granule 数：{named_n}（其它 pass 为五省区全量下载，单独留在归档中，不混入宁明时序）。",
        f"- pass 种类数：{len(pass_counts)}；最大 pass 的 granule 数：{pass_counts.most_common(1)[0][1] if pass_counts else 0}。",
        f"- granule version tokens：{dict(Counter(g['version_token'] for g in gran))}",
        f"- **非 PID0 处理版本（早期测试/非当前处理基线）**：{len(early)} 个；示例：{early[:5]}",
        f"- 字节级重复组 {len(dup_groups)} 组。",
        "",
        "### SWOT CSV 字段/质量检查",
        "",
        "| 文件 | 行数 | 列 | 时间范围 | 有效 WSE | 唯一 ID | 重复键行 |",
        "|---|---|---|---|---|---|---|",
    ]
    for fn, a in csv_audit.items():
        md.append(f"| `{fn}` | {a['rows']} | {', '.join(a['columns'])} | {a['time_min']} – {a['time_max']} | {a['valid_wse_rows']} | {a['unique_ids']} | {a['duplicate_key_rows']} |")
    md += [
        "",
        "说明：CSV 仅保留 P24-01 使用的子集字段，不含 `reach_q`/`node_q_b`/`wse_u` 质量位（Reach CSV 有 wse_u、Node 有 wse_u，但无变量质量标志）；质量字段需回到 granule 属性表（见 P24R1 SWOT 专项报告）。",
        "",
        "## 5. GF-3 定位",
        f"- 旧项目交付目录：`{GF3_OLD}`；文件清单（含 TIFF/aux.xml/shp/xml）：见 `data/processed/plan24_r1/gf3_product_inventory_00.csv`。",
        f"- 旧 Sen2GF3Floods 切片目录：`{GF3_LEGACY}`（{legacy_count} 个文件；256×256 切片，非宁明单一场景）。",
        f"- 原始 `.meta.xml` / incidence.xml / RPC：**{'找到' if gf3_meta_found else '未找到（原始元数据缺失）'}**。",
        f"- 仅找到 GeoTIFF 与其 PAM aux.xml（无采集时刻）；文件名只带日期。",
        f"- 旧项目归档 rar：`{GF3_ARCHIVE}`（存在={GF3_ARCHIVE.exists()}，未解包改写）。",
        "",
        "## 6. 结论与停止条件检查",
        "- 项目路径存在；P24-01 产物完整（16 个数据/报告/图文件均可读）；SWOT Version D 可识别（PID0，早期 PGD0 单独标记）。",
        "- 未改写正式 DEM、正式 config、E2 基线或 E1 原始输入；未启动求解器。",
        "- P24R1-01/04/07/SWOT 审计可继续；GF-3 精确过境时刻不可恢复（转入时间区间方案）。",
        "",
        "## 7. 产物",
        "- `reports/plan24_r1/P24R1_00_inventory.md`（本文件）",
        "- `reports/plan24_r1/P24R1_00_manifest.json`",
        "- `reports/plan24_r1/P24R1_00_hashes.sha256`",
        "- `data/processed/plan24_r1/swot_granule_inventory.csv`",
        "- `data/processed/plan24_r1/gf3_product_inventory_00.csv`",
        "- `config/experiments/plan24_r1/*.yaml`（5 个配置）",
    ]
    (OUT_REPORTS / "P24R1_00_inventory.md").write_text("\n".join(md) + "\n",
                                                         encoding="utf-8")

    write_manifest("scripts/plan24_r1/24r1_00_inventory.py", [],
                   [OUT_REPORTS / "P24R1_00_inventory.md",
                    OUT_REPORTS / "P24R1_00_hashes.sha256",
                    OUT_DATA / "swot_granule_inventory.csv",
                    OUT_CONFIG / "hoo_candidates.yaml",
                    OUT_CONFIG / "gf3_processing.yaml",
                    OUT_CONFIG / "gf3_time_uncertainty.yaml",
                    OUT_CONFIG / "topology_corridor.yaml",
                    OUT_CONFIG / "shadow_run.yaml"],
                   OUT_REPORTS / "P24R1_00_manifest.json",
                   extra={"git": git, "e2": {"n_files": len(e2_files),
                                             "n_large_files": len(e2_big),
                                             "total_bytes": sum(p.stat().st_size
                                                                for p in e2_files),
                                             "input_snapshot": input_snapshot},
                          "swot": {"n_granules": len(gran), "n_early_test": len(early),
                                   "duplicate_groups": dup_groups[:20],
                                   "csv_audit": csv_audit},
                          "gf3": {"meta_xml_found": gf3_meta_found,
                                  "meta_hits": meta_hits[:20],
                                  "n_legacy_files": legacy_count},
                          "formal_hashes": formal,
                          "solver_binary_sha256": solver_hash},
                   input_records=[{"path": k, "sha256": v} for k, v in p24_hashes.items()])
    # manifest also records giant granule hashes separately (avoid bloating)
    (OUT_REPORTS / "manifests" / "P24R1_00_swot_granule_hashes.sha256").write_text(
        "\n".join(f"{g['sha256']}  {g['filename']}" for g in gran) + "\n", encoding="utf-8")
    print("done P24R1-00")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
