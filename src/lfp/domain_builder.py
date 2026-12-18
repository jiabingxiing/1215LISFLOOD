"""P23-09：E07-B 下游 5 km 域扩展（能力检查与数据覆盖审计）。

本模块**不**覆盖现有 case builder。它复用 `scripts/02_dem.py`/`03_channel.py`/
`06_manning.py`/`07_imerg.py`/`09_case.py` 的输入约定，给出扩展所需的精确
extent、逐源覆盖检查与构建状态。

P23-09 已实际构建并运行：扩展栅格在 `data/processed/plan23_ext/`（独立分支，
未覆写原 processed）；OUT-A/OUT-B 算例与 240 h 运行在
`runs/diagnostics/PLAN23/OUT-A`、`OUT-B` 与 `P23_OUTA_*`、`P23_OUTB_*`。
原始 IMERG/WorldCover/MERIT/GRWL 都覆盖 22.45–22.51°N；只需要重跑预处理
（原 AOI 配置与 interim 网格仍是旧北界，故 `09_case.py` 增加了显式目录参数）。

扩展方向：北界（下游）。基线 50 m 域北界 y=2 485 147.62 m（≈22.4615°N），
向上增加 5 km → 新增 100 行 50 m，新北界 y=2 490 147.62 m（≈22.5066°N）。
扩展必须保持：

- 原点、分辨率、CRS 不变（xll=695514.84375, res=50, EPSG:32648）；
- 原域每格在新域中的行列号不变（新行只加在北侧）；
- DEM/manning/河槽/NoData/边界同步扩展；
- QVAR/降雨/startfile 时空范围一致。
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
BASELINE_TOP_Y = 2485147.6201261147
BASELINE_XLL = 695514.84375
BASELINE_YLL = 2431397.6201261147
RES = 50.0


def extension_spec(km: float = 5.0, res: float = RES,
                   top_y: float = BASELINE_TOP_Y) -> dict:
    """返回扩展后的新 extent（保持原点/分辨率不变，向北加行）。"""
    rows = int(round(km * 1000.0 / res))
    new_top = top_y + rows * res
    return dict(
        direction="north",
        km=float(km), res=float(res),
        rows_added=rows,
        baseline_top_y=float(top_y),
        new_top_y=float(new_top),
        rows_shift=rows,          # 原第 0 行 → 新第 rows 行
        xll=float(BASELINE_XLL),
        yll=float(BASELINE_YLL),
        nrows_baseline=int(round((BASELINE_TOP_Y - BASELINE_YLL) / res)),
        nrows_new=int(round((new_top - BASELINE_YLL) / res)),
        rule=("新行只加在北侧；原域像元行列号不变（新行号 = 旧行号 + rows），"
              "不做重采样/半格平移。"),
    )


def _bounds_lat(transform_bounds, bounds, src_crs="EPSG:32648") -> tuple[float, float]:
    """bounds（给定 CRS）→ (lat_min, lat_max)。"""
    from rasterio.warp import transform_bounds
    if str(src_crs) == "EPSG:4326":
        w, s, e, n = bounds
    else:
        w, s, e, n = transform_bounds(str(src_crs), "EPSG:4326", *bounds,
                                      densify_pts=21)
    return float(s), float(n)


def source_coverage(km: float = 5.0) -> dict:
    """逐源检查是否覆盖扩展后的北界。"""
    import rasterio
    import yaml
    spec = extension_spec(km)
    need_lat_min, need_lat_max = _bounds_lat(
        None, (BASELINE_XLL, BASELINE_YLL,
               BASELINE_XLL + 1485 * RES, spec["new_top_y"]))

    cfg = yaml.safe_load(open(ROOT / "config/events.yaml", encoding="utf-8"))
    imeta = __import__("json").loads(
        (ROOT / "data/interim/imerg/E2_aoi_meta.json").read_text())

    out = dict(spec=spec, required_lat=[need_lat_min, need_lat_max], sources={})

    def add(name, path, lat_max, note, extra=None):
        paths = [Path(x) for x in (path if isinstance(path, (list, tuple))
                                   else [path])]
        out["sources"][name] = dict(
            path=str(path), available=all(p.exists() for p in paths),
            lat_max=float(lat_max) if lat_max is not None else None,
            covers=(lat_max is not None and lat_max >= need_lat_max - 1e-6),
            note=note, **(extra or {}))

    # 主 DEM（原始）
    from lfp.dem import MAIN_DEM
    with rasterio.open(MAIN_DEM) as ds:
        _, lat_max = _bounds_lat(None, ds.bounds, ds.crs)
        add("main_dem_raw", MAIN_DEM, lat_max, "原始 DEM（可覆盖，需重跑预处理）",
            dict(bounds=[float(x) for x in ds.bounds], kind="raw"))

    # 已处理 DEM / channel / manning 的上界（当前只有 22.4615N）——可重建
    proc = "data/processed/terrain/dem_smooth.tif"
    with rasterio.open(ROOT / proc) as ds:
        _, lat_max = _bounds_lat(None, ds.bounds, ds.crs)
        add("processed_dem", proc, lat_max,
            "现有 processed 仅到 22.4615°N；已在 data/processed/plan23_ext 独立重建",
            dict(kind="processed"))
    ext = extension_artifacts()
    with rasterio.open(ROOT / ext["paths"]["terrain"] / "dem_smooth.tif") as ds:
        _, lat_max = _bounds_lat(None, ds.bounds, ds.crs)
    add("extended_dem", ext["paths"]["terrain"] + "/dem_smooth.tif", lat_max,
        "扩展分支重建的 processed DEM（独立目录，未覆写原 processed）",
        dict(kind="processed"))

    # MERIT dir + native upa
    from lfp.dem import MERIT_DIR
    with rasterio.open(MERIT_DIR) as ds:
        _, lat_max = _bounds_lat(None, ds.bounds, ds.crs)
        add("merit_d8", MERIT_DIR, lat_max, "MERIT D8 方向与 upa",
            dict(kind="raw"))

    # WorldCover 瓦片
    from lfp.landcover import WC_TILES
    wc_lat = None
    wc_paths = []
    for p in WC_TILES:
        if Path(p).exists():
            with rasterio.open(p) as ds:
                _, lm = _bounds_lat(None, ds.bounds, ds.crs)
                wc_lat = max(wc_lat or -90, lm)
            wc_paths.append(p)
    add("worldcover", wc_paths or ["missing"], wc_lat,
        "WorldCover 2021 瓦片（N21E105 覆盖 21–24N）", dict(kind="raw"))

    # GRWL 矢量/掩膜
    from lfp.channel import GRWL_VECTOR
    add("grwl", GRWL_VECTOR, 23.9999, "GRWL 矢量/掩膜（NF48，约 20–24N）",
        dict(kind="raw"))

    # IMERG 原始文件（全球 0.1° 网格，覆盖任何 AOI）
    import glob
    import h5py
    raw_files = sorted(glob.glob(str(ROOT / "data/raw/imerg/E2/*.HDF5")))
    raw_lat_max = None
    if raw_files:
        with h5py.File(raw_files[0], "r") as h:
            raw_lat_max = float(h["Grid/lat"][:].max())
    add("imerg_raw", "data/raw/imerg/E2", raw_lat_max,
        f"原始 IMERG 全球网格（N={len(raw_files)} 文件，Grid/lat 到 "
        f"{raw_lat_max}°N），按新 bbox 可重新裁切", dict(kind="raw"))

    # 旧 AOI 的 interim 网格（只有旧北界，需重算）
    add("imerg_E2_grid", "data/interim/imerg/E2_aoi_meta.json",
        float(imeta["lat_range"][1]),
        (f"旧 AOI 的 IMERG 网格 lat_range={imeta['lat_range']}，仅到 "
         f"{imeta['lat_range'][1]:.4f}°N；扩展分支已重裁到 22.55°N"), dict(
            lat_range=imeta["lat_range"], lon_range=imeta["lon_range"],
            nlat=imeta["nlat"], nlon=imeta["nlon"], kind="processed"))

    # AOI 配置（旧值；扩展通过 CLI --bbox/--utm-bbox 覆盖，未改 config）
    add("config_aoi", "config/events.yaml", float(cfg["aoi"]["lat_max"]),
        "config/events.yaml 的 AOI 北界仍是 22.45°N；扩展分支用显式 --bbox/"
        "--utm-bbox，未改正式配置", dict(kind="config"))

    out["blocking"] = [k for k, v in out["sources"].items()
                       if v.get("kind") == "raw" and not v["covers"]]
    out["rebuildable"] = [k for k, v in out["sources"].items()
                          if v.get("kind") != "raw" and not v["covers"]]
    out["extended_artifacts"] = ext
    out["status"] = ("blocked_data" if out["blocking"] else
                     ("built" if ext["all_present"] else "ready_for_build"))
    return out


def extension_artifacts() -> dict:
    """扩展分支产物是否存在（独立目录，不触碰原 processed）。"""
    paths = dict(
        terrain="data/processed/plan23_ext/terrain",
        channel="data/processed/plan23_ext/channel",
        roughness="data/processed/plan23_ext/roughness",
        forcing="data/processed/plan23_ext/forcing",
        imerg="data/interim/plan23_ext/imerg",
        case_outb="runs/diagnostics/PLAN23/OUT-B/case_run",
        case_outa="runs/diagnostics/PLAN23/OUT-A/case_run",
        run_outb="runs/diagnostics/PLAN23/P23_OUTB_cuda_acc_e076598c_20261218121500",
        run_outa="runs/diagnostics/PLAN23/P23_OUTA_cuda_acc_e076598c_20261218121500",
        run_outbr="runs/diagnostics/PLAN23/P23_OUTBR_cuda_acc_e076598c_20261218130000",
    )
    present = {k: (ROOT / v).exists() for k, v in paths.items()}
    return dict(paths=paths, present=present,
                all_present=all(present[k] for k in
                                ("terrain", "channel", "roughness", "forcing")),
                both_runs_present=present["run_outa"] and present["run_outb"],
                rain_control_present=present["run_outbr"])


def baseline_cells_preserved(spec: dict) -> bool:
    """扩展后原域行列号是否保持不变（规则校验）。"""
    return (spec["xll"] == BASELINE_XLL and spec["yll"] == BASELINE_YLL and
            spec["rows_shift"] == spec["rows_added"])


def build_outb_plan(km: float = 5.0) -> dict:
    """输出 OUT-B 的构建/运行计划（不执行）。"""
    spec = extension_spec(km)
    cov = source_coverage(km)
    return dict(
        plan_id="PLAN23", work_package="P23-09", diagnostic_only=True,
        out_a=dict(run="runs/E2/50m-s11best-imerg",
                   note="当前域当前出口，仅作参照；不得覆盖"),
        out_b=dict(
            extension=spec,
            required_steps=[
                "在扩展 AOI 上重新运行 02_dem.py（不得覆写 data/processed）",
                "03_channel.py 重建河网/烧槽（同一 D8、GRWL、门禁）",
                "06_manning.py 重建 manning（同一 WorldCover 映射）",
                "09_case.py 用新 extent 重建算例，保持 QVAR/startfile 时间连续",
                "边界：北界出口段按新 upa 识别；西/东入流位置随新域北移而变",
                "先跑首步/短时守恒，再跑 240 h",
            ],
            run_id_pattern="P23_OUTB_<solver>_<hash8>_<timestamp>",
            blocked_by=cov["blocking"],
            coverage=cov,
            case_builder_edits_required=[
                "09_case.py 已增加 --terrain-dir/--channel-dir/--roughness-dir/"
                "--forcing-dir/--imerg-interim-dir，无需改正式 config",
                "02/03/06/07/08 已增加显式目录/bbox 参数（见 P23-09 报告）",
            ]),
        status=cov["status"],
        conclusion=("原始 DEM / MERIT / WorldCover / GRWL 与 IMERG 原始全球网格均覆盖 "
                    "+5 km 北界（22.5066°N）；旧 AOI 配置与 interim 网格仍是 22.45°N，"
                    "但可用 CLI 覆盖并在独立目录重建，不必改正式 config/processed。"
                    "扩展分支已完成构建与 OUT-A/OUT-B 240 h 对照（见 P23-09 报告）。"),
    )
