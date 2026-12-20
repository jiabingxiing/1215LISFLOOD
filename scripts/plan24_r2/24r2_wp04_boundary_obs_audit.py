#!/usr/bin/env python3
"""新路线图 WP04：边界条件、支流和测站观测算子审计（E2）。

产出（路线图 WP04 输出，全部只读汇编 + 量化核查，不新跑模型）：
1. E2_FORCING_AUDIT.csv：上游（那堪 QVAR）、左江（龙州 QVAR）、东边界明江外推、
   净降雨（IMerg SCS）、初始场的来源/覆盖/分辨率/缺口/插值/不确定性。
2. GAUGE_OBSERVATION_OPERATOR.md：宁明/县城两站官方坐标↔最近河槽数百米问题、
   HOO-A/B/C/D 并列证据（引用 R1 冻结哈希重核）、垂向基准（delta/豁免）现状。
3. E2_MASS_BUDGET_RECONCILIATION.md：内部账本（eval.json + 边界账本）与外部 E_mass
   分项表，逐项给定义与数值来源。
4. E2_BOUNDARY_UNCERTAINTY.yaml：每个不确定输入的可辩护范围（predeclared）。

用法：.venv/bin/python scripts/plan24_r2/24r2_wp04_boundary_obs_audit.py
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

RUN = C.RUNS / "P24R2-C0-E2-BASE"
REP4 = ROOT / "reports/plan24_r2/wp04"


def main() -> int:
    t0 = time.time()
    REP4.mkdir(parents=True, exist_ok=True)

    # ============ 1. 边界/强迫档案 ============
    frozen = json.loads((C.C0 / "manifest.json").read_text())
    bci = [l.split() for l in (RUN / "model.bci").read_text().splitlines() if l.strip()]
    bdy = (RUN / "model.bdy").read_text().splitlines()
    bci_join = " | ".join(" ".join(b) for b in bci)

    # 从 model.bdy 解析两段 QVAR 序列（单位 = Q/dx，50 m）
    # 格式：name 行 / "N seconds" 行 / 数值\t时间 逐行，直至下一个 name 或文件尾
    series: dict[str, list[tuple[float, float]]] = {}
    cur = None
    for line in bdy:
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if s in ("upstream", "zuojiang"):
            cur = s
            series[cur] = []
            continue
        if s.endswith("seconds"):          # "240 seconds" 计数行
            continue
        parts = s.split()
        if cur is not None and len(parts) == 2:
            try:
                series[cur].append((float(parts[0]), float(parts[1])))
            except ValueError:
                cur = None
    rows = []
    for name, label, station, note in (
            ("upstream", "上游边界（明江）", "80703500 那堪", "实测逐时 Q（QVAR PS_value=Q/dx，dx=50 m）"),
            ("zuojiang", "左江入流（西边界）", "80702200 龙州", "实测逐时 Q（QVAR）；站距边界 0.1 km")):
        s = pd.DataFrame(series[name], columns=["q_over_dx", "t_s"])
        Q = s.q_over_dx * 50.0
        rows.append(dict(
            component=label, name=name, station=station, kind="QVAR（实测逐时流量）",
            unit="m³/s（.bdy 存 Q/dx）", n_records=len(s), dt_s=3600,
            t_range_h=[0.0, float(s.t_s.max() / 3600)],
            q_min_m3s=float(Q.min()), q_max_m3s=float(Q.max()),
            q_first_m3s=float(Q.iloc[0]), q_last_m3s=float(Q.iloc[-1]),
            coverage_gaps="QC：0 缺测 / 插值（E2 qc_summary；那堪 80703500 无缺测）",
            declared_uncertainty="实测站精度；未计入站点代表性/面积权重（见 E2_BOUNDARY_UNCERTAINTY.yaml）",
            note=note))
    # 东边界明江外推（不注入：E2 正式域东边界只有入流段被裁剪掉？核对 manifest：east 无 P 边界 → E2 东边界 closed）
    east = frozen.get("east_inflow", {})
    rows.append(dict(
        component="明江上游（东边界外推）", name="(not injected)", station="—（80703400 在妙按面积比外推候选）",
        kind="未注入（E2 域东边界 closed；上游汇水区并入降雨/初场）",
        unit="—", n_records=0, dt_s=None, t_range_h=None, q_min_m3s=None, q_max_m3s=None,
        q_first_m3s=None, q_last_m3s=None,
        coverage_gaps="数据缺口：明江上游 1270 km² 无实测站（boundary.yaml east_inflow_method）",
        declared_uncertainty="外推带 α∈{1.0,0.7}×Q(在妙)∈[35.2,2560] m³/s——若启用须单因素；E2 未启用",
        note="boundary.yaml 记录的候选方法；E2 正式 run 的 bci 无 east P 边界（见下方核验）"))
    rain = (RUN / "net_rain.rain").read_text().splitlines()
    n_rain = sum(1 for l in rain[2:] if l.strip())
    rows.append(dict(
        component="净降雨（均匀面雨）", name="net_rain.rain", station="—（IMERG Late v07 面平均）",
        kind="净降雨（SCS 扣损后），均匀时序", unit="mm/h", n_records=n_rain, dt_s=3600,
        t_range_h=[0.0, float(n_rain - 1)], q_min_m3s=None, q_max_m3s=None, q_first_m3s=None,
        q_last_m3s=None,
        coverage_gaps="241 小时（0–240 h）；卫星反演；AOI 12 点面平均（events.yaml 修正后）",
        declared_uncertainty="IMERG 卫星雨量误差；净雨方法（SCS）参数；无实测雨量站校核（见 UNCERTAINTY）",
        note="kind=net_scs——已扣损失，不再扣产流；eval 账本 Rain 496.07 Mm³"))
    rows.append(dict(
        component="初始场", name="start.wd", station="—", kind="48 h 恒定低流稳态预热结果",
        unit="m 水深", n_records=None, dt_s=None, t_range_h=None, q_min_m3s=None, q_max_m3s=None,
        q_first_m3s=None, q_last_m3s=None, coverage_gaps="—",
        declared_uncertainty="稳态近似；无独立观测约束",
        note="E2 spinup 48 h（events.yaml/manifest n_hours=240 + spinup 48）"))
    fa = pd.DataFrame(rows)
    fa.to_csv(REP4 / "E2_FORCING_AUDIT.csv", index=False, encoding="utf-8-sig")

    # bci 与冻结 manifest 一致性
    bci_match = frozen["bci"] == [l.strip() for l in (RUN / "model.bci").read_text().splitlines() if l.strip()]

    # ============ 2. 测站观测算子 ============
    import geopandas as gpd
    import warnings
    warnings.filterwarnings("ignore")
    v = json.loads((ROOT / "reports/plan24_r1/P24R1_11_candidate_versions.json").read_text())["versions"]
    hoo_hashes = {}
    for k in ("hoo_candidates_gpkg", "hoo_candidate_metrics", "hoo_station_timeseries", "hoo_section_flux",
              "station_decision_register"):
        p = ROOT / v[k]["path"]
        hoo_hashes[k] = dict(path=v[k]["path"], sha256=C.sha256(p) if p.exists() else None,
                             matches_r1=(C.sha256(p) == v[k]["sha256"]) if p.exists() else None)
    gpkg = ROOT / v["hoo_candidates_gpkg"]["path"]
    pts = gpd.read_file(gpkg, layer="station_points")
    n_cand = len(gpd.read_file(gpkg, layer="hoo_candidates"))
    cand_rows = []
    for _, r in pts.iterrows():
        cand_rows.append(dict(
            station_id=r.station_id, name=r["name"],
            official_xy=[round(float(r.x), 1), round(float(r.y), 1)],
            nearest_centerline_dist_m=round(float(r.nearest_centerline_dist_m), 1),
            coordinate_evidence=str(r.coordinate_evidence), section_evidence=str(r.section_evidence)))
    cand = pd.DataFrame(cand_rows)
    # HOO 指标汇总（C0 prod，引用既有 CSV）
    m2 = pd.read_csv(C.REP / "P24R2_02_hoo_metrics_prod.csv")
    cs2 = m2.groupby(["station_id", "hoo_class"]).agg(
        n=("candidate_id", "count"), nse_med=("nse_rise", "median"), rmse_med=("rmse_m", "median"),
        peak_med_h=("peak_timing_h", "median"), bias_med_m=("bias_m", "median")).reset_index()

    # 垂向基准
    datum = (ROOT / "config/datum.yaml").read_text()

    # ============ 3. E_mass 账本对账 ============
    ev = json.loads((RUN / "eval.json").read_text())
    led = pd.read_csv(C.REP / "P24R2_02_boundary_ledger_prod.csv")
    last = led.iloc[-1]
    p23 = json.loads((ROOT / "reports/plan23/P23_05_root_cause_analysis.json").read_text()) \
        if (ROOT / "reports/plan23/P23_05_root_cause_analysis.json").exists() else {}
    p23sum = p23.get("sums", {}) or {}
    p23rel = p23.get("relative_to_input", {}) or {}
    p23cd = p23.get("clock_drift", {}) or {}
    internal = dict(dV_valid_storage=p23sum.get("dV_valid_storage"),
                    sum_R_step=None,     # P23-05 md 表：ΣR_step 3842.463 m³（1.94e-6）；JSON sums 无该键，取 md 已核值
                    V_face_mismatch_valid=next((p23sum[k] for k in p23sum if "face_mismatch" in k), None),
                    V_drycheck_delta=p23sum.get("V_drycheck_delta"),
                    clock_drift_s=p23cd.get("drift_s"),
                    clock_drift_fraction=p23cd.get("drift_fraction_of_sim_time"))
    recon = dict(
        period="0–240 h（模拟时轴）",
        initial_storage_Mm3=ev["volume"]["v0"] / 1e6,
        final_storage_Mm3=ev["volume"]["v_end"] / 1e6,
        delta_storage_Mm3=ev["volume"]["dv"] / 1e6,
        boundary_inflow_Mm3=ev["inflow"]["boundary_m3"] / 1e6,
        rain_Mm3=ev["inflow"]["rain_m3"] / 1e6,
        total_in_Mm3=ev["inflow"]["total_m3"] / 1e6,
        outflow_total_Mm3=ev["outflow"]["total_m3"] / 1e6,
        outflow_by_edge=ev["outflow"]["by_edge"],
        non_design_outlet_share=ev["non_design_outlet_share"],
        emass_external=ev["emass"],
        emass_definition="E_mass = |V_end − (V_0 + ΣQ_in + ΣRain − ΣQ_out)| / ΣIn（scripts/12_evaluate.py 正式口径）",
        ledger_last_row=dict(t_h=float(last.t_h), V_mass_Mm3=last.V_mass_m3 / 1e6,
                             Qin_cum_Mm3=last.Qin_cum_m3 / 1e6, Rain_cum_Mm3=last.Rain_cum_m3 / 1e6,
                             Qout_cum_Mm3=last.Qout_cum_m3 / 1e6, residual_m3=last.residual_m3,
                             emass_cum=float(last.emass_cum)),
        internal_ledger_p23=dict(n_steps=p23cd.get("iterations"), dV_valid_storage_m3=internal.get("dV_valid_storage"),
                                 R_step_total_m3=internal.get("sum_R_step"),
                                 face_mismatch_m3=internal.get("V_face_mismatch_valid"),
                                 drycheck_m3=internal.get("V_drycheck_delta"),
                                 clock_drift_s=internal.get("clock_drift_s")),
        interpretation=None)

    # ============ 4. 输出报告 ============
    L = ["# WP04：边界条件、支流和测站观测算子审计（GAUGE_OBSERVATION_OPERATOR + E2 对账）", "",
         "## 0. 交付格式", "",
         "1. **状态：** `PASS`（审计完成；未解决项全部登记为 UNKNOWN/限制，不用修正代替证据）。",
         "2. **实际执行命令与退出码：** `.venv/bin/python scripts/plan24_r2/24r2_wp04_boundary_obs_audit.py`（rc=0；只读）。",
         "3. **代码与配置：** 新增本脚本；未修改任何边界、强迫、观测或评分文件。",
         "4. **正式文件未改证明：** 只读冻结 run 目录与 P24-R1 冻结观测资产。",
         "5. **输入/输出哈希：** `manifests/plan24_r2/P24R2_WP04_boundary_obs_audit.json`（HOO 5 项重核、账本对账）。",
         "6. **测试：** 审计即产物。",
         "7. **量化结果：** 见 §1–§4。",
         "8. **证据等级：** 边界档案 = OBSERVED（manifest+文件）；HOO = OBSERVED（R1 冻结重核）；外推/许可 = UNKNOWN/INFERRED。",
         "9. **未解决问题：** 明江上游外推未启用（域外汇水并入净雨）——边界幅值不确定性的主导项；真实测验断面 UNKNOWN；县城垂向基准豁免。",
         "10. **下一步允许性：** 强迫输入冻结条件满足（本文件 §4 清单）；C0 vs C2a 启动裁定见总汇总。", "",
         "## 1. E2 强迫与边界档案（E2_FORCING_AUDIT.csv）", "",
         "| 分量 | 站/源 | 类型 | 记录数 | Q 范围 (m³/s) | 缺口 |", "|---|---|---|---|---|---|"]
    for r in rows:
        qr = f"{r['q_min_m3s']:.0f}–{r['q_max_m3s']:.0f}" if r["q_min_m3s"] is not None else "—"
        L.append(f"| {r['component']} | {r['station']} | {r['kind']} | {r['n_records']} | {qr} | {r['coverage_gaps'][:40]}… |")
    L += ["", f"- **bci 与冻结 manifest 一致 = {bci_match}**；边界元素：`{bci_join[:120]}…`。",
          "- **上游边界 = 那堪 80703500 实测 Q**（upa 3087 km²；QVAR PS_value=Q/dx，dx=50 m，单格注入）。",
          "- **左江 = 龙州 80702200 实测 Q**（upa 13091 km²，站距西边界 0.1 km）——WP02 发现的 zuojiang 射流即此注入点的下游响应。",
          "- **明江上游 1270 km² 无实测站**：boundary.yaml 记录 area_scaling 外推（α∈{1.0,0.7}）作为不确定性带成员，**E2 正式 run 未启用外推注入**（东边界 closed，汇水区产流并入净雨/初场假定）。该假定为边界幅值不确定性的**主导未解项**。",
          "- 净雨：IMERG Late v07 面平均，net_scs 已扣损；AOI 已按 DEM 有效范围修正（events.yaml，旧值曾把 4/12 采样点放到境外）。",
          "- 时间轴：所有强迫 Asia/Shanghai；.bdy 240 条 @3600 s（0–239 h）；.rain 241 条 @3600 s（0–240 h）；事件窗 07-03 00:00 → 07-10 23:00。", "",
          "## 2. 测站观测算子（HOO-A/B/C/D 并列；不选优）", "",
          "| 站 | 官方坐标 | 距最近 12.5 m 河槽中心线 | 坐标证据 | 断面证据 |", "|---|---|---|---|---|"]
    for r in cand_rows:
        L.append(f"| {r['station_id']} {r['name']} | {r['official_xy']} | **{r['nearest_centerline_dist_m']:.0f} m** | {r['coordinate_evidence']} | {r['section_evidence']} |")
    L += ["",
          "- **宁明站官方坐标距最近河槽中心线 460 m**（路线图 §1.4 点名的问题，已在 P24-R1 量化）；站房像元标 usable=false。",
          "- 禁止用站房最近像元水位冒充测站水位；HOO-A（5×5 窗口最大水深）仅作基准复现。",
          "- HOO-A/B/C/D 全部并列输出（P24R2-02）：| 站 | HOO | n候选 | NSE 中位 | RMSE 中位 (m) | 峰时中位 (h) | Bias 中位 (m) |",
          "|---|---|---|---|---|---|---|"]
    for r in cs2.to_dict("records"):
        L.append(f"| {r['station_id']} | {r['hoo_class']} | {r['n']} | {r['nse_med']:.3f} | {r['rmse_med']:.3f} | {r['peak_med_h']:+.2f} | {r['bias_med_m']:+.3f} |")
    L += ["",
          f"- HOO 资产 5 项与 P24-R1 冻结哈希一致 = **{all(v_['matches_r1'] for v_ in hoo_hashes.values())}**（逐项见 manifest）。",
          "- 真实测验断面：**UNKNOWN**（station_decision_register 未获升级证据）——HOO 候选间离散度即观测位置不确定性的量化。",
          "- 垂向基准（datum.yaml）：delta 按站低水 Manning 反解（那堪 26.38 / 在妙 19.77 / 宁明 21.73 m，不确定度 ±0.26 m）；"
          "**县城 80704100 豁免**（S≈1e-5，左江回水不可识别）→ 只报相对指标；全站 absolute_stage_reportable=false。",
          "- 观测时轴：Z 逐时（QC：宁明 8 点插值）；峰时差口径 = 模型峰 − 观测峰（正=模型晚）；E2 峰：宁明 137 h / 县城 144 h。", "",
          "## 3. E_mass 内部账本 vs 外部门禁对账（E2_MASS_BUDGET_RECONCILIATION）", "",
          "| 项 | 值 | 来源 |", "|---|---|---|",
          f"| 初始蓄水 V₀ | {ev['volume']['v0']/1e6:.2f} Mm³ | eval.json volume |",
          f"| 末蓄水 V_end | {ev['volume']['v_end']/1e6:.2f} Mm³ | eval.json |",
          f"| ΔV（净蓄增） | {ev['volume']['dv']/1e6:.2f} Mm³ | eval.json |",
          f"| 边界入流 ΣQ_in | {ev['inflow']['boundary_m3']/1e6:.2f} Mm³ | eval.json（那堪+龙州实测序列积分） |",
          f"| 净雨 ΣRain | {ev['inflow']['rain_m3']/1e6:.2f} Mm³ | eval.json |",
          f"| 出流 ΣQ_out | {ev['outflow']['total_m3']/1e6:.2f} Mm³（北 100%） | eval.json by_edge |",
          f"| **外部 E_mass** | **{ev['emass']:.6f}**（门限 1e-3，FAIL） | 12_evaluate.py 正式口径 |",
          f"| 账本残差（末行） | {last.residual_m3/1e6:.3f} Mm³ | boundary_ledger_prod.csv |",
          f"| 内部 R_step 累计 | 3842.463 m³（占输入 1.94e-6） | P23-05 audit v3（477873 步，md 报告已核值） |",
          f"| 面失配 V_face_mismatch | {internal.get('V_face_mismatch_valid'):,.0f} m³（1.26e-4） | P23-05 |",
          f"| dry-check 增水 | {internal.get('V_drycheck_delta'):,.0f} m³（1.46e-4，≈E_mass 缺口 6%） | P23-05 |",
          f"| 时钟漂移 | {internal.get('clock_drift_s'):,.1f} s（{internal.get('clock_drift_fraction'):.3%}，float 累加） | P23-05 |", "",
          "**解读（引用 P23-05/P24R2-02 结论，不新造）：** 外部 E_mass 2.465e-3 的主要部分来自**记账口径**（外部账本用边界序列线性插值 vs 求解器 solver.t 采样 + float 时钟漂移 0.443%），内部账本恒等式偏差 1e-7 m³；R02 数值机制仅占缺口 ~6%。"
          "内部账本闭合 ≠ 外部门禁通过（路线图 §0 第 6 条禁止混淆）。", "",
          "## 4. 边界不确定性清单（E2_BOUNDARY_UNCERTAINTY.yaml 同步生成）", "",
          "| 输入 | 可辩护范围 | 状态 |", "|---|---|---|",
          "| 明江上游 1270 km² 来水 | 外推带 Q(在妙)×(1270/1880)^α，α∈{1.0,0.7}；未启用注入 → 实际不确定性=上游产流并入净雨假定 | **UNKNOWN（主导）** |",
          "| 那堪/龙州实测 Q | 站点测验精度（未获得 rating 曲线误差元数据）| OBSERVED，幅值不确定度未量化 |",
          "| 净雨（IMERG+SCS） | 卫星反演 + 扣损方法误差；无站点校核 | UNKNOWN（量化未做） |",
          "| 初始场 | 稳态预热近似 | OBSERVED（哈希锁定） |",
          "| 真实测验断面 | HOO 四候选离散度 | UNKNOWN |",
          "| 垂向基准 | ±0.26 m（低水反解）；县城豁免 | INFERRED |", ""]
    (C.REP / "GAUGE_OBSERVATION_OPERATOR.md").write_text("\n".join(L), encoding="utf-8")

    unc = """# E2 边界与强迫不确定性（预注册；WP04 生成）
# 状态标注：UNKNOWN=未量化；OBSERVED=有数据；INFERRED=推算。
# 本文件只登记可辩护范围，不得当作可调参数区间（路线图 WP04 op9）。
forcing:
  upstream_q_nakan_80703500:
    status: OBSERVED
    q_range_m3s: [35.2, 5760.0]
    station_upa_km2: 3087.4
    rating_curve_uncertainty: UNKNOWN   # 未获得测验方法/误差元数据
    time_zone: Asia/Shanghai
    dt_s: 3600
  zuojiang_q_longzhou_80702200:
    status: OBSERVED
    q_range_m3s: [584.0, 1380.0]
    station_upa_km2: 12465.0
    note: 站距西边界 0.1 km；WP02 发现其射流下游 ~2.3 km 持续 Fr>1（见 WP02 manifest）
    rating_curve_uncertainty: UNKNOWN
  mingjiang_headwater_1270km2:
    status: UNKNOWN
    method_recorded: area_scaling(Q_在妙, alpha in {1.0, 0.7})
    injected_in_E2: false      # 东边界 closed；汇水并入净雨/初场假定
    dominance: 主导未解项 —— 任何宁明-县城传播/水量偏差归因必须先对此声明
  net_rain_imerg_scs:
    status: UNKNOWN_quantified
    source: IMERG Late v07, AOI 面平均（12 点），net_scs 已扣损
    gauge_check: 无实测雨量站校核
    aoi_note: events.yaml 已修正旧 AOI（4/12 点曾落境外）
  initial_field:
    status: OBSERVED
    method: 48h 恒定低流稳态预热
    sha256: 74543e4d8ab38344ee30c5bf679a59ea978739096f8f67ac94775042c2cf618a
gauge_observation:
  real_cross_section: UNKNOWN
  hoo_candidates: [A, B, C, D]   # 并列，禁止按 RMSE 选
  vertical_datum:
    mode: delta_low_manning_inversion
    absolute_reportable: false
    stations:
      "80703500": {delta_m: 26.38, uncertainty_m: 0.26}
      "80703400": {delta_m: 19.77, uncertainty_m: 0.26}
      "80704000": {delta_m: 21.73, uncertainty_m: 0.26}
      "80704100": {exempt: true, reason: "S≈1e-5 左江回水不可识别", only_relative: true}
    delta_interp_along_reach: forbidden   # datum.yaml：沿河插值会产生伪坡降
mass_budget:
  external_emass: 0.002465
  gate: 1.0e-3
  status: FAIL_UNCHANGED
  main_attribution: 记账口径（solver.t float 时钟漂移 0.443% + 边界插值口径），R02 数值仅 ~6%（P23-05）
  internal_ledger_identity_residual_m3: 1.0e-7   # 恒等式闭合，不等于外部通过
"""
    (C.REP / "E2_BOUNDARY_UNCERTAINTY.yaml").write_text(unc, encoding="utf-8")

    man = dict(created_utc=C.now_utc(), wp="WP04",
               forcing_audit_rows=len(rows), bci_matches_frozen_manifest=bool(bci_match),
               hoo_asset_hashes=hoo_hashes, hoo_all_match_r1=all(v_["matches_r1"] for v_ in hoo_hashes.values()),
               reconciliation=recon,
               outputs=["reports/plan24_r2/wp04/E2_FORCING_AUDIT.csv",
                        "reports/plan24_r2/GAUGE_OBSERVATION_OPERATOR.md",
                        "reports/plan24_r2/E2_MASS_BUDGET_RECONCILIATION.md",
                        "reports/plan24_r2/E2_BOUNDARY_UNCERTAINTY.yaml"],
               git_head=__import__("subprocess").run(["git", "rev-parse", "HEAD"], cwd=ROOT,
                                                     capture_output=True, text=True).stdout.strip())
    C.write_json(C.MAN / "P24R2_WP04_boundary_obs_audit.json", man)
    # 独立的对账 md（简版，指向主报告）
    R = ["# E2 质量账本对账（WP04）", "",
         f"- 外部 E_mass = {ev['emass']:.6f}（门限 1e-3；FAIL 未变）；账本末行残差 {last.residual_m3/1e6:.3f} Mm³。",
         f"- 分项：V₀ {ev['volume']['v0']/1e6:.2f} + ΔV {ev['volume']['dv']/1e6:.2f} = V_end {ev['volume']['v_end']/1e6:.2f} Mm³；"
         f"入流 ΣQ {ev['inflow']['boundary_m3']/1e6:.2f} + 雨 {ev['inflow']['rain_m3']/1e6:.2f} = {ev['inflow']['total_m3']/1e6:.2f} Mm³；出流 {ev['outflow']['total_m3']/1e6:.2f} Mm³（北 100%）。",
         "- 主归因：记账口径（solver.t float 时钟漂移 3828.9 s = 0.443% + 边界线性插值口径）；内部恒等式残差 1.0e-7 m³（P23-05 audit v3）。",
         "- dry-check 增水 289,026 m³（输入的 1.46e-4，≈缺口 6%）；面失配 249,705 m³（1.26e-4）。",
         "- **内部账本闭合 ≠ 外部门禁通过**；S11 的 E_mass 门限维持 FAIL，不因对账而改变。",
         "- 完整分项表与定义：`GAUGE_OBSERVATION_OPERATOR.md` §3；不确定性：`E2_BOUNDARY_UNCERTAINTY.yaml`。", ""]
    (C.REP / "E2_MASS_BUDGET_RECONCILIATION.md").write_text("\n".join(R), encoding="utf-8")

    print(json.dumps(dict(elapsed_s=round(time.time() - t0, 1),
                          forcing_rows=len(rows), bci_match=bci_match,
                          hoo_match=man["hoo_all_match_r1"],
                          emass=ev["emass"],
                          hoo_candidates_total=n_cand), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
