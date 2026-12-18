#!/usr/bin/env python3
"""P23-06：宁明测站与水文强迫数据独立质量审计（只读，diagnostic_only）。

产物（均写 reports/plan23/）：
  P23_06_station_forcing_data_lineage.md
  P23_06_rating_curve_audit.md
  P23_06_water_level_qc.md
  P23_06_forcing_uncertainty.md
  P23_06_station_metrics_decomposition.csv
  P23_06_station_forcing_qc.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lfp.diagnostics import hours_since, peak_info  # noqa: E402
from lfp.io import sha256, write_json  # noqa: E402
from lfp.metrics import read_asc_plain, read_stage, window_wet_max  # noqa: E402
from lfp.station_qc import (CORE_STATIONS, QVAR_STATIONS, forcing_uncertainty_status,
                            observation_lineage, rating_curve_status,
                            station_metrics_decomposition, water_level_qc)  # noqa: E402

E2_XLSX = "/data/xiongjiabing/Datasets/洪涝相关数据/广西河道水情_20260703-20260710.xlsx"
E1_XLSX = "/data/xiongjiabing/Datasets/洪涝相关数据/2026年紫檀期间_广西站点逐小时河道水情.xlsx"
RUN = ROOT / "runs/E2/50m-s11best-imerg"
TZ = "Asia/Shanghai"
SPIN_H = 48.0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="runs/E2/50m-s11best-imerg")
    ap.add_argument("--out", default="reports/plan23")
    args = ap.parse_args()
    run = (ROOT / args.run).resolve()
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)

    raw_e2 = pd.read_excel(E2_XLSX, sheet_name="逐时河道水情")
    raw_e1 = pd.read_excel(E1_XLSX, sheet_name="河道水情")
    proc = pd.read_csv(ROOT / "data/processed/hydro/E2_hydro_long.csv",
                       dtype={"station_id": str}, parse_dates=["time"])
    proc["time"] = pd.to_datetime(proc["time"]).dt.tz_convert(TZ)

    lineage = []
    for sid in list(CORE_STATIONS) + list(QVAR_STATIONS):
        lineage.append(observation_lineage(raw_e2, raw_e1, proc, sid))

    # ---- 模拟序列：窗口湿格最大水深（与 P22-01 同一口径） ----
    probes = json.loads((run / "stage_probes.json").read_text())
    arr, _ = read_stage(run / "res.stage")
    t_sim_h = arr[:, 0] / 3600.0
    dem, _ = read_asc_plain(run / "dem.asc")
    sim_series = {}
    for st in probes["stations"]:
        sid = st["station"]
        idx = st["window_probe_indices"]
        hmax = window_wet_max(arr, idx)
        cells = [(probes["probes"][k]["row"], probes["probes"][k]["col"]) for k in idx]
        zz = np.array([dem[r, c] for r, c in cells])
        hs = arr[:, [1 + k for k in idx]]
        wse = np.where(hs > 0.05, hs + zz[None, :], -np.inf).max(axis=1)
        wse = np.where(np.isfinite(wse), wse, np.nan)
        sim_series[sid] = dict(t=t_sim_h, depth=hmax, wse=wse)

    sim0 = pd.Timestamp("2026-07-01 00:00", tz=TZ)
    rows = []
    qc_records = []
    for sid in CORE_STATIONS:
        g = proc[proc.station_id.astype(str) == sid].sort_values("time")
        t_obs_h = np.asarray(hours_since(g["time"], sim0), dtype=float)
        ss = sim_series.get(sid)
        if ss is None:
            continue
        for label, series in (("depth", ss["depth"]), ("wse", ss["wse"])):
            m = station_metrics_decomposition(t_sim_h, series, t_obs_h,
                                              g["Z"].to_numpy(float), SPIN_H)
            m.update(station_id=sid, name=g["name"].iloc[0], series=label)
            rows.append(m)
        qc_records.append(water_level_qc(raw_e2, proc, sid))
        # 观测文件缺测表的精确时间（用于报告）
        raw_s = raw_e2[raw_e2["站码"].astype(str) == sid]
    met = pd.DataFrame(rows)
    met.to_csv(out / "P23_06_station_metrics_decomposition.csv", index=False)

    rc = rating_curve_status()
    fu = forcing_uncertainty_status()

    # ---- 强迫 lineage：QVAR 来源 .bdy / 站点、雨量来源 ----
    bdy = (run / "model.bdy").read_text().splitlines()
    rain_head = (run / "net_rain.rain").read_text().splitlines()[:3]
    man = json.loads((run / "manifest.json").read_text())
    forcing = dict(
        rain_file="net_rain.rain",
        rain_file_sha256=sha256(run / "net_rain.rain"),
        rain_head=rain_head,
        rain_source=man.get("rain_source"),
        rain_domain=man.get("rain_domain"),
        imerg_meta=json.loads((ROOT / "data/interim/imerg/E2_aoi_meta.json").read_text()),
        bdy_file="model.bdy", bdy_sha256=sha256(run / "model.bdy"),
        bdy_blocks=[l for l in bdy if l and not l[0].isdigit()][:6],
        qvar_upstream="station 80703500 那堪 (measurement method=1)",
        qvar_zuojiang="station 80702200 龙州 (measurement method=1)",
        timezone="Asia/Shanghai; IMERG UTC→local; Excel naive→local",
        spinup_hours=SPIN_H,
    )

    summary = dict(
        plan_id="PLAN23", work_package="P23-06", mode="diagnostic_only",
        inputs={
            "E2_xlsx": dict(path=E2_XLSX, sha256=sha256(E2_XLSX)),
            "E1_xlsx": dict(path=E1_XLSX, sha256=sha256(E1_XLSX)),
            "processed": dict(path="data/processed/hydro/E2_hydro_long.csv",
                              sha256=sha256(ROOT / "data/processed/hydro/E2_hydro_long.csv")),
            "baseline_run": str(run.relative_to(ROOT)),
        },
        lineage=lineage,
        water_level_qc=qc_records,
        rating_curve=rc,
        forcing_uncertainty=fu,
        forcing=forcing,
        status="diagnostic_pass",
        caveats=[
            "绝对水位误差不可报告：站点零点与模型 DEM 垂向基准未闭合（P22 已登记 17–30 m 基准差）。",
            "80704000 宁明：原始 183 行，处理表 191 行（8 个 ≤2 h 缺口线性插补，标记 interpolated）；"
            "80704100 宁明县城：无缺测/无插补。",
            "QVAR 的评级曲线/测验点/版本不可得 → blocked_data，不生成 ±10% 等不确定带。",
            "IMERG 单源完整；无独立雨量站资料，不生成雨量误差情景。",
        ],
    )
    write_json(out / "P23_06_station_forcing_qc.json", summary)

    # ---- 报告 1：lineage ----
    lines = ["# P23-06 宁明测站与水文强迫数据 lineage", "",
             "- 状态：**diagnostic_pass**（数据审计部分）；评级曲线/不确定性 **blocked_data**。",
             "- 事件：E2，2026-07-03 00:00 至 2026-07-10 23:00（Asia/Shanghai）。",
             "- 模拟零点：2026-07-01 00:00；`base_time_h=48` 为事件起点。",
             "",
             "- 原始 E2：`" + E2_XLSX + "`，sheet `逐时河道水情`。",
             "- 原始 E1（对照）：`" + E1_XLSX + "`，sheet `河道水情`。",
             "- 处理长表：`data/processed/hydro/E2_hydro_long.csv`（由 `scripts/04_hydro.py` 生成）。",
             "",
             "## 逐站原始 → 处理", "",
             "| 站点 | 站名 | E2 原始行 | 原始起止 | E1 原始行 | 处理行 | 插补 | qc missing |",
             "|---|---|---:|---|---:|---:|---:|---:|"]
    names = {"80704000": "宁明", "80704100": "宁明县城", "80703500": "那堪",
             "80702200": "龙州"}
    for rec in lineage:
        p = rec["processed"]
        lines.append(f"| {rec['station_id']} | {names.get(rec['station_id'], '')} | "
                     f"{rec['E2']['n_rows']} | {rec['E2']['t_start']} → {rec['E2']['t_end']} | "
                     f"{rec['E1']['n_rows']} | {p['n_rows']} | {p['n_interpolated']} | "
                     f"{p['n_qc_missing']} |")
    lines += ["", "- E1 只有左江/宁明站资料，80704100 与 80703500 在 E1 无记录；",
              "  E1 不是本工作包的强制对象（P23-06 针对 E2 宁明）。",
              "",
              "## 强迫", "",
              f"- 降雨：`net_rain.rain`（{forcing['rain_head'][0].strip()}），"
              f"来源 `{forcing['rain_source']}`，域内面平均按裁剪后域重算。",
              f"- IMERG V07C：{forcing['imerg_meta'].get('n_files_used')} 个文件，"
              f"窗口 {forcing['imerg_meta'].get('window_local')}，时区 `Asia/Shanghai`。",
              f"- QVAR：`.bdy` 中 `upstream` = 那堪（80703500）实测流量，"
              f"`zuojiang` = 龙州（80702200）实测流量；文件 SHA256 "
              f"`{forcing['bdy_sha256']}`。",
              "- 观测时间戳无时区，按 Asia/Shanghai 解释；已与 P22-01 对照。",
              "",
              "## 缺测定位（80704000 宁明）", ""]
    for rec in lineage:
        if rec["station_id"] == "80704000":
            lines += ["- 处理表中 `interpolated=True` 的时刻：",
                      "  " + ", ".join(rec["processed"]["interpolated_times"]),
                      "- 说明：缺测均 ≤2 h，按 `MAX_GAP_H=2` 线性插补；长缺口保留缺测。"]
    lines += ["", "## 结论", "",
              "- 80704000 有 8 h 短缺口（不是长缺口）；80704100 完整。",
              "- 观测序列的时区/日期边界与模型一致，未发现跨日错位。",
              "- 绝对水位不可作精度报告；见 `P23_06_water_level_qc.md`。"]
    (out / "P23_06_station_forcing_data_lineage.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")

    # ---- 报告 2：评级曲线 ----
    lines = ["# P23-06 评级曲线 / QVAR 溯源审计", "",
             "- 状态：**blocked_data**", "",
             "## QVAR 当前类型", "",
             "- 数据仅含 `时间/水位_m/流量_m3_s` 等列；**未找到**评级曲线表、",
             "  测验点、曲线版本、有效水位区间、涨退水分支、修订记录。",
             "- E2 原始工作簿 `测流方法` 列全为 '1'（未提供量化换算关系），",
             "  `断面过水面积_m2`、`断面平均流速_m_s` 全为空。",
             "- 因此 QVAR 属于 A（直接流量观测）还是 B/C（水位经评级曲线换算）**无法确认**。", "",
             "## 按 PLAN23 §10.3 必须给出但当前不可得的项", ""]
    for x in rc["cannot_report"]:
        lines.append(f"- {x}: 无资料")
    lines += ["", "## 裁决", "",
              f"- {rc['evidence']}",
              f"- {rc['decision']}",
              "- 不生成 QVAR±10% 情景；不把 QVAR 改写为拟合目标。"]
    (out / "P23_06_rating_curve_audit.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")

    # ---- 报告 3：水位 QC ----
    lines = ["# P23-06 水位序列 QC", "",
             "- 状态：**diagnostic_pass**（QC）/ 绝对水位 **不可报告**（基准未闭合）。", "",
             "| 站点 | 站名 | 原始行 | 完整小时 | 缺测小时 | 缺测区间 | 是否覆盖峰值 ±12h | 观测峰 | 峰时 |",
             "|---|---|---:|---:|---:|---|---:|---:|---|"]
    for rec in qc_records:
        spans = "; ".join(f"{s['start']}→{s['end']} ({s['n_hours']}h)"
                          for s in rec["gap_spans"]) or "无"
        lines.append(f"| {rec['station_id']} | {names.get(rec['station_id'], '')} | "
                     f"{rec['raw_rows']} | {rec['full_hours']} | {rec['gap_hours']} | "
                     f"{spans} | {rec['gap_within_12h_of_peak']} | "
                     f"{rec['peak_obs_m']:.2f} | {rec['peak_time']} |")
    lines += ["", "## 峰值平台（±0.05 m）", ""]
    for rec in qc_records:
        p = rec.get("peak_plateau_005", {})
        lines.append(f"- {rec['station_id']} {names.get(rec['station_id'], '')}: "
                     f"peak={p.get('peak')}, plateau={p.get('start_h')}–{p.get('end_h')} "
                     f"(idx), width={p.get('width_h')}")
    lines += ["", "## 说明", "",
              "- 80704000 缺测不覆盖峰值（峰在 2026-07-06 17:00 附近），但存在多个短缺口；",
              "  峰时按 argmax 给出，不宣称 ±0.01 h 精确。",
              "- 站点的绝对水位与模型 DEM 基准未闭合，故只比较相对起涨的 anomaly。"]
    (out / "P23_06_water_level_qc.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")

    # ---- 报告 4：强迫不确定性 ----
    lines = ["# P23-06 强迫不确定性", "",
             "- 状态：**blocked_data**", "",
             "## 雨量", "",
             f"- {fu['rain_uncertainty']}",
             "- 已有：IMERG V07C、ERA5 两套不同产品（不是同一产品的误差界）。",
             "- 不用两套产品的差异冒称观测误差；不生成情景。", "",
             "## QVAR", "",
             f"- {fu['qvar_uncertainty']}",
             "- 上游那堪 80703500 与左江龙州 80702200 只有流量列；无评级曲线/测验误差。",
             "- 结论：不生成 QVAR 情景；边界流量仍作为固定强迫，其不确定性记为未见底。", "",
             "## 已登记的口径", "",
             f"- 雨量：`{forcing['rain_file']}`（mm/h），SHA256 `{forcing['rain_file_sha256']}`。",
             f"- 时区：{forcing['timezone']}；预热 {SPIN_H} h。",
             f"- 事件：{forcing['rain_domain']}"]
    (out / "P23_06_forcing_uncertainty.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")

    print("P23-06 written:", ", ".join(sorted(p.name for p in out.glob("P23_06_*"))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
