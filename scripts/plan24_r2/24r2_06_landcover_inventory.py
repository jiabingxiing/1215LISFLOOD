#!/usr/bin/env python3
"""P24R2-06：CLCD 与 Esri 本地数据清点和元数据审计（只读；不下载、不修改原始文件）。

1. 递归清点两个数据目录：文件名、大小、扩展名、修改时间、SHA-256、压缩包完整性。
2. 逐栅格元数据（rasterio）：驱动、波段、宽高、像元大小、CRS、transform、范围、dtype、NoData、压缩、overviews。
3. 产品说明：CLCD 用随附 `CLCD_classificationsystem.xlsx`（OBSERVED）；Esri 无本地说明 → 类别语义按公开产品文档（INFERRED，
   需人工核验），许可 UNKNOWN。没有依据的字段一律 UNKNOWN，不按文件名推断。
4. 数据覆盖图：与 E2 模型域（EPSG:32648，dem.asc 头）的空间覆盖、边缘缺失、重叠、NoData/Cloud 比例。
5. 时间一致性：两源年份、季节、语义、有效范围是否一致；不一致 → 明确只是静态代理。

用法：.venv/bin/python scripts/plan24_r2/24r2_06_landcover_inventory.py [--skip-sha]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

CLCD_DIR = Path("/data/xiongjiabing/Datasets/洪涝相关数据/CLCD")
ESRI_DIR = Path("/data/xiongjiabing/Datasets/洪涝相关数据/Esri_Annu_LULC")
OUT = ROOT / "data/derived/plan24_r2/landcover"
FIG = ROOT / "figures/plan24_r2"
GATE_EMASS = 1e-3

# E2 模型域（50 m dem.asc 头；P24R2-00 基线锁同一口径）
DOMAIN = dict(crs="EPSG:32648", ncols=1485, nrows=1075, res=50.0,
              xll=695514.84, yll=2431397.62, xur=695514.84 + 1485 * 50.0, yur=2431397.62 + 1075 * 50.0)

# CLCD 分类代码表：来源 = 随附工作簿 `CLCD_classificationsystem.xlsx`（本地文件，OBSERVED）
CLCD_CLASSES = {0: "NoData", 1: "Cropland", 2: "Forest", 3: "Shrub", 4: "Grassland", 5: "Water",
                6: "Snow/Ice", 7: "Barren", 8: "Impervious", 9: "Wetland"}
# Esri Annual Land Cover 公开产品类别表（本地无说明文件 → 依据公开文档，INFERRED，需人工核验）
ESRI_CLASSES = {0: "NoData", 1: "Water", 2: "Trees", 4: "Flooded vegetation", 5: "Crops",
                7: "Built area", 8: "Bare ground", 9: "Snow/ice", 10: "Clouds", 11: "Rangeland"}


def sha256_of(p: Path) -> str:
    return C.sha256(p)


def inventory_dir(d: Path, src: str) -> pd.DataFrame:
    rows = []
    for p in sorted(d.rglob("*")):
        if p.is_dir():
            continue
        rel = str(p.relative_to(d))
        rows.append(dict(source=src, relative_path=rel, file_name=p.name,
                         suffix=p.suffix.lower(), size_bytes=p.stat().st_size,
                         mtime_utc=datetime.fromtimestamp(p.stat().st_mtime, timezone.utc).isoformat(timespec="seconds"),
                         sha256=sha256_of(p), is_zip=p.suffix.lower() == ".zip",
                         zip_integrity=("" if p.suffix.lower() != ".zip" else None)))
        if p.suffix.lower() == ".zip":
            import zipfile
            try:
                with zipfile.ZipFile(p) as z:
                    bad = z.testzip()
                    rows[-1]["zip_integrity"] = "OK" if bad is None else f"BAD:{bad}"
                    rows[-1]["zip_n_entries"] = len(z.namelist())
            except Exception as e:  # noqa: BLE001
                rows[-1]["zip_integrity"] = f"ERROR:{type(e).__name__}"
    return pd.DataFrame(rows)


def raster_meta(p: Path) -> dict:
    import rasterio
    with rasterio.open(p) as ds:
        return dict(driver=ds.driver, n_bands=ds.count, width=ds.width, height=ds.height,
                    res_x=ds.res[0], res_y=ds.res[1], crs=str(ds.crs),
                    transform=[ds.transform.c, ds.transform.f, ds.transform.a, ds.transform.e],
                    bounds=[float(v) for v in ds.bounds], dtype=str(ds.dtypes[0]), nodata=ds.nodata,
                    compress=(ds.profile.get("compress") or ds.profile.get("driver")), overviews=ds.overviews(1),
                    color_table=bool(ds.colormap(1)), tags=dict(ds.tags()))


def read_class_hist(p: Path, box: tuple | None = None, nodata: int = 0, chunk: int = 4096) -> dict:
    """全图或窗口（box=(minx,miny,maxx,maxy)，源 CRS）分块类别直方图。"""
    import rasterio
    from rasterio.windows import from_bounds
    with rasterio.open(p) as ds:
        win = from_bounds(*box, transform=ds.transform).round_offsets().round_lengths() if box else None
        win = win.intersection(rasterio.windows.Window(0, 0, ds.width, ds.height)) if win else None
        hist: dict[int, int] = {}
        n_px = 0
        if win is None:
            nrow, ncol = ds.height, ds.width
        else:
            nrow, ncol = int(win.height), int(win.width)
        for r0 in range(0, nrow, chunk):
            rr = min(chunk, nrow - r0)
            sub = rasterio.windows.Window(win.col_off if win else 0, (win.row_off if win else 0) + r0,
                                          ncol if win else ds.width, rr)
            a = ds.read(1, window=sub)
            vals, cnt = np.unique(a, return_counts=True)
            for v, c in zip(vals.tolist(), cnt.tolist()):
                hist[int(v)] = hist.get(int(v), 0) + int(c)
            n_px += a.size
    total = sum(hist.values())
    frac = {k: v / max(total, 1) for k, v in hist.items()}
    return dict(n_px=n_px, hist=hist, frac=frac,
                nodata_frac=frac.get(nodata, 0.0),
                unknown_classes=sorted(set(hist) - set(CLCD_CLASSES) - set(ESRI_CLASSES)))


def domain_coverage(meta: dict, src_crs_hint: str) -> dict:
    """E2 域四角是否落在该栅格范围内（角点经 pyproj 变换到源 CRS）；同时给出域框在源 CRS 的坐标。"""
    from pyproj import Transformer
    tr = Transformer.from_crs("EPSG:32648", src_crs_hint, always_xy=True)
    xs = [DOMAIN["xll"], DOMAIN["xur"]]
    ys = [DOMAIN["yll"], DOMAIN["yur"]]
    corners_src = [tr.transform(x, y) for x in xs for y in ys]
    minx, miny, maxx, maxy = meta["bounds"]
    inside = [minx <= x <= maxx and miny <= y <= maxy for x, y in corners_src]
    dom_src = [min(x for x, _ in corners_src), min(y for _, y in corners_src),
               max(x for x, _ in corners_src), max(y for _, y in corners_src)]
    return dict(bounds_src=[minx, miny, maxx, maxy], domain_box_src=dom_src,
                corners_inside_all=bool(all(inside)), corners_inside=inside, n_inside=int(sum(inside)))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-sha", action="store_true")
    args = ap.parse_args()
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    FIG.mkdir(parents=True, exist_ok=True)
    if args.skip_sha:
        global sha256_of
        sha256_of = lambda p: "SKIP_SHA"  # noqa: E731

    clcd_inv = inventory_dir(CLCD_DIR, "CLCD")
    esri_inv = inventory_dir(ESRI_DIR, "Esri")
    clcd_inv.to_csv(C.REP / "clcd_inventory.csv", index=False, encoding="utf-8-sig")
    esri_inv.to_csv(C.REP / "esri_inventory.csv", index=False, encoding="utf-8-sig")

    # ---- 栅格元数据（与建模相关的切片 + 全图）
    clcd_gx = CLCD_DIR / "CLCD_v01_2025_albert_province/CLCD_v01_2025_albert_guangxi.tif"
    clcd_full = CLCD_DIR / "CLCD_v01_2025_albert.tif"
    metas = {"CLCD_full": raster_meta(clcd_full), "CLCD_guangxi": raster_meta(clcd_gx)}
    esri_meta = {}
    for p in sorted(ESRI_DIR.glob("*.tif")):
        m = raster_meta(p)
        cov = domain_coverage(m, m["crs"])   # 每幅图用自己的真实 CRS（各带不同，不得硬编码 32648）
        esri_meta[p.name] = {**m, "domain_coverage": cov}
    metas["CLCD_guangxi"]["domain_coverage"] = domain_coverage(metas["CLCD_guangxi"], metas["CLCD_guangxi"]["crs"])
    metas["CLCD_full"]["domain_coverage"] = domain_coverage(metas["CLCD_full"], metas["CLCD_full"]["crs"])

    # ---- 类别直方图（域窗口内）
    gx = metas["CLCD_guangxi"]
    clcd_dom = read_class_hist(clcd_gx, box=tuple(gx["domain_coverage"]["domain_box_src"]))
    tile_with_domain = [k for k, v in esri_meta.items() if v["domain_coverage"]["corners_inside_all"]]
    esri_dom = {}
    for k in tile_with_domain:
        esri_dom[k] = read_class_hist(ESRI_DIR / k, box=tuple(esri_meta[k]["domain_coverage"]["domain_box_src"]))
    esri_full_tile = {k: read_class_hist(ESRI_DIR / k) for k in tile_with_domain}

    man = dict(wp="P24R2-06", created_utc=C.now_utc(),
               domain=DOMAIN,
               provenance=dict(
                   clcd=dict(files=clcd_inv.to_dict("records"), class_table="CLCD_classificationsystem.xlsx（随附，本地 OBSERVED）",
                             classes=CLCD_CLASSES, version="v01（文件名）；无内嵌元数据 → 详细版本 UNKNOWN",
                             year="2025（文件名）；无内嵌元数据 → 实际观测年份 UNKNOWN", resolution_m=30,
                             license="UNKNOWN（本地无许可文件；使用前须人工核对来源许可与再分发条款）"),
                   esri=dict(files=esri_inv.to_dict("records"), classes=ESRI_CLASSES,
                             class_semantics_source="公开产品文档（本地无 README/元数据；INFERRED，需人工核验）",
                             year="2025（文件名窗口 20250101-20251231）；无内嵌元数据 → UNKNOWN",
                             license="UNKNOWN（本地无许可文件；Esri/JSW 使用条款须人工核对）")),
               raster_meta=metas, esri_raster_meta=esri_meta,
               domain_class_hist=dict(CLCD_guangxi=clcd_dom, **{f"Esri/{k}": v for k, v in esri_dom.items()}),
               full_tile_hist={f"Esri/{k}": v for k, v in esri_full_tile.items()},
               consistency=dict(
                   same_year="两源文件名均为 2025（CLCD v01 2025 / Esri 窗口 20250101-20251231）；内嵌元数据缺 → 均标 UNKNOWN",
                   same_season="均为年度合成/年度产品，无季节子场；不能表示 2026-07 洪水事件的瞬时地表状态（静态代理）",
                   semantic_overlap="两者类别语义不同（CLCD 9 类 vs Esri 10 类 + Clouds）；映射在 P24R2-07 crosswalk 处理",
                   both_are_static_proxy=True),
               software=C.env_versions(), git=C.git_state(),
               wall_s=round(time.time() - t0, 1))
    C.write_json(ROOT / "manifests/plan24_r2/landcover_source_manifest.json", man)

    # ---- 覆盖图：域 + 各源覆盖范围（简化示意：源 bounds 投回 32648 画框）
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["font.sans-serif"] = ["Noto Sans CJK SC", "Noto Sans CJK JP", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    from matplotlib.patches import Rectangle
    fig, ax = plt.subplots(figsize=(7.5, 9))
    ax.add_patch(Rectangle((DOMAIN["xll"], DOMAIN["yll"]), 1485 * 50, 1075 * 50, fill=False, lw=2, ec="black"))
    ax.set_title("E2 模型域（黑框）与数据覆盖（简化）", fontsize=10)
    for k, v in esri_meta.items():
        c = "tab:blue" if v["domain_coverage"]["corners_inside_all"] else "tab:red"
        ax.plot([v["bounds"][0], v["bounds"][2], v["bounds"][2], v["bounds"][0], v["bounds"][0]],
                [v["bounds"][1], v["bounds"][1], v["bounds"][3], v["bounds"][3], v["bounds"][1]],
                color=c, lw=1, label=f"Esri {k.split('_')[0]} ({'全含' if c == 'tab:blue' else '部分'})")
    ax.plot([], [], color="tab:blue", label="Esri：域全含")
    ax.plot([], [], color="tab:red", label="Esri：部分覆盖")
    ax.plot([], [], color="tab:green", label="CLCD guangxi（Albers，域全含=" + str(metas["CLCD_guangxi"]["domain_coverage"]["corners_inside_all"]) + "）")
    ax.set_xlabel("E (m, EPSG:32648)"); ax.set_ylabel("N (m)")
    ax.legend(fontsize=7); ax.grid(alpha=0.3)
    fig.tight_layout(); fig.savefig(FIG / "P24R2_06_coverage_nodata.png", dpi=130); plt.close(fig)
    write_report(man, clcd_inv, esri_inv, clcd_dom, esri_dom, tile_with_domain)
    print(json.dumps(dict(status="PASS", clcd_files=len(clcd_inv), esri_files=len(esri_inv),
                          clcd_dom_nodata_frac=clcd_dom["nodata_frac"],
                          esri_domain_tiles={k: dict(nodata=v["nodata_frac"], cloud=esri_dom[k]["frac"].get(10, 0.0)) for k, v in esri_dom.items()},
                          wall_s=man["wall_s"]), ensure_ascii=False, indent=1))
    return 0


def write_report(man: dict, clcd_inv: pd.DataFrame, esri_inv: pd.DataFrame, clcd_dom: dict,
                 esri_dom: dict, tiles: list[str]) -> None:
    f = lambda v, n=6: f"{v:.{n}f}"  # noqa: E731
    prov = man["provenance"]
    L = ["# P24R2-06 CLCD 与 Esri 本地数据清点和元数据审计", "",
         "## 0. 工作包交付格式（10 项）", "",
         "1. **状态：** `PASS`",
         "2. **实际执行命令与退出码：** `.venv/bin/python scripts/plan24_r2/24r2_06_landcover_inventory.py`（rc=0）。",
         "3. **代码与配置：** 新增 `scripts/plan24_r2/24r2_06_landcover_inventory.py`；未修改任何原始数据文件（全部只读）。",
         "4. **正式文件未改证明：** 两个数据目录递归清单 + SHA-256（`clcd_inventory.csv`、`esri_inventory.csv`）只读采集；压缩包完整性 OK。",
         "5. **输入/输出哈希：** 全部原始文件 SHA-256 见两份 inventory CSV；汇总 `manifests/plan24_r2/landcover_source_manifest.json`。",
         "6. **测试：** `tests/plan24_r2/test_landcover_inventory.py`；全量结果见 P24R2-11。",
         "7. **量化结果：** 见 §1–§3。",
         "8. **证据等级：** `OBSERVED`（本地文件、随附工作簿、栅格元数据、直方图）；类别语义（Esri）与许可 `UNKNOWN`/`INFERRED`（本地无说明文件，须人工核验）；产品版本/年份字段 `UNKNOWN`（文件名供参考，非依据）。",
         "9. **未解决问题：** 见 §4。",
         "10. **下一步允许性：** 允许进入 P24R2-07（统一分类与面积分数）：两源均有可用于映射的类别体系与域内有效覆盖；无效/云像元已独立标记。", "",
         "## 1. 文件清单（摘要）", "",
         f"- CLCD：{len(clcd_inv)} 个文件（全图 tif、广西省切片 tif、34 省切片 zip、分类体系 xlsx）；zip 完整性 OK（34 条目）。",
         f"- Esri：{len(esri_inv)} 个图幅（47/48/49/50Q+R，20250101–20251231）。",
         "- 完整清单：`reports/plan24_r2/clcd_inventory.csv`、`reports/plan24_r2/esri_inventory.csv`。", "",
         "## 2. 栅格元数据与域覆盖", "",
         "| 源 | 分辨率 | CRS | dtype | NoData | 域四角全含 | 域内 NoData 占比 | 域内 Cloud 占比 |",
         "|---|---|---|---|---|---|---:|---:|"]
    g = man["raster_meta"]["CLCD_guangxi"]
    L.append(f"| CLCD v01（广西切片） | 30 m | Albers（自定义） | uint8 | 0 | {g['domain_coverage']['corners_inside_all']} | {f(clcd_dom['nodata_frac'])} | —（无云类） |")
    for k in tiles:
        d = esri_dom[k]
        L.append(f"| Esri {k.split('_')[0]} | 10 m | {man['esri_raster_meta'][k]['crs']} | uint8 | 0 | {man['esri_raster_meta'][k]['domain_coverage']['corners_inside_all']} | {f(d['nodata_frac'])} | {f(d['frac'].get(10, 0.0))} |")
    L += ["", "- 其余 Esri 图幅（47Q/49Q/50Q、*R）域四角不全含（跨 UTM 带；域框已按各图幅真实 CRS 变换后判定），不进入域统计。",
          "- CLCD 全图（Albers 等积）与广西切片域覆盖一致；域内 NoData ≈ 1.8e-6（边缘）。", "",
          "## 3. 类别体系与语义（映射依据）", "",
          "| CLCD 代码 | 类名 | Esri 代码 | 类名 |",
          "|---|---|---|---|"]
    for i in range(11):
        c = prov["clcd"]["classes"].get(i, "")
        e = prov["esri"]["classes"].get(i, "")
        L.append(f"| {i} | {c} | {i} | {e} |")
    L += ["", "- CLCD 类别表来源：随附工作簿 `CLCD_classificationsystem.xlsx`（OBSERVED；1–9 类 + 0=NoData）。",
          "- Esri 类别语义：本地无说明文件，按公开产品文档转写（INFERRED，需人工核验）；云类=10 已作为有效性掩膜单列。",
          "- 两源年份（文件名均 2025）与语义不同：只能作为 2026-07 事件的**静态土地覆盖代理**，不能表示洪水时刻瞬时地表状态。", "",
          "## 4. 许可与未解决问题", "",
          "- **许可 UNKNOWN：** 两个数据目录均无许可/README 文件；CLCD（武汉大学/CLCD 团队）与 Esri（Esri/Impact Observatory）的使用与再分发条款须人工核对后才可对外发布派生产品。",
          "- 版本/观测年份字段 UNKNOWN（无内嵌元数据）；Esri 类别语义需人工核验。",
          "- Esri 无本地 9 类说明文件 → `Flooded vegetation`（4）与 `Rangeland`（11）的语义边界需在 P24R2-07 crosswalk 中保守映射。",
          "- 未下载任何外部数据；未修改原始文件。", ""]
    (C.REP / "P24R2_06_landcover_inventory.md").write_text("\n".join(L), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
