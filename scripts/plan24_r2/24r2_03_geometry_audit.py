#!/usr/bin/env python3
"""P24R2-03：C0/C2/C3 几何候选输入审计（只读 P24-R1 冻结候选；需要时派生新版本 C2a）。

1. 候选清单：从 P24-R1 候选清单读 C0/C2/C3 的文件、构造方法、上游来源与 SHA-256（不重建、不替换）。
2. 栅格元数据核验与 50 m 模型网格对齐（CRS/transform/像元/行列/NoData/类型/有效域）。
3. 冻结构建器复现检查：`09_case.py` 原样重建 C0，全部输出必须与冻结 C0 逐位一致；
   再用同一构建器把候选走廊/床面（R1 冻结 12.5 m 栅格）按 C0 同一聚合规则生成新版本 C2a。
4. 差值栅格 C2−C0、C2a−C0：分布、极值、改变比例、范围、挖填体积；改变像元分类，必须落在设计走廊内。
5. 拓扑指标（ROI 与全域）：用 P24-R1 同一库函数只读重算，与 P24-R1 门禁数字逐项对照；并复核冻结候选掩膜可复现。
6. 纵向剖面与固定断面集（P24-R1 HOO 断面）：床面、坡降、宽度、深度、断面面积、相邻段连续性；只标记不修。
7. 挖填体积（区分 12.5 m 原始候选与 50 m 聚合）。
8. 河槽掩膜与现有主槽糙率掩膜对照 → `channel_protection_mask_50m_C0.tif`。

用法：.venv/bin/python scripts/plan24_r2/24r2_03_geometry_audit.py [--skip-builder]
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
from rasterio.transform import from_origin
from scipy.ndimage import label as cc_label

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402
from lfp.diagnostics.plan24_r1.channel_graph import (  # noqa: E402
    assign_segments, attach_chainage, build_reaches, centerline_sites, densify_links, load_d8,
)
from lfp.diagnostics.plan24_r1.topology_corridor import (  # noqa: E402
    ST4, assign_corridor_labels, build_adjacency, centerline_preserved, four_neighbor_edges,
    is_adjacent, remove_shortcut_gaps, shortcut_edges,
)
from lfp.diagnostics.plan24_r1.section_geometry import (  # noqa: E402
    build_transect, grid_from_asc, sample_cell_centered,
)
from lfp.io import write_asc  # noqa: E402

TOPO = ROOT / "data/derived/plan24_r1/topology"
CH = ROOT / "data/processed/channel"
TERR = ROOT / "data/processed/terrain"
OUT = ROOT / "data/derived/plan24_r2/geometry"
SCRATCH = C.RUNS / "P24R2_03_builder"
ROI = (2895, 2930, 1450, 1640)      # P24-R1 固定的 1.9 km 颈部 ROI（12.5 m 行列）
F = 4                               # 12.5 m → 50 m
E2_COLS12 = 1485 * F
RES12 = 12.5
plt.rcParams["font.sans-serif"] = ["Noto Sans CJK SC", "Noto Sans CJK JP", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False


def rd(p: Path):
    with rasterio.open(p) as ds:
        return ds.read(1), ds.transform, ds.crs, ds.nodata, ds.dtypes[0]


def meta(p: Path, arr=None) -> dict:
    with rasterio.open(p) as ds:
        return dict(path=str(p.relative_to(ROOT)), sha256=C.sha256(p), driver=ds.driver, width=ds.width, height=ds.height,
                    dtype=ds.dtypes[0], crs=str(ds.crs), transform=list(ds.transform)[:6],
                    res=ds.transform.a, nodata=ds.nodata, nodata_cells=int((ds.read(1) == (ds.nodata if ds.nodata is not None else -1)).sum())
                    if ds.nodata is not None else 0, min=float(ds.read(1).min()), max=float(ds.read(1).max()))


def wr(p: Path, arr, transform, crs, dtype, nodata=None):
    p.parent.mkdir(parents=True, exist_ok=True)
    prof = dict(driver="GTiff", height=arr.shape[0], width=arr.shape[1], count=1, dtype=dtype, crs=crs,
                transform=transform, compress="deflate", tiled=True, nodata=nodata)
    with rasterio.open(p, "w", **prof) as ds:
        ds.write(np.asarray(arr, dtype=dtype), 1)


# ---------------------------------------------------------------- 1–2. 清单与对齐
def ledger_rows() -> list[dict]:
    r1 = json.loads((ROOT / "reports/plan24_r1/P24R1_11_candidate_versions.json").read_text())["versions"]
    gate = json.loads((ROOT / "data/processed/plan24_r1/P24R1_09_topology_gate.json").read_text())
    rows = [
        dict(candidate="C0", role="E2 正式基线地形（冻结）", files="runs/E2/50m-s11best-imerg/dem.asc;data/processed/channel/{corridor_12.5,dem_channel_12.5}.tif",
             construction="09_case.py：走廊任一子格→走廊内最小床面，否则 16 子格均值；burn×dscale 0.75",
             upstream="dem_smooth.tif + corridor_12.5.tif + dem_channel_12.5.tif（PLAN S3/S9/S11）",
             sha256_dem=C.sha256(C.C0 / "dem.asc"), sha256_corridor=r1["baseline_corridor_12p5m"]["sha256"],
             status="FROZEN", gate="passed=" + str(gate["passed"])),
        dict(candidate="C2", role="R1 冻结拓扑候选（E2 事件），50 m partitioned 聚合", files="data/derived/plan24_r1/topology/channel_burn_candidate_50m.tif",
             construction="P24R1-08/09：gap removal 走廊 + 烧槽床面×0.75；50 m：候选占比≥0.25→候选子格最小床面，否则 16 子格均值",
             upstream="MERIT D8 reach/segment 图 + corridor_12.5 + dem_smooth/dem_channel",
             sha256_dem=r1["burn_candidate_50m"]["sha256"], sha256_corridor=r1["topology_corridor_v1"]["sha256"],
             sha256_bed12=r1["burn_candidate_12p5m"]["sha256"], status="FROZEN_R1", gate="passed=" + str(gate["passed"])),
        dict(candidate="C3", role="与 C2 同一走廊栅格；R1 冻结矩阵中为 E1 影子事件", files="同 C2（corridor_topology_v1_12p5m.tif）",
             construction="同 C2（事件不同，几何相同）", upstream="同 C2", sha256_dem=r1["burn_candidate_50m"]["sha256"],
             sha256_corridor=r1["topology_corridor_v1"]["sha256"], status="NOT_DISTINCT_GEOMETRY_FOR_E2", gate="passed=" + str(gate["passed"])),
        dict(candidate="C2a", role="新版本：R1 候选走廊/床面 + C0 同一构建器聚合规则（单因素=走廊几何）", files="data/derived/plan24_r2/geometry/C2a_builder_50m_E2.tif",
             construction="09_case.py --corridor-tif corridor_topology_v1_12p5m.tif --bed-tif channel_burn_candidate_12p5m.tif --dscale 1.0（床面已×0.75）"
                          "；非河槽格用候选 12.5 m 床面（=天然 dem_smooth）的 16 子格均值",
             upstream="R1 冻结 12.5 m 候选 + 冻结构建器 scripts/09_case.py", status="DERIVED_THIS_WP", gate="同 C2 走廊（同一 12.5 m 掩膜）"),
    ]
    return rows, r1, gate


def frozen_check(r1: dict) -> dict:
    keys = ["topology_corridor_v1", "topology_segment_id", "topology_collision", "burn_candidate_12p5m", "burn_candidate_50m",
            "baseline_corridor_12p5m", "baseline_centerline_12p5m"]
    out = {}
    for k in keys:
        p = ROOT / r1[k]["path"]
        out[k] = dict(path=r1[k]["path"], sha256=C.sha256(p) if p.exists() else None, r1=r1[k]["sha256"],
                      matches=(p.exists() and C.sha256(p) == r1[k]["sha256"]))
    out["all_match"] = all(v["matches"] for v in out.values() if isinstance(v, dict))
    return out


# ---------------------------------------------------------------- 3. 构建器
def builder(cmd_extra: list[str], out_dir: Path, tag: str, dscale075: bool = True) -> dict:
    out_dir = Path(out_dir)
    cmd = [str(ROOT / ".venv/bin/python"), str(ROOT / "scripts/09_case.py"), "--event", "E2", "--res", "50", "--tag", tag,
           "--source", "imerg", "--rain", "net_scs", "--nc", "0.03", "--kc", "1.0", "--kf", "0.8", "--saveint", "1800",
           "--elevoff", "--qoutput", "--start-wd", str(C.C0 / "start.wd"), "--diagnostic-only",
           "--unique-change", f"P24R2-03 {tag}", "--out-dir", str(out_dir)] + (["--dscale", "0.75"] if dscale075 else []) + cmd_extra
    if not (out_dir / "dem.asc").exists():
        if out_dir.exists():
            import shutil
            shutil.rmtree(out_dir)
        t0 = time.time()
        p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        (out_dir).mkdir(parents=True, exist_ok=True)
        (out_dir / "builder.stdout.txt").write_text(p.stdout)
        (out_dir / "builder.stderr.txt").write_text(p.stderr)
        (out_dir / "builder_command.json").write_text(json.dumps(dict(cmd=cmd, rc=p.returncode, wall_s=round(time.time() - t0, 1)), ensure_ascii=False, indent=1))
        if p.returncode != 0:
            raise RuntimeError(f"builder 失败：{p.stderr[-800:]}")
    bc = json.loads((out_dir / "builder_command.json").read_text())
    return dict(cmd=cmd, rc=bc["rc"], wall_s=bc["wall_s"], out_dir=str(out_dir.relative_to(ROOT)))


def compare_dirs(a: Path, b: Path, files: list[str]) -> dict:
    return {f: dict(a=C.sha256(a / f) if (a / f).exists() else None, b=C.sha256(b / f) if (b / f).exists() else None) for f in files} | {}


def builder_stage(r1: dict) -> dict:
    files = ["dem.asc", "manning.asc", "start.wd", "model.bci", "model.bdy", "net_rain.rain", "stage.stage", "run.par", "manifest.json"]
    # 3a. C0 复现
    c0 = builder([], SCRATCH / "C0_rebuild", "p24r2c0rebuild")
    rep = compare_dirs(C.C0, SCRATCH / "C0_rebuild", files)
    rep_ok = {f: (rep[f]["a"] == rep[f]["b"]) for f in files if f != "manifest.json"}
    # 3b. C2a：候选用同一构建器；非河槽格取候选 12.5 m 床面（=天然面）均值 → 临时 channel 目录
    cdir = SCRATCH / "channel_candidate"
    cdir.mkdir(parents=True, exist_ok=True)
    for f in ("corridor_12.5.tif", "centerline_12.5.tif", "depth_12.5.tif", "width_12.5.tif", "upa_12.5.tif"):
        dst = cdir / f
        if not dst.exists():
            dst.symlink_to((CH / f).resolve())
    dst = cdir / "dem_channel_12.5.tif"
    if not dst.exists():
        dst.symlink_to(TOPO / "channel_burn_candidate_12p5m.tif")
    c2a = builder(["--channel-dir", str(cdir), "--corridor-tif", str(TOPO / "corridor_topology_v1_12p5m.tif"),
                   "--bed-tif", str(TOPO / "channel_burn_candidate_12p5m.tif"), "--dscale", "1.0"], SCRATCH / "C2a", "p24r2c2a", dscale075=False)
    return dict(c0_rebuild=c0, c0_reproduction=rep, c0_reproduced=all(rep_ok.values()), c0_file_equal=rep_ok, c2a=c2a,
                note="C2a 用 --dscale 1.0：R1 候选床面已含 0.75 缩放（P24R1-08 第 8 条），再乘会二次缩放")


# ---------------------------------------------------------------- 5. 12.5 m 拓扑（只读重算）
def topology_125() -> dict:
    t0 = time.time()
    dirn, upa, ntr = load_d8()
    R = build_reaches(dirn, upa, 50.0)
    R = attach_chainage(R, ntr)
    with rasterio.open(CH / "centerline_12.5.tif") as ds:
        cl = ds.read(1).astype(bool); tr = ds.transform; crs = ds.crs
    shape = cl.shape
    samples = densify_links(shape, tr, upa, dirn, ntr, R, 50.0, 20.0)
    sites = centerline_sites(str(CH / "centerline_12.5.tif"), str(CH / "width_12.5.tif"), str(CH / "depth_12.5.tif"), samples)
    sites = assign_segments(sites, 50.0)
    width = sites["width"].astype(np.float64)
    sx = tr.c + (sites["col"] + 0.5) * tr.a
    sy = tr.f - (sites["row"] + 0.5) * abs(tr.e)
    sites_xy = np.c_[sx, sy]
    adj_info = build_adjacency(sites, R, sites_xy, same_reach_chainage_m=100.0, confluence_dist_m=250.0)
    adj, reach_pairs = adj_info["adj"], adj_info["reach_pairs"]
    cor = rd(CH / "corridor_12.5.tif")[0].astype(bool)
    rr_cor, cc_cor = np.where(cor)
    corridor_xy = np.c_[tr.c + (cc_cor + 0.5) * tr.a, tr.f - (rr_cor + 0.5) * abs(tr.e)]
    label = assign_corridor_labels(cor, sites_xy, sites["segment_id"], k=8, corridor_xy=corridor_xy)["label"]
    cand = rd(TOPO / "corridor_topology_v1_12p5m.tif")[0].astype(bool)
    seg_frozen = rd(TOPO / "corridor_segment_id_12p5m.tif")[0].astype(np.int64)
    coll_frozen = rd(TOPO / "corridor_cell_collision_12p5m.tif")[0].astype(bool)
    roi_mask = np.zeros(shape, bool); roi_mask[ROI[0]:ROI[1] + 1, ROI[2]:ROI[3] + 1] = True
    reach = label // 100000

    base_short, base_short_roi = shortcut_edges(label, cor, adj), shortcut_edges(label, cor, adj, roi=ROI)
    cand_short, cand_short_roi = shortcut_edges(label, cand, adj), shortcut_edges(label, cand, adj, roi=ROI)
    cl_check = centerline_preserved(cl, cand)

    def _reach_contact(mask_):
        out = set()
        for (r0, c0, r1, c1, la, lb) in four_neighbor_edges(label, mask_):
            if la != lb:
                out.add(tuple(sorted((la // 100000, lb // 100000))))
        return out

    def _conf(mask_):
        have = [(a, b) for a, b in reach_pairs if (mask_ & (reach == a)).any() and (mask_ & (reach == b)).any()]
        rp = _reach_contact(mask_)
        return len(have), sum(1 for a, b in have if (a, b) in rp), [(a, b) for a, b in have if (a, b) not in rp]

    conf_bt, conf_bk, _ = _conf(cor)
    conf_t, conf_k, conf_lost = _conf(cand)
    multi_b = multi_c = 0
    for rid in np.unique(reach[cor]):
        m0 = cor & (reach == rid)
        if m0.any() and cc_label(m0, structure=ST4)[1] > 1:
            multi_b += 1
        m1 = cand & (reach == rid)
        if m1.any() and cc_label(m1, structure=ST4)[1] > 1:
            multi_c += 1
    # collision（与 P24-R1 同一代码路径）
    from scipy.spatial import cKDTree
    tree = cKDTree(sites_xy)
    dist8, idx8 = tree.query(corridor_xy, k=8)
    seg_ids, seg_w = sites["segment_id"][idx8], width[idx8]
    near_lab = seg_ids[:, 0]
    second_lab = np.zeros(len(rr_cor), np.int64); second_dist = np.full(len(rr_cor), np.inf); second_w = np.zeros(len(rr_cor))
    for j in range(1, 8):
        new = (seg_ids[:, j] != near_lab) & (second_dist == np.inf)
        second_lab[new], second_dist[new], second_w[new] = seg_ids[new, j], dist8[new, j], seg_w[new, j]
    nonadj = np.array([not is_adjacent(int(a), int(b), adj) and a != b for a, b in zip(near_lab, second_lab)])
    coll_vec = nonadj & (dist8[:, 0] <= seg_w[:, 0] / 2) & (second_dist <= second_w / 2)
    collision = np.zeros(shape, bool); collision[rr_cor[coll_vec], cc_cor[coll_vec]] = True
    # 候选掩膜复现
    gap = remove_shortcut_gaps(label, cor, cl, adj, max_iter=20)
    repro = dict(removed=gap["removed"], iterations=gap["iterations"], n_diff_cells=int((gap["mask"] != cand).sum()),
                 n_only_repro=int((gap["mask"] & ~cand).sum()), n_only_frozen=int((cand & ~gap["mask"]).sum()),
                 remaining_shortcuts=len(gap["remaining_edges"]))
    del gap
    seg_consistent = bool((label[cand] == seg_frozen[cand]).all())
    out = dict(wall_s=round(time.time() - t0, 1), n_adjacent_pairs=int(adj_info["n_adj"]),
               roi=dict(shortcut_baseline=len(base_short_roi), shortcut_candidate=len(cand_short_roi)),
               domain=dict(shortcut_baseline=len(base_short), shortcut_candidate=len(cand_short)),
               centerline=dict(total=cl_check["total"], lost=cl_check["lost"], preserved=cl_check["preserved"]),
               confluences=dict(baseline=f"{conf_bk}/{conf_bt}", candidate=f"{conf_k}/{conf_t}", baseline_total=conf_bt,
                                baseline_preserved=conf_bk, total=conf_t, preserved=conf_k, lost_pairs=conf_lost),
               collision=dict(recomputed=int(collision.sum()), roi=int((collision & roi_mask).sum()), frozen=int(coll_frozen.sum()),
                              frozen_equal=bool((collision == coll_frozen).all()), within_candidate=int((collision & cand).sum())),
               multi_component_reaches=dict(baseline=multi_b, candidate=multi_c),
               components_4=dict(baseline=int(cc_label(cor, structure=ST4)[1]), candidate=int(cc_label(cand, structure=ST4)[1])),
               candidate_mask_reproduction=repro, frozen_segment_ids_consistent_with_recomputed_labels=seg_consistent,
               corridor_cells=dict(baseline=int(cor.sum()), candidate=int(cand.sum()), removed=int((cor & ~cand).sum()), added=int((cand & ~cor).sum())),
               roi_corridor_cells=dict(baseline=int((cor & roi_mask).sum()), candidate=int((cand & roi_mask).sum())))
    aux = dict(label=label, cor=cor, cand=cand, cl=cl, adj=adj, sites=sites, tr=tr, crs=crs, collision=collision, seg_frozen=seg_frozen)
    return out, aux


# ---------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-builder", action="store_true")
    args = ap.parse_args()
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True); C.FIG.mkdir(parents=True, exist_ok=True)
    rows, r1, gate = ledger_rows()
    frozen = frozen_check(r1)
    print("frozen candidate hashes match R1:", frozen["all_match"], flush=True)

    # ---- 3. 构建器
    bld = builder_stage(r1) if not args.skip_builder else json.loads((SCRATCH / "builder_stage.json").read_text())
    C.write_json(SCRATCH / "builder_stage.json", bld)
    print("builder: C0 reproduced bitwise =", bld["c0_reproduced"], {k: v for k, v in bld["c0_file_equal"].items() if not v}, f"{time.time()-t0:.0f}s", flush=True)

    # ---- 读入 50 m 候选
    dem0, hdr0 = C.read_asc_fast(C.C0 / "dem.asc")
    ny, nx = dem0.shape
    c2_full, tr_c2, crs_c2, nd_c2, dt_c2 = rd(TOPO / "channel_burn_candidate_50m.tif")
    c2 = c2_full[:ny, :nx].astype(np.float64)
    c2a, hdr_a = C.read_asc_fast(SCRATCH / "C2a" / "dem.asc")
    for arr, name in ((c2a, "C2a"), (dem0, "C0")):
        assert (arr.shape == (ny, nx)), (name, arr.shape)
    # C2a 以与 C0 相同的 ASCII 精度入库（GeoTIFF 由 ASCII 值写入，保证运行文件==审计文件）
    write_asc(OUT / "C2a_dem_50m_E2.asc", c2a, hdr0["xllcorner"], hdr0["yllcorner"], 50.0, nodata=-9999.0, precision=2)
    write_asc(OUT / "C2_R1frozen_dem_50m_E2.asc", c2, hdr0["xllcorner"], hdr0["yllcorner"], 50.0, nodata=-9999.0, precision=2)
    c2, _ = C.read_asc_fast(OUT / "C2_R1frozen_dem_50m_E2.asc")          # 审计对象=实际将运行的文件（精度 2 位）
    c2a, _ = C.read_asc_fast(OUT / "C2a_dem_50m_E2.asc")
    rows[3]["sha256_dem"] = C.sha256(OUT / "C2a_dem_50m_E2.asc")
    tr50 = from_origin(hdr0["xllcorner"], hdr0["yllcorner"] + ny * 50.0, 50.0, 50.0)
    for name, arr in (("C0_dem_50m_E2", dem0), ("C2a_builder_50m_E2", c2a), ("C2_R1frozen_50m_E2", c2)):
        wr(OUT / f"{name}.tif", arr, tr50, "EPSG:32648", "float32", nodata=-9999.0)

    rows[3]["sha256_tif"] = C.sha256(OUT / "C2a_builder_50m_E2.tif")
    # ---- 2. 对齐
    align = dict(
        C0=dict(shape=[ny, nx], xll=hdr0["xllcorner"], yll=hdr0["yllcorner"], cellsize=hdr0["cellsize"], nodata_header=hdr0.get("nodata"),
                nodata_cells=int((dem0 <= -9998).sum()), dtype="float64 (ASCII %.2f)", crs="EPSG:32648（manifest/基线锁）"),
        C2=dict(shape_full=list(c2_full.shape), shape_used=[ny, nx], columns_outside_E2_domain=int(c2_full.shape[1] - nx),
                crs=str(crs_c2), transform_origin=[tr_c2.c, tr_c2.f], res=tr_c2.a, dtype=dt_c2, nodata=nd_c2,
                origin_offset_vs_C0_m=[tr_c2.c - hdr0["xllcorner"], tr_c2.f - (hdr0["yllcorner"] + ny * 50.0)],
                nodata_cells_in_domain=int((c2 <= -9998).sum()), vertical_unit="m（与 C0 同一高程基准；P24-R1 未闭合垂向基准，UNKNOWN）"),
        C2a=dict(shape=list(c2a.shape), header_equal_C0=all(hdr_a[k] == hdr0[k] for k in ("ncols", "nrows", "xllcorner", "yllcorner", "cellsize")),
                 nodata_cells=int((c2a <= -9998).sum())),
        resampling="无：C2 为冻结 50 m 栅格的子集（列 0:1485），C2a 由构建器直接在目标网格生成；未做任何重采样")
    align["compatible"] = (abs(align["C2"]["origin_offset_vs_C0_m"][0]) < 0.01 and abs(align["C2"]["origin_offset_vs_C0_m"][1]) < 0.01
                           and align["C2a"]["header_equal_C0"] and align["C0"]["nodata_cells"] == 0
                           and align["C2"]["nodata_cells_in_domain"] == 0 and align["C2a"]["nodata_cells"] == 0)

    # ---- 12.5 m 输入 + 改变分类
    dem_s = rd(TERR / "dem_smooth.tif")[0]
    bed_s = rd(CH / "dem_channel_12.5.tif")[0]
    cand_bed = rd(TOPO / "channel_burn_candidate_12p5m.tif")[0]
    cor = rd(CH / "corridor_12.5.tif")[0].astype(bool)
    cand = rd(TOPO / "corridor_topology_v1_12p5m.tif")[0].astype(bool)
    sl = (slice(0, ny * F), slice(0, nx * F))
    agg = lambda a: a[sl].reshape(ny, F, nx, F).mean(axis=(1, 3))  # noqa: E731
    cor_f, cand_f = agg(cor.astype(np.float32)), agg(cand.astype(np.float32))
    has_c0, has_cc = cor_f > 0, cand_f > 0
    natural50 = agg(dem_s)                        # 天然面 50 m 均值
    rows_c = []
    for name, arr in (("C2", c2), ("C2a", c2a)):
        d = arr - dem0
        chg = np.abs(d) >= 0.005
        k1 = has_c0 & ~has_cc       # 失去全部走廊子格
        k2 = has_c0 & has_cc        # 保留走廊子格（最小床面可能改变）
        k3 = ~has_c0 & has_cc       # 新增（候选应是基线子集：应为 0）
        k0 = ~has_c0 & ~has_cc      # 设计外
        frac = cand_f
        part = has_cc & (frac < 0.25)   # partitioned 规则：占比<0.25 的河槽格改用均值
        cls = dict(K0_outside_design=int((chg & k0).sum()), K1_lost_all_corridor=int((chg & k1).sum()),
                   K2_kept_corridor=int((chg & k2).sum()), K3_added_corridor=int((chg & k3).sum()),
                   K1_sign_violations=int((chg & k1 & (d < -0.005)).sum()),      # 失去河槽的格只应抬高（回填）
                   K2_sign_violations=int((chg & k2 & (d < -0.005)).sum()))
        low = chg & (d < -0.005)
        rr, cc = np.where(chg)
        bbox = [int(rr.min()), int(rr.max()), int(cc.min()), int(cc.max())] if len(rr) else None
        rows_c.append(dict(candidate=name, n_cells=int(arr.size), n_changed=int(chg.sum()), frac_changed=round(float(chg.mean()), 5),
                           d_min=round(float(d.min()), 3), d_max=round(float(d.max()), 3), d_mean=round(float(d[chg].mean()) if chg.any() else 0, 3),
                           d_p01=round(float(np.percentile(d[chg], 1)), 3) if chg.any() else None,
                           d_p50=round(float(np.percentile(d[chg], 50)), 3) if chg.any() else None,
                           d_p99=round(float(np.percentile(d[chg], 99)), 3) if chg.any() else None,
                           n_raised=int((chg & (d > 0)).sum()), n_lowered=int((chg & (d < 0)).sum()),
                           fill_volume_Mm3=round(float(d[chg & (d > 0)].sum() * 2500 / 1e6), 3),
                           cut_volume_Mm3=round(float(-d[chg & (d < 0)].sum() * 2500 / 1e6), 3),
                           net_volume_Mm3=round(float(d.sum() * 2500 / 1e6), 3), changed_bbox_rows_cols=bbox,
                           **cls, n_lowered_in_partition_rule=int((low & part).sum()), n_lowered_outside_partition_rule=int((low & ~part).sum()),
                           n_partitioned_rule_cells=int(part.sum()),
                           partitioned_rule_max_sill_m=round(float((arr - dem0)[part].max()), 3) if part.any() else 0.0,
                           partitioned_rule_mean_d_m=round(float((arr - dem0)[part].mean()), 3) if part.any() else 0.0,
                           n_channel_cells=int((has_cc if name == "C2a" else (cand_f >= 0.25)).sum())))
        wr(OUT / f"diff_{name}_minus_C0_50m_E2.tif", np.where(chg, d, 0.0).astype(np.float32), tr50, "EPSG:32648", "float32", nodata=0.0)
    diff = pd.DataFrame(rows_c)
    diff.to_csv(C.REP / "P24R2_03_geometry_diff_stats.csv", index=False, encoding="utf-8-sig")
    print(diff.T.to_string(), flush=True)

    # ---- 5. 拓扑（12.5 m 只读重算）
    top, aux = topology_125()
    print("topology 12.5 m:", json.dumps({k: v for k, v in top.items() if k != "candidate_mask_reproduction"}, ensure_ascii=False)[:600], flush=True)
    g = gate
    top_rows = [
        dict(metric="roi_shortcut_edges", scope="ROI 1.9 km", r1_baseline=g["roi_shortcut_edges_baseline"], r1_candidate=g["roi_shortcut_edges_candidate"],
             r2_baseline=top["roi"]["shortcut_baseline"], r2_candidate=top["roi"]["shortcut_candidate"]),
        dict(metric="global_shortcut_edges", scope="全模型域", r1_baseline=None, r1_candidate=g["global_shortcut_edges_candidate"],
             r2_baseline=top["domain"]["shortcut_baseline"], r2_candidate=top["domain"]["shortcut_candidate"]),
        dict(metric="centerline_cells_lost", scope="全模型域", r1_baseline=0, r1_candidate=g["centerline_cells_lost"],
             r2_baseline=0, r2_candidate=top["centerline"]["lost"]),
        dict(metric="true_confluences_preserved", scope="全模型域", r1_baseline=g["true_confluences_baseline_preserved"], r1_candidate=g["true_confluences_preserved"],
             r2_baseline=top["confluences"]["baseline_preserved"], r2_candidate=top["confluences"]["preserved"]),
        dict(metric="true_confluences_total", scope="全模型域", r1_baseline=g["true_confluences_baseline_total"], r1_candidate=g["true_confluences_total"],
             r2_baseline=top["confluences"]["baseline_total"], r2_candidate=top["confluences"]["total"]),
        dict(metric="collision_cells_12p5", scope="全模型域", r1_baseline=None, r1_candidate=g["collision_cells_explicit"],
             r2_baseline=None, r2_candidate=top["collision"]["recomputed"]),
        dict(metric="collision_cells_12p5_roi", scope="ROI 1.9 km", r1_baseline=None, r1_candidate=g["collision_cells_roi"],
             r2_baseline=None, r2_candidate=top["collision"]["roi"]),
        dict(metric="reaches_multi_component", scope="全模型域", r1_baseline=11, r1_candidate=g["reaches_multi_component"],
             r2_baseline=top["multi_component_reaches"]["baseline"], r2_candidate=top["multi_component_reaches"]["candidate"]),
        dict(metric="d8_contact_pairs (n_adjacent_pairs)", scope="全模型域", r1_baseline=g["n_adjacent_pairs"], r1_candidate=g["n_adjacent_pairs"],
             r2_baseline=top["n_adjacent_pairs"], r2_candidate=top["n_adjacent_pairs"]),
        dict(metric="channel_components_4n", scope="全模型域", r1_baseline=None, r1_candidate=None,
             r2_baseline=top["components_4"]["baseline"], r2_candidate=top["components_4"]["candidate"]),
    ]
    for r in top_rows:
        r["candidate_match_r1"] = (r["r1_candidate"] == r["r2_candidate"]) if r["r1_candidate"] is not None else None
        r["baseline_match_r1"] = (r["r1_baseline"] == r["r2_baseline"]) if r["r1_baseline"] is not None else None
    topdf = pd.DataFrame(top_rows)
    topdf.to_csv(C.REP / "P24R2_03_topology_metrics.csv", index=False, encoding="utf-8-sig")

    # 50 m 拓扑（E2 域）
    label, adj, sites, cl = aux["label"], aux["adj"], aux["sites"], aux["cl"]
    lab50 = np.zeros((ny, nx), np.int64)
    lf = label[sl].reshape(ny, F, nx, F)
    for i in range(ny):      # 每格取走廊子格中最多标签（众数）
        blk = lf[i]
        for j in range(nx):
            u, c = np.unique(blk[:, j, :][blk[:, j, :] > 0], return_counts=True)
            if len(u):
                lab50[i, j] = u[np.argmax(c)]
    seg_c = aux["seg_frozen"][sl].reshape(ny, F, nx, F)

    def unrep(mask50, segblk):
        out = np.zeros((ny, nx), bool)
        for i in range(ny):
            for j in range(nx):
                if not mask50[i, j]:
                    continue
                u = np.unique(segblk[i, :, j, :][segblk[i, :, j, :] > 0])
                for a in range(len(u)):
                    for b in range(a + 1, len(u)):
                        if not is_adjacent(int(u[a]), int(u[b]), adj):
                            out[i, j] = True
                            break
                    if out[i, j]:
                        break
        return out

    def short50(mask50):
        e = 0
        a_, b_ = lab50[:, :-1], lab50[:, 1:]
        m = mask50[:, :-1] & mask50[:, 1:] & (a_ > 0) & (b_ > 0) & (a_ != b_)
        for la, lb in zip(a_[m], b_[m]):
            e += 0 if is_adjacent(int(la), int(lb), adj) else 1
        a_, b_ = lab50[:-1, :], lab50[1:, :]
        m = mask50[:-1, :] & mask50[1:, :] & (a_ > 0) & (b_ > 0) & (a_ != b_)
        for la, lb in zip(a_[m], b_[m]):
            e += 0 if is_adjacent(int(la), int(lb), adj) else 1
        return int(e)
    cl50 = agg(cl.astype(np.float32)) > 0
    ch_c2 = cand_f >= 0.25
    t50 = []
    for name, m in (("C0", has_c0), ("C2a", has_cc), ("C2_partitioned", ch_c2)):
        t50.append(dict(candidate=name, n_channel_cells=int(m.sum()), components_4=int(cc_label(m, structure=ST4)[1]),
                        centerline_cells=int(cl50.sum()), centerline_cells_not_channel=int((cl50 & ~m).sum()),
                        unrepresentable_cells_50m=int(unrep(m, seg_c).sum()), shortcut_edges_50m=short50(m)))
    t50 = pd.DataFrame(t50)
    wr(OUT / "segment_label_mode_50m.tif", lab50.astype(np.int32), tr50, "EPSG:32648", "int32", nodata=0)
    faces = []

    def _faces(name, m):
        for tag, a_, b_, m_ in (("E", lab50[:, :-1], lab50[:, 1:], m[:, :-1] & m[:, 1:]),
                                ("S", lab50[:-1, :], lab50[1:, :], m[:-1, :] & m[1:, :])):
            mm = m_ & (a_ > 0) & (b_ > 0) & (a_ != b_)
            for r_, c_ in zip(*np.nonzero(mm)):
                la, lb = int(a_[r_, c_]), int(b_[r_, c_])
                if is_adjacent(la, lb, adj):
                    continue
                skip = (la // 100000 == lb // 100000) and abs(la % 100000 - lb % 100000) <= 2
                faces.append(dict(candidate=name, face=tag, row=int(r_), col=int(c_), label_a=la, label_b=lb,
                                  kind=("skip_bin_same_reach" if skip else "non_adjacent"),
                                  roi=bool(ROI[0] // F <= r_ <= ROI[1] // F and ROI[2] // F <= c_ <= ROI[3] // F)))
    for name, m in (("C0", has_c0), ("C2a", has_cc), ("C2_partitioned", ch_c2)):
        _faces(name, m)
    fdb = pd.DataFrame(faces)
    for r_ in t50.to_dict("records"):
        fs = fdb[fdb.candidate == r_["candidate"]]
        for kk, vv in dict(shortcut_edges_50m_skip_bin=int((fs.kind == "skip_bin_same_reach").sum()),
                           shortcut_edges_50m_non_adjacent=int((fs.kind == "non_adjacent").sum()),
                           shortcut_edges_50m_roi=int(fs.roi.sum())).items():
            t50.loc[t50.candidate == r_["candidate"], kk] = vv
    t50.to_csv(C.REP / "P24R2_03_topology_50m.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(faces).to_csv(OUT / "shortcut_faces_50m.csv", index=False, encoding="utf-8-sig")
    C.write_json(C.MAN / "P24R2_03_segment_adjacency.json", dict(n_adjacent_pairs=len(adj), pairs=sorted([int(a), int(b)] for a, b in adj)))

    # ---- 6. 纵向剖面与固定断面
    st = sites
    tr12 = aux["tr"]
    pd.DataFrame(dict(reach_id=np.asarray(st["reach_id"], np.int64), row12=np.asarray(st["row"], np.int32), col12=np.asarray(st["col"], np.int32),
                      x=tr12.c + (np.asarray(st["col"]) + 0.5) * tr12.a, y=tr12.f + (np.asarray(st["row"]) + 0.5) * tr12.e,
                      chainage_m=np.asarray(st["chainage"], float), segment_id=np.asarray(st["segment_id"], np.int64),
                      width_m=np.asarray(st["width"], float), depth_m=np.asarray(st["depth"], float))
                 ).to_parquet(OUT / "centerline_sites_12p5.parquet", index=False)
    seg_cells = {}
    lf_cand = aux["cand"][sl].reshape(ny, F, nx, F)
    segblk = aux["seg_frozen"][sl].reshape(ny, F, nx, F)
    seg_of_cell = {}
    prof_rows = []
    reach_span = pd.DataFrame(dict(rid=st["reach_id"], ch=st["chainage"])).groupby("rid")["ch"].agg(["min", "max", "size"])
    reach_span["span"] = reach_span["max"] - reach_span["min"]
    main_reaches = list(reach_span.sort_values("span", ascending=False).head(6).index)
    roi_reach = sorted(set(int(x) for x in st["reach_id"][(st["row"] >= ROI[0]) & (st["row"] <= ROI[1]) & (st["col"] >= ROI[2]) & (st["col"] <= ROI[3])]))
    seg_to_cell = {}
    ii, jj = np.nonzero(lf_cand.any(axis=(1, 3)))
    for i, j in zip(ii, jj):
        for s in np.unique(segblk[i, :, j, :][segblk[i, :, j, :] > 0]):
            seg_to_cell.setdefault(int(s), []).append((int(i), int(j)))
    def sub(mask):
        return {k: (v[mask] if isinstance(v, np.ndarray) and v.ndim == 1 and len(v) == len(mask) else v) for k, v in st.items()}
    prof = {}
    for rid in sorted(set(main_reaches + roi_reach)):
        ss = sub(st["reach_id"] == rid)
        segs = sorted(set(ss["segment_id"]))
        rec = []
        for s in segs:
            cells = seg_to_cell.get(int(s), [])
            if not cells:
                continue
            ci = [c[0] for c in cells]; cj = [c[1] for c in cells]
            ch = float(ss["chainage"][ss["segment_id"] == s].mean())
            rec.append(dict(reach_id=int(rid), segment_id=int(s), chainage_m=ch, n_cells=len(cells),
                            bed_C0=float(dem0[ci, cj].min()), bed_C2a=float(c2a[ci, cj].min()), bed_C2=float(c2[ci, cj].min()),
                            bed_natural_mean=float(natural50[ci, cj].min())))
        if len(rec) < 2:
            continue
        df = pd.DataFrame(rec).sort_values("chainage_m")
        prof[int(rid)] = df
        for col in ("bed_C0", "bed_C2a", "bed_C2"):
            z = df[col].to_numpy(); dz = np.diff(z)
            prof_rows.append(dict(reach_id=int(rid), series=col, n=len(z), chainage_span_m=float(df["chainage_m"].max() - df["chainage_m"].min()),
                                  n_adverse_slope=int((dz > 0.10).sum()), max_adverse_rise_m=round(float(dz.max()), 3),
                                  n_isolated_pits=int(sum(1 for k in range(1, len(z) - 1) if z[k] < min(z[k - 1], z[k + 1]) - 0.5)),
                                  n_abrupt_jumps=int((np.abs(dz) > 2.0).sum()), bed_min=float(z.min()), bed_max=float(z.max())))
    profdf = pd.DataFrame(prof_rows)
    profdf.to_csv(C.REP / "P24R2_03_profile_flags.csv", index=False, encoding="utf-8-sig")
    for rid, df in prof.items():
        df.to_csv(C.REP / f"P24R2_03_profile_reach{rid}.csv", index=False, encoding="utf-8-sig")

    # 固定断面集：P24-R1 HOO 候选断面
    grid = grid_from_asc(C.C0 / "dem.asc")
    geoms = gpd.read_file(ROOT / "data/processed/plan24_r1/hoo_candidates.gpkg", layer="candidate_geometries")
    nat = natural50
    xs_rows = []
    sec = geoms[(geoms.kind == "section") & geoms.usable]
    for _, g in sec.iterrows():
        tr_ = build_transect(grid, g.center_x, g.center_y, g.tangent_x, g.tangent_y, g.half_width_m, 2.5)
        rec = dict(geometry_id=g.geometry_id, station_id=str(g.station_id), role=str(g.role), width_m=g.width_m)
        for col, arr in (("C0", dem0), ("C2a", c2a), ("C2", c2), ("natural", nat)):
            z = sample_cell_centered(arr, grid, tr_["x"], tr_["y"])
            rec[f"bed_{col}"] = float(np.nanmin(z))
        zn = sample_cell_centered(nat, grid, tr_["x"], tr_["y"])
        for col, arr in (("C0", dem0), ("C2a", c2a), ("C2", c2)):
            z = sample_cell_centered(arr, grid, tr_["x"], tr_["y"])
            below = z < zn - 0.05
            rec[f"depth_{col}"] = float((zn - z).max())
            rec[f"xs_area_{col}"] = float(((zn - z) * 2.5)[below].sum())    # m²（取样间距 2.5 m）
            rec[f"xs_width_{col}"] = float(below.sum() * 2.5)
        xs_rows.append(rec)
    xs = pd.DataFrame(xs_rows)
    xs.to_csv(C.REP / "P24R2_03_cross_sections.csv", index=False, encoding="utf-8-sig")

    # ---- 7. 挖填体积
    vol_rows = [
        dict(item="burn_12p5_dscale0.75_baseline_E2cols", value_Mm3=round(float(np.where(cor[:, :E2_COLS12], dem_s[:, :E2_COLS12] - bed_s[:, :E2_COLS12], 0).sum()
                                                                              * 0.75 * 156.25) / 1e6, 2)),
        dict(item="burn_12p5_dscale0.75_candidate_frozen_E2cols", value_Mm3=round(float(np.where(cand[:, :E2_COLS12], dem_s[:, :E2_COLS12] - cand_bed[:, :E2_COLS12], 0).sum()
                                                                                      * 156.25) / 1e6, 2)),
        dict(item="burn_12p5_dscale0.75_candidate_frozen_full", value_Mm3=round(float(np.where(cand, dem_s - cand_bed, 0).sum() * 156.25) / 1e6, 2), r1_reported=259.15),
        dict(item="incision_50m_C0_E2", value_Mm3=round(float((natural50 - dem0).sum() * 2500 / 1e6), 2)),
        dict(item="incision_50m_C2a_E2", value_Mm3=round(float((natural50 - c2a).sum() * 2500 / 1e6), 2)),
        dict(item="incision_50m_C2_E2", value_Mm3=round(float((natural50 - c2).sum() * 2500 / 1e6), 2)),
    ]
    voldf = pd.DataFrame(vol_rows)
    voldf.to_csv(C.REP / "P24R2_03_volume_ledger.csv", index=False, encoding="utf-8-sig")

    # ---- 8. 掩膜
    man, _ = C.read_asc_fast(C.C0 / "manning.asc")
    nch = np.abs(man - 0.03) < 1e-9
    wr(OUT / "channel_protection_mask_50m_C0.tif", nch.astype(np.uint8), tr50, "EPSG:32648", "uint8", nodata=0)
    masks = dict(roughness_channel_cells=int(nch.sum()), dem_channel_cells_has_c=int(has_c0.sum()),
                 overlap=int((nch & has_c0).sum()), roughness_channel_not_in_dem_channel=int((nch & ~has_c0).sum()),
                 dem_channel_not_in_roughness_channel=int((~nch & has_c0).sum()),
                 candidate_channel_cells_has_cc=int(has_cc.sum()), candidate_partitioned_channel_cells=int(ch_c2.sum()),
                 rule="糙率主槽 = 走廊占比≥0.25（manning.asc==n_c·k_c=0.03）；地形河槽 = 任一走廊子格。两者口径不同，差异如实报告",
                 protection_mask="channel_protection_mask_50m_C0.tif = 糙率主槽格（后续土地覆盖糙率不得覆盖）")

    # ---- 图
    fig, axes = plt.subplots(1, 2, figsize=(16, 8))
    for ax, name, arr in zip(axes, ("C2a", "C2"), (c2a, c2)):
        d = np.where(has_c0 | has_cc, arr - dem0, np.nan)
        im = ax.imshow(d, cmap="RdBu_r", vmin=-5, vmax=5)
        ax.set_title(f"{name} − C0 高程差（仅设计走廊格；蓝=下切，红=回填）", fontsize=10)
        ax.set_aspect("equal"); plt.colorbar(im, ax=ax, shrink=0.7, label="m")
    fig.tight_layout(); fig.savefig(C.FIG / "P24R2_03_geometry_diff_map.png", dpi=130); plt.close(fig)
    n_p = max(1, len(prof)); ncol = 3; nrow = int(np.ceil(n_p / ncol))
    fig, axes = plt.subplots(nrow, ncol, figsize=(17, 4.2 * nrow), squeeze=False)
    for ax, (rid, df) in zip(axes.ravel(), prof.items()):
        for col, lab_, lw in (("bed_C0", "C0", 1.5), ("bed_C2a", "C2a", 1.0), ("bed_C2", "C2（R1 冻结）", 1.0)):
            ax.plot(df["chainage_m"] / 1000, df[col], lw=lw, label=lab_)
        ax.set_title(f"reach {rid}（{len(df)} 段）", fontsize=9); ax.set_xlabel("链程 (km)"); ax.set_ylabel("河槽最小床面 (m)")
        ax.grid(alpha=0.3); ax.legend(fontsize=7)
    for ax in axes.ravel()[n_p:]:
        ax.axis("off")
    fig.suptitle("主要 reach 纵向河槽剖面（50 m 链程 bin；只标记不修）", y=1.0)
    fig.tight_layout(); fig.savefig(C.FIG / "P24R2_03_longitudinal_profile.png", dpi=130); plt.close(fig)
    r0, r1_, c0, c1 = ROI[0] // F - 10, ROI[1] // F + 10, ROI[2] // F - 10, ROI[3] // F + 10
    fig, axes = plt.subplots(1, 3, figsize=(18, 6))
    for ax, (name, arr) in zip(axes, (("C0", dem0), ("C2a", c2a), ("C2", c2))):
        m = has_c0 if name == "C0" else has_cc
        show = np.where(m, arr, np.nan)[r0:r1_, c0:c1]
        im = ax.imshow(show, cmap="terrain")
        ax.set_title(f"{name} 1.9 km 颈部 ROI 河槽格床面", fontsize=10); ax.set_aspect("equal"); plt.colorbar(im, ax=ax, shrink=0.7)
    fig.tight_layout(); fig.savefig(C.FIG / "P24R2_03_ROI_corridor.png", dpi=130); plt.close(fig)

    # ---- 汇总与报告
    d2a, d2 = diff.iloc[0] if diff.iloc[0]["candidate"] == "C2a" else diff.iloc[1], diff.iloc[0] if diff.iloc[0]["candidate"] == "C2" else diff.iloc[1]
    c2_sill = float(d2["partitioned_rule_max_sill_m"]); c2a_sill = float(d2a["partitioned_rule_max_sill_m"])
    checks = dict(frozen_hashes_match_r1=frozen["all_match"], builder_reproduces_C0_bitwise=bld["c0_reproduced"],
                  grids_compatible=align["compatible"],
                  topology_reproduced=bool(all(r["candidate_match_r1"] for r in top_rows if r["candidate_match_r1"] is not None)
                                           and all(r["baseline_match_r1"] for r in top_rows if r["baseline_match_r1"] is not None)),
                  candidate_mask_reproduced=(top["candidate_mask_reproduction"]["n_diff_cells"] == 0),
                  frozen_collision_raster_equal=top["collision"]["frozen_equal"],
                  frozen_segment_labels_consistent=top["frozen_segment_ids_consistent_with_recomputed_labels"],
                  change_footprint_within_design=bool((diff["K0_outside_design"] == 0).all() and (diff["K3_added_corridor"] == 0).all()),
                  c2_equals_c2a_outside_partition_rule=None,
                  no_nodata_in_domain=bool(align["C0"]["nodata_cells"] == 0 and align["C2"]["nodata_cells_in_domain"] == 0 and align["C2a"]["nodata_cells"] == 0))
    d2a_, d2_ = (diff.set_index("candidate").loc["C2a"], diff.set_index("candidate").loc["C2"])
    checks["c2_equals_c2a_outside_partition_rule"] = bool(np.abs(c2 - c2a)[~part][np.abs(c2 - c2a)[~part] >= 0.005].size == 0)
    checks["no_unexplained_change"] = bool(d2a_["K1_sign_violations"] == 0 and d2a_["K2_sign_violations"] == 0 and d2a_["n_lowered"] == 0
                                           and d2_["K1_sign_violations"] == 0 and d2_["n_lowered_outside_partition_rule"] == 0
                                           and checks["c2_equals_c2a_outside_partition_rule"])
    status = "PASS" if all(v is not False for v in checks.values()) else "FAIL"
    man_ = dict(wp="P24R2-03", created_utc=C.now_utc(), status=status, checks=checks, ledger=rows, frozen_hashes=frozen,
                builder=bld, alignment=align, diff_stats=diff.to_dict("records"), topology_12p5=top, topology_50m=t50.to_dict("records"),
                profile_flags=profdf.to_dict("records"), volumes=vol_rows, masks=masks, gate_r1=gate,
                candidate_sha256={p.name: C.sha256(p) for p in sorted(OUT.glob("*"))},
                ascii_dem_sha256=dict(C0=C.sha256(C.C0 / "dem.asc"), C2a=C.sha256(OUT / "C2a_dem_50m_E2.asc"), C2=C.sha256(OUT / "C2_R1frozen_dem_50m_E2.asc")),
                environment=C.env_versions(), git=C.git_state(), wall_s=round(time.time() - t0, 1))
    C.write_json(C.MAN / "P24R2_03_geometry_manifest.json", man_)
    pd.DataFrame(rows).to_csv(C.REP / "geometry_candidate_ledger.csv", index=False, encoding="utf-8-sig")
    write_report(man_, diff, topdf, t50, profdf, xs)
    print(json.dumps(dict(status=status, checks=checks, wall_s=man_["wall_s"]), ensure_ascii=False, indent=1))
    return 0 if status == "PASS" else 1


def write_report(m: dict, diff, topdf, t50, profdf, xs) -> None:
    bld, al, top, g = m["builder"], m["alignment"], m["topology_12p5"], m["gate_r1"]
    d = {r["candidate"]: r for r in m["diff_stats"]}
    f = lambda v, n=3: ("—" if v is None else (f"{v:.{n}g}" if isinstance(v, float) else str(v)))  # noqa: E731
    md = lambda k: " | ".join(f(r[k]) for r in m["diff_stats"])  # noqa: E731
    L = ["# P24R2-03 几何候选输入审计（C0 / C2 / C3 / C2a）", "",
         "## 0. 工作包交付格式（10 项）", "",
         f"1. **状态：** `{m['status']}`" + ("" if m["status"] == "PASS" else f"（未通过项：{[k for k, v in m['checks'].items() if not v]}）"),
         "2. **实际执行命令与退出码：** `.venv/bin/python scripts/plan24_r2/24r2_03_geometry_audit.py`（rc="
         f"{0 if m['status'] == 'PASS' else 1}）；冻结构建器复现与 C2a 生成：`scripts/09_case.py`（rc={bld['c0_rebuild']['rc']}/{bld['c2a']['rc']}，完整命令见 "
         "`runs/plan24_r2/P24R2_03_builder/*/builder_command.json`）。",
         "3. **代码与配置：** 新增 `scripts/plan24_r2/24r2_03_geometry_audit.py` 与派生候选 `data/derived/plan24_r2/geometry/`；"
         "未修改任何正式 DEM、配置或 P24-R1 冻结候选。",
         "4. **正式文件未改证明：** P24-R1 冻结候选与基线走廊/中心线 7 个栅格 SHA-256 与 `P24R1_11_candidate_versions.json` 逐项一致："
         f"{m['frozen_hashes']['all_match']}；C0 `dem.asc` SHA `{m['ascii_dem_sha256']['C0'][:16]}…` 不变；冻结构建器原样重建 C0 的全部输出与冻结 C0 逐位一致："
         f"{bld['c0_reproduced']}（dem/manning/start/bci/bdy/rain/stage/run.par）。",
         "5. **输入/输出 SHA-256：** `manifests/plan24_r2/P24R2_03_geometry_manifest.json`（候选清单、候选 GeoTIFF 与 ASCII、派生差值栅格、主槽保护掩膜）。",
         "6. **测试：** `tests/plan24_r2/test_geometry_audit.py`（候选哈希、对齐、改变范围、拓扑复现、掩膜）；结果见 P24R2-11 汇总。",
         f"7. **量化结果：** C2a 相对 C0 改变 {d['C2a']['n_changed']} 格（{100*d['C2a']['frac_changed']:.3f} %），回填 {d['C2a']['fill_volume_Mm3']} Mm³、下切 {d['C2a']['cut_volume_Mm3']} Mm³，"
         f"最大 {d['C2a']['d_max']} m；C2（R1 冻结 partitioned）改变 {d['C2']['n_changed']} 格，回填 {d['C2']['fill_volume_Mm3']} Mm³、下切 {d['C2']['cut_volume_Mm3']} Mm³，"
         f"其中 {d['C2']['n_partitioned_rule_cells']} 格受“占比<0.25 改用均值”规则影响（最大壅高 {d['C2']['partitioned_rule_max_sill_m']} m）；"
         f"规则格外 C2 与 C2a 逐位相同={m['checks']['c2_equals_c2a_outside_partition_rule']}，C2 的 {d['C2']['n_lowered']} 个下切格全部落在规则格内"
         f"（规则外 {d['C2']['n_lowered_outside_partition_rule']} 个）。",
         "8. **证据等级：** `REPRODUCED`（哈希、构建器复现、拓扑重算）；`DIAGNOSTIC`（派生候选 C2a）。",
         "9. **未解决问题：** 真实测验断面 UNKNOWN（P24-R1）；垂向基准未闭合；collision 601 格（12.5 m）不可由单一 50 m 床面表达；见 §9。",
         "10. **下一步允许性：** " + ("允许进入 P24R2-04（C2 与 C2a 都作为单因素几何候选运行；C3 不单独运行）。" if m["status"] == "PASS" else "未通过，须先解决上述项。"), "",
         "## 1. 候选清单（只读 P24-R1 冻结件）", "",
         "| 候选 | 角色 | 文件 | 构造方法 | SHA-256（DEM / 走廊） | 状态 |", "|---|---|---|---|---|---|"]
    for r in m["ledger"]:
        L.append(f"| {r['candidate']} | {r['role']} | `{r['files']}` | {r['construction']} | `{str(r['sha256_dem'])[:16]}…` / `{str(r.get('sha256_corridor'))[:16]}…` | {r['status']} |")
    L += ["", "C2 与 C3 是同一走廊栅格（P24-R1 冻结矩阵中 C2=E2 事件、C3=E1 影子事件）；对 E2 水动力不是两个几何，E2 只运行一次（记为 C2），C3 的含义在 P24R2-12 复核。", "",
          "## 2. 栅格元数据与 50 m 网格对齐", "",
          "| 项 | C0 | C2（R1 冻结） | C2a |", "|---|---|---|---|",
          f"| 行列 | {al['C0']['shape']} | 全图 {al['C2']['shape_full']}，取 E2 域 {al['C2']['shape_used']}（域外 {al['C2']['columns_outside_E2_domain']} 列不用） | {al['C2a']['shape']} |",
          f"| CRS / 像元 | EPSG:32648 / 50 m | {al['C2']['crs']} / {al['C2']['res']} m | 同 C0 |",
          f"| 原点偏移 vs C0 (m) | — | {al['C2']['origin_offset_vs_C0_m']}（ASCII 头 2 位小数舍入） | 头逐项相同={al['C2a']['header_equal_C0']} |",
          f"| 数据类型 / NoData | {al['C0']['dtype']} / 头 {al['C0']['nodata_header']}，域内 NoData 格 {al['C0']['nodata_cells']} | {al['C2']['dtype']} / nodata {al['C2']['nodata']}，域内 {al['C2']['nodata_cells_in_domain']} 格 | 域内 {al['C2a']['nodata_cells']} 格 |",
          f"| 垂向单位 | m | {al['C2']['vertical_unit']} | m |",
          f"| 重采样 | — | {al['resampling']} | — |", "",
          f"对齐相容：**{al['compatible']}**。", "",
          "## 3. 冻结构建器复现与 C2a 派生", "",
          f"- `scripts/09_case.py`（未改动）以 C0 参数原样重建：dem.asc、manning.asc、start.wd、model.bci、model.bdy、net_rain.rain、stage.stage、run.par 与冻结 C0 **逐位一致**（{bld['c0_reproduced']}）"
          "→ 构建器可作为“C0 同一聚合规则”的权威实现。",
          "- C2a = 同一构建器 + R1 冻结候选走廊 `corridor_topology_v1_12p5m.tif` + 冻结候选床面 `channel_burn_candidate_12p5m.tif`（已含 dscale 0.75，故传 `--dscale 1.0`，避免二次缩放）；"
          "非河槽格用候选床面（=天然 dem_smooth）的 16 子格均值。构建器同时输出的 manning/bci/bdy 不使用（会改动糙率场与边界识别，属第二因子）；水动力对照只取 `dem.asc`。",
          "- C2（R1 冻结 50 m）的聚合规则与 C0 不同：候选占比 < 0.25 的河槽格改用 16 子格均值。S11 已证明该规则会把窄河段深槽（明江县城以北）抹平成门槛；本审计量化其影响（§4）。", "",
          "## 4. 高程差与改变范围", "",
          "| 项 | " + " | ".join(r["candidate"] for r in m["diff_stats"]) + " |", "|---|---|" + "---|" * len(m["diff_stats"])]
    for k, lab_ in (("n_changed", "改变格数（|Δ|≥0.005 m）"), ("frac_changed", "改变比例"), ("d_min", "Δmin (m)"), ("d_max", "Δmax (m)"),
                    ("d_mean", "Δmean（改变格）"), ("d_p01", "Δp01"), ("d_p50", "Δp50"), ("d_p99", "Δp99"), ("n_raised", "抬高格（回填）"),
                    ("n_lowered", "降低格（下切）"), ("n_lowered_in_partition_rule", "下切格中属 partitioned 规则格"),
                    ("n_lowered_outside_partition_rule", "下切格中在规则之外（须为 0）"), ("fill_volume_Mm3", "回填体积 (Mm³)"), ("cut_volume_Mm3", "下切体积 (Mm³)"), ("net_volume_Mm3", "净体积 (Mm³)"),
                    ("changed_bbox_rows_cols", "改变范围 bbox [r0,r1,c0,c1]"), ("K0_outside_design", "K0 设计外改变格"), ("K1_lost_all_corridor", "K1 失去全部走廊子格"),
                    ("K2_kept_corridor", "K2 保留走廊子格"), ("K3_added_corridor", "K3 新增走廊格"), ("K1_sign_violations", "K1 符号违例（应只抬高）"),
                    ("K2_sign_violations", "K2 符号违例（应只抬高）"), ("n_partitioned_rule_cells", "partitioned 规则影响格"), ("partitioned_rule_max_sill_m", "该规则最大壅高 (m)"),
                    ("n_channel_cells", "河槽格数（50 m）")):
        L.append(f"| {lab_} | " + " | ".join(str(r[k]) for r in m["diff_stats"]) + " |")
    L += ["", "分类口径：K1=基线有走廊子格而候选没有（应回填到天然面）；K2=两者都有（最小床面只应抬高）；K3=候选新增（候选应为基线子集，须为 0）；K0=两者都没有（必须为 0）。"
          "差值栅格：`data/derived/plan24_r2/geometry/diff_*_minus_C0_50m_E2.tif`；图：`figures/plan24_r2/P24R2_03_geometry_diff_map.png`。", "",
          "## 5. 拓扑指标（与 P24-R1 门禁逐项对照）", "",
          "12.5 m 只读重算：用 P24-R1 同一库函数（MERIT D8 reach/segment 图、邻接集合、标签、捷径边、汇流接触、collision、分量）。", "",
          "| 指标 | 范围 | R1 基线 | R1 候选 | R2 基线 | R2 候选 | 候选一致 | 基线一致 |", "|---|---|---:|---:|---:|---:|---|---|"]
    for r in topdf.to_dict("records"):
        L.append(f"| {r['metric']} | {r['scope']} | {f(r['r1_baseline'])} | {f(r['r1_candidate'])} | {f(r['r2_baseline'])} | {f(r['r2_candidate'])} | {r['candidate_match_r1']} | {r['baseline_match_r1']} |")
    rp = top["candidate_mask_reproduction"]
    L += ["", f"- 冻结候选掩膜可复现：`remove_shortcut_gaps` 重跑与冻结 `corridor_topology_v1_12p5m.tif` 相差 {rp['n_diff_cells']} 格（移除 {rp['removed']} 格，{rp['iterations']} 轮，残余捷径 {rp['remaining_shortcuts']}）；"
          f"冻结 segment 标签与重算标签一致：{top['frozen_segment_ids_consistent_with_recomputed_labels']}；collision 栅格重算逐位一致：{top['collision']['frozen_equal']}。",
          f"- 走廊格：基线 {top['corridor_cells']['baseline']}，候选 {top['corridor_cells']['candidate']}（移除 {top['corridor_cells']['removed']}，新增 {top['corridor_cells']['added']}）。", "",
          "50 m（E2 域）：", "",
          "“非相邻接触边”= 相邻两个河槽格的众数 segment 标签不在 12.5 m 邻接集合内。同一 reach 内只隔 1 个链程 bin（|Δbin|≤2）的边多是 50 m 众数标签“跳 bin”造成的伪捷径，单列为 `skip_bin`；"
          "其余 `non_adjacent` 才是候选的跨段捷径。该统计只用于定位，是否构成非物理捷径由 P24R2-04 的穿面通量判定。", "",
          "| 候选 | 河槽格 | 4 邻域分量 | 中心线格 | 中心线格非河槽 | 不可表达格（非相邻 segment 同格） | 50 m 非相邻接触边 | 其中 skip_bin / non_adjacent | ROI 内 |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for r in t50.to_dict("records"):
        L.append(f"| {r['candidate']} | {r['n_channel_cells']} | {r['components_4']} | {r['centerline_cells']} | {r['centerline_cells_not_channel']} | {r['unrepresentable_cells_50m']} | {r['shortcut_edges_50m']} | {r['shortcut_edges_50m_skip_bin']} / {r['shortcut_edges_50m_non_adjacent']} | {r['shortcut_edges_50m_roi']} |")
    L += ["", "## 6. 纵向剖面与固定断面（只标记，不修）", "",
          "沿 MERIT D8 reach 链程（50 m bin）取该 segment 走廊所在 50 m 格的最小床面；固定断面集 = P24-R1 HOO 候选断面。逆坡=相邻 bin 床面上升 >0.10 m；孤立洼地=低于两侧 ≥0.5 m；突变=相邻 bin |Δ|>2 m。", "",
          "| reach | 序列 | 段数 | 链程跨度 (m) | 逆坡段 | 最大逆坡 (m) | 孤立洼地 | 突变 | 床面 min/max |", "|---:|---|---:|---:|---:|---:|---:|---:|---|"]
    for r in profdf.to_dict("records"):
        L.append(f"| {r['reach_id']} | {r['series']} | {r['n']} | {r['chainage_span_m']:.0f} | {r['n_adverse_slope']} | {r['max_adverse_rise_m']} | {r['n_isolated_pits']} | {r['n_abrupt_jumps']} | {r['bed_min']:.2f}/{r['bed_max']:.2f} |")
    L += ["", f"断面汇总（{len(xs)} 个固定断面）：床面/深度/面积/宽度见 `P24R2_03_cross_sections.csv`；图 `figures/plan24_r2/P24R2_03_longitudinal_profile.png`、`P24R2_03_ROI_corridor.png`。", "",
          "## 7. 挖填体积（12.5 m 原始候选 vs 50 m 聚合）", "", "| 项 | 体积 (Mm³) |", "|---|---:|"]
    for v in m["volumes"]:
        L.append(f"| {v['item']} | {v['value_Mm3']}" + (f"（R1 报告 {v['r1_reported']}）" if v.get("r1_reported") else "") + " |")
    mk = m["masks"]
    L += ["", "## 8. 河槽掩膜与主槽糙率掩膜", "",
          f"- 糙率主槽格（C0 `manning.asc`==0.03）：{mk['roughness_channel_cells']}；地形河槽格（任一走廊子格）：{mk['dem_channel_cells_has_c']}；重叠 {mk['overlap']}；"
          f"糙率主槽而不在地形河槽：{mk['roughness_channel_not_in_dem_channel']}；地形河槽而非糙率主槽：{mk['dem_channel_not_in_roughness_channel']}。",
          f"- {mk['rule']}。主槽区域可独立识别：`channel_protection_mask_50m_C0.tif`（{mk['protection_mask']}）。", "",
          "## 9. 结论与未解决问题", "",
          f"- C0/C2/C2a 坐标与网格相容；拓扑指标与 P24-R1 门禁逐项一致（{m['checks']['topology_reproduced']}），冻结候选掩膜可复现（{m['checks']['candidate_mask_reproduced']}）。",
          f"- C2a 的改变全部落在设计走廊内（K0={d['C2a']['K0_outside_design']}，K3={d['C2a']['K3_added_corridor']}），只表现为回填（K1/K2 符号违例 {d['C2a']['K1_sign_violations']}/{d['C2a']['K2_sign_violations']}）。",
          f"- C2（R1 冻结 partitioned）除走廊变化外还叠加了聚合规则变化：{d['C2']['n_partitioned_rule_cells']} 个窄河槽格被均值化，最大壅高 {d['C2']['partitioned_rule_max_sill_m']} m —— 对 E2 不是纯几何因子；"
          "按计划第 8 条作为“C2 原样”与“C2a 同规则”两个版本一并进入 P24R2-04，结论以 C2a（单因素）为主、C2 用于说明聚合规则的影响。",
          f"- 分解核验：规则格（候选占比 <0.25）之外 C2 与 C2a 逐位相同（{m['checks']['c2_equals_c2a_outside_partition_rule']}）；C2 的 {d['C2']['n_lowered']} 个下切格"
          f"全部是规则格（陡坡上 16 子格均值低于窄河槽子格的最小床面），不是河道下切，属聚合规则的已知副作用，已在 S11 记录。",
          "- 12.5 m collision 601 格（ROI 7 格）在 50 m 单床面下不可表达，候选只作诊断，不覆盖正式 DEM。",
          "- 未解决：真实测验断面 UNKNOWN；垂向基准未闭合（P24-R1 SWOT 审计）；剖面逆坡/洼地只是标记，未平滑或填洼。", ""]
    (C.REP / "P24R2_03_geometry_candidate_audit.md").write_text("\n".join(L), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
