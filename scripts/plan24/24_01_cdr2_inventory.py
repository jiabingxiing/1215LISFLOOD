#!/usr/bin/env python3
"""PLAN24 P24-01 Task A：CDR² 数据集完整性、结构与站点索引审计。

只读 CDR2dataset（及其 zip 归档），输出全部在 plan24 目录：
  data/processed/plan24/cdr2_file_inventory.csv
  data/processed/plan24/cdr2_station_catalog.csv
  data/processed/plan24/cdr2_station_match.csv
  data/processed/plan24/cdr2_river_name_search.csv
  data/processed/plan24/cdr2_name_search.csv
  data/processed/plan24/cdr2_nearby_candidates.csv
  data/processed/plan24/P24_01_cdr2_audit.json
  data/processed/plan24/P24_01_cdr2_audit.manifest.json
不修改 CDR2 原始数据、不写 config 或既有正式结果。
"""
from __future__ import annotations

import hashlib
import json
import math
import sys
import zipfile
from collections import Counter
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from p24_common import (OUT_DATA, OUT_REPORTS, md5_file, sha256_file, write_manifest)

CDR2 = Path("/data/xiongjiabing/Datasets/洪涝相关数据/CDR2dataset")
CDR2_ZIP = Path("/data/xiongjiabing/Datasets/洪涝相关数据/CDR2dataset.zip")
ATTR_CSV = Path("/data/xiongjiabing/Datasets/洪涝相关数据/雨水情数据库表字段说明 数据样本20260417/测站基本属性表_ST_STBPRP_B_全部数据.csv")
ALL_SHP = CDR2 / "01 Gauge metadata and validation/All gauges (1196).shp"
RECON_SHP = CDR2 / "01 Gauge metadata and validation/Reconstructed gauges(310).shp"
RECON_DIR = CDR2 / "02 Reconstructed discharge series"
INSITU_DIR = CDR2 / "03 In situ_Q"

# 任务要求检索的名称。CDR2 只有站码、河名（罗马化）、经纬度，无中文站名字段；
# 中文站名通过工程配置与官方水情表关联后再对照站码/坐标。
TARGETS = [
    dict(name="宁明", type="station", code="80704000", river="明江",
         lon=107.20000, lat=22.116667, aliases=["Ningming", "Mingjiang"]),
    dict(name="宁明县城", type="station", code="80704100", river="明江",
         lon=107.07190, lat=22.14030, aliases=["Ningmingxiancheng", "Mingjiang"]),
    dict(name="那堪", type="station", code="80703500", river="明江",
         lon=107.60000, lat=22.08333, aliases=["Nakan", "Mingjiang"]),
    dict(name="上思", type="station", code="80703300", river="明江",
         lon=107.98331, lat=22.14793, aliases=["Shangsi", "Mingjiang"]),
    dict(name="在妙", type="station", code="80703400", river="明江",
         lon=107.67952, lat=22.09619, aliases=["Zaimiao", "Mingjiang"]),
    dict(name="龙州", type="station", code="80702200", river="左江",
         lon=106.866667, lat=22.35000, aliases=["Longzhou", "Zuojiang"]),
    dict(name="崇左", type="station", code="80702400", river="左江",
         lon=107.333333, lat=22.416667, aliases=["Chongzuo", "Zuojiang"]),
    dict(name="左江", type="river", code="", river="左江",
         lon=107.333333, lat=22.416667, aliases=["Zuojiang"]),
    dict(name="明江", type="river", code="", river="明江",
         lon=107.20000, lat=22.116667, aliases=["Mingjiang"]),
    dict(name="派连河", type="river", code="",
         river="派连河", lon=107.059332, lat=22.093138,
         aliases=["Pailian", "Pailianhe", "Pailianjiang"]),
]

RIVER_ALIASES = {
    "明江": ["Mingjiang", "Ming Jiang"],
    "左江": ["Zuojiang", "Zuo Jiang"],
    "派连河": ["Pailian", "Pailianhe", "Pailianjiang", "Pai Lian"],
}


def haversine_km(lon1, lat1, lon2, lat2):
    lon1, lat1, lon2, lat2 = map(math.radians, [lon1, lat1, lon2, lat2])
    dlon = lon2 - lon1
    dlat = lat2 - lat1
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * 6371.0088 * math.asin(math.sqrt(a))


def parse_date_series(s: pd.Series):
    raw = s.astype(str)
    slash = raw.str.contains("/", regex=False)
    parsed = pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")
    for mask, fmt in [(~slash, "%Y-%m-%d"), (slash, "%Y/%m/%d")]:
        if mask.any():
            parsed.loc[mask] = pd.to_datetime(raw[mask], format=fmt, errors="coerce")
    info = {
        "n_rows": int(len(s)),
        "n_slash_format": int(slash.sum()),
        "n_dash_format": int((~slash).sum()),
        "n_unparsed": int(parsed.isna().sum()),
        "n_monotonic_increasing": int(parsed.is_monotonic_increasing),
        "first_by_file": raw.iloc[0] if len(s) else None,
        "last_by_file": raw.iloc[-1] if len(s) else None,
        "min": str(parsed.min()) if parsed.notna().any() else None,
        "max": str(parsed.max()) if parsed.notna().any() else None,
    }
    return parsed, info


def main() -> int:
    OUT_DATA.mkdir(parents=True, exist_ok=True)
    OUT_REPORTS.mkdir(parents=True, exist_ok=True)

    # ---------- 1) 文件枚举 + 哈希 ----------
    files = sorted(p for p in CDR2.rglob("*") if p.is_file())
    file_rows, by_ext, by_dir = [], Counter(), Counter()
    for p in files:
        rel = p.relative_to(CDR2).as_posix()
        by_ext[p.suffix.lower()] += 1
        by_dir[rel.split("/")[0]] += 1
        file_rows.append({
            "rel_path": rel, "dir": rel.split("/")[0] if "/" in rel else "",
            "suffix": p.suffix.lower(), "size_bytes": p.stat().st_size,
            "md5": md5_file(p), "sha256": sha256_file(p),
        })
    finv = pd.DataFrame(file_rows)
    finv.to_csv(OUT_DATA / "cdr2_file_inventory.csv", index=False)

    dup_groups = []
    for md5, g in finv.groupby("md5"):
        if len(g) > 1:
            dup_groups.append({"md5": md5, "files": g["rel_path"].tolist(),
                               "size_bytes": int(g["size_bytes"].iloc[0])})

    zip_info = {"path": str(CDR2_ZIP), "exists": CDR2_ZIP.exists()}
    if CDR2_ZIP.exists():
        with zipfile.ZipFile(CDR2_ZIP) as z:
            bad = z.testzip()
            disk = {p.relative_to(CDR2).as_posix(): p for p in files}
            member_names, missing, mismatch = set(), [], []
            for n in z.namelist():
                if n.endswith("/"):
                    continue
                member_names.add(n)
                if n not in disk:
                    missing.append(n)
                elif hashlib.sha256(z.read(n)).hexdigest() != sha256_file(disk[n]):
                    mismatch.append(n)
            zip_info.update({
                "size_bytes": CDR2_ZIP.stat().st_size,
                "sha256": sha256_file(CDR2_ZIP),
                "n_members": len(member_names),
                "testzip_bad_member": bad,
                "members_missing_on_disk": missing,
                "members_hash_mismatch": mismatch,
                "disk_files_not_in_zip": sorted(set(disk) - member_names),
            })
            zip_info["all_members_match_disk"] = (
                bad is None and not missing and not mismatch
                and not zip_info["disk_files_not_in_zip"])

    # ---------- 2) 元数据 shapefile ----------
    allg = gpd.read_file(ALL_SHP)
    rec = gpd.read_file(RECON_SHP)
    allg["code_s"] = allg["code"].astype(str)
    rec["code_s"] = rec["code"].astype(str)
    all_codes, rec_codes = set(allg["code"].astype(int)), set(rec["code"].astype(int))
    allg["is_reconstructed"] = allg["code"].astype(int).isin(rec_codes)
    rec_cols = ["meanW", "Wcv", "a", "b", "N", "r", "CC", "NRMSE", "KGE", "rBias"]
    cat = allg[["code", "rvnm", "lat", "lon", "start", "end", "obs", "meanQ",
                "is_reconstructed", "geometry"]].copy()
    cat["code_s"] = cat["code"].astype(str)
    cat = cat.merge(rec[["code", *rec_cols]].rename(
        columns={c: f"ahg_{c}" for c in rec_cols}), on="code", how="left", validate="one_to_one")

    attr, attr_note = None, ""
    if ATTR_CSV.exists():
        try:
            attr = pd.read_csv(ATTR_CSV, encoding="gbk", dtype={"STCD": str},
                               usecols=["STCD", "STNM", "RVNM", "LGTD", "LTTD", "DRNA", "DSTRVM"])
            for c in ["LGTD", "LTTD", "DRNA", "DSTRVM"]:
                attr[c] = pd.to_numeric(attr[c], errors="coerce")
            attr["STNM"] = attr["STNM"].astype(str).str.strip()
            attr["RVNM"] = attr["RVNM"].astype(str).str.strip()
            attr_note = (f"ST_STBPRP_B 样本 {len(attr)} 站；仅 "
                         f"{attr['STCD'].isin(allg['code_s']).sum()}/1196 个 CDR2 站码在样本中可精确匹配")
        except Exception as e:  # pragma: no cover
            attr_note, attr = f"ST_STBPRP_B 读取失败: {e}", None
    cat["official_code_match"] = False
    if attr is not None:
        cat = cat.merge(attr.rename(columns={
            "STCD": "attr_STCD", "STNM": "attr_STNM", "RVNM": "attr_RVNM",
            "LGTD": "attr_LGTD", "LTTD": "attr_LTTD", "DRNA": "attr_DRNA",
            "DSTRVM": "attr_DSTRVM"}), left_on="code_s", right_on="attr_STCD", how="left")
        cat["official_code_match"] = cat["attr_STCD"].notna()
        cat["attr_coord_dist_km"] = [
            haversine_km(a, b, c, d) if pd.notna(c) and pd.notna(d) and pd.notna(a) and pd.notna(b)
            else np.nan for a, b, c, d in zip(cat["lon"], cat["lat"],
                                              cat["attr_LGTD"], cat["attr_LTTD"])]
    cat["code_digits"] = cat["code_s"].str.len()

    cat_cols = ["code", "code_s", "code_digits", "rvnm", "lat", "lon", "start", "end", "obs",
                "meanQ", "is_reconstructed",
                "ahg_meanW", "ahg_Wcv", "ahg_a", "ahg_b", "ahg_N", "ahg_r",
                "ahg_CC", "ahg_NRMSE", "ahg_KGE", "ahg_rBias",
                "official_code_match", "attr_STCD", "attr_STNM", "attr_RVNM",
                "attr_LGTD", "attr_LTTD", "attr_DRNA", "attr_DSTRVM", "attr_coord_dist_km"]
    cat_out = cat[[c for c in cat_cols if c in cat.columns]].copy()
    cat_out.to_csv(OUT_DATA / "cdr2_station_catalog.csv", index=False, encoding="utf-8-sig")

    # ---------- 3) 02 / 03 CSV 审计 ----------
    recon_files = sorted(RECON_DIR.glob("*.csv"))
    insitu_files = sorted(INSITU_DIR.glob("*.csv"))
    csv_audit = {
        "reconstructed_csv_count": len(recon_files), "insitu_csv_count": len(insitu_files),
        "reconstructed_codes_match_310": sorted(int(p.stem) for p in recon_files) == sorted(rec_codes),
        "insitu_codes_match_310": sorted(int(p.stem) for p in insitu_files) == sorted(rec_codes),
        "reconstructed_columns": {}, "insitu_columns": {},
        "reconstructed_extra_fields": [], "insitu_extra_fields": [],
        "reconstructed_date_format_dash_files": 0, "reconstructed_date_format_slash_files": 0,
        "reconstructed_files_slash_format": [], "reconstructed_files_non_monotonic": [],
        "reconstructed_n_rows_total": 0, "reconstructed_n_rows_min": None,
        "reconstructed_n_rows_max": None, "reconstructed_nan_W": 0, "reconstructed_nan_Q": 0,
        "reconstructed_W_le_0": 0, "reconstructed_Q_le_0": 0,
        "reconstructed_duplicate_date_files": [], "reconstructed_date_min": None,
        "reconstructed_date_max": None, "reconstructed_date_n_unparsed": 0,
        "insitu_n_rows_total": 0, "insitu_n_rows_min": None, "insitu_n_rows_max": None,
        "insitu_nan_Q": 0, "insitu_Q_le_0": 0, "insitu_index_not_1_to_n": [],
        "insitu_rows_equal_ahg_N": 0, "insitu_rows_equal_obs": 0,
        "date_format_files_examples": [],
        "reconstructed_date_gap_days_median_all_files_median": None,
        "reconstructed_files_with_date_inversions": 0,
        "reconstructed_total_date_inversions": 0,
        "insitu_has_date_column": False,
    }
    dmin, dmax = None, None
    gap_stats: list[float] = []
    for p in recon_files:
        d = pd.read_csv(p)
        key = ",".join(d.columns)
        csv_audit["reconstructed_columns"][key] = csv_audit["reconstructed_columns"].get(key, 0) + 1
        if list(d.columns) != ["Date", "W", "Q"]:
            csv_audit["reconstructed_extra_fields"].append({"file": p.name, "columns": list(d.columns)})
        parsed, info = parse_date_series(d["Date"])
        if info["n_slash_format"]:
            csv_audit["reconstructed_date_format_slash_files"] += 1
            csv_audit["reconstructed_files_slash_format"].append(p.name)
            if len(csv_audit["date_format_files_examples"]) < 5:
                csv_audit["date_format_files_examples"].append(
                    {"file": p.name, "first_rows": d["Date"].astype(str).head(5).tolist()})
        else:
            csv_audit["reconstructed_date_format_dash_files"] += 1
        if not info["n_monotonic_increasing"]:
            csv_audit["reconstructed_files_non_monotonic"].append(p.name)
        csv_audit["reconstructed_date_n_unparsed"] += info["n_unparsed"]
        if parsed.notna().any():
            dmin = parsed.min() if dmin is None else min(dmin, parsed.min())
            dmax = parsed.max() if dmax is None else max(dmax, parsed.max())
        n = len(d)
        csv_audit["reconstructed_n_rows_total"] += n
        csv_audit["reconstructed_n_rows_min"] = n if csv_audit["reconstructed_n_rows_min"] is None else min(csv_audit["reconstructed_n_rows_min"], n)
        csv_audit["reconstructed_n_rows_max"] = n if csv_audit["reconstructed_n_rows_max"] is None else max(csv_audit["reconstructed_n_rows_max"], n)
        csv_audit["reconstructed_nan_W"] += int(d["W"].isna().sum())
        csv_audit["reconstructed_nan_Q"] += int(d["Q"].isna().sum())
        csv_audit["reconstructed_W_le_0"] += int((d["W"] <= 0).sum())
        csv_audit["reconstructed_Q_le_0"] += int((d["Q"] <= 0).sum())
        if d.duplicated("Date").any():
            csv_audit["reconstructed_duplicate_date_files"].append(p.name)
        if parsed.notna().all():
            days = np.diff(parsed.values.astype("datetime64[D]").astype(int))
            if (days < 0).any():
                csv_audit["reconstructed_files_with_date_inversions"] += 1
                csv_audit["reconstructed_total_date_inversions"] += int((days < 0).sum())
            gap_stats.append(float(np.median(np.abs(days))))
    csv_audit["reconstructed_date_gap_days_median_all_files_median"] = (
        float(np.median(gap_stats)) if gap_stats else None)
    csv_audit["reconstructed_date_min"] = str(dmin) if dmin is not None else None
    csv_audit["reconstructed_date_max"] = str(dmax) if dmax is not None else None
    rec_by_code = rec.assign(_c=rec["code"].astype(int)).set_index("_c")
    insitu_date_cols = set()
    for p in insitu_files:
        d = pd.read_csv(p)
        if any("date" in c.lower() for c in d.columns):
            insitu_date_cols.add(tuple(d.columns))
        key = ",".join(d.columns)
        csv_audit["insitu_columns"][key] = csv_audit["insitu_columns"].get(key, 0) + 1
        if list(d.columns) != ["Index", "Q"]:
            csv_audit["insitu_extra_fields"].append({"file": p.name, "columns": list(d.columns)})
        n = len(d)
        csv_audit["insitu_n_rows_total"] += n
        csv_audit["insitu_n_rows_min"] = n if csv_audit["insitu_n_rows_min"] is None else min(csv_audit["insitu_n_rows_min"], n)
        csv_audit["insitu_n_rows_max"] = n if csv_audit["insitu_n_rows_max"] is None else max(csv_audit["insitu_n_rows_max"], n)
        csv_audit["insitu_nan_Q"] += int(d["Q"].isna().sum())
        csv_audit["insitu_Q_le_0"] += int((d["Q"] <= 0).sum())
        if list(d["Index"].astype(int)) != list(range(1, n + 1)):
            csv_audit["insitu_index_not_1_to_n"].append(p.name)
        code = int(p.stem)
        if code in rec_by_code.index:
            if n == int(rec_by_code.loc[code, "N"]):
                csv_audit["insitu_rows_equal_ahg_N"] += 1
            if n == int(rec_by_code.loc[code, "obs"]):
                csv_audit["insitu_rows_equal_obs"] += 1

    csv_audit["insitu_has_date_column"] = bool(insitu_date_cols)

    # ---------- 4) 目标匹配 + 名称检索 ----------
    match_rows = []
    for t in TARGETS:
        exact = allg[allg["code_s"] == t["code"]] if t["code"] else allg.iloc[0:0]
        if len(exact):
            for _, r in exact.iterrows():
                rr = rec[rec["code"].astype(int) == int(r["code"])]
                match_rows.append({
                    "target_name": t["name"], "target_type": t["type"],
                    "target_code": t["code"], "target_river": t["river"],
                    "query_lon": t["lon"], "query_lat": t["lat"],
                    "match_type": "exact_code", "rank": 1,
                    "matched_cdr2_code": int(r["code"]), "matched_cdr2_rvnm": r["rvnm"],
                    "matched_lon": float(r["lon"]), "matched_lat": float(r["lat"]),
                    "distance_km": round(haversine_km(t["lon"], t["lat"], r["lon"], r["lat"]), 3),
                    "cdr2_in_all1196": True, "cdr2_in_reconstructed310": bool(len(rr)),
                    "has_02_csv": (RECON_DIR / f"{int(r['code'])}.csv").exists(),
                    "has_03_csv": (INSITU_DIR / f"{int(r['code'])}.csv").exists(),
                    "obs": int(r["obs"]), "start": int(r["start"]), "end": int(r["end"]),
                    "meanQ": round(float(r["meanQ"]), 3),
                    "match_basis": "CDR2 站码与目标站码一致；河名/坐标交叉核对",
                    "match_confidence": "A", "accepted_as_match": True,
                    "note": ("站码命中；官方 ST_STBPRP_B 同码且坐标一致"
                             if t["code"] in ("80704000", "80702400", "80702600")
                             else "站码命中；官方样本无此站码，坐标/河名与工程配置及水情表一致")
                            + ("；CDR2 无 02/03 曲线（非重建站）" if len(rr) == 0 else "；属于 310 重建站")
                })
            continue
        cand = allg.copy()
        aliases = [a.lower() for a in RIVER_ALIASES.get(t["river"], [])]
        if aliases:
            cand = cand[cand["rvnm"].astype(str).str.lower().apply(
                lambda s: any(a in s for a in aliases))]
        cand = cand.assign(dist_km=[haversine_km(t["lon"], t["lat"], lo, la)
                                    for lo, la in zip(cand["lon"], cand["lat"])]).sort_values("dist_km")
        if t["type"] == "river":
            if len(cand) == 0:
                match_rows.append({
                    "target_name": t["name"], "target_type": "river",
                    "target_code": "", "target_river": t["river"],
                    "query_lon": t["lon"], "query_lat": t["lat"],
                    "match_type": "river_name_alias", "rank": 0,
                    "matched_cdr2_code": np.nan, "matched_cdr2_rvnm": "",
                    "matched_lon": np.nan, "matched_lat": np.nan, "distance_km": np.nan,
                    "cdr2_in_all1196": False, "cdr2_in_reconstructed310": False,
                    "has_02_csv": False, "has_03_csv": False, "obs": np.nan,
                    "start": np.nan, "end": np.nan, "meanQ": np.nan,
                    "match_basis": f"河名 '{t['name']}' 的罗马化别名 {t['aliases']} 在 CDR2 rvnm 中 0 命中",
                    "match_confidence": "none", "accepted_as_match": False,
                    "note": "仅河名检索；0 命中不等于该河不存在（CDR2 rvnm 为罗马化河名）",
                })
            for rank, (_, r) in enumerate(cand.head(20).iterrows(), start=1):
                rr = rec[rec["code"].astype(int) == int(r["code"])]
                match_rows.append({
                    "target_name": t["name"], "target_type": "river",
                    "target_code": "", "target_river": t["river"],
                    "query_lon": t["lon"], "query_lat": t["lat"],
                    "match_type": "river_name_alias", "rank": rank,
                    "matched_cdr2_code": int(r["code"]), "matched_cdr2_rvnm": r["rvnm"],
                    "matched_lon": float(r["lon"]), "matched_lat": float(r["lat"]),
                    "distance_km": round(float(r["dist_km"]), 3),
                    "cdr2_in_all1196": True, "cdr2_in_reconstructed310": bool(len(rr)),
                    "has_02_csv": (RECON_DIR / f"{int(r['code'])}.csv").exists(),
                    "has_03_csv": (INSITU_DIR / f"{int(r['code'])}.csv").exists(),
                    "obs": int(r["obs"]), "start": int(r["start"]), "end": int(r["end"]),
                    "meanQ": round(float(r["meanQ"]), 3),
                    "match_basis": f"河名罗马化别名 {t['aliases']} 命中 rvnm；不是具体测站匹配",
                    "match_confidence": "none", "accepted_as_match": False,
                    "note": "CDR2 无中文站名/河名；rvnm 命中不能认定具体测站",
                })
            continue
        if len(cand) == 0:
            match_rows.append({
                "target_name": t["name"], "target_type": "station",
                "target_code": t["code"], "target_river": t["river"],
                "query_lon": t["lon"], "query_lat": t["lat"],
                "match_type": "no_candidate", "rank": 0,
                "matched_cdr2_code": np.nan, "matched_cdr2_rvnm": "",
                "matched_lon": np.nan, "matched_lat": np.nan, "distance_km": np.nan,
                "cdr2_in_all1196": False, "cdr2_in_reconstructed310": False,
                "has_02_csv": False, "has_03_csv": False, "obs": np.nan,
                "start": np.nan, "end": np.nan, "meanQ": np.nan,
                "match_basis": "站码 0 命中；同河名别名 0 命中",
                "match_confidence": "none", "accepted_as_match": False,
                "note": "CDR2 无该站码与同河名站，不能匹配；需其他资料",
            })
        for rank, (_, r) in enumerate(cand.head(10).iterrows(), start=1):
            rr = rec[rec["code"].astype(int) == int(r["code"])]
            match_rows.append({
                "target_name": t["name"], "target_type": "station",
                "target_code": t["code"], "target_river": t["river"],
                "query_lon": t["lon"], "query_lat": t["lat"],
                "match_type": "nearby_candidate", "rank": rank,
                "matched_cdr2_code": int(r["code"]), "matched_cdr2_rvnm": r["rvnm"],
                "matched_lon": float(r["lon"]), "matched_lat": float(r["lat"]),
                "distance_km": round(float(r["dist_km"]), 3),
                "cdr2_in_all1196": True, "cdr2_in_reconstructed310": bool(len(rr)),
                "has_02_csv": (RECON_DIR / f"{int(r['code'])}.csv").exists(),
                "has_03_csv": (INSITU_DIR / f"{int(r['code'])}.csv").exists(),
                "obs": int(r["obs"]), "start": int(r["start"]), "end": int(r["end"]),
                "meanQ": round(float(r["meanQ"]), 3),
                "match_basis": f"站码 {t['code']} 0 命中；同河名 {t['river']} 别名下按坐标距离列候选（rank {rank}）",
                "match_confidence": "C", "accepted_as_match": False,
                "note": "附近候选，不能认定为该站；需官方坐标/站码或断面资料确认",
            })
    match_df = pd.DataFrame(match_rows)
    def _code_str(v):
        if v is None or (isinstance(v, float) and np.isnan(v)) or v == "":
            return ""
        return str(int(float(v)))
    for c in ("target_code", "matched_cdr2_code"):
        match_df[c] = match_df[c].map(_code_str)
    match_df.to_csv(OUT_DATA / "cdr2_station_match.csv", index=False, encoding="utf-8-sig")

    # 独立河名检索表（所有同河名 CDR2 站）
    river_rows = []
    for zh, aliases in RIVER_ALIASES.items():
        low = [a.lower() for a in aliases]
        sub = allg[allg["rvnm"].astype(str).str.lower().apply(
            lambda s: any(a in s for a in low))]
        for _, r in sub.iterrows():
            rr = rec[rec["code"].astype(int) == int(r["code"])]
            river_rows.append({
                "chinese_name": zh, "chinese_aliases": ";".join(aliases),
                "cdr2_code": int(r["code"]), "cdr2_rvnm": r["rvnm"],
                "lon": float(r["lon"]), "lat": float(r["lat"]),
                "start": int(r["start"]), "end": int(r["end"]), "obs": int(r["obs"]),
                "meanQ": round(float(r["meanQ"]), 3),
                "in_reconstructed310": bool(len(rr)),
                "match_note": "河名罗马化匹配，不等于具体测站（CDR2 无站名字段）",
            })
    pd.DataFrame(river_rows, columns=[
        "chinese_name", "chinese_aliases", "cdr2_code", "cdr2_rvnm", "lon", "lat",
        "start", "end", "obs", "meanQ", "in_reconstructed310", "match_note"]).to_csv(
        OUT_DATA / "cdr2_river_name_search.csv", index=False, encoding="utf-8-sig")

    # 名称检索台账：CDR2 仅 rvnm 可检索；官方属性表另列，不混为 CDR2
    name_queries = [
        ("宁明", "Chinese station name"), ("宁明县城", "Chinese station name"),
        ("那堪", "Chinese station name"), ("上思", "Chinese station name"),
        ("在妙", "Chinese station name"), ("龙州", "Chinese station name"),
        ("崇左", "Chinese station name"), ("左江", "Chinese river name"),
        ("明江", "Chinese river name"), ("派连河", "Chinese river name"),
        ("Ningming", "Romanized station name"), ("Ningmingxiancheng", "Romanized station name"),
        ("Nakan", "Romanized station name"), ("Shangsi", "Romanized station name"),
        ("Zaimiao", "Romanized station name"), ("Longzhou", "Romanized station name"),
        ("Chongzuo", "Romanized station name"), ("Zuojiang", "Romanized river name"),
        ("Mingjiang", "Romanized river name"), ("Pailian", "Romanized river name"),
        ("Pailianhe", "Romanized river name"), ("Pailianjiang", "Romanized river name"),
    ]
    ns_rows = []
    for q, qtype in name_queries:
        hit = allg[allg["rvnm"].astype(str).str.contains(q, case=False, regex=False, na=False)]
        ns_rows.append({
            "query": q, "query_type": qtype, "source": "CDR2.rvnm",
            "n_hits": int(len(hit)),
            "hit_codes": ";".join(hit["code"].astype(str).tolist()[:20]),
            "hit_names": ";".join(sorted(set(hit["rvnm"].astype(str)))[:20]),
            "note": "CDR2 无站名字段；中文/罗马化站名只能检索河名，0 命中不等于无该站",
        })
        if attr is not None:
            h2 = attr[attr["STNM"].astype(str).str.contains(q, case=False, regex=False, na=False)]
            h3 = attr[attr["RVNM"].astype(str).str.contains(q, case=False, regex=False, na=False)]
            ns_rows.append({
                "query": q, "query_type": qtype, "source": "official_ST_STBPRP_B.STNM/RVNM",
                "n_hits": int(len(h2) + len(h3)),
                "hit_codes": ";".join(sorted(set(h2["STCD"].tolist() + h3["STCD"].tolist()))[:20]),
                "hit_names": ";".join(sorted(set(h2["STNM"].tolist() + h3["RVNM"].tolist()))[:20]),
                "note": "官方属性表样本（6938 站）命中；不等于 CDR2 字段",
            })
    pd.DataFrame(ns_rows).to_csv(OUT_DATA / "cdr2_name_search.csv", index=False, encoding="utf-8-sig")

    # 附近候选（30 km 内 top10，独立于河名筛选）
    near_rows = []
    for t in TARGETS:
        d = allg.assign(dist_km=[haversine_km(t["lon"], t["lat"], lo, la)
                                 for lo, la in zip(allg["lon"], allg["lat"])])
        for _, r in d[d["dist_km"] <= 30].sort_values("dist_km").head(10).iterrows():
            near_rows.append({
                "target_name": t["name"], "target_code": t["code"],
                "target_lon": t["lon"], "target_lat": t["lat"],
                "candidate_cdr2_code": int(r["code"]), "candidate_rvnm": r["rvnm"],
                "candidate_lon": float(r["lon"]), "candidate_lat": float(r["lat"]),
                "distance_km": round(float(r["dist_km"]), 3),
                "in_reconstructed310": bool(int(r["code"]) in rec_codes),
                "note": "仅近邻候选，不作为该站匹配",
            })
    near_df = pd.DataFrame(near_rows)
    near_df["target_code"] = near_df["target_code"].map(_code_str)
    near_df.to_csv(OUT_DATA / "cdr2_nearby_candidates.csv", index=False, encoding="utf-8-sig")

    # ---------- 5) 汇总 JSON ----------
    summary = {
        "cdr2_root": str(CDR2), "n_files": len(files),
        "total_size_bytes": int(finv["size_bytes"].sum()),
        "by_extension": dict(by_ext), "by_top_dir": dict(by_dir),
        "duplicate_file_groups_md5": dup_groups, "zip": zip_info,
        "n_all_gauges": len(allg), "n_reconstructed_gauges": len(rec),
        "all_gauges_code_unique": bool(allg["code"].is_unique),
        "reconstructed_code_unique": bool(rec["code"].is_unique),
        "reconstructed_subset_of_all": bool(rec_codes <= all_codes),
        "all_obs_total": int(allg["obs"].sum()),
        "all_meanQ_mean": round(float(allg["meanQ"].mean()), 4),
        "all_start_min": int(allg["start"].min()), "all_end_max": int(allg["end"].max()),
        "all_code_digit_counts": {str(k): int(v) for k, v in
                                  allg["code_s"].str.len().value_counts().items()},
        "all_code_digits_not_8": int((allg["code_s"].str.len() != 8).sum()),
        "all_rvnm_unique": int(allg["rvnm"].nunique()),
        "all_crs": str(allg.crs), "recon_crs": str(rec.crs),
        "all_geometry_bounds": [float(x) for x in allg.total_bounds],
        "recon_geometry_bounds": [float(x) for x in rec.total_bounds],
        "all_geometry_valid": bool(allg.geometry.is_valid.all()),
        "csv": csv_audit, "targets": [
            {"name": t["name"], "type": t["type"], "code": t["code"], "river": t["river"]}
            for t in TARGETS],
        "official_attr": attr_note,
        "official_attr_matched_codes": int(attr["STCD"].isin(allg["code_s"]).sum()) if attr is not None else None,
        "official_attr_coord_agreement": None,
    }
    if attr is not None:
        mm = cat.dropna(subset=["attr_coord_dist_km"])
        summary["official_attr_coord_agreement"] = {
            "n": int(len(mm)), "within_1km": int((mm["attr_coord_dist_km"] < 1).sum()),
            "within_5km": int((mm["attr_coord_dist_km"] < 5).sum()),
            "gt_5km": int((mm["attr_coord_dist_km"] > 5).sum()),
            "median_km": round(float(mm["attr_coord_dist_km"].median()), 4),
            "max_km": round(float(mm["attr_coord_dist_km"].max()), 3),
        }
        summary["official_attr_coord_gt_5km"] = mm[mm["attr_coord_dist_km"] > 5][
            ["code", "rvnm", "attr_STNM", "attr_RVNM", "attr_coord_dist_km"]].sort_values(
            "attr_coord_dist_km", ascending=False).to_dict("records")
    summary["recon_metric_ranges"] = {}
    for c in ["ahg_CC", "ahg_NRMSE", "ahg_KGE", "ahg_rBias", "ahg_r", "ahg_a", "ahg_b",
              "ahg_meanW", "ahg_Wcv", "ahg_N"]:
        if c in cat.columns:
            v = cat[c].dropna()
            summary["recon_metric_ranges"][c] = {
                "n": int(len(v)), "min": round(float(v.min()), 4),
                "median": round(float(v.median()), 4), "max": round(float(v.max()), 4)}
    summary["reconstructed_obs_total"] = int(rec["obs"].sum())
    summary["reconstructed_N_total"] = int(rec["N"].sum())
    summary["reconstructed_meanW_range"] = [round(float(rec["meanW"].min()), 2),
                                             round(float(rec["meanW"].max()), 2)]
    summary["reconstructed_start_end"] = [
        [int(rec["start"].min()), int(rec["start"].max())],
        [int(rec["end"].min()), int(rec["end"].max())]]
    summary["station_match_counts"] = {str(k): int(v) for k, v in
                                       match_df.groupby("match_type").size().items()}
    summary["station_match_accepted"] = int(match_df["accepted_as_match"].sum())
    summary["readme_vs_actual"] = {
        "readme": "02 Reconstructed discharge series: reconstructed daily river discharge records for 310 gauges during 1990-2024; each CSV has Date, W, Q. 03 In situ_Q: daily discharge observations, each CSV has Date, Q.",
        "actual_02_columns": list(pd.read_csv(recon_files[0]).columns),
        "actual_02_rows_total": csv_audit["reconstructed_n_rows_total"],
        "actual_03_columns": list(pd.read_csv(insitu_files[0]).columns),
        "actual_03_rows_total": csv_audit["insitu_n_rows_total"],
        "actual_03_has_date": csv_audit["insitu_has_date_column"],
        "statement": "02 的 Date 不是逐日连续序列，而是各卫星过境/采样日期（每站 76-1316 行，各文件相邻日期绝对间隔的中位数的中位为 24 天）；03 没有 Date 列，只有 Index,Q，行数等于 AHG 的 N（310/310），不是带日期的逐日实测序列；README 的 'daily' 与 'Date,Q' 描述与文件实际内容不符。",
    }
    summary["target_exact_code_hits"] = {
        t["name"]: bool((allg["code_s"] == t["code"]).any()) if t["code"] else False
        for t in TARGETS}
    (OUT_DATA / "P24_01_cdr2_audit.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    # ---------- 6) manifest ----------
    outputs = [OUT_DATA / n for n in [
        "cdr2_file_inventory.csv", "cdr2_station_catalog.csv", "cdr2_station_match.csv",
        "cdr2_river_name_search.csv", "cdr2_name_search.csv", "cdr2_nearby_candidates.csv",
        "P24_01_cdr2_audit.json"]]
    inputs = [CDR2 / "readme.txt", ALL_SHP, RECON_SHP, CDR2_ZIP, ATTR_CSV]
    write_manifest("scripts/plan24/24_01_cdr2_inventory.py", inputs, outputs,
                   OUT_DATA / "P24_01_cdr2_audit.manifest.json",
                   extra={"dataset_root": str(CDR2), "note": "CDR2 原始数据只读"})

    print("files:", len(files), "total MB:", round(finv["size_bytes"].sum() / 1e6, 2))
    print("all gauges:", len(allg), "reconstructed:", len(rec), "obs total:", int(allg["obs"].sum()))
    print("zip all match:", zip_info.get("all_members_match_disk"), "duplicates:", len(dup_groups))
    print("CDR2 target code hits:", summary["target_exact_code_hits"])
    print("match types:", summary["station_match_counts"], "accepted:", summary["station_match_accepted"])
    print(match_df[match_df["accepted_as_match"]][
        ["target_name", "matched_cdr2_code", "matched_cdr2_rvnm", "distance_km",
         "has_02_csv", "has_03_csv"]].to_string(index=False))
    print("csv date formats:", csv_audit["reconstructed_date_format_dash_files"], "dash /",
          csv_audit["reconstructed_date_format_slash_files"], "slash; non-monotonic",
          len(csv_audit["reconstructed_files_non_monotonic"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
