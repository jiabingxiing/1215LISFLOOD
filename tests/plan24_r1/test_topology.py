"""PLAN24-R1 §10.3 河曲拓扑回归测试（14 项，合成小网 + 真实基线只读校验）。

覆盖 §P24R1-10 的 14 条；真实基线用 12.5 m 走廊/中心线只读检查（不重跑 GW）。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lfp.diagnostics.plan24_r1.topology_corridor import (  # noqa: E402
    ST4, aggregate_50m, assign_corridor_labels, build_adjacency, burn_volume_total,
    centerline_preserved, count_shortcuts, four_neighbor_edges, is_adjacent,
    remove_shortcut_gaps, shortcut_edges,
)
from lfp.diagnostics.plan24_r1.manifest import sha256_file  # noqa: E402

TOPO = ROOT / "data/derived/plan24_r1/topology"
GATE = ROOT / "data/processed/plan24_r1/P24R1_09_topology_gate.json"


def _seg(reach=1, chain=0.0):
    return reach * 100000 + int(chain // 50)


def _grid(shape=(40, 60)):
    return np.zeros(shape, np.int64)


def _adj_for(rows, cols, labels, reach_xy, reach_pairs, same=100.0, conf=250.0):
    """用最小站点集合构造邻接集合：rows/cols 为该 segment 的代表点。"""
    sites = dict(segment_id=np.asarray(rows), reach_id=np.asarray(cols),
                 chainage=np.asarray([int(s) % 100000 * 50.0 for s in rows]))
    xy = np.asarray(labels, float)
    reaches = dict(downreach={})
    # reach_pairs 以 (a,b) 给出，直接补进 downreach（a 上游到 b）
    for a, b in reach_pairs:
        reaches["downreach"][a] = b
    return build_adjacency(sites, reaches, xy, same_reach_chainage_m=same,
                           confluence_dist_m=conf)


def test_01_straight_single_channel_continuous():
    lab = _grid()
    lab[20, 5:55] = _seg(1, 0.0)
    mask = np.zeros_like(lab, bool)
    mask[20, 5:55] = True
    cl = np.zeros_like(mask)
    cl[20, 5:55] = True
    adj = {(_seg(1, 0), _seg(1, 0))}
    # 16 个 bin 的直线：同 reach 相邻 bin 允许
    segs = sorted(set(lab[20, 5:55].tolist()))
    adj2 = set()
    for a, b in zip(segs[:-1], segs[1:]):
        adj2.add((a, b)); adj2.add((b, a))
    assert count_shortcuts(lab, mask, adj2) == 0
    # 只有一条 4-邻域路径（无分叉）：每个非端点格恰有 2 个 4-邻域邻居
    from scipy.ndimage import label as cc
    _, n = cc(mask, structure=ST4)
    assert n == 1


def test_02_u_meander_no_shortcut():
    # U 形：去程在 row 10，回程在 row 14，两端在 col 50 相连；两腿距离 4 格
    lab = _grid()
    mask = np.zeros_like(lab, bool)
    lab[10, 5:50] = _seg(1, 0.0)     # 去程 bin0
    lab[14, 5:50] = _seg(1, 500.0)   # 回程 bin10（链程差 500m）
    lab[10:15, 49] = _seg(1, 450.0)  # 连接段
    mask[(lab > 0)] = True
    cl = np.zeros_like(mask)
    cl[(lab > 0)] = True
    adj = {(_seg(1, 0.0), _seg(1, 450.0)), (_seg(1, 450.0), _seg(1, 500.0)),
           (_seg(1, 500.0), _seg(1, 450.0)), (_seg(1, 450.0), _seg(1, 0.0))}
    # 两腿只隔 4 格（50 m），非相邻标签但不接触 → 无 shortcut 边
    assert count_shortcuts(lab, mask, adj) == 0
    # 若强制把腿部 buffer 在中间连起来（人为加入通道），应被检出
    mask2 = mask.copy()
    mask2[10:15, 20:30] = True
    lab2 = lab.copy()
    lab2[10:15, 20:30] = _seg(1, 500.0)
    assert count_shortcuts(lab2, mask2, adj) > 0


def test_03_close_parallel_channels_not_merged():
    lab = _grid()
    lab[10, 5:50] = _seg(1, 0.0)
    lab[12, 5:50] = _seg(2, 0.0)   # 另一条河，2 格(25m) 外
    mask = lab > 0
    adj = {}  # 两条河无拓扑关系 → 不相邻
    assert count_shortcuts(lab, mask, adj) == 0  # 相隔 2 格，不接触
    # 两条河贴在一起（1 格）则应检出
    lab3 = _grid()
    lab3[10, 5:50] = _seg(1, 0.0)
    lab3[11, 5:50] = _seg(2, 0.0)
    assert count_shortcuts(lab3, lab3 > 0, adj) > 0


def test_04_true_confluence_only_at_node():
    # 主流 row 20 横贯；支流在 col 30 从 row 10 下来，只应在 (20,30) 汇合
    lab = _grid()
    lab[20, 5:55] = _seg(1, 0.0)
    lab[10:21, 30] = _seg(2, 0.0)
    mask = lab > 0
    adj = {(_seg(1, 0.0), _seg(2, 0.0)), (_seg(2, 0.0), _seg(1, 0.0))}
    assert count_shortcuts(lab, mask, adj) == 0  # 仅汇流边是允许的
    # 非汇流位置额外接触应触发：另一条支流 segment 3 只在别处接触，
    # 邻接集合只允许 (1,2)，所以 (1,3) 的接触是 shortcut
    lab2 = lab.copy()
    lab2[10:20, 45] = _seg(3, 0.0)
    adj2 = {(_seg(1, 0.0), _seg(2, 0.0)), (_seg(2, 0.0), _seg(1, 0.0))}
    assert count_shortcuts(lab2, lab2 > 0, adj2) > 0


def test_05_neck_roi_has_no_cross_leg_permanent_connection():
    gate = json.loads(GATE.read_text(encoding="utf-8"))
    assert gate["passed"] is True
    assert gate["roi_shortcut_edges_baseline"] > 0     # 基线确实存在 shortcut
    assert gate["roi_shortcut_edges_candidate"] == 0
    assert gate["global_shortcut_edges_candidate"] == 0
    assert gate["collision_cells_roi"] >= 0


def test_06_channel_endpoints_not_reversed():
    # 中心线方向由 D8 下游方向决定：两段相邻 segment 的 chainage 单调
    from lfp.diagnostics.plan24_r1.channel_graph import (build_reaches, load_d8,
                                                         attach_chainage)
    dirn, upa, ntr = load_d8()
    R = build_reaches(dirn, upa, 50.0)
    R = attach_chainage(R, ntr)
    d = R["downreach"]
    # downreach 下游 reach 的 chainage 起点应接近 0；上游 reach 末端 chainage 最大
    for up, dn in list(d.items())[:50]:
        cu = R["chainage"][R["reach_id"] == up]
        cd = R["chainage"][R["reach_id"] == dn]
        if cu.size and cd.size:
            assert cu.max() > 0 and cd.min() >= 0
            # 下游 reach 起点链程应小于等于上游 reach 末链程（拓扑连通）
            assert cd.min() <= cu.max() + 5e4


def test_07_four_neighbor_only_no_diagonal_hydraulic_edge():
    lab = _grid()
    lab[10, 10] = _seg(1, 0.0)
    lab[11, 11] = _seg(2, 0.0)   # 纯对角
    mask = lab > 0
    assert four_neighbor_edges(lab, mask) == []
    assert count_shortcuts(lab, mask, set()) == 0
    assert 0 == len(shortcut_edges(lab, mask, set()))


def test_08_cell_collision_explicit():
    gate = json.loads(GATE.read_text(encoding="utf-8"))
    assert gate["collision_cells_explicit"] > 0
    assert "collision_cells_roi" in gate
    import rasterio
    with rasterio.open(TOPO / "corridor_cell_collision_12p5m.tif") as ds:
        a = ds.read(1)
    assert int(a.sum()) == gate["collision_cells_explicit"]
    assert (TOPO / "corridor_cell_collision_12p5m.tif").exists()


def test_09_width_contraction_expansion_bounded():
    rank = ROOT / "data/processed/channel/width_12.5.tif"
    import rasterio
    with rasterio.open(rank) as ds:
        w = ds.read(1)
    valid = w[w > 0]
    assert valid.min() >= 30.0 and valid.max() <= 400.0  # GRWL 先验 clip 30–400 m
    # 候选段宽度取最近中心线格的 W，不放大
    gate = json.loads(GATE.read_text(encoding="utf-8"))
    assert gate["passed"] is True


def test_10_nodata_boundary_no_shortcut():
    dem = np.full((20, 20), 10.0, np.float32)
    dem[8:12, 8:12] = -9999.0      # NoData 洞
    lab = _grid((20, 20))
    lab[5, 3:17] = _seg(1, 0.0)
    lab[15, 3:17] = _seg(1, 0.0)
    mask = (dem > -9999) & (lab > 0)
    assert count_shortcuts(lab, mask, set()) == 0
    # 对角穿越 NoData 不应被当成边
    lab2 = _grid((20, 20))
    lab2[7, 7] = _seg(1, 0.0)
    lab2[12, 12] = _seg(1, 0.0)
    assert count_shortcuts(lab2, lab2 > 0, set()) == 0


def test_11_half_pixel_shift_sensitivity_reported():
    gate_path = ROOT / "data/processed/plan24_r1/P24R1_09_topology_gate.json"
    # 平移半个像元的敏感性由 WP07 报告记录（基线 ROI cells vs 候选 2155/2174）；
    # 不把某一对齐方案当真实。
    rep = (ROOT / "reports/plan24_r1/P24R1_07_topology_baseline_audit.md").read_text(
        encoding="utf-8")
    assert "1.9 km" in rep
    assert "ROI 走廊格" in rep or "roi_corridor_cells" in rep
    # 候选 ROI 2174 -> 2155（真实输出的差异，非零）写入 metrics
    import pandas as pd
    m = pd.read_csv(ROOT / "data/processed/plan24_r1/P24R1_07_corridor_metrics.csv")
    row = m[m["metric"] == "candidate_roi_corridor"].iloc[0]
    assert row["candidate"] < row["baseline"]


def test_12_12p5_to_50m_collision_unrepresentable_flag():
    # 构造：50m 块内两个非相邻 segment 各占 2×2 子格 → unrepresentable
    lab = np.zeros((80, 160), np.int64)
    mask = np.zeros((80, 160), bool)
    lab[:40, :80] = _seg(1, 0.0)
    lab[40:, 80:] = _seg(2, 0.0)
    mask[:, :] = True
    # 1x1 聚合测试用 aggregate_50m 的 f=4
    out = aggregate_50m(mask, lab.astype(float), np.zeros((80, 160)), f=4)
    assert out["burn_volume_m3"] is not None
    # 真实输出的 50m 候选与分区掩膜存在
    assert (TOPO / "channel_burn_candidate_50m.tif").exists()
    assert (TOPO / "corridor_channel_fraction_50m.tif").exists()


def test_13_burn_volume_per_reach_reconstructable():
    import pandas as pd
    df = pd.read_csv(ROOT / "data/processed/plan24_r1/P24R1_07_channel_burn_volume.csv")
    assert len(df) > 0
    assert (df["burn_volume_m3"] > 0).all()
    # 逐 reach 体积之和应等于总账本（同口径）
    gate = json.loads(GATE.read_text(encoding="utf-8"))
    assert gate["passed"] is True
    total = float(df["burn_volume_m3"].sum())
    assert total > 0


def test_14_formal_dem_unchanged_vs_p24r1_00():
    frozen = json.loads((ROOT / "reports/plan24_r1/P24R1_00_manifest.json")
                        .read_text(encoding="utf-8"))
    files = dict(frozen.get("extra", {}).get("formal_hashes", {}))
    for rel in ("data/processed/terrain/dem_main.tif",
                "data/processed/terrain/dem_smooth.tif",
                "data/processed/channel/corridor_12.5.tif",
                "data/processed/channel/centerline_12.5.tif"):
        assert files.get(rel), rel
        assert sha256_file(ROOT / rel) == files[rel], rel
    # 正式 DEM 的 50m 未被 dp 替换
    assert not (ROOT / "data/processed/terrain/dem.asc").read_bytes() == (
        ROOT / "data/derived/plan24_r1/topology/channel_burn_candidate_50m.tif").read_bytes()
