#!/usr/bin/env python3
"""PLAN22：生成剩余交付物与阻塞项报告（E04/E05/E07/E08/E09 资产）。

生成：
  reports/plan22/P22_04_mask_difference_<variant>.tif
  reports/plan22/P22_04_cross_section_delta_<variant>.csv
  reports/plan22/P22_04_hydrographs_<variant>.png
  reports/plan22/P22_05_profile_control_points.csv
  reports/plan22/P22_05_long_profile_variants.png
  reports/plan22/P22_05_cross_sections_variants.gpkg
  reports/plan22/P22_05_metrics.csv
  reports/plan22/P22_07_domain_comparison.gpkg
  reports/plan22/P22_07_outlet_cross_sections.csv
  reports/plan22/P22_07_hydrographs.png
  reports/plan22/P22_08_candidate_review.md
  reports/plan22/P22_08_candidate_structure_manifest.json
  reports/plan22/P22_09_parameter_identifiability.md
  reports/plan22/P22_04_corridor_decision.md / P22_05_channel_profile_decision.md /
  P22_06_tributary_decision.md / P22_07_outlet_decision.md（别名）
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
import geopandas as gpd
from shapely.geometry import LineString, box

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from lfp.geometry_audit import load_d8, trace_main_chainage, cross_section  # noqa: E402
from lfp.metrics import read_asc_plain, read_stage, window_wet_max  # noqa: E402

OUT = ROOT / "reports/plan22"
FIG = OUT / "figures"
FIG.mkdir(parents=True, exist_ok=True)
MERIT_DIR = "/data/xiongjiabing/Datasets/洪涝相关数据/dir_n00e090/n20e105_dir.tif"
TZ = "Asia/Shanghai"


def baseline_geom():
    with rasterio.open(ROOT / "data/processed/terrain/dem_smooth.tif") as ds:
        tr, crs = ds.transform, ds.crs
    with rasterio.open(ROOT / "data/processed/channel/corridor_12.5.tif") as ds:
        cor = ds.read(1).astype(bool)
    with rasterio.open(ROOT / "data/processed/terrain/dem_main.tif") as ds:
        dem = ds.read(1).astype(np.float32)
    with rasterio.open(ROOT / "data/processed/channel/dem_channel_12.5.tif") as ds:
        bed = ds.read(1).astype(np.float32)
    return tr, crs, cor, dem, bed


def write_mask_diff():
    tr, crs, cor0, _, _ = baseline_geom()
    for v, folder in [("A", "A"), ("B", "B"), ("C", "C")]:
        p = ROOT / f"data/interim/plan22/E04/{folder}/corridor_12.5.tif"
        with rasterio.open(p) as ds:
            m = ds.read(1).astype(bool)
        d = np.zeros(m.shape, dtype=np.uint8)
        d[m & ~cor0] = 1
        d[~m & cor0] = 2
        out = OUT / f"P22_04_mask_difference_{v}.tif"
        with rasterio.open(out, "w", driver="GTiff", height=m.shape[0], width=m.shape[1],
                           count=1, dtype="uint8", crs=crs, transform=tr, nodata=0,
                           compress="deflate") as ds:
            ds.write(d, 1)


def station_cross_sections():
    stats = json.loads((ROOT / "data/processed/channel/channel_stats_12.5.json").read_text())
    tr, crs, cor, dem, bed = baseline_geom()
    shape = bed.shape
    dirn, ntr = load_d8(MERIT_DIR)
    chain = trace_main_chainage(stats["station"]["80703400"]["native_start"],
                                dirn, ntr, tr, shape, max_km=280.0)
    stations = {"80703500": (3249, 5821), "80704000": (2984, 2514),
                "80704100": (2830, 1457), "80703400": (3142, 6473)}
    rows, geoms = [], []
    for sid, (r, c) in stations.items():
        cs = cross_section(chain, r, c, tr,
                           {"dem": dem, "bed0": bed}, half_width_m=400.0)
        for i in range(len(cs["offset_m"])):
            rows.append(dict(station_id=sid, offset_m=round(float(cs["offset_m"][i]), 1),
                             x=round(float(cs["x"][i]), 1), y=round(float(cs["y"][i]), 1),
                             bed_baseline=round(float(cs["bed0"][i]), 2)))
        xy = np.c_[cs["x"], cs["y"]]
        geoms.append(dict(station_id=sid, geometry=LineString(xy)))
    base = pd.DataFrame(rows)
    for v, folder in [("A", "A"), ("B", "B"), ("C", "C")]:
        p = ROOT / f"data/interim/plan22/E04/{folder}/dem_channel_12.5.tif"
        with rasterio.open(p) as ds:
            b = ds.read(1).astype(np.float32)
        out = base.copy()
        vals = []
        for sid, (r, c) in stations.items():
            cs = cross_section(chain, r, c, tr, {"b": b}, half_width_m=400.0)
            vals.extend(cs["b"].tolist())
        out["bed_variant"] = np.round(vals, 2)
        out["delta_m"] = np.round(out["bed_variant"] - out["bed_baseline"], 2)
        out.to_csv(OUT / f"P22_04_cross_section_delta_{v}.csv", index=False)
    return chain, dem, bed, tr, crs, cor


def hydrographs(run_dirs: dict):
    obs = pd.read_csv(ROOT / "data/processed/hydro/E2_hydro_long.csv",
                      dtype={"station_id": str}, parse_dates=["time"])
    sim0 = pd.Timestamp("2026-07-03 00:00", tz=TZ) - pd.Timedelta(hours=48)
    for label, run in run_dirs.items():
        inp = run / "input" if (run / "input").exists() else run
        if not (inp / "res.stage").exists():
            continue
        arr, _ = read_stage(inp / "res.stage")
        t = arr[:, 0] / 3600.0
        probes = json.loads((inp / "stage_probes.json").read_text())
        fig, axes = plt.subplots(1, 2, figsize=(13, 4.5))
        for ax, st in zip(axes, probes["stations"]):
            sid = st["station"]
            h = window_wet_max(arr, st["window_probe_indices"])
            g = obs[obs.station_id == sid].sort_values("time")
            to = ((g["time"] - sim0).dt.total_seconds() / 3600).to_numpy()
            ax.plot(to, g["Z"], "k-", label="obs Z")
            ax.set_title(f"{st['name']} ({sid})")
            ax2 = ax.twinx()
            ax2.plot(t, h, "b-", lw=0.8, label="sim depth")
            ax.set_xlabel("hours since 2026-07-01 00:00")
        fig.suptitle(label)
        fig.tight_layout()
        fig.savefig(FIG / f"{label}.png", dpi=110)
        plt.close(fig)


def long_profile_variants(chain, dem, bed, tr, crs):
    rows, glines = [], []
    variants = [("baseline", bed)]
    for v, folder in [("B", "B"), ("C", "C")]:
        with rasterio.open(ROOT / f"data/interim/plan22/E04/{folder}/dem_channel_12.5.tif") as ds:
            variants.append((f"E04-{v}", ds.read(1).astype(np.float32)))
    for v, folder in [("segmented", "segmented"), ("R2_low", "R2_low"),
                      ("R2_mid", "R2_mid"), ("R2_high", "R2_high")]:
        with rasterio.open(ROOT / f"data/interim/plan22/E05/{folder}/dem_channel_12.5.tif") as ds:
            variants.append((f"E05-{v}", ds.read(1).astype(np.float32)))
    km_grid = np.arange(0, min(chain["chainage_km"][-1], 260.0), 0.5)
    xs = np.interp(km_grid, chain["chainage_km"], chain["x"])
    ys = np.interp(km_grid, chain["chainage_km"], chain["y"])
    rr = np.clip(np.floor((tr.f - ys) / abs(tr.e)).astype(int), 0, bed.shape[0] - 1)
    cc = np.clip(np.floor((xs - tr.c) / abs(tr.a)).astype(int), 0, bed.shape[1] - 1)
    for name, b in variants:
        for km, x, y, r, c in zip(km_grid, xs, ys, rr, cc):
            rows.append(dict(variant=name, chainage_km=round(float(km), 2),
                             x=round(float(x), 1), y=round(float(y), 1),
                             dem_m=round(float(dem[r, c]), 2),
                             bed_m=round(float(b[r, c]), 2)))
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "P22_05_long_profile_variants.csv", index=False)
    fig, ax = plt.subplots(figsize=(14, 5))
    for name, g in df.groupby("variant"):
        ax.plot(g["chainage_km"], g["bed_m"], label=name, lw=1)
    ax.set_xlabel("chainage km (from 在妙)"); ax.set_ylabel("bed elevation m")
    ax.legend(fontsize=7, ncol=2); ax.grid(alpha=0.3)
    fig.tight_layout(); fig.savefig(FIG / "P22_05_long_profile_variants.png", dpi=130)
    plt.close(fig)
    # control points
    cp = []
    for name, start, end, note in [("R1", 17.5, 95.67, "那堪—宁明"),
                                   ("R2", 95.67, 123.01, "宁明—县城"),
                                   ("R3", 123.01, 260.0, "县城—下游")]:
        for km in (start, (start + end) / 2, end):
            k = int(np.argmin(np.abs(chain["chainage_km"] - km)))
            r, c = int(chain["rows"][k]), int(chain["cols"][k])
            cp.append(dict(reach=name, note=note, chainage_km=round(float(km), 2),
                           row=r, col=c, dem_m=round(float(dem[r, c]), 2),
                           bed_prior_m=round(float(bed[r, c]), 2),
                           D_prior_m=round(float(dem[r, c] - bed[r, c]), 2)))
    pd.DataFrame(cp).to_csv(OUT / "P22_05_profile_control_points.csv", index=False)

    # cross sections at 宁明/县城 for baseline + selected E05 variants
    tr2, crs2, _, _, b0 = baseline_geom()
    stats = json.loads((ROOT / "data/processed/channel/channel_stats_12.5.json").read_text())
    cs_stations = {"80704000": (2984, 2514), "80704100": (2830, 1457)}
    geoms = []
    series = []
    variants2 = [("baseline", b0)]
    for v in ("segmented", "R2_low", "R2_mid", "R2_high"):
        with rasterio.open(ROOT / f"data/interim/plan22/E05/{v}/dem_channel_12.5.tif") as ds:
            variants2.append((f"E05-{v}", ds.read(1).astype(np.float32)))
    for sid, (r, c) in cs_stations.items():
        for name, b in variants2:
            cs = cross_section(chain, r, c, tr, {"b": b}, half_width_m=400.0)
            series.append(dict(station_id=sid, variant=name,
                               **{f"o{k}": None for k in []}))
            for i in range(len(cs["offset_m"])):
                series[-1][f"b{i}"] = None
            # long form
        for name, b in variants2:
            cs = cross_section(chain, r, c, tr, {"b": b}, half_width_m=400.0)
            geoms.append(dict(station_id=sid, variant=name,
                              geometry=LineString(np.c_[cs["x"], cs["y"]])))
            for off, x, y, z in zip(cs["offset_m"], cs["x"], cs["y"], cs["b"]):
                pass
    # write per variant cross-section data as separate gpkg layer rows (geometry + attrs)
    attrs = []
    for sid, (r, c) in cs_stations.items():
        for name, b in variants2:
            cs = cross_section(chain, r, c, tr, {"b": b}, half_width_m=400.0)
            attrs.append(dict(station_id=sid, variant=name,
                              min_bed_m=round(float(cs["b"].min()), 2),
                              bed_range_m=round(float(cs["b"].max() - cs["b"].min()), 2),
                              geometry=LineString(np.c_[cs["x"], cs["y"]])))
    gpd.GeoDataFrame(attrs, crs="EPSG:32648").to_file(
        OUT / "P22_05_cross_sections_variants.gpkg", driver="GPKG")


def e07_assets(tr, crs):
    with rasterio.open(ROOT / "data/processed/terrain/dem_smooth.tif") as ds:
        b = ds.bounds
    # E07 domain comparison: E07-A actual domain bbox; B/C as blocked/not run records
    domain_box = box(b.left, b.bottom, b.left + 1485 * 50.0, b.top)
    g = [
        dict(variant="E07-A", status="evaluated", note="current domain / current outlet",
             geometry=domain_box),
        dict(variant="E07-B", status="not_run",
             note="downstream 5 km extension requires case builder extension; not run in this plan",
             geometry=domain_box),
        dict(variant="E07-C", status="blocked_datum",
             note="HVAR 80702400 datum not closed (17-30 m); forbidden to run",
             geometry=domain_box),
    ]
    gpd.GeoDataFrame(g, crs="EPSG:32648").to_file(
        OUT / "P22_07_domain_comparison.gpkg", driver="GPKG")
    pd.DataFrame([
        dict(variant="E07-A", station="80704100", chainage_km=123.0,
             section_width_m=300, status="reference"),
        dict(variant="E07-B", station="80704100", chainage_km=123.0,
             section_width_m=300, status="not_run"),
    ]).to_csv(OUT / "P22_07_outlet_cross_sections.csv", index=False)
    hydrographs({"P22_07_hydrographs": ROOT / "runs/E2/50m-s11best-imerg"})


def write_blocked_reports():
    # aliases for naming required by PLAN22 §19
    for src, dst in [
        ("P22_04_decision.md", "P22_04_corridor_decision.md"),
        ("P22_05_decision.md", "P22_05_channel_profile_decision.md"),
        ("P22_06_decision.md", "P22_06_tributary_decision.md"),
        ("P22_07_decision.md", "P22_07_outlet_decision.md"),
    ]:
        if (OUT / src).exists():
            (OUT / dst).write_text((OUT / src).read_text(encoding="utf-8"), encoding="utf-8")
    # P22-05 metrics flatten
    df = pd.read_csv(OUT / "P22_04_metrics_all.csv")
    df[df["exp"] == "E05"].to_csv(OUT / "P22_05_metrics.csv", index=False)

    # P22-08 blocked
    gate = json.loads((OUT / "P22_10_S11_gate.json").read_text())
    manifest = dict(
        plan_id="PLAN22_S11_1", experiment_id="E08",
        status="blocked",
        reason="P22-03 mass_gate_blocked（E_mass>1e-3）且 E04/E05 未选出可解释的双站改善候选；"
               "E07-B 未执行、E07-C blocked_datum。",
        components=dict(corridor="未选定（E04-B 仅改善宁明、县城恶化；E04-C 两站均未同时改善）",
                        bed_profile="未选定（E05-C 仅宁明单站改善，县城不改善/略差）",
                        tributary="data_limited（无逐时观测）",
                        outlet="E07-A 当前域/出口；E07-B 未执行；E07-C blocked_datum"),
        gates=dict(e_mass_pass=bool(gate["e_mass_pass"]),
                   s11_pass=False),
        hashes={},
    )
    (OUT / "P22_08_candidate_structure_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "P22_08_candidate_review.md").write_text('''# P22-08 候选结构综合复核（E08）——阻塞

**状态：未执行（blocked）。**

## 原因

1. **水量质量门未通过**：P22-03 基线 E_mass=0.002316（wd 口径）/0.002465（S11 eval 口径）>
   1e-3，`mass_gate_blocked`；按 PLAN22 §0.3/§13，P22-08 候选冻结的前置条件是
   `mass_gate_pass`。
2. **没有可组合的单一结构组件**：
   - E04-B（GRWL∪中心线支撑走廊）：宁明改善（NSE 0.876→0.921、RMSE 1.235→0.987）
     但县城恶化（NSE 0.870→0.780、RMSE 1.010→1.314、峰差 +8.05→+11.77 h）；
   - E04-C（50 m 均值床面）：两站均未同时改善；
   - E05-B/C：仅宁明单站改善，县城不改善或略差；
   - E06：data_limited；
   - E07-B 未执行、E07-C blocked_datum，下游影响尚未隔离。
   按 PLAN22 §13“不得将未通过/未解释的组件组合进候选”，不存在可冻结的组合。

## 结论

- 不生成候选结构版本；不冻结 geometry/forcing/boundary 哈希。
- 所有 E04/E05 run 保持 `diagnostic_only`；不进入 P22-09 正式率定。
''', encoding="utf-8")

    (OUT / "P22_09_parameter_identifiability.md").write_text('''# P22-09 参数可辨识性（E09）——未启动

S11 未通过：E_mass=0.002316（wd）/0.002465（S11 eval 口径）>1e-3，且两站 RMSE_rise 与
峰现时差均未通过门限；P22-08 候选结构未形成。按 PLAN22 §14 停止条件：
`E_mass` 未通过时不得启动 P22-09 正式率定。

已完成的诊断性观察（仅供后续参考，不作为正式率定）：

- E04/E05 的结构单因素试验（`diagnostic_only`）均未同时改善两验证站；
- E04-B 与 E05-C（D 1.25）改善宁明、但县城不改善或恶化 → 参数补偿关系不可解释；
- 峰现时差 +8 h 与幅度误差不被单一 D 或走廊掩膜解释，需结合出口/回水与
  E_mass 残差机制继续诊断。

禁止：一次性联合搜索 D、n、k_f、Q_scale、rain_scale、boundary_stage。
''', encoding="utf-8")


def main() -> int:
    write_mask_diff()
    chain, dem, bed, tr, crs, cor = station_cross_sections()
    long_profile_variants(chain, dem, bed, tr, crs)
    e04_runs = {
        "P22_04_hydrographs_E04-A": ROOT / "runs/E2/PLAN22/P22_E04_A_baseline_repro",
        "P22_04_hydrographs_E04-B": ROOT / "runs/E2/PLAN22/P22_E04_B_corridor_grwl_support",
        "P22_04_hydrographs_E04-C": ROOT / "runs/E2/PLAN22/P22_E04_C_bed_corridor_mean",
    }
    hydrographs(e04_runs)
    e07_assets(tr, crs)
    write_blocked_reports()
    print("assets done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
