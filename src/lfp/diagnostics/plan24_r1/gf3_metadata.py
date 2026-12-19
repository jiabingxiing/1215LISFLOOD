"""P24R1-04：GF-3 产品元数据/时间审计工具。

原则：不预设 XML 节点名；先完整保存原始字段，再映射统一字段；只靠文件名日期时
不得构造精确时刻；所有时间同时保存 UTC 与 Asia/Shanghai。
"""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import rasterio

TZ_CST = "Asia/Shanghai"


# --------------------------------------------------------------------------
# 时间工具
# --------------------------------------------------------------------------
def parse_iso_utc(s: str) -> datetime | None:
    """解析 ISO 时间字符串（Z 或偏移）；naive 视为未知时区返回 None。"""
    if not s:
        return None
    t = str(s).strip()
    if t.endswith("Z"):
        t = t[:-1] + "+00:00"
    try:
        d = datetime.fromisoformat(t)
    except ValueError:
        return None
    if d.tzinfo is None:
        return None
    return d


def to_cst(d: datetime | None) -> str | None:
    if d is None:
        return None
    from zoneinfo import ZoneInfo
    return d.astimezone(ZoneInfo(TZ_CST)).isoformat(timespec="seconds")


def to_utc(d: datetime | None) -> str | None:
    if d is None:
        return None
    return d.astimezone(timezone.utc).isoformat(timespec="seconds")


def filename_date(name: str, year_prefix: str = "2026") -> str | None:
    """从文件名提取可识别的日期（仅用于交叉验证，不据此构造时刻）。"""
    pats = [re.compile(r"(20\d{2})[-_]?([01]\d)[-_]?([0-3]\d)"),
            re.compile(r"(\d{1,2})月(\d{1,2})日")]
    m = pats[1].search(name)
    if m:
        return f"{year_prefix}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"
    m = pats[0].search(name)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    return None


# --------------------------------------------------------------------------
# 元数据提取（完整保存）
# --------------------------------------------------------------------------
def read_xml_fields(path: Path) -> list[dict]:
    """递归提取 XML 全部叶节点字段（path, tag, value），不假定节点名。"""
    out: list[dict] = []
    try:
        tree = ET.parse(path)
    except Exception as exc:
        return [{"xml": str(path), "path": "", "tag": "__parse_error__",
                 "value": str(exc)}]
    root = tree.getroot()

    def walk(node, prefix):
        tag = node.tag.split("}")[-1]
        p = f"{prefix}/{tag}" if prefix else tag
        children = list(node)
        txt = (node.text or "").strip()
        if txt:
            out.append({"xml": str(path), "path": p, "tag": tag,
                        "attr": dict(node.attrib), "value": txt})
        for k, v in node.attrib.items():
            out.append({"xml": str(path), "path": f"{p}@{k}", "tag": tag,
                        "attr": {}, "value": v})
        for ch in children:
            walk(ch, p)

    walk(root, "")
    return out


def time_like_fields(fields: list[dict]) -> list[dict]:
    """按字段名/值格式识别时间相关字段（含坐标元数据创建时间，明确区分）。"""
    out = []
    for f in fields:
        tag = f["tag"].lower()
        val = str(f["value"])
        if any(k in tag for k in ("date", "time", "crea", "mod", "sync")) or \
                re.search(r"20\d{2}[-/]\d{2}[-/]\d{2}", val) or \
                re.fullmatch(r"\d{8}", val) or \
                re.fullmatch(r"\d{6}\d{2}(\.\d+)?", val):
            out.append(f)
    return out


def tiff_metadata(path: Path) -> dict:
    """TIFF 自身元数据（不含几何/时间以外的推断）。"""
    with rasterio.open(path) as ds:
        tags = {k: str(v) for k, v in ds.tags().items()}
        bands = []
        for i in range(1, ds.count + 1):
            bands.append({"band": i, "tags": {k: str(v) for k, v in ds.tags(i).items()},
                          "dtype": ds.dtypes[i - 1]})
        return dict(
            path=str(path), width=ds.width, height=ds.height, count=ds.count,
            dtypes=list(ds.dtypes), crs=ds.crs.to_string() if ds.crs else None,
            transform=list(ds.transform)[:6], bounds=list(ds.bounds),
            nodata=ds.nodata, tags=tags, bands=bands,
            image_structure={k: str(v) for k, v in ds.tags(ns="IMAGE_STRUCTURE").items()},
        )


def sidecar_metadata(tif_path: Path) -> dict:
    """TFW 与 .aux.xml（ArcGIS 统计）等伴随文件。"""
    out = {}
    tfw = tif_path.with_suffix(".tfw")
    if tfw.exists():
        vals = [float(x) for x in tfw.read_text().split()]
        out["tfw"] = dict(values=vals, path=str(tfw),
                          note="tfw 6 值: A,D,B,E,C,F（像素尺寸/旋转/左上角）")
    aux = Path(str(tif_path) + ".aux.xml")
    if aux.exists():
        out["aux_xml_xpath_fields"] = read_xml_fields(aux)[:400]
    return out


def sidecar_time_fields(tif_path: Path) -> list[dict]:
    """在 .aux.xml 和同目录 *.shp.xml 中查找任何时间字段。"""
    found = []
    for p in [Path(str(tif_path) + ".aux.xml"),
              *tif_path.parent.glob("*.shp.xml")]:
        if p.exists():
            for f in time_like_fields(read_xml_fields(p)):
                f["source_file"] = p.name
                found.append(f)
    return found


def product_record(path: Path, tif_path: Path | None = None) -> dict:
    """单个 GF-3 文件记录（原始交付目录）。"""
    rec = dict(path=str(path), filename=path.name, suffix=path.suffix.lower(),
               size_bytes=path.stat().st_size,
               is_dir=path.is_dir())
    if path.suffix.lower() in (".tif", ".tiff"):
        try:
            m = tiff_metadata(path)
            rec.update({k: m[k] for k in ("width", "height", "count", "dtypes",
                                          "crs", "bounds", "nodata", "transform")})
            rec["tiff_tags"] = m["tags"]
            rec["image_structure"] = m["image_structure"]
            rec["band_tags"] = m["bands"]
            rec["sidecar"] = sidecar_metadata(path)
            rec["time_fields"] = sidecar_time_fields(path)
            rec["is_sar"] = True
        except Exception as exc:  # pragma: no cover
            rec["read_error"] = str(exc)
    return rec


# --------------------------------------------------------------------------
# 场景级审计
# --------------------------------------------------------------------------
def scene_audit(records: list[dict], label: str) -> dict:
    """从 TIFF 记录汇总场景级属性，并明确时间可得性。"""
    tifs = [r for r in records if r.get("is_sar")]
    out = dict(label=label, n_tif=len(tifs))
    if not tifs:
        out["status"] = "no_tif"
        return out
    r = tifs[0]
    # 时间：检查 TIFF tags / sidecar / 文件名
    possible_times = []
    for band in r.get("band_tags", []):
        for k, v in band.get("tags", {}).items():
            if any(x in k.lower() for x in ("time", "date")) or \
                    re.search(r"20\d{2}[-/]\d{2}[-/]\d{2}", str(v)):
                possible_times.append(dict(where="band_tag", key=k, value=v))
    for k, v in (r.get("tiff_tags") or {}).items():
        if any(x in k.lower() for x in ("time", "date")):
            possible_times.append(dict(where="tiff_tag", key=k, value=v))
    sem = r.get("time_fields", []) or []
    out.update(
        file=r["filename"], size_bytes=r["size_bytes"], width=r["width"],
        height=r["height"], dtype=r.get("dtypes"),
        crs=r.get("crs"), bounds=r.get("bounds"), nodata=r.get("nodata"),
        polarization_mode="NOT_RECORDED (single-band uint8 DN, no polarization metadata)",
        imaging_mode="NOT_RECORDED", incidence_angle="NOT_RECORDED",
        processing_level="NOT_RECORDED (GeoTIFF water/backscatter product only)",
        radiometric_calibration="UNKNOWN (DN 0-254, no calibration XML)",
        geometric_correction="UNKNOWN (raster georeferenced to EPSG:4326)",
        orbit_direction="NOT_RECORDED",
        time_fields_in_tiff=[t for t in possible_times if t["where"] == "tiff_tag"],
        time_fields_in_sidecar=sem,
        acquisition_start_utc=None, acquisition_end_utc=None,
        scene_center_time_utc=None, local_time=None,
        time_source="filename date only" if filename_date(r["filename"]) else "none",
        time_precision="date_only",
        date_label=filename_date(r["filename"]),
        metadata_available=dict(
            meta_xml=False, incidence_xml=False, rpc=False, orbit_file=False,
            time_in_tiff_tags=bool(possible_times),
            time_in_sidecar=bool(sem),
            note="交付目录仅含 TIFF/TFW/aux.xml(统计)/SHP；没有 *.meta.xml、incidence.xml、RPC 或轨道文件"),
        comparable_risk=(
            "两期均为同目录交付的单波段 uint8 DN、同 CRS/分辨率/宽度，但成像模式、极化、"
            "入射角、处理等级与轨道方向均无元数据；不能证明同模式/同极化/相近入射角，"
            "固定阈值逐像元比较强度存在可比性风险。"),
        sar_metadata_has_acquisition_time=False,
    )
    return out


def e1_time_alignment(public_peaks: dict | None = None) -> list[dict]:
    """GF-3 / E1 小时表 / 官方峰值 / SWOT 过境 的时间对齐表。"""
    from zoneinfo import ZoneInfo
    cst = ZoneInfo(TZ_CST)
    rows = []
    def add(**kw):
        rows.append(kw)

    add(source="GF-3 scene label 2026-08-06", kind="date_only",
        time_local="2026-08-06", time_utc=None,
        precision="date_only", note="文件名日期；不是过境时刻；窗口=整日未知")
    add(source="GF-3 scene label 2026-08-24", kind="date_only",
        time_local="2026-08-24", time_utc=None,
        precision="date_only", note="文件名日期；不是过境时刻；旧项目约定 08:00±6h 仅为假设")
    add(source="E1 Excel hourly table 宁明 peak", kind="hourly",
        time_local="2026-08-24 23:00", time_utc="2026-08-24 15:00",
        precision="1 h (整点)", note="E1 小时表最大值；与公开 00:40 差 1 h40 min，不自动修正")
    add(source="Official/public 宁明 peak", kind="instant",
        time_local="2026-08-25 00:40", time_utc="2026-08-24 16:40",
        precision="10 min (公开表述)", note="广西水利厅/政府网公开峰现")
    add(source="Official/public 宁明县城 peak", kind="instant",
        time_local="2026-08-25 07:30", time_utc="2026-08-24 23:30",
        precision="10 min (公开表述)", note="仅官方峰值；E1 无连续小时过程")
    add(source="Official/public 龙州 peak", kind="instant",
        time_local="2026-08-25 03:10", time_utc="2026-08-24 19:10",
        precision="10 min (公开表述)", note="左江龙州站，下游边界参考")
    add(source="E1 simulation window start/end", kind="hourly",
        time_local="2026-08-20 00:00 → 2026-08-27 00:00",
        time_utc="2026-08-19 16:00 → 2026-08-26 16:00",
        precision="1 h", note="E1 事件窗口（Asia/Shanghai）")
    add(source="SWOT 2026 passes (E1-period candidates)", kind="date_only",
        time_local="2026-08-01..2026-08-27", time_utc=None,
        precision="pass time in filename (UTC)",
        note="Reach/Node 文件 time_str 为 UTC 过境时刻；与 GF-3 日期同日者见 P24R1_SWOT_field_audit.md")
    return rows
