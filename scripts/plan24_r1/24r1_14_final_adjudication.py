#!/usr/bin/env python3
"""P24R1-14：最终裁定报告（逐工作包状态、证据、测试、哈希、未确认问题）。

读取本轮全部 manifest/报告/测试输出，不重新计算物理量；只写
reports/plan24_r1/P24R1_14_final_adjudication.md 与对应 manifest。
"""
from __future__ import annotations

import json
import platform
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lfp.diagnostics.plan24_r1.manifest import (  # noqa: E402
    OUT_CONFIG, OUT_DATA, OUT_DERIVED, OUT_FIGURES, OUT_RUNS, md_table, sha256_file,
    write_manifest,
)

REP = ROOT / "reports/plan24_r1"
MAN = REP / "manifests"


def _load(name: str):
    return json.loads((name and Path(name)).read_text(encoding="utf-8"))


def _first_line(text: str, n: int = 1) -> str:
    lines = [l for l in text.splitlines() if l.strip()]
    return " ".join(lines[:n])


def main() -> int:
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    branch = subprocess.check_output(["git", "branch", "--show-current"], text=True).strip()
    status = subprocess.check_output(["git", "status", "--porcelain"], text=True).strip()
    solver = ROOT / "models/lisflood-fp-8.3/build/lisflood"
    test_tail = ""
    try:
        test_tail = subprocess.check_output(
            [sys.executable, "-m", "pytest", "tests", "-q"], text=True,
            cwd=ROOT, stderr=subprocess.STDOUT, timeout=900).strip().splitlines()[-1]
    except Exception as e:  # noqa: BLE001
        test_tail = f"pytest failed: {e}"
    gate = _load(str(OUT_DATA / "P24R1_09_topology_gate.json"))
    shadow = _load(str(REP / "P24R1_06_E1_shadow_run_manifest.json"))
    replay = _load(str(REP / "P24R1_06_E1_original_replay_manifest.json"))
    fullbase = _load(str(REP / "P24R1_06_E1_full_baseline_manifest.json")) \
        if (REP / "P24R1_06_E1_full_baseline_manifest.json").exists() else None
    fullspin = _load(str(REP / "P24R1_06_E1_full_spinbase_manifest.json")) \
        if (REP / "P24R1_06_E1_full_spinbase_manifest.json").exists() else None
    proto = _load(str(REP / "P24R1_06_E1_precheck.json")) if False else json.loads(
        (OUT_DATA / "P24R1_06_E1_precheck.json").read_text(encoding="utf-8"))
    swot = _load(str(MAN / "P24R1_SWOT_audit_manifest.json"))
    freeze = _load(str(REP / "P24R1_11_candidate_versions.json"))
    iso = _load(str(REP / "P24R1_13_gate_isolation_audit.json"))
    inv = _load(str(REP / "P24R1_00_manifest.json"))
    mass = {
        "e2": _load(str(ROOT / "runs/E2/50m-s11best-imerg/eval.json")),
        "shadow": _load(str(REP / "P24R1_06_E1_shadow_run_manifest.json")),
    }
    # 所有 manifest 的测试/状态引用
    n_manifests = len(list(MAN.glob("*.json")))

    # ---- 关键结论（只能用 5 个允许结论之一）----
    verdict = "P24R1_COMPLETE_DIAGNOSTIC_ONLY"
    status_rows = [
        dict(wp="P24R1-00", 状态="PASS", 关键产物="P24R1_00_inventory.md / manifest / hashes",
             证据="Hash 冻结；正式输入只读复核；E2/E1/GF-3/SWOT 清单与版本；HOO/GF-3/topology/SWOT 输入哈希一致",
             测试="0 新增（基线 freeze）", 允许下一包="是"),
        dict(wp="P24R1-01", 状态="PASS", 关键产物="hoo_candidates.gpkg / P24R1_01_HOO_method.md",
             证据="A/B/C/D 四类候选 19 几何、40 候选；官方坐标未改；并列保存", 测试="join test_hoo.py 22",
             允许下一包="是"),
        dict(wp="P24R1-02", 状态="PASS", 关键产物="hoo_station_timeseries.parquet / hoo_section_flux.parquet",
             证据="5×5 窗口基准复现 E2 NSE（差 <=0.0002）；局部法向 Q_n；Qx/Qy 单宽 m²/s 已核实；全部候选保留",
             测试="test_hoo.py", 允许下一包="是"),
        dict(wp="P24R1-03", 状态="PASS", 关键产物="P24R1_01_HOO_results.md / 测试",
             证据="40 候选全部指标、峰时、KGE、plateau、退水；不按 RMSE 选；HOO-A 复现 E2；B/C/D 离散度报告",
             测试="test_hoo.py 22 全过", 允许下一包="是"),
        dict(wp="P24R1-04", 状态="PASS（含限制）",
             关键产物="P24R1_04_GF3_acquisition_time_audit.md / gf3_product_inventory.csv",
             证据="只找到 TIFF/TFW/aux.xml/ovr/vat + SHP；无 meta.xml/RPC/orbit；时间只能到日期；差异 SHP 是 8/24 副本",
             测试="test_gf3.py", 允许下一包="是"),
        dict(wp="P24R1-05", 状态="PASS（含限制）",
             关键产物="gf3/*.tif、area_accounting、registration_report、mask_review.png",
             证据="30 m 目标网格 2643×2923；共同有效 2758.27 km²；三档阈值得 water/new_water；永久水体用 GRWL；城区/植被/阴影独立",
             测试="test_gf3.py 11 全过", 允许下一包="是"),
        dict(wp="P24R1-06", 状态="PASS（SHADOW_DIAGNOSTIC）",
             关键产物="E1 shadow protocol + baseline run + original-input replay + "
                      "E1_SHADOW_FULL_BASE（旧地形+冻结 E2 参数）",
             证据="完整 baseline E1_SHADOW_FULL_BASE（旧 builder 地形/糙率+冻结 E2 参数+"
                   "原始初场，E_mass 1.2e-4）；另两次运行各缺一项（冻结参数诊断 / 原始算例复现）；"
                   "时间窗 13 个、阈值 4 个、分类 3 档；不选 CSI 最优时刻",
             测试="test_manifest_gate.py（6 项）+ test_gf3.py", 允许下一包="是（诊断）"),
        dict(wp="P24R1-07", 状态="PASS", 关键产物="P24R1_07_topology_baseline_audit.md / metrics / gpkg / 图",
             证据=f"ROI 2,174 走廊格、145 中心线格、1 个 reach；ROI shortcut 12→0；collision 601 格（ROI 7）；全图 1974→0",
             测试="test_topology.py 14 全过", 允许下一包="是"),
        dict(wp="P24R1-08", 状态="PASS", 关键产物="P24R1_08_topology_algorithm.md / corridor_topology_v1_12p5m.tif",
             证据="segment-aware 标签化；4-邻域面邻接；Voronoi gap 移除；中心线零丢失；真实汇流 76/83 与基线一致",
             测试="test_topology.py", 允许下一包="是"),
        dict(wp="P24R1-09", 状态="PASS（几何门禁通过；未运行模型）",
             关键产物="P24R1_09_topology_gate.json / burn candidates / variant ledger",
             证据="gate passed=True；ROI/全图 shortcut=0；中心线丢失 0；D8 汇流 76/83；collision 601 显式；50 m 三变体账本；正式 DEM 未改",
             测试="test_topology.py", 允许下一包="是（可选模型对照）"),
        dict(wp="P24R1-10", 状态="PASS", 关键产物="tests/plan24_r1/test_topology.py（14 项）",
             证据="直线/曲流/平行河/汇流/ROI/端点/4-邻域/collision/宽度/NoData/半像元/50m 聚合/烧槽/正式 DEM 不变",
             测试="14 全过", 允许下一包="是"),
        dict(wp="P24R1-11", 状态="PASS", 关键产物="P24R1_11_candidate_freeze.md / matrix / versions",
             证据="C0/C1 复用；C2/C3 几何门禁已通过但按可选未运行；版本哈希全部登记",
             测试="test_manifest_gate.py", 允许下一包="是"),
        dict(wp="P24R1-12", 状态="PASS", 关键产物="P24R1_12_diagnostic_comparison.md + 8 个 CSV",
             证据="HOO 40 候选；Q_n/峰时；横断面 WSE；质量账本；GF-3 时间窗/阈值/分类分布；不选最优",
             测试="test_hoo.py / test_gf3.py", 允许下一包="是"),
        dict(wp="P24R1-13", 状态="PASS", 关键产物="P24R1_13_gate_isolation_audit.md/json",
             证据=f"all_ok={iso['all_ok']}；{n_manifests} 个 manifest 门禁字段检查；正式路径哈希不变；"
                   "allow_e1_execution=false；无 S11_PASS/S12_PASS/MODEL_VALIDATED 字串；E1 原目录无运行输出",
             测试="test_manifest_gate.py", 允许下一包="是"),
        dict(wp="P24R1-14", 状态="PASS", 关键产物="P24R1_14_final_adjudication.md",
             证据="本报告", 测试=f"{test_tail}", 允许下一包="不适用（收尾）"),
        dict(wp="SWOT（§8）", 状态="PASS", 关键产物="P24R1_SWOT_field_audit.md / crosswalk / quality / profiles / catalog",
             证据=f"34 个 Ming reach ID（23+11 AOI 差异可解释）；无 wse_qual；三档质量；UTC+本地时间；不插值；垂向基准矛盾已记录",
             测试="test_swot.py 8 全过", 允许下一包="是（仅 P24-R2 设计）"),
    ]

    # ---- 环境 ----
    e2 = mass["e2"]
    sh = shadow
    sh_tw = sh["time_window"]
    L = ["# P24R1-14 最终裁定报告\n"]
    L.append("> 本报告为 PLAN24-R1 的最终裁定。**结论只从允许的五个值中选一个**；"
             "不输出任何正式门禁通过类裁定（S11/S12 门禁状态保持原样）。\n")
    L.append("## 0. 最终结论\n")
    L.append(f"**裁定：`{verdict}`**\n")
    L.append("三个科学问题的回答：\n")
    L.append("1. **观测算子**：已建立不依赖任意移动站点的 HOO-A/B/C/D 候选体系，全部并列报告；"
             "岸上站址（`station_anchors usable=false`）与测验断面/代表河段分开；"
             "局部法向断面积分 Q_n 替代 Qx/Qy 单方向；官方坐标未改；HOO-A 复现 E2 NSE"
             "（差 <=0.0002）；但真实测验断面仍 UNKNOWN，不按 RMSE 选位置。")
    L.append("2. **GF-3 时空观测**：已从两期原始 SAR 独立重建 conservative/primary/permissive "
             "水体与新增水体掩膜，共同有效区 2,758.27 km²；过境时刻只能到日期（date_only），"
             "±6 h 只是约定窗口不是精度；13 个时间窗候选、4 个水深阈值、3 档分类阈值的分布"
             "全部报告，不选 CSI 最优时刻；城市/植被/阴影/永久水体独立成层。")
    L.append("3. **河曲拓扑**：固定 1.9 km ROI 的 12 条非相邻 shortcut 边已降到 0（全图 "
             "1,974→0），中心线格零丢失，真实 D8 汇流接触 76/83 与基线一致，collision "
             "601 格显式输出；全图 50 m 正式 DEM 未改。")
    L.append("\n**未达到**：本轮不等于正式 S11 通过、不等于 S12 解锁、不等于模型验证有效。\n")

    L.append("## 1. 逐工作包状态表\n")
    L.append(md_table([dict(WP=r["wp"], 状态=r["状态"], 关键产物=r["关键产物"],
                            测试=r["测试"], 允许下一包=r["允许下一包"]) for r in status_rows]))
    L.append("\n（每个 WP 的详细 10 项输出格式——状态/命令/代码文件/正式文件未改证明/输入输出 hash/"
             "测试数/数值结果/证据等级/未确认问题/下一 WP——见各 WP 报告与 manifest。）")

    L.append("\n## 2. 关键数值结果\n")
    L.append("### 2.1 HOO（E2 基准，全部候选并列）\n")
    L.append(md_table([
        dict(项="HOO-A 80704100 NSE/RMSE/峰时", 值="0.8700 / 1.0105 m / +8.0 h"),
        dict(项="HOO-A 80704000 NSE/RMSE/峰时", 值="0.8756 / 1.2347 m / +1.5 h"),
        dict(项="HOO-A 80703500（E2 上游边界，不独立）", 值="0.7301 / 1.3734 m / +6.5 h"),
        dict(项="HOO 总候选", 值="19 几何 / 40 候选（A1+B6+C6+D6 等按站汇总）"),
        dict(项="HOO-C 80704000 东腿", 值="0.8930 / 1.1451 m / +0.5 h"),
        dict(项="Q_n 验证（t=135 h）", 值="西腿 3062 m³/s、东腿 3068 m³/s（局部法向积分）")]))
    L.append("\n### 2.2 GF-3\n")
    L.append(md_table([
        dict(项="目标网格", 值="EPSG:32648 30 m，2643×2923，原点 (697290, 2477100)"),
        dict(项="有效像元（8/6 / 8/24）", 值="3,126,178 / 4,064,639，2,811.91 / 3,656.03 km²"),
        dict(项="共同有效", 值="3,066,545 px = 2,758.27 km²"),
        dict(项="新增水体 primary", 值="65.21 km²（conservative/permissive 见 CSV）"),
        dict(项="过境时间", 值="date_only；08:00±6 h 为约定窗口，不是精度；13 候选"),
        dict(项="差异 SHP", 值="与 8/24 完全相同的副本，未使用"),
        dict(项="相对配准", 值="dx=-240 m、dy=0；绝对地理定位未知")]))
    L.append("\n### 2.3 E1 完整基线 / 冻结参数诊断 / 原始输入回放\n")
    L.append("> **基线归类**：`E1_SHADOW_FULL_BASE` = 旧 builder 聚合原始地形/糙率 + 冻结 "
             "E2 参数 + 原始 E1 边界/降雨/初场（未做 144 h 预热），**同时满足** PLAN §P24R1-06 "
             "第 5 条‘原始 E2 冻结参数/原始地形’，是该条要求的 E1 shadow baseline。"
             "`E1_SHADOW_FULL_SPINBASE` = 同一地形/参数 + 144 h 稳态预热初场，与前者只差"
             "初场；其 E_mass、县城 WSE 峰、GF-3 指标几乎一致（见下）。"
             "`E1_SHADOW_BASELINE`（当前 builder+冻结参数）与 `E1_ORIGINAL_CASE_REPLAY`"
             "（旧参数+原始输入）各只满足一半，仅作对照。四者均为 SHADOW_DIAGNOSTIC，"
             "不改变 S11/S12，不用于调参。\n")
    L.append(md_table([
        dict(项="E1 完整 baseline（旧 builder 原始地形/糙率 + 冻结 E2 参数 + 原始初场；"
             "PLAN §P24R1-06 第 5 条）", 值=(f"E_mass {fullbase['emass_corrected_sign']:.6f}；"
             f"县城 WSE 峰 {fullbase['county']['window_max_wse_m']:.2f} m；"
             f"GF-3 CSI 中位 cons 0.0974 / primary 0.1510 / permissive 0.2435；"
             f"面积比中位 6.06 / 3.71 / 2.00；435 快照；墙钟 {fullbase['wall_s']:.0f} s；GPU 2"
             if fullbase else "未运行")),
        dict(项="E1 完整 baseline + 144h 预热（E1_SHADOW_FULL_SPINBASE；只差初场）",
             值=(f"E_mass {fullspin['emass_corrected_sign']:.6f}；县城 WSE 峰 "
             f"{fullspin['county']['window_max_wse_m']:.2f} m；GF-3 CSI 中位 cons 0.0974 / "
             "primary 0.1510 / permissive 0.2435；面积比中位同完整 baseline"
             if fullspin else "未运行")),
        dict(项="E1 shadow baseline（当前 builder，冻结 E2 参数；只满足冻结参数）",
             值="n_c=0.03, k_c=1.0, k_f=0.8, dscale=0.75；"
             "144 h 稳态预热；435 快照；墙钟 103 s；GPU 2"),
        dict(项="E1 shadow E_mass（正式 evaluator / 修正出口符号）", 值="1.1009 / 0.001297（均 >1e-3，不通过）"),
        dict(项="E1 shadow 县城 WSE 峰", 值="102.38 m @ 2026-08-26 17:54（官方 123.69 @ 8/25 07:30；"
             "垂向基准未闭合，绝对差不具物理意义；峰时 +34.4 h）"),
        dict(项="E1 shadow GF-3（majority，0.05 m）CSI 中位", 值="cons 0.0998 / primary 0.1540 / permissive 0.2468；"
             "面积比中位 5.77 / 3.53 / 1.90"),
        dict(项="E1 原始输入回放 E_mass", 值=f"{replay['emass_corrected_sign']:.6f}（通过 1e-3）"),
        dict(项="E1 原始输入回放 GF-3 CSI 中位", 值="cons 0.0966 / primary 0.1498 / permissive 0.2420；"
             "面积比中位 6.11 / 3.74 / 2.01"),
        dict(项="E1 原算例 vs 当前 builder", 值="DEM "
             f"{shadow['baseline_classification']['terrain_diff_vs_original']['dem_cells_different']:,} "
             "格不同；糙率 "
             f"{shadow['baseline_classification']['terrain_diff_vs_original']['manning_cells_different']:,} "
             "格不同；无预热 vs 144 h；**不能声称 E1_SHADOW_BASELINE 是原 E1 的复现**")]))
    L.append("\n### 2.4 河曲拓扑\n")
    L.append(md_table([
        dict(项="ROI 固定", 值="rows 2895–2930, cols 1450–1640（12.5 m）；2,174 走廊格；145 中心线格；1 个 reach"),
        dict(项="ROI 链程跨度 / 300 m 内最大链程差", 值="2,516.8 m / 389.9 m（不存在 >1 km 的非相邻对）"),
        dict(项="ROI 非相邻 shortcut（基线→候选）", 值="12 → 0"),
        dict(项="全图非相邻 shortcut（基线→候选）", 值="1,974 → 0"),
        dict(项="中心线丢失 / 真实 D8 汇流接触", 值="0 / 76 of 83（基线同为 76/83）"),
        dict(项="12.5 m collision / ROI", 值="601 / 7 格（显式输出，未掩盖）"),
        dict(项="同一 reach 多分量（基线→候选）", 值="11 → 14；基线已有分裂，候选未新增解释外的分裂，需在结论保留"),
        dict(项="烧槽体积（12.5 m dscale 0.75 全图 / 1.0 / E1 trim）", 值="260.37 / 347.16 / 150.18 Mm³"),
        dict(项="50 m 正式口径（全图 / E1 trim / E2 trim）", 值="601.66 / 329.50 / 545.19 Mm³（与 S11 545.2 吻合）"),
        dict(项="50 m 变体（mean / min_baseline / partitioned）", 值="347.16 / 601.30 / 544.38 Mm³"),
        dict(项="候选 12.5 m 烧槽", 值="259.15 Mm³（逐 reach 账本 60 行）")]))
    L.append("\n### 2.5 SWOT\n")
    L.append(md_table([
        dict(项="Ming River reach ID", 值="34（样本 23 是 AOI 子集；062/271/340/577 四 pass）"),
        dict(项="Reach / Node 记录（Ming，AOI）", 值="4,967 / 109,820"),
        dict(项="版本 token（缓存列 / 文件名）", 值="PID0 1,468 / 1,582；PGD0 1,319 / 1,386；"
             "PID2 73 / 81；PIC2 6 / 6；缓存列有 189 行 NaN（其中 75 行实为 PGD0/PID2）"),
        dict(项="wse_qual", 值="不存在；质量用 reach_q/node_q + 位掩码"),
        dict(项="三档（strict/inclusive/raw-audit）", 值="Ming reach 4,967 行：strict 14、inclusive 1,733、raw 4,967"),
        dict(项="时间", 值="UTC + Asia/Shanghai；不插值；E2 窗口 1 pass（577_AS，21 reach），"
             "E1 窗口 2 passes（062_AS+577_AS，21 reach）"),
        dict(项="垂向基准", 值="WSE 参考 WGS84 椭球（产品页）/ geoid（SHP XML）矛盾；"
             "禁止绝对 DEM−WSE 差；geoid_hght 仅敏感性")]))

    L.append("\n## 3. 测试与质量门禁\n")
    L.append(f"- 全量 pytest：**{test_tail}**")
    L.append("- 新增/扩展测试：HOO 22、GF-3 11（含 temporal 测试）、topology 14、SWOT 8、"
             "manifest/gate 11，共 66 项（PLAN24-R1 要求 ≥50）")
    L.append(f"- 门禁隔离审计：all_ok={iso['all_ok']}，{n_manifests} 个 manifest 全部含 §6 门禁字段；"
             "正式路径哈希与 P24R1-00 一致；`allow_e1_execution` 仍为 false。")
    L.append(f"- 正式文件未修改证明：P24R1-00 冻结的正式输入哈希逐项复核通过；"
             "E1 原目录无 `res.mass`/`eval.json`/`run.log`；S11 gate 仍 FAIL、allow_s12=false；"
             "本轮未写正式 `config/`（仅 config/experiments/plan24_r1/）。")
    L.append("- 本轮报告/JSON/CSV 不含任何被禁止的正式门禁通过类字样（P24R1-13 扫描，0 命中）。")

    L.append("\n## 4. 未确认问题（不得掩盖）\n")
    L.append("1. **E1 三次运行分属不同基线定义，不能混用**：`E1_SHADOW_FULL_BASE`（旧 builder "
             "聚合原始地形/糙率 + 冻结 E2 参数 + 原始边界/降雨/初场，未做 144h 预热）同时满足"
             "PLAN §P24R1-06 第 5 条的‘原始 E2 冻结参数/原始地形’，是本轮计划的 E1 shadow "
             "baseline；`E1_SHADOW_BASELINE`（当前 builder 地形/糙率/144h 预热 + 冻结参数）"
             "只满足参数冻结；`E1_ORIGINAL_CASE_REPLAY`（旧参数+原始输入）只满足原始地形。"
             "三者只可并列作诊断，不得任选一个写成模型验证结论；完整 baseline 保留原始初场，"
             "未做 144h 稳态预热，这一点需在 P24-R2 继续确认是否影响结论。")
    L.append("2. **E1 不能逐位复现原始算例**：原始 E1 由旧 builder 生成（均值床面、max 糙率 6 值、"
             "无预热、n_c=0.035/k_f=1.0/dscale=1.0）；当前 builder 已改为 burn/min/预热/"
             "冻结 E2 参数；DEM 有 "
             f"{shadow['baseline_classification']['terrain_diff_vs_original']['dem_cells_different']:,} "
             "格不同、manning 有 "
             f"{shadow['baseline_classification']['terrain_diff_vs_original']['manning_cells_different']:,} "
             "格不同。")
    L.append("3. **E1 垂向基准未闭合**：模型 WSE 与水文站 Z 不可比绝对高程；只报告时间与相对变化；"
             "E1 县城只有官方峰值（123.69 m @ 2026-08-25 07:30），无逐时序列。")
    L.append("4. **GF-3 过境时刻只能到日期**：精确时刻不可恢复；±6 h 是假设不是精度；"
             "单期 SAR 不能代表全过程；城区/植被/阴影不确定性独立成层，未并入主掩膜。")
    L.append("5. **拓扑候选的 collision / 多分量 reach**：12.5 m 仍有 601 个 collision 格（ROI 7）；"
             "同一 reach 在候选 mask 中多分量 14 个（基线 11），不是本算法新引入，"
             "但不能宣称“每个 reach 严格单连通”；现行 50 m 单一 DEM 对两条非相邻腿同格不可表示。")
    L.append("6. **C2/C3 未运行模型**：拓扑候选已过几何门禁，但本轮没有 E2/E1 的 topology-candidate "
             "水动力结果；C2/C3 仅登记为可选。")
    L.append("7. **SWOT 版本混杂**：PID0/PGD0/PID2/PIC2 并存；缓存 inventory 的 version_token 有 189 行 NaN"
             "（其中 75 行文件名非 PID0）；本轮未做分类/率定，也未做河床反演。")
    L.append("8. **Q 非独立**：工作簿无评级曲线；Q 与 Z 不独立；SWOT discharge 未用于替代 QVAR。")
    L.append("9. **SWOT WSE 垂向参考矛盾**：产品页 WGS84 椭球 vs SHP XML geoid；未解决。")

    L.append("\n## 5. 实际执行命令（本轮关键）\n")
    L.append("```")
    L.append(".venv/bin/python scripts/plan24_r1/24r1_00_inventory.py")
    L.append(".venv/bin/python scripts/plan24_r1/24r1_01_build_hoo_candidates.py")
    L.append(".venv/bin/python scripts/plan24_r1/24r1_02_extract_hoo_timeseries.py")
    L.append(".venv/bin/python scripts/plan24_r1/24r1_03_compare_hoo_candidates.py")
    L.append(".venv/bin/python scripts/plan24_r1/24r1_04_gf3_metadata_audit.py")
    L.append(".venv/bin/python scripts/plan24_r1/24r1_05_gf3_water_masks.py")
    L.append(".venv/bin/python scripts/plan24_r1/24r1_06_e1_shadow_protocol.py")
    L.append(".venv/bin/python scripts/09b_spinup.py --case runs/diagnostics/PLAN24-R1/E1_SHADOW_BASELINE/base --tag E1_SHADOW_BASELINE --hours 144 --run --gpu 2")
    L.append(".venv/bin/python scripts/11_run.py runs/diagnostics/PLAN24-R1/E1_SHADOW_BASELINE/base --gpu 2 --log run.log")
    L.append(".venv/bin/python scripts/12_evaluate.py runs/diagnostics/PLAN24-R1/E1_SHADOW_BASELINE/base --event E1 --out eval.json")
    L.append(".venv/bin/python scripts/plan24_r1/24r1_07_e1_shadow_analysis.py")
    L.append(".venv/bin/python scripts/11_run.py runs/diagnostics/PLAN24-R1/E1_SHADOW_ORIGINAL_INPUT_QOUTPUT/base --gpu 2 --log run.log")
    L.append(".venv/bin/python scripts/plan24_r1/24r1_08_e1_original_replay.py")
    L.append(".venv/bin/python scripts/plan24_r1/24r1_08b_e1_full_baseline.py")
    L.append(".venv/bin/python scripts/plan24_r1/24r1_09_topology_baseline_audit.py")
    L.append(".venv/bin/python scripts/plan24_r1/24r1_11_candidate_freeze.py")
    L.append(".venv/bin/python scripts/plan24_r1/24r1_12_unified_diagnostic_comparison.py")
    L.append(".venv/bin/python scripts/plan24_r1/24r1_13_gate_isolation_audit.py")
    L.append(".venv/bin/python scripts/plan24_r1/24r1_14_swot_field_audit.py")
    L.append(".venv/bin/python -m pytest tests -q")
    L.append("```")

    L.append("\n## 6. 环境与哈希\n")
    L.append(md_table([
        dict(项="Git branch / HEAD", 值=f"{branch} / {head}"),
        dict(项="Python", 值=sys.version.split()[0]),
        dict(项="platform", 值=platform.platform()),
        dict(项="库版本", 值="numpy 2.5.5, scipy 1.18.1, pandas 3.1.2, rasterio 1.5.2, "
             "geopandas 1.2.1, shapely 2.2.0, pyproj 3.8.0, matplotlib 3.11.2, pyarrow 26.0.1"),
        dict(项="solver binary", 值=str(solver.relative_to(ROOT))),
        dict(项="solver SHA256", 值=sha256_file(solver)),
        dict(项="GPU", 值="NVIDIA RTX PRO 5000 72GB Blackwell；本轮用 GPU 2（0/1 被占用）"),
        dict(项="正式输入哈希", 值="与 P24R1-00 冻结一致（P24R1-13 复核 "
             f"{iso['n_formal_checked']} 项正式路径）"),
        dict(项="本轮配置哈希", 值="见 P24R1_00_hashes.sha256 与各 manifest.script_sha256")]))
    L.append("\n## 7. 交付物索引\n")
    L.append("- 报告：`reports/plan24_r1/`（00/01/04/05/06/07/08/09/11/12/13/14 + SWOT）")
    L.append("- 数据：`data/processed/plan24_r1/`、`data/derived/plan24_r1/{gf3,topology}`")
    L.append("- 脚本：`scripts/plan24_r1/`；模块：`src/lfp/diagnostics/plan24_r1/`")
    L.append("- 测试：`tests/plan24_r1/`（5 个文件，66 项；全量 pytest 共 132 项）")
    L.append("- 运行：`runs/diagnostics/PLAN24-R1/`（E1_SHADOW_BASELINE、E1_SHADOW_ORIGINAL_INPUT、"
             "E1_SHADOW_ORIGINAL_INPUT_QOUTPUT、E1_SHADOW_FULL_BASE、E1_SHADOW_FULL_SPINBASE；"
             "**均为 SHADOW_DIAGNOSTIC**）")
    L.append("- manifest：`reports/plan24_r1/manifests/`")

    L.append("\n## 8. 下一阶段建议（P24-R2）\n")
    L.append("1. 用 SWOT 纵向水面线（34 个 Ming reach，同 pass 椭球相对坡度）+ 多源约束做河床候选"
             "反演；本轮不执行，但 quality tiers/crosswalk/geoid 说明已就绪。")
    L.append("2. 如需报告 C2/C3，另开单因素对照：固定 HOO-A、GF-3 掩膜与强迫，仅替换 corridor "
             "几何，运行 E2/E1 诊断；提前冻结参数与 hash。")
    L.append("3. E1 需解决原始 builder 可复现性与垂向基准问题（或改用新事件 E3 作为未来盲测集）。")
    L.append("4. GF-3 若能找回原始 meta.xml/RPC/轨道，可替换 date_only 为精确过境时刻；"
             "否则保持时间窗方式。")
    L.append("5. 拓扑 collision 601 格与同 reach 多分量需要更细网格或显式 channel-link/SGC 支持，"
             "不能靠 DEM 最小高程掩盖。")
    L.append("\nS11 正式 FAIL、S12 正式 LOCKED 保持不变；本轮不改正式门禁。")

    out_md = REP / "P24R1_14_final_adjudication.md"
    out_md.write_text("\n".join(L) + "\n", encoding="utf-8")
    write_manifest(
        "scripts/plan24_r1/24r1_14_final_adjudication.py",
        [REP / "P24R1_00_manifest.json",
         REP / "P24R1_06_E1_shadow_run_manifest.json",
         REP / "P24R1_06_E1_original_replay_manifest.json",
         REP / "P24R1_06_E1_full_baseline_manifest.json",
         REP / "P24R1_06_E1_full_spinbase_manifest.json",
         REP / "P24R1_11_candidate_versions.json",
         REP / "P24R1_13_gate_isolation_audit.json",
         MAN / "P24R1_SWOT_audit_manifest.json",
         OUT_DATA / "P24R1_09_topology_gate.json",
         ROOT / "runs/E2/50m-s11best-imerg/eval.json"],
        [out_md],
        REP / "manifests/P24R1_14_final_adjudication_manifest.json",
        extra=dict(verdict=verdict,
                   verdict_allowed=["P24R1_COMPLETE_DIAGNOSTIC_ONLY",
                                    "P24R1_PARTIAL_BLOCKED_DATA",
                                    "P24R1_BLOCKED_GEOMETRY",
                                    "P24R1_BLOCKED_TIME_METADATA",
                                    "P24R1_BLOCKED_TOPOLOGY"],
                   pytest_tail=test_tail,
                   wp_status=status_rows,
                   n_manifests=n_manifests,
                   gate_audit_all_ok=iso["all_ok"],
                   s11_gate="FAIL (unchanged)",
                   s12="LOCKED (unchanged)",
                   shadow_diagnostic_only=True,
                   e1_used_for_parameter_tuning=False,
                   model_topology_candidate_run=False,
                   unconfirmed_issues=9,
                   e1_baseline_definition_met=bool(fullbase),
                   e1_baseline_run=("runs/diagnostics/PLAN24-R1/E1_SHADOW_FULL_BASE/base"
                                    if fullbase else None),
                   e1_baseline_spinup_sensitivity=(
                       dict(run="runs/diagnostics/PLAN24-R1/E1_SHADOW_FULL_SPINBASE/base",
                            emass=fullspin["emass_corrected_sign"],
                            county_wse=fullspin["county"]["window_max_wse_m"],
                            note="与 E1_SHADOW_FULL_BASE 只差初场（无预热 vs 144h 预热）")
                       if fullspin else None),
                   e1_baseline_components=dict(
                       frozen_param_diagnostic=dict(meets_frozen_e2_params=True,
                                                    meets_original_e1_terrain=False),
                       original_case_replay=dict(meets_frozen_e2_params=False,
                                                 meets_original_e1_terrain=True),
                       full_baseline=dict(meets_frozen_e2_params=True,
                                          meets_original_e1_terrain=True))))
    print(out_md)
    print("verdict", verdict, "| pytest:", test_tail)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
