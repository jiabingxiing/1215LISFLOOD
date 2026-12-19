#!/usr/bin/env python3
"""P24R1-04：GF-3 原始产品溯源与时间审计。

输出：
  data/processed/plan24_r1/gf3_product_inventory.csv
  data/processed/plan24_r1/gf3_time_evidence.csv
  data/processed/plan24_r1/P24R1_04_GF3_metadata_fields.json
  data/processed/plan24_r1/P24R1_04_E1_timestamp_alignment.csv
  reports/plan24_r1/P24R1_04_GF3_acquisition_time_audit.md
  reports/plan24_r1/manifests/P24R1_04_metadata_audit_manifest.json
  reports/plan24_r1/P24R1_04_GF3_provenance_manifest.json

不重命名、不移动原始 GF-3 产品；时间无法恢复时只记录日期与不确定性区间。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lfp.diagnostics.plan24_r1.manifest import (  # noqa: E402
    OUT_DATA, OUT_REPORTS, load_config, md_table, sha256_file, write_manifest,
)
from lfp.diagnostics.plan24_r1.gf3_metadata import (  # noqa: E402
    e1_time_alignment, filename_date, product_record, scene_audit,
)
from lfp.diagnostics.plan24_r1.manifest import git_commit  # noqa: E402

GF3 = Path("/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/"
           "2d_hydro_project/data/raw/ningming_validation/淹没深度验证数据-崇左宁明县")
LEGACY = Path("/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/"
              "2d_hydro_project/flood_visualization/data/processed/assets/sar/"
              "ningming_gf3_20260824.json")
BEFORE = GF3 / "宁明县8月6日SAR影像.tif"
AFTER = GF3 / "宁明县8月24日SAR.tif"


def main() -> int:
    OUT_DATA.mkdir(parents=True, exist_ok=True)
    (OUT_REPORTS / "manifests").mkdir(parents=True, exist_ok=True)
    cfg = load_config("gf3_processing.yaml")

    # ---- 1. 原始交付目录全量清单 ----
    files = sorted([p for p in GF3.rglob("*") if p.is_file()])
    recs = []
    for p in files:
        r = product_record(p)
        r["scene_date_label"] = filename_date(p.name)
        r["sha256"] = sha256_file(p)
        recs.append(r)
    df = pd.DataFrame(recs)
    inv_path = OUT_DATA / "gf3_product_inventory.csv"
    df.drop(columns=["tiff_tags", "image_structure", "band_tags", "sidecar",
                     "time_fields"], errors="ignore").to_csv(
        inv_path, index=False, encoding="utf-8-sig")

    # 全字段（含 XML 叶节点）落 JSON
    meta_fields = {
        "inventory": [r for r in recs],
        "xml_time_fields": [],
        "sidecar_xml_fields": {},
    }
    for p in sorted(GF3.glob("*.xml")) + sorted(GF3.glob("*.shp.xml")):
        from lfp.diagnostics.plan24_r1.gf3_metadata import read_xml_fields, time_like_fields
        fields = read_xml_fields(p)
        meta_fields["sidecar_xml_fields"][p.name] = fields[:2000]
        for f in time_like_fields(fields):
            meta_fields["xml_time_fields"].append({**f, "source_file": p.name})
    meta_path = OUT_DATA / "P24R1_04_GF3_metadata_fields.json"
    meta_path.write_text(json.dumps(meta_fields, ensure_ascii=False, indent=1),
                         encoding="utf-8")

    before = scene_audit([product_record(BEFORE)], "2026-08-06")
    after = scene_audit([product_record(AFTER)], "2026-08-24")

    # 时间证据表
    ev = []
    for sc, label in ((before, "before"), (after, "after")):
        ev.append(dict(
            label=label, date_label=sc.get("date_label"),
            filename=sc.get("file"),
            acquisition_start_utc=sc.get("acquisition_start_utc"),
            acquisition_end_utc=sc.get("acquisition_end_utc"),
            scene_center_time_utc=sc.get("scene_center_time_utc"),
            local_time=sc.get("local_time"),
            time_source=sc.get("time_source"), time_precision=sc.get("time_precision"),
            uncertainty_window_hours=cfg["acquisition_time"]["uncertainty_window_hours"],
            uncertainty_basis=cfg["acquisition_time"]["uncertainty_basis"],
            metadata_xml_present=sc["metadata_available"]["meta_xml"],
            time_in_tiff_tags=sc["metadata_available"]["time_in_tiff_tags"],
            time_in_sidecar=sc["metadata_available"]["time_in_sidecar"],
            evidence_grade="C (仅文件名日期 + 旧项目约定)",
            comparable_risk=sc["comparable_risk"],
        ))
    ev_path = OUT_DATA / "gf3_time_evidence.csv"
    pd.DataFrame(ev).to_csv(ev_path, index=False, encoding="utf-8-sig")

    # 与 E1、官方峰值、SWOT 对齐
    align = pd.DataFrame(e1_time_alignment())
    align.to_csv(OUT_DATA / "P24R1_04_E1_timestamp_alignment.csv",
                 index=False, encoding="utf-8-sig")

    # 溯源 manifest（原始产品哈希 + 软件）
    prov = dict(
        plan="PLAN24-R1", generated_by="scripts/plan24_r1/24r1_04_gf3_metadata_audit.py",
        git_commit=git_commit(),
        raw_delivery=str(GF3),
        original_files=[dict(path=r["path"], size=r["size_bytes"], sha256=r["sha256"])
                        for r in recs if r.get("is_dir") is not True],
        legacy_project_json=dict(path=str(LEGACY), exists=LEGACY.exists(),
                                 sha256=sha256_file(LEGACY) if LEGACY.exists() else None),
        scenes=dict(before_0806=before, after_0824=after),
        time_conclusion=(
            "两期 GF-3 均只有文件名日期；交付目录无 *.meta.xml / incidence.xml / RPC / "
            "轨道文件；TIFF 标签、TFW、aux.xml(统计) 与 SHP 的 ArcGIS 元数据只给出"
            "2026-09-04 的处理日期，不是获取时间。精确 acquisition time 不可恢复；"
            "旧项目 2026-08-24 08:00 本地 ±6 h 仅为不确定性假设（非观测精度），"
            "本轮以日期级时间窗处理，不选择使 CSI 最高的时刻。"),
        original_modified=False,
        legacy_difference_shp_copy=True,
        legacy_difference_shp_note=(
            "GF3_8月6_24日水体淹没范围 与 8/24 水体 SHP 由同一 Clip+Erase 链在 "
            "2026-09-04 生成；差值 SHP 的 type=second 是 8/24 水体副本，不是真差分。"),
    )
    prov_path = OUT_REPORTS / "P24R1_04_GF3_provenance_manifest.json"
    prov_path.write_text(json.dumps(prov, ensure_ascii=False, indent=2), encoding="utf-8")

    # ---- 报告 ----
    L = []
    L.append("# P24R1-04 GF-3 原始产品溯源与获取时间审计\n")
    L.append("本报告只依据本地交付文件与公开发布记录；不对原始产品重命名、移动或改写。"
             "工具：`src/lfp/diagnostics/plan24_r1/gf3_metadata.py`，"
             "脚本：`scripts/plan24_r1/24r1_04_gf3_metadata_audit.py`。\n")
    L.append("## 1. 原始交付清单\n")
    L.append(f"目录：`{GF3}`\n\n共 {len(files)} 个文件；逐文件大小与 SHA256 见 "
             "`data/processed/plan24_r1/gf3_product_inventory.csv`。\n")
    L.append(md_table([
        dict(文件="宁明县8月6日SAR影像.tif", 大小_mb=round(BEFORE.stat().st_size / 1e6, 1),
             尺寸=f"{before['width']}×{before['height']}",
             类型=str(before["dtype"]), 日期标签=before["date_label"]),
        dict(文件="宁明县8月24日SAR.tif", 大小_mb=round(AFTER.stat().st_size / 1e6, 1),
             尺寸=f"{after['width']}×{after['height']}",
             类型=str(after["dtype"]), 日期标签=after["date_label"]),
        dict(文件="GF3_8月6日水体_宁明县.shp", 大小_mb=None, 尺寸="矢量",
             类型="water mask (value)", 日期标签="2026-08-06"),
        dict(文件="GF3_8月24日水体_宁明县.shp", 大小_mb=None, 尺寸="矢量",
             类型="water type=second", 日期标签="2026-08-24"),
        dict(文件="GF3_8月6_24日水体淹没范围_宁明县.shp", 大小_mb=None, 尺寸="矢量",
             类型="suspect difference", 日期标签="2026-08-06/24"),
    ]))
    L.append("\n## 2. 元数据可得性与时间结论\n")
    L.append(
        "- 交付目录仅有 TIFF、TFW、`.tif.aux.xml`（GDAL/ArcGIS 统计数据）、`.ovr`、"
        "`.vat.dbf`、SHP 及其 `.shp.xml`（ArcGIS 处理记录）。**没有** `*.meta.xml`、"
        "`*.incidence.xml`、RPC、轨道或缩略图文件。\n"
        "- TIFF 标签只有 `AREA_OR_POINT=Area`、`DataType=Generic`、统计量；"
        "没有获取时间。`.aux.xml` 的 Histograms 是像元值直方图，不是时间。\n"
        "- SHP 的 `.shp.xml` 只记录 2026-09-04 的 Clip/Erase/ExportFeatures 处理时间；"
        "这是二次处理日期，不是 SAR 成像时间。\n"
        "- 两期 acquire time **不可恢复**。唯一可用时间证据是文件名日期（2026-08-06、"
        "2026-08-24），精度=date_only。旧项目登记 2026-08-24 08:00 本地 ±6 h 仅为"
        "不确定性假设（`ningming_gf3_20260824.json`），**不是观测精度**。\n"
        "- 因此本轮不报告精确过境时刻；时间窗检验用日期级时间窗（见 P24R1-06 协议）。")
    L.append("\n## 3. 成像属性与可比性\n")
    L.append(
        "- 单波段 uint8，DN 0–254；0 占约 46%（8/6 44,416,904 像元）与 42%（8/24），"
        "0 被当作 NoData/无效，但**没有** nodata 标记；255 也存在（8/6 约 75 万像元），"
        "需在掩膜处理中单独识别。\n"
        "- 极化、成像模式、入射角、观测方向、处理级别、辐射定标、几何校正状态均"
        "**未记录**（NOT_RECORDED/UNKNOWN）。两期虽同为同一交付目录的单波段 uint8、"
        "同 CRS/分辨率/宽度（10870 列），但不能证明同模式、同极化或相近入射角，"
        "**固定阈值比较强度的可比性风险必须保留**；因此在 P24R1-05 中只做阈值敏感性，"
        "不把单阈值当唯一真值。\n"
        "- 8/6 有 8780 行、8/24 有 11249 行；北界一致（22.3779°N）、西/东界一致；"
        "8/24 向南多 3.55 km（更覆盖下游），8/6 缺少该南段。共同有效区由两期"
        "`raw>0` 取交（P24R1-05）。")
    L.append("\n## 4. 8/6→8/24 差值 SHP 的内部来源\n")
    L.append(
        "SHPXML 处理链直接显示：\n\n"
        "1. `Clip GF3-8月24日水体 宁明县-行政边界`（2026-09-04 11:12:18）\n"
        "2. `Erase GF3_8月24日水体 GF3_8月6日水体`（2026-09-04 11:13:28）\n"
        "3. `ExportFeatures GF3_8月6_24日水体淹没范围 → GF3_8月24日水体_宁明县.shp`"
        "（2026-09-04 11:36:57）\n\n"
        "而所谓“8月6_24日水体淹没范围”的 SHP 自身的 `.shp.xml` 也记录同一 Clip + Erase"
        " 链（11:13:28 / 11:36:21）。这解释了 P24-01 发现的“差值 SHP 与 8/24 水体 SHP "
        "逐要素相同（7,924 个 type='second'，面积约 130.1 km²）”：它不是 8/6—8/24 "
        "差分，而是 8/24 水体剪除 8/6 水体后再被覆盖导出到 8/24 命名文件的副本。"
        "**本轮不使用该 SHP 作为差分**，全部从两期原始 TIFF 重新生成。")
    L.append("\n## 5. 与 E1 / 官方峰值 / SWOT 的时间对齐\n")
    L.append(md_table(align.to_dict("records")))
    L.append("\n要点：GF-3 2 期只有日期；E1 宁明小时表峰值 8/24 23:00 与官方实测 "
             "8/25 00:40 相差 1 h40 min（不同时间定义，不自动修正）；E1 无县城/那堪逐时"
             "序列，县城只有官方峰值 8/25 07:30；SWOT 过境时刻来自文件名/DBF UTC，"
             "与 E1 期间存在 8 月的 pass（见 SWOT 审计）。")
    L.append("\n## 6. 主要结论与限制\n")
    L.append(
        "1. 精确 acquisition time：**不可恢复**（停止条件触发），只保留日期与 ±6 h "
        "来源明确的不确定性假设；不编造具体时刻。\n"
        "2. 原产品未被改名/移动；全部哈希见 provenance manifest。\n"
        "3. 两期可比性风险（模式/极化/入射角未知）已登记；分类必须做阈值敏感性。\n"
        "4. 差值 SHP 已确认是 8/24 的副本链；P24R1-05 重新生成独立掩膜与差分。\n"
        "5. E1 时间轴与公开峰值的 1 h40 min 差异不自动修正；GF-3 时刻不选 CSI 最优。")
    report = "\n".join(L) + "\n"
    rep_path = OUT_REPORTS / "P24R1_04_GF3_acquisition_time_audit.md"
    rep_path.write_text(report, encoding="utf-8")

    write_manifest(
        "scripts/plan24_r1/24r1_04_gf3_metadata_audit.py",
        [BEFORE, AFTER, GF3 / "GF3_8月6日水体_宁明县.shp",
         GF3 / "GF3_8月24日水体_宁明县.shp",
         GF3 / "GF3_8月6_24日水体淹没范围_宁明县.shp", LEGACY,
         ROOT / "config/experiments/plan24_r1/gf3_processing.yaml"],
        [inv_path, ev_path, meta_path,
         OUT_DATA / "P24R1_04_E1_timestamp_alignment.csv", prov_path, rep_path],
        OUT_REPORTS / "manifests/P24R1_04_metadata_audit_manifest.json",
        extra=dict(acquisition_time_available=False,
                   time_precision="date_only",
                   uncertainty_window_hours=6,
                   source_of_uncertainty="旧项目约定，不是观测精度",
                   original_files_modified=False,
                   suspect_difference_shp_used=False))
    print("wrote", inv_path, ev_path, rep_path)
    print(prov["time_conclusion"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
