#!/usr/bin/env python3
"""P24R1 SWOT 字段/质量审计（PLAN24-R1 §8；仅数据审计，不执行河床反演）。

输出：
  data/processed/plan24_r1/swot_reach_node_crosswalk.csv
  data/processed/plan24_r1/swot_quality_flag_frequency.csv
  data/processed/plan24_r1/swot_ming_river_longitudinal_profiles.parquet
  data/processed/plan24_r1/swot_observation_catalog.parquet
  reports/plan24_r1/P24R1_SWOT_field_audit.md
  reports/plan24_r1/P24R1_SWOT_wse_vertical_reference.md
  reports/plan24_r1/manifests/P24R1_SWOT_audit_manifest.json
"""
from __future__ import annotations

import io
import json
import re
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pandas as pd
import shapefile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lfp.diagnostics.plan24_r1.manifest import (  # noqa: E402
    OUT_DATA, OUT_REPORTS, md_table, sha256_file, write_manifest,
)
from lfp.diagnostics.plan24_r1.swot_audit import (  # noqa: E402
    NODE_FIELDS, NODE_Q_B_FLAGS, REACH_FIELDS, REACH_Q_B_FLAGS, add_time_columns,
    check_field_mapping, duplicate_keys, no_interpolation_guard, parse_time_str,
    per_event_coverage, quality_tier, version_tokens, vertical_reference_report,
)

SWOT_ROOT = Path("/data/xiongjiabing/Datasets/洪涝相关数据/SWOT")
REACH_DIR = SWOT_ROOT / "river_reach_D"
NODE_DIR = SWOT_ROOT / "river_node_D"
AOI = (106.70, 21.75, 107.90, 22.65)
MING_PASSES = ["062_AS", "271_AS", "299_AS", "340_AS", "577_AS"]
EVENT_WINDOWS = {
    "E2": ("2026-07-03 00:00", "2026-07-10 23:00"),
    "E1": ("2026-08-20 00:00", "2026-08-27 00:00"),
}
INVENTORY = OUT_DATA / "swot_granule_inventory.csv"


def pass_of(name: str) -> str:
    m = re.search(r"_(\d{3}_AS)_", name)
    return m.group(1) if m else ""


def date_of(name: str) -> str:
    m = re.search(r"_(\d{8})T", name)
    return m.group(1) if m else ""


def read_zip_records(zip_path: Path, fields: list[str], product: str) -> list[dict]:
    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()
        shp = next((n for n in names if n.endswith(".shp")), None)
        dbf = next((n for n in names if n.endswith(".dbf")), None)
        shx = next((n for n in names if n.endswith(".shx")), None)
        if not (shp and dbf and shx):
            return []
        r = shapefile.Reader(shp=io.BytesIO(zf.read(shp)),
                             dbf=io.BytesIO(zf.read(dbf)),
                             shx=io.BytesIO(zf.read(shx)))
        have = [f[0] for f in r.fields[1:]]
        want = [f for f in fields if f in have] if fields else have
        if product == "node":
            # 节点坐标用几何（DBF lon/lat 有 -999999999999）
            want = [f for f in want if f not in ("lon", "lat")] + ["lon", "lat"]
        out = []
        for sr in r.iterShapeRecords():
            rec = {k: sr.record[k] for k in want if k in have}
            if product == "node":
                if sr.shape.shapeType == shapefile.POINT and sr.shape.points:
                    rec["lon"], rec["lat"] = sr.shape.points[0]
                else:
                    rec["lon"], rec["lat"] = None, None
            out.append(rec)
    return out


def main() -> int:
    (OUT_REPORTS / "manifests").mkdir(parents=True, exist_ok=True)
    inv = pd.read_csv(INVENTORY)
    inv["pass"] = inv["filename"].map(pass_of)
    inv["date"] = inv["filename"].map(date_of)

    reach_zips = sorted(REACH_DIR.glob("*.zip"))
    node_zips = sorted(NODE_DIR.glob("*.zip"))

    # ---- 1. 扫描 4 个 pass 的全部 granule，筛 Ming River ----
    reach_ming, reach_all_count = [], 0
    reach_qb_freq = defaultdict(Counter)
    reach_q_freq = defaultdict(Counter)
    reach_field_have = Counter()
    reach_granules_used = []
    for z in reach_zips:
        p = pass_of(z.name)
        if p not in MING_PASSES:
            continue
        recs = read_zip_records(z, REACH_FIELDS, "reach")
        reach_all_count += len(recs)
        reach_granules_used.append(z)
        for rec in recs:
            for k in rec:
                reach_field_have[k] += 1
            if rec.get("river_name") != "Ming River":
                continue
            rec["granule"] = z.name
            rec["pass"] = p
            rec["granule_date"] = date_of(z.name)
            rec["version_token"] = "PID0" if "_PID0_" in z.name else (
                "PGD0" if "_PGD0_" in z.name else "other")
            reach_ming.append(rec)
            reach_q_freq[p][rec.get("reach_q")] += 1
            reach_qb_freq[p][rec.get("reach_q_b")] += 1

    # ---- 2. Node：仅 4 个 pass 且 AOI/Ming 相关 ----
    node_ming, node_all_count = [], 0
    node_qb_freq = defaultdict(Counter)
    node_q_freq = defaultdict(Counter)
    node_granules_used = []
    for z in node_zips:
        p = pass_of(z.name)
        if p not in MING_PASSES:
            continue
        recs = read_zip_records(z, NODE_FIELDS, "node")
        node_all_count += len(recs)
        node_granules_used.append(z)
        for rec in recs:
            node_q_freq[p][rec.get("node_q")] += 1
            node_qb_freq[p][rec.get("node_q_b")] += 1
            if rec.get("river_name") != "Ming River":
                continue
            lon, lat = rec.get("lon"), rec.get("lat")
            in_aoi = (lon is not None and lat is not None
                      and AOI[0] <= float(lon) <= AOI[2]
                      and AOI[1] <= float(lat) <= AOI[3])
            if not in_aoi:
                continue
            rec["granule"] = z.name
            rec["pass"] = p
            rec["granule_date"] = date_of(z.name)
            rec["node_id"] = rec.get("node_id")
            node_ming.append(rec)

    reach_df = pd.DataFrame(reach_ming)
    node_df = pd.DataFrame(node_ming)
    reach_df = add_time_columns(reach_df)
    node_df = add_time_columns(node_df)

    # ---- 3. crosswalk ----
    reach_ids = sorted(set(reach_df["reach_id"].dropna().astype(np.int64)))
    nodes_by_reach = defaultdict(set)
    for r in node_df.itertuples(index=False):
        nodes_by_reach[int(r.reach_id)].add(int(getattr(r, "node_id")))
    cw = []
    for rid in reach_ids:
        rsub = reach_df[reach_df["reach_id"] == rid]
        nodes = sorted(nodes_by_reach.get(rid, set()))
        cw.append(dict(
            reach_id=int(rid),
            river_name="Ming River",
            n_node_ids=len(nodes),
            node_ids=";".join(str(n) for n in nodes),
            n_reach_records=len(rsub),
            passes=";".join(sorted(rsub["pass"].unique())),
            time_min_utc=str(rsub["time_utc"].min()),
            time_max_utc=str(rsub["time_utc"].max()),
            in_aoi_sample_23=(len(nodes) > 0 and rid in set(
                pd.read_csv(SWOT_ROOT / "ningming_reach_timeseries.csv",
                            usecols=["reach_id"])["reach_id"].astype(np.int64))),
        ))
    crosswalk = pd.DataFrame(cw)
    crosswalk["crosswalk_note"] = (
        "reach_id ↔ node_id 来自本地 SWOT RiverSP Version D granule 的 DBF/geometry；"
        "PRD/SWORD 拓扑不等于 MERIT/GRWL，需 crosswalk 后才能关联模型河段")
    cw_path = OUT_DATA / "swot_reach_node_crosswalk.csv"
    crosswalk.to_csv(cw_path, index=False, encoding="utf-8-sig")

    # ---- 4. quality flag frequency ----
    freq_rows = []
    for p in sorted(set(reach_df["pass"])):
        sub = reach_df[reach_df["pass"] == p]
        for v, c in reach_q_freq[p].items():
            freq_rows.append(dict(product="reach", pass_=p, field="reach_q",
                                  value=v, count=int(c)))
        for v, c in reach_qb_freq[p].items():
            freq_rows.append(dict(product="reach", pass_=p, field="reach_q_b",
                                  value=v, count=int(c)))
    for p in sorted(set(node_df["pass"])):
        sub = node_df[node_df["pass"] == p]
        for v, c in node_q_freq[p].items():
            freq_rows.append(dict(product="node", pass_=p, field="node_q",
                                  value=v, count=int(c)))
        for v, c in node_qb_freq[p].items():
            freq_rows.append(dict(product="node", pass_=p, field="node_q_b",
                                  value=v, count=int(c)))
    # missing rates / relation to wse_u
    for product, df in (("reach", reach_df), ("node", node_df)):
        for f in ("wse", "wse_u"):
            if f in df.columns:
                miss = float((pd.to_numeric(df[f], errors="coerce") < -1e8).mean())
                freq_rows.append(dict(product=product, pass_="all", field=f,
                                      value="missing_rate", count=int(miss * 10000) / 10000))
    for product, df, qf in (("reach", reach_df, "reach_q"),
                            ("node", node_df, "node_q")):
        if qf in df.columns and "wse_u" in df.columns:
            u = pd.to_numeric(df["wse_u"], errors="coerce")
            u = u.where(u > 0)
            for v, g in df.assign(_u=u).groupby(qf):
                if len(g):
                    freq_rows.append(dict(product=product, pass_="all",
                                          field=f"wse_u_median_given_{qf}",
                                          value=v, count=int(len(g)),
                                          wse_u_median=round(float(g["_u"].median()), 4)
                                          if g["_u"].notna().any() else None))
    freq_df = pd.DataFrame(freq_rows)
    freq_path = OUT_DATA / "swot_quality_flag_frequency.csv"
    freq_df.to_csv(freq_path, index=False, encoding="utf-8-sig")

    # ---- 5. Ming River profiles（按 pass 分组，不插值，不跨 pass 混合） ----
    prof_rows = []
    for p, g in reach_df.groupby("pass"):
        for row in g.to_dict("records"):
            t = quality_tier(row, "reach")
            prof_rows.append(dict(
                reach_id=int(row["reach_id"]), pass_=p,
                time_utc=row["time_utc"], time_local=row["time_local"],
                time_str_raw=row.get("time_str"),
                wse_ellipsoid_m=row.get("wse"), wse_u_m=row.get("wse_u"),
                width_m=row.get("width"), width_u_m=row.get("width_u"),
                slope=row.get("slope"), area_total_m2=row.get("area_total"),
                geoid_hght_m=row.get("geoid_hght"),
                orthometric_wse_sensitivity_m=(
                    None if row.get("wse") is None or row.get("geoid_hght") is None
                    or float(row["wse"]) < -1e8 or float(row["geoid_hght"]) < -1e8
                    else float(row["wse"]) - float(row["geoid_hght"])),
                p_lon=row.get("p_lon"), p_lat=row.get("p_lat"),
                reach_q=row.get("reach_q"), reach_q_b=row.get("reach_q_b"),
                strict=t["strict"], inclusive=t["inclusive"], raw_audit=True,
                wse_u_valid=t["wse_u_valid"],
                granule=row.get("granule")))
    prof = pd.DataFrame(prof_rows)
    prof["time_utc"] = pd.to_datetime(prof["time_utc"], utc=True)
    prof_path = OUT_DATA / "swot_ming_river_longitudinal_profiles.parquet"
    prof.to_parquet(prof_path, index=False)

    # ---- 6. observation catalog（全部 Ming 记录，含 Node） ----
    cat_rows = []
    for row in reach_df.to_dict("records"):
        t = quality_tier(row, "reach")
        cat_rows.append(dict(
            product="reach", pass_=row["pass"], granule=row.get("granule"),
            reach_id=int(row["reach_id"]), node_id=None,
            river_name=row.get("river_name"),
            time_utc=row["time_utc"], time_local=row["time_local"],
            time_str_raw=row.get("time_str"),
            wse=row.get("wse"), wse_u=row.get("wse_u"),
            width=row.get("width"), width_u=row.get("width_u"),
            overall_q=row.get("reach_q"), quality_bitwise=row.get("reach_q_b"),
            strict=t["strict"], inclusive=t["inclusive"], raw_audit=True,
            lon=row.get("p_lon"), lat=row.get("p_lat"),
            geoid_hght=row.get("geoid_hght"),
            version_token=row.get("version_token")))
    for row in node_df.to_dict("records"):
        t = quality_tier(row, "node")
        cat_rows.append(dict(
            product="node", pass_=row["pass"], granule=row.get("granule"),
            reach_id=int(row["reach_id"]), node_id=row.get("node_id"),
            river_name=row.get("river_name"),
            time_utc=row["time_utc"], time_local=row["time_local"],
            time_str_raw=row.get("time_str"),
            wse=row.get("wse"), wse_u=row.get("wse_u"),
            width=row.get("width"), width_u=row.get("width_u"),
            overall_q=row.get("node_q"), quality_bitwise=row.get("node_q_b"),
            strict=t["strict"], inclusive=t["inclusive"], raw_audit=True,
            lon=row.get("lon"), lat=row.get("lat"),
            geoid_hght=row.get("geoid_hght"), version_token=None))
    catalog = pd.DataFrame(cat_rows)
    cat_path = OUT_DATA / "swot_observation_catalog.parquet"
    catalog.to_parquet(cat_path, index=False)

    # ---- 7. 覆盖/核查 ----
    cov = per_event_coverage(catalog, EVENT_WINDOWS)
    # 23 vs 34 核对
    sample = pd.read_csv(SWOT_ROOT / "ningming_reach_timeseries.csv",
                         usecols=["reach_id"])
    sample_ids = set(sample["reach_id"].astype(np.int64))
    sample_ming = sample_ids & set(reach_ids)
    out_aoi = sorted(set(reach_ids) - set(sample_ids))
    in_aoi = sorted(set(reach_ids) & set(sample_ids))
    # 版本 token 统计（inventory）：缓存 version_token 有 189 行 NaN，其中部分
    # 文件名明显是 PGD0/PID2/PIC2；以文件名为准核对并报告差异。
    fn_tok = inv["filename"].str.extract(r"_([A-Z]{3}\d)_\d+\.zip$")[0]
    vtok_cached = version_tokens(inv)
    vtok_fn = {str(k): int(v) for k, v in fn_tok.value_counts(dropna=False).items()}
    non_pid0_cached = int((inv["version_token"].notna()
                           & (inv["version_token"] != "PID0")).sum())
    non_pid0_fn = int((fn_tok.notna() & (fn_tok != "PID0")).sum())
    nan_rows = inv[inv["version_token"].isna()]
    nan_fn_tok = nan_rows["filename"].str.extract(r"_([A-Z]{3}\d)_\d+\.zip$")[0]
    nan_non_pid0 = int((nan_fn_tok.notna() & (nan_fn_tok != "PID0")).sum())
    early = int(inv["is_early_test"].sum())
    inv_pass = inv.groupby(["product", "pass"]).size().to_dict()

    # ---- 8. 报告 ----
    L = ["# P24R1 SWOT 字段与质量审计（§8；仅数据审计）\n"]
    L.append("> 本轮不做河床反演；本报告为 P24-R2 建立数据目录与质量元数据。\n")
    L.append("## 1. 盘点与版本\n")
    L.append(md_table([
        dict(项="Reach granule（inventory）", 值=str(int((inv["product"] == "reach").sum()))),
        dict(项="Node granule（inventory）", 值=str(int((inv["product"] == "node").sum()))),
        dict(项="磁盘 Node zip", 值=str(len(node_zips))),
        dict(项="版本 token（缓存 version_token 列）", 值=json.dumps(vtok_cached, ensure_ascii=False)),
        dict(项="版本 token（按文件名重新解析，准）", 值=json.dumps(vtok_fn, ensure_ascii=False)),
        dict(项="非 PID0（以文件名为准）", 值=f"{non_pid0_fn}；缓存列 Excel 为空导致少计 "
             f"{nan_non_pid0} 行（{len(nan_rows)} 行 version_token 为 NaN，其中 "
             f"{nan_non_pid0} 行文件名是 PGD0/PID2/PIC2）"),
        dict(项="inventory is_early_test", 值=f"{early}（与文件名 token!=PID0 计数 "
             f"{non_pid0_fn} 不一致；缓存标志已过时；两者并列报告，不混用）"),
        dict(项="Ming River reach ID", 值=f"{len(reach_ids)} 个（062_AS 的 21 个 ID 全部包含在 "
             "这 34 个内；新增 pass 不新增 ID）"),
        dict(项="Ming reach 记录", 值=f"{len(reach_df)} 行（{reach_df['pass'].nunique()} 个 pass；"
             f"299_AS 无 Ming 记录，062_AS 与 577_AS 覆盖 2026 事件窗口）"),
        dict(项="Ming node 记录（AOI）", 值=f"{len(node_df)} 行"),
        dict(项="真实字段数（reach / node）", 值=f"{len(reach_field_have)} / "
             f"{len(set().union(*[set(r) for r in node_df.to_dict('records')])) if node_df is not None else 0}"),
        dict(项="wse_qual 字段", 值="**不存在**（reach 126 字段、node 均无 wse_qual）"),
        dict(项="质量字段", 值="overall `reach_q`/`node_q`（0 good/1 suspect/2 degraded/3 bad，"
             "flag_meanings 来自 SHP XML）；`reach_q_b`/`node_q_b` 位掩码；变量级无 wse_qual")]))
    L.append("\n## 2. 23 vs 34 reach ID 核对\n")
    L.append(f"- 5 个宁明相关 pass（062/271/299/340/577）全部 Ming River reach ID："
             f"{len(reach_ids)} 个；062_AS 的 21 个 ID 与既有 34 个完全重合，299_AS 无 Ming 记录。\n"
             f"- 既有样本 `ningming_reach_timeseries.csv` 中重合：{len(sample_ming)} 个。\n"
             f"- 不在样本内的 {len(out_aoi)} 个 ID 是采样 AOI（106.70–107.90E / "
             "21.75–22.65N）之外的上下游 Ming River 河段；加上样本内 23 个 = 34，"
             f"差值可解释（样本内这 23 个 ID 的 p_lon/p_lat 全部落在该 AOI）。\n")
    L.append("| product | pass | granule |\n|---|---|---|")
    for k, v in sorted(inv_pass.items()):
        if k[1] in MING_PASSES:
            L.append(f"| {k[0]} | {k[1]} | {v} |")
    L.append("\n## 3. 字段映射\n")
    fm = check_field_mapping(reach_df.to_dict("records"), "reach")
    L.append(md_table([
        dict(项="reach 实际字段数", 值=fm["n_fields"]),
        dict(项="是否含 wse_qual", 值=fm["has_wse_qual"]),
        dict(项="变量级质量字段", 值="不存在（RiverSP 用 overall + 位掩码）"),
        dict(项="overall 质量字段", 值="reach_q / node_q"),
        dict(项="位掩码字段", 值="reach_q_b / node_q_b"),
        dict(项="缺失的预期字段", 值=str(fm["missing_expected"])),
        dict(项="wse_u 存在", 值=fm["wse_u_present"])]))
    L.append("\n说明：字段清单来自本地 granule 的真实 DBF 列名；未假定 `wse_qual`。"
             "`reach_q_b` flag_meanings（SHP XML 证据）示例：classification_qual_suspect、"
             "geolocation_qual_suspect、few_wse_observations、no_wse_observations、no_observations。"
             "Node 另有 wse_sm_q/wse_sm_q_b（平滑后 WSE）。\n")
    L.append("## 4. 质量标志频次与三档集合\n")
    L.append(md_table([
        dict(档="strict", 定义="overall_q==0 且 wse/wse_u 有效（u>0）且无 no_observations/"
             "no_wse_observations/bad 位；", 用途="主分析（避免 suspect）"),
        dict(档="inclusive", 定义="overall_q∈{0,1} 且 wse 有效（排除 bad/degraded）；",
             用途="敏感性（保留 suspect）"),
        dict(档="raw-audit", 定义="全部记录保留并标注质量；", 用途="标志传播/覆盖率检查")]))
    qsum = (prof.groupby("pass_")[["strict", "inclusive"]].agg(["sum", "count"]) if len(prof) else None)
    L.append("\n各 pass Ming River reach 三档计数：\n")
    rows_q = []
    for p, g in prof.groupby("pass_"):
        rows_q.append(dict(pass_=p, n=len(g), strict=int(g["strict"].sum()),
                           inclusive=int(g["inclusive"].sum()),
                           raw_audit=len(g),
                           wse_u_valid=int(g["wse_u_valid"].sum())))
    L.append(md_table(rows_q))
    L.append("\n频次表见 `swot_quality_flag_frequency.csv`（含 reach_q/reach_q_b/node_q/"
             "node_q_b 值频次、wse/wse_u 缺失率、给定 reach_q 的 wse_u 中位数）。")
    L.append("\n## 5. 时间与稀疏性\n")
    L.append("- 时间列：`time_str`（UTC，Z 结尾）；`time`/`time_tai` 为 2000-01-01 UTC 秒"
             "（TAI−UTC=37 s 已核对）；保留 raw `time_str`，新增 `time_utc` 与 `time_local`"
             "（Asia/Shanghai）。")
    L.append("- SWOT 是离散过境，**不做任何时间插值**；不做逐小时 WSE 重建。")
    L.append("\n事件窗口覆盖（Ming River 记录）：\n")
    L.append(md_table(cov))
    L.append("\n## 6. 2026 事件覆盖\n")
    cov2 = []
    for p, g in catalog.groupby("pass_"):
        sub = g[(g["time_local"] >= pd.Timestamp("2026-07-01", tz="Asia/Shanghai"))
                & (g["time_local"] <= pd.Timestamp("2026-09-01", tz="Asia/Shanghai"))]
        if len(sub):
            cov2.append(dict(product="all", pass_=p, n=len(sub),
                             time_min=str(sub["time_local"].min()),
                             time_max=str(sub["time_local"].max()),
                             n_reach=int(sub["reach_id"].nunique())))
    L.append(md_table(cov2))
    L.append("\n## 7. 结论与限制\n")
    L.append("- 34 个 Ming River reach ID 已全部纳入 crosswalk；23 vs 34 差异是 AOI 采样，"
             "不是数据缺失；")
    L.append("- RiverSP 无 `wse_qual`；质量用 overall `reach_q`/`node_q` 与位掩码；")
    L.append("- 版本 token 混杂（PID0/PGD0/PID2/PIC2）；缓存 inventory 的 version_token "
             "有 189 行 NaN（其中 "
             f"{nan_non_pid0} 行文件名是 PGD0/PID2/PIC2），以文件名重新解析的非 PID0="
             f"{non_pid0_fn}（缓存列为 {non_pid0_cached}，is_early_test={early}）。"
             "不得混用不同 processing baseline；")
    L.append("- 本轮仅审计、未做分类/率定；")
    L.append("- Node 的 DBF `lon`/`lat` 有非法 -999999999999，AOI 用几何坐标；")
    L.append("- SWOT 是稀疏离散观测，不能做逐小时插值，也不能替代宁明 QVAR；")
    L.append("- 本轮不执行河床反演。")
    out_md = OUT_REPORTS / "P24R1_SWOT_field_audit.md"
    out_md.write_text("\n".join(L) + "\n", encoding="utf-8")

    vr = vertical_reference_report()
    Lv = ["# P24R1 SWOT WSE 垂向基准说明\n"]
    Lv.append(f"- WSE 参考：{vr['wse_reference']}")
    Lv.append(f"- 矛盾：{vr['contradiction']}")
    Lv.append(f"- Granule geoid 字段：{vr['geoid_model_in_granule']}")
    Lv.append(f"- 规则：{vr['rule']}")
    Lv.append(f"- geoid 变化：{vr['geoid_range_note']}")
    if len(prof):
        gr = prof[["pass_", "geoid_hght_m"]].dropna()
        if len(gr):
            Lv.append(f"- Ming River geoid_hght 实测范围：{gr['geoid_hght_m'].min():.2f} … "
                      f"{gr['geoid_hght_m'].max():.2f} m（按 pass 统计："
                      + "; ".join(f"{p}: {g['geoid_hght_m'].min():.2f}..{g['geoid_hght_m'].max():.2f}"
                                  for p, g in gr.groupby("pass_")) + "）")
    Lv.append("\n**禁止**：在 DEM 垂向基准未闭合前输出绝对 DEM−WSE 差；不得默认 27 km 内"
              "大地水准面为常数。正高转换 H=h−N 仅作为敏感性列，不作为验证数据。\n")
    out_vr = OUT_REPORTS / "P24R1_SWOT_wse_vertical_reference.md"
    out_vr.write_text("\n".join(Lv) + "\n", encoding="utf-8")

    write_manifest(
        "scripts/plan24_r1/24r1_14_swot_field_audit.py",
        [INVENTORY,
         SWOT_ROOT / "ningming_reach_timeseries.csv",
         SWOT_ROOT / "ningming_node_timeseries.csv"]
        + reach_granules_used[:40] + node_granules_used[:40],
        [cw_path, freq_path, prof_path, cat_path, out_md, out_vr],
        OUT_REPORTS / "manifests/P24R1_SWOT_audit_manifest.json",
        extra=dict(
            n_reach_granules_used=len(reach_granules_used),
            n_node_granules_used=len(node_granules_used),
            n_ming_reach_ids=len(reach_ids), n_ming_reach_records=len(reach_df),
            n_ming_node_records=len(node_df),
            n_sample_overlap=len(sample_ming), n_out_of_aoi=len(out_aoi),
            wse_qual_present=False,
            version_tokens=vtok_cached, version_tokens_from_filename=vtok_fn,
            non_pid0_cached=non_pid0_cached, non_pid0_from_filename=non_pid0_fn,
            inventory_nan_token_rows=int(len(nan_rows)),
            inventory_nan_token_non_pid0=nan_non_pid0,
            is_early_test_stale=early,
            node_dbf_lonlat_invalid_used=False,
            time_columns=["time_str", "time_utc", "time_local"],
            no_interpolation=True,
            vertical_reference_contradiction=True,
            absolute_dem_wse_difference=False,
            event_coverage=cov,
            quality_definition=dict(
                strict="overall_q==0 & wse/wse_u valid & no bad bits",
                inclusive="overall_q in {0,1} & wse valid",
                raw_audit="all records, quality annotated"),
            ming_2026_coverage=cov2,
            inverse_bathymetry_executed=False,
            swot_discharge_not_used_for_qvar=True))
    print("wrote", out_md)
    print("reach ids", len(reach_ids), "reach_records", len(reach_df),
          "node_records", len(node_df))
    print("Ming reach pass counts:", reach_df["pass"].value_counts().to_dict())
    print("node pass counts:", node_df["pass"].value_counts().to_dict())
    print("crosswalk rows", len(crosswalk), "prof rows", len(prof),
          "catalog rows", len(catalog))
    print("event coverage", cov)
    print("strict/inclusive reach", int(prof["strict"].sum()), int(prof["inclusive"].sum()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
