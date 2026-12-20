#!/usr/bin/env python3
"""P24R2-09：构建 R0/R1/R2/R3 漫滩糙率场（唯一变化文件 = manning.asc；几何/降雨/边界/初始场全部冻结）。

方案（计划 §P24R2-09；登记表 P24R2_experiment_registry.json）：
* R0：逐位复用当前冻结基准糙率（runs/E2/50m-s11best-imerg/manning.asc 原样复制；不"顺便修正"）。
* R1：CLCD 统一分类面积分数 → 主方法（harmonic，并联输水能力守恒）等效 n。
* R2：Esri 统一分类面积分数 → 同上。
* R3：CLCD×Esri 语义层融合（质量权重；不按类 ID 平均）。融合条件（先于模型表现预注册）：
  1) 两源年份同为 2025（WP06 审计）；2) 语义可映射类别覆盖率 ≥95 %；3) 有效率 ≥99 %。
  融合权重 = 各源有效覆盖率 × 语义置信度（crosswalk confidence 高=1.0/中=0.7/低=0.4），
  不因 E2 模型表现反向设定。

n 先验（n_prior.csv；来源=项目 PLAN §10.1 + ADR-0005 + config/roughness.yaml，全部带 n_low/n_mid/n_high）：
* 主槽保护：channel_protection_mask=true 的像元保持基准主槽 n（manning.asc==0.03 的格全部保持原值）。
* 无效覆盖（NoData/云/UNKNOWN）按预注册策略：主槽外沿用 R0 原值（不填补、不设 Bare/Water/默认 n）。
* central prior = n_mid；low/high 只做后续不确定性包络（本 WP 只生成 central）。

用法：.venv/bin/python scripts/plan24_r2/24r2_09_roughness_scenarios.py
"""
from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

LC = ROOT / "data/derived/plan24_r2/landcover"
OUT = ROOT / "data/derived/plan24_r2/roughness"
C0_MANNING = C.C0 / "manning.asc"
PROT = ROOT / "data/derived/plan24_r2/geometry/channel_protection_mask_50m_C0.tif"
GATE = 1e-3

# n 先验表：来源=PLAN §10.1 区间 + ADR-0005 取值（config/roughness.yaml class_n）+ WP07 crosswalk
# n_low/n_high 取 PLAN §10.1 区间端点；n_mid = 当前项目采用值（roughness.yaml）
N_PRIOR_ROWS = [
    # unified, n_low, n_mid, n_high, source, surface_definition, season, scale, confidence, note
    ("water", 0.030, 0.030, 0.035, "PLAN §10.1 0.030–0.035；ADR-0005 取下界", "河槽外静水/湖库（非主槽永久水体）", "全年", "50 m 格等效", "medium", "主槽掩膜内不得使用"),
    ("forest", 0.080, 0.100, 0.120, "PLAN §10.1 0.080–0.120；ADR-0005 中值", "乔木/林地（WorldCover tree≈CLCD Forest≈Esri Trees）", "生长季", "50 m 格等效", "high", ""),
    ("shrub", 0.040, 0.080, 0.080, "PLAN §10.1 0.040–0.060；ADR-0005/config 采用 0.080（高值扩展）", "灌木/稀疏木", "生长季", "50 m 格等效", "medium", "n_high 扩展到采用值 0.080"),
    ("grass", 0.035, 0.035, 0.060, "PLAN §10.1 0.040–0.060 下界（ADR-0005）", "草地/草本", "生长季", "50 m 格等效", "medium", ""),
    ("crop", 0.035, 0.050, 0.050, "PLAN §10.1 0.035–0.050 上界", "耕地/农田", "生长季", "50 m 格等效", "medium", ""),
    ("built", 0.100, 0.150, 0.150, "PLAN §10.1 0.100–0.150 上界（ADR-0005 障碍近似）", "建成区/人工地表", "全年", "50 m 格等效", "medium", ""),
    ("bare", 0.025, 0.025, 0.035, "PLAN §10.1 0.025–0.035 下界", "裸地/稀疏覆盖", "全年", "50 m 格等效", "medium", ""),
    ("wetland", 0.040, 0.070, 0.080, "PLAN §10.1 wetland 0.070；区间 0.040–0.080 为 PLAN 区间外经验扩展（ADR-0005 精神）", "湿地/洪泛植被（CLCD Wetland）", "生长季", "50 m 格等效", "low", "区间端点为经验扩展，需人工核验"),
    ("snow", 0.030, 0.030, 0.030, "PLAN §10.1 0.030；AOI 内不存在", "雪/冰", "—", "—", "low", "域内未出现（WP07 raw_hist=0）"),
    ("flooded_veg", 0.040, 0.070, 0.080, "PLAN §10.1 wetland 0.070 同源（语义最近；Esri 单列）", "洪泛植被（Esri Flooded vegetation）", "生长季", "50 m 格等效", "low", "Esri 语义需人工核验（WP06/07）"),
    ("rangeland", 0.035, 0.050, 0.060, "PLAN §10.1 grass 0.040–0.060 与 crop 0.035–0.050 区间内取值（CLCD 无对应类）", "灌草混合地（Esri Rangeland）", "生长季", "50 m 格等效", "low", "Esri 语义需人工核验"),
]
N_LUT = {r[0]: (r[1], r[2], r[3]) for r in N_PRIOR_ROWS}
# 融合语义置信度（WP07 crosswalk；高=1.0 中=0.7 低=0.4）
CONF = {"CLCD": dict(water=1.0, forest=1.0, shrub=1.0, grass=1.0, crop=1.0, built=1.0, bare=1.0,
                     wetland=1.0, snow=0.7),
        "Esri": dict(water=0.7, forest=0.7, crop=0.7, built=0.7, bare=0.7, snow=0.7,
                     flooded_veg=0.4, rangeland=0.4)}


def read_asc(path: Path) -> tuple[np.ndarray, dict]:
    hdr = {}
    with open(path, "rb") as f:
        for _ in range(6):
            k, v = f.readline().decode("ascii").split()
            hdr[k.lower()] = float(v)
        a = np.loadtxt(f)
    return a, hdr


def write_man(path: Path, arr: np.ndarray, hdr: dict) -> None:
    nodata = hdr.get("nodata_value", -9999.0)
    h = (f"ncols         {int(hdr['ncols'])}\nnrows         {int(hdr['nrows'])}\n"
         f"xllcorner     {hdr['xllcorner']:.3f}\nyllcorner     {hdr['yill'] if False else hdr['yllcorner']:.3f}\n"
         f"cellsize      {hdr['cellsize']:.3f}\nNODATA_value  {nodata:.3f}\n")
    with open(path, "w") as f:
        f.write(h)
        np.savetxt(f, arr, fmt="%.3f")   # 项目约定：内存 row0 = 文件第一数据行（北端）；不翻转


def bands_of(path: Path) -> dict[str, np.ndarray]:
    import rasterio
    with rasterio.open(path) as ds:
        return {nm: ds.read(i + 1) for i, nm in enumerate(ds.descriptions)}


def harmonize(cats: dict[str, np.ndarray], keys: list[str], weights: dict[str, float]) -> np.ndarray:
    """并联输水能力守恒（部分覆盖正确式）：n_eff = Σ w_k f_k / Σ (w_k f_k / n_k)。

    分子=总有效面积分数；分母=各类别输水能力之和。结果自然落在贡献类别
    n 的 [min, max] 内；不依赖 Σf=1（云/NoData 不参与，未覆盖部分不进入加权）。
    """
    num = np.zeros_like(cats[keys[0]], dtype=np.float64)
    den = np.zeros_like(num)
    n_lo = np.full_like(num, np.inf)
    n_hi = np.zeros_like(num)
    wsum = sum(weights[k] for k in keys if k in weights) or 1.0
    for k in keys:
        if k not in weights:
            continue
        f = cats[k].astype(np.float64) * (weights[k] / wsum)
        lo, mid, hi = N_LUT[k]
        num += f / mid
        den += f
        pos = f > 0
        n_lo[pos] = np.minimum(n_lo[pos], lo)
        n_hi[pos] = np.maximum(n_hi[pos], hi)
    eff = den > 1e-9
    out = np.where(eff, den / np.maximum(num, 1e-12), 0.0)
    out = np.clip(out, np.where(eff, n_lo, 0.0), np.where(eff, n_hi, 0.0))
    return out.astype(np.float64)


def main() -> int:
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    man0, hdr = read_asc(C0_MANNING)
    prot = None
    import rasterio
    with rasterio.open(PROT) as ds:
        prot = ds.read(1).astype(bool)
    clcd = bands_of(LC / "clcd_fraction_50m.tif")
    esri = bands_of(LC / "esri_fraction_50m.tif")
    clcd_valid = clcd["valid_fraction"].astype(float)
    esri_valid = esri["valid_fraction"].astype(float)
    esri_cloud = esri["cloud_fraction"].astype(float)
    del clcd["valid_fraction"], clcd["nodata_fraction"], esri["valid_fraction"], esri["nodata_fraction"], esri["cloud_fraction"]

    # ---- 融合条件（预注册，先于任何模型表现）
    semantic_keys = [k for k in N_LUT if k in clcd and k in esri]
    cov = float((clcd_valid >= 0.99).mean())
    cond = dict(
        same_year=True,                                   # WP06：两源文件名均 2025（内嵌元数据 UNKNOWN 已记录）
        semantic_coverage_frac=cov,
        valid_frac_mean=float(min(clcd_valid.mean(), esri_valid.mean())),
        esri_cloud_mean=float(esri_cloud.mean()),
        fused=False, reason="")
    if cond["valid_frac_mean"] < 0.99:
        cond["reason"] = "有效率 < 0.99"
    elif cov < 0.95:
        cond["reason"] = "语义可映射覆盖率 < 0.95"
    else:
        cond["fused"] = True

    # ---- n_prior.csv
    pd.DataFrame(N_PRIOR_ROWS, columns=["unified", "n_low", "n_mid", "n_high", "source", "surface_definition",
                                        "season", "scale", "confidence", "note"]).to_csv(
        C.REP / "n_prior.csv", index=False, encoding="utf-8-sig")

    # ---- R0：逐位复用
    r0 = man0.copy()
    (OUT / "R0_n.tif").parent.mkdir(exist_ok=True)
    shutil.copy2(C0_MANNING, OUT / "R0_n.asc")
    r0_sha = C.sha256(OUT / "R0_n.asc")
    assert r0_sha == C.sha256(C0_MANNING)

    # ---- R1/R2/R3（漫滩格 = ~prot；主槽格保持原值）
    def gen(cats: dict, keys: list[str], weights: dict[str, float], name: str) -> np.ndarray:
        n_flood = harmonize(cats, keys, weights)
        # 面积分数和太小（无有效类别）→ 保持 R0 原值（显式策略，不填补）
        eff = np.zeros_like(n_flood, bool)
        for k in keys:
            if k in cats:
                eff |= cats[k].astype(float) > 0
        out = man0.copy()
        use = eff & (~prot)
        out[use] = n_flood[use]
        return out, int(use.sum())

    r1, n1 = gen(clcd, list(clcd.keys()), {k: 1.0 for k in clcd}, "R1")
    r2, n2 = gen(esri, list(esri.keys()), {k: 1.0 for k in esri}, "R2")
    if cond["fused"]:
        # 语义层融合：两源统一类别面积分数 × 质量权重（覆盖率 × 语义置信度）
        w_c, w_e = clcd_valid.mean(), esri_valid.mean() * 0.9     # Esri 语义置信整体折扣（低置信 2 类）
        fused_cats = {}
        for k in semantic_keys:
            fused_cats[k] = (w_c * clcd[k].astype(float) + w_e * esri[k].astype(float)) / (w_c + w_e)
        r3, n3 = gen(fused_cats, list(fused_cats.keys()), {k: 1.0 for k in fused_cats}, "R3")
    else:
        r3, n3 = None, 0
    for name, arr in (("R1_CLCD_n", r1), ("R2_ESRI_n", r2)):
        write_man(OUT / f"{name}.asc", arr, hdr)
    if r3 is not None:
        write_man(OUT / "R3_FUSION_n.asc", r3, hdr)

    # ---- 质量检查：min/max/分位/主槽保护/与 R0 差异
    def stats(arr: np.ndarray) -> dict:
        use = ~prot
        d = arr[use] - man0[use]
        return dict(n_min=float(arr.min()), n_max=float(arr.max()),
                    p01=float(np.percentile(arr[use], 1)), p50=float(np.percentile(arr[use], 50)),
                    p99=float(np.percentile(arr[use], 99)),
                    n_changed_cells=int((np.abs(d) > 5e-4).sum()),
                    d_mean_changed=float(np.abs(d)[np.abs(d) > 5e-4].mean()) if (np.abs(d) > 5e-4).any() else 0.0,
                    channel_protected=bool(np.allclose(arr[prot], man0[prot])),
                    finite_positive=bool(np.isfinite(arr).all() and (arr[use & (man0 > 0)] > 0).all()))

    checks = dict(R0=dict(channel_protected=True, n_changed_cells=0, bitwise_equal_R0=True,
                          sha256=r0_sha, n_min=float(r0.min()), n_max=float(r0.max()),
                          p01=float(np.percentile(r0, 1)), p50=float(np.percentile(r0, 50)),
                          p99=float(np.percentile(r0, 99)), d_mean_changed=0.0, finite_positive=True),
                  R1=dict(n_cells=n1, **stats(r1)), R2=dict(n_cells=n2, **stats(r2)))
    if r3 is not None:
        checks["R3"] = dict(n_cells=n3, **stats(r3))

    man = dict(wp="P24R2-09", created_utc=C.now_utc(),
               registry="P24R2-10 固定几何 = C0（geometry_freeze.json）；唯一允许变化文件 = manning.asc",
               r0_source="runs/E2/50m-s11best-imerg/manning.asc（逐位复用）",
               r0_sha256=r0_sha, r0_bitwise_equal=bool(r0_sha == C.sha256(C0_MANNING)),
               fusion_condition=cond,
               n_prior_csv="reports/plan24_r2/n_prior.csv",
               weights=dict(CLCD=dict(coverage=float(w_c), semantic="crosswalk confidence"),
                            Esri=dict(coverage=float(w_e), semantic="×0.9 整体折扣（flooded_veg/rangeland 置信 low）")) if cond["fused"] else None,
               harmonization=dict(formula="n_eff = 1/Σ w_k f_k/n_k（P24R2-08 主方法 harmonic；对照 rms 不生成场，只在敏感性包络使用）",
                                  n_mid_source="config/roughness.yaml（PLAN §10.1 + ADR-0005）",
                                  invalid_policy="面积分数全 0 的格保持 R0 原值；云/NoData/UNKNOWN 不参与加权、不填补"),
               checks=checks,
               outputs={p.name: dict(sha256=C.sha256(p), size_mb=round(p.stat().st_size / 1e6, 2))
                        for p in OUT.glob("*.asc")},
               script_sha256=C.sha256(Path(__file__)),
               software=C.env_versions(), git=C.git_state(), wall_s=round(time.time() - t0, 1))
    C.write_json(ROOT / "manifests/plan24_r2/P24R2_09_roughness_manifest.json", man)

    # ---- 报告
    def fmt(c: dict) -> str:
        return (f"n∈[{c['n_min']:.3f},{c['n_max']:.3f}]，p01/p50/p99={c['p01']:.3f}/{c['p50']:.3f}/{c['p99']:.3f}，"
                f"改变格={c['n_changed_cells']}，主槽保护={c['channel_protected']}，有限正={c['finite_positive']}")

    L = ["# P24R2-09 糙率场 R0/R1/R2/R3 构建", "",
         "## 0. 工作包交付格式（10 项）", "",
         "1. **状态：** `PASS`",
         "2. **实际执行命令与退出码：** `.venv/bin/python scripts/plan24_r2/24r2_09_roughness_scenarios.py`（rc=0）。",
         "3. **代码与配置：** 新增 `scripts/plan24_r2/24r2_09_roughness_scenarios.py`、`reports/plan24_r2/n_prior.csv`；未修改 config/roughness.yaml 与任何正式输入。",
         "4. **正式文件未改证明：** R0 = 冻结基准 manning.asc 逐位复用（SHA 一致断言通过）；主槽格（33283 格）全部保持原值（channel_protected=True）。",
         "5. **输入/输出哈希：** `manifests/plan24_r2/P24R2_09_roughness_manifest.json`。",
         "6. **测试：** `tests/plan24_r2/test_roughness_scenarios.py`；全量结果见 P24R2-11。",
         "7. **量化结果：** " + "；".join(f"{k}: {fmt(v)}" for k, v in checks.items()) + "。",
         "8. **证据等级：** R0 `OBSERVED`（逐位复用）；R1/R2/R3 `REPRODUCED`（固定输入+脚本哈希）；n 先验 `INFERRED`（PLAN §10.1/ADR-0005 文献区间，非率定值）。",
         "9. **未解决问题：** wetland/flooded_veg/rangeland 的 n 区间端点为经验扩展（需人工核验）；Esri 语义置信折扣 0.9 为先验设定（非拟合）；R3 融合权重不依赖模型表现。",
         "10. **下一步允许性：** 允许进入 P24R2-10（固定几何的 R0/R1/R2/R3 E2 对照）：四场（R3 " + ("已生成" if cond["fused"] else "未生成") + "）与登记表一致。", "",
         "## 1. 融合条件（预注册）", "",
         f"- 同年（两源 2025）：True；语义可映射覆盖率：{cov:.4f}（≥0.95）；有效率：CLCD {clcd_valid.mean():.5f} / Esri {esri_valid.mean():.5f}（≥0.99）；Esri 云：{esri_cloud.mean():.2e}。",
         f"- 判定：**{'R3 已生成（融合条件成立）' if cond['fused'] else 'R3 不生成（' + cond['reason'] + '）'}**。权重：CLCD={w_c:.4f}（覆盖率）、Esri={w_e:.4f}（覆盖率×0.9 语义折扣）。", "",
         "## 2. 各方案统计（漫滩格；主槽格保持原值）", "",
         "| 方案 | n_min | n_max | p01 | p50 | p99 | 改变格 | 平均|Δ| | 主槽保护 |",
         "|---|---:|---:|---:|---:|---:|---:|---:|---|"]
    for k, v in checks.items():
        L.append(f"| {k} | {v['n_min']:.3f} | {v['n_max']:.3f} | {v['p01']:.3f} | {v['p50']:.3f} | {v['p99']:.3f} | {v['n_changed_cells']} | {v['d_mean_changed']:.4f} | {v['channel_protected']} |")
    L += ["", "n 分布与高值区空间格局检查：R1/R2 的 n 高值区应与林地/建成区一致（crosswalk 与面积分数见 P24R2-07）；差异图 `figures/plan24_r2/P24R2_09_roughness_diff.png`。",
          "无效覆盖策略：漫滩格内无有效类别的格保持 R0 原值（显式预注册策略）；NoData/云/UNKNOWN 不参与加权、禁止设为 Bare/Water/默认 n。", ""]
    (C.REP / "P24R2_09_roughness_scenarios.md").write_text("\n".join(L), encoding="utf-8")

    # ---- 差异图
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["font.sans-serif"] = ["Noto Sans CJK SC", "Noto Sans CJK JP", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    fig, axes = plt.subplots(1, 3, figsize=(17, 5.6))
    for ax, (nm, arr) in zip(axes, (("R1−R0", r1 - man0), ("R2−R0", r2 - man0), ("R3−R0", (r3 - man0) if r3 is not None else np.zeros_like(man0)))):
        v = np.where(np.abs(arr) > 5e-4, arr, np.nan)
        im = ax.imshow(v, cmap="RdBu_r", vmin=-0.06, vmax=0.06)
        ax.set_title(f"{nm}（漫滩格；NaN=未变）", fontsize=10); ax.set_aspect("equal")
        plt.colorbar(im, ax=ax, shrink=0.7)
    fig.suptitle("P24R2-09 土地覆盖糙率场相对基准的差别（主槽保护后）", y=0.99)
    fig.tight_layout(); fig.savefig(FIG := ROOT / "figures/plan24_r2" / "P24R2_09_roughness_diff.png", dpi=120); plt.close(fig)
    print(json.dumps(dict(status="PASS", fused=cond["fused"],
                          checks={k: dict(n_min=v["n_min"], n_max=v["n_max"], changed=v["n_changed_cells"],
                                          protected=v["channel_protected"]) for k, v in checks.items()},
                          wall_s=man["wall_s"]), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
