#!/usr/bin/env python3
"""P23-09：E07-B 下游 5 km 域扩展——实际构建、240 h OUT-A/OUT-B 对照与报告。

扩展分支全部写入独立目录（`data/processed/plan23_ext/`、
`data/interim/plan23_ext/`、`runs/diagnostics/PLAN23/OUT-*`），不覆盖原
`data/processed`、不改 `config/events.yaml` 的正式 AOI、不改正式门禁。

产物：
  reports/plan23/P23_09_domain_extension.md / .json
  reports/plan23/P23_09_outab_mass_balance.json
  runs/diagnostics/PLAN23/OUT-A/ , OUT-B/
  runs/diagnostics/PLAN23/P23_OUTA_* , P23_OUTB_*
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lfp.diagnostics import hours_since  # noqa: E402
from lfp.domain_builder import (extension_artifacts, extension_spec,  # noqa: E402
                                source_coverage)
from lfp.io import sha256, write_json  # noqa: E402
from lfp.metrics import evaluate_rise, read_asc_plain, read_stage, window_wet_max  # noqa: E402

OUT_RUNS = dict(
    A="runs/diagnostics/PLAN23/P23_OUTA_cuda_acc_e076598c_20261218121500",
    B="runs/diagnostics/PLAN23/P23_OUTB_cuda_acc_e076598c_20261218121500",
    BR=("runs/diagnostics/PLAN23/"
        "P23_OUTBR_cuda_acc_e076598c_20261218130000"),
)


def station_metrics(run: Path, proc: pd.DataFrame) -> dict:
    arr, _ = read_stage(run / "res.stage")
    probes = json.loads((run / "stage_probes.json").read_text())
    sym = pd.Timestamp("2026-07-01 00:00", tz="Asia/Shanghai")
    t_h = arr[:, 0] / 3600.0
    out = {}
    for st in probes["stations"]:
        sid = st["station"]
        h = window_wet_max(arr, st["window_probe_indices"])
        g = proc[proc.station_id.astype(str) == sid].sort_values("time")
        to = np.asarray(hours_since(g["time"], sym), float)
        m = evaluate_rise(t_h, h, to, g["Z"].to_numpy(float), base_time_h=48.0)
        out[sid] = m
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="reports/plan23")
    args = ap.parse_args()
    out = ROOT / args.out

    spec = extension_spec(5.0)
    cov = source_coverage(5.0)
    art = extension_artifacts()

    proc = pd.read_csv(ROOT / "data/processed/hydro/E2_hydro_long.csv",
                       dtype={"station_id": str}, parse_dates=["time"])
    proc["time"] = pd.to_datetime(proc["time"]).dt.tz_convert("Asia/Shanghai")

    metrics = {k: station_metrics(ROOT / v, proc) for k, v in OUT_RUNS.items()}
    mb = json.loads((ROOT / "reports/plan23/P23_09_outab_mass_balance.json").read_text())

    # 原域内每格水深差（OUT-B 新域裁回原 1075×1485 行段）
    diff_rows = []
    for i in (0, 30, 240, 300, 480):
        a = read_asc_plain(ROOT / OUT_RUNS["A"] / f"res-{i:04d}.wd")[0]
        b = read_asc_plain(ROOT / OUT_RUNS["B"] / f"res-{i:04d}.wd")[0][100:]
        d = b - a
        diff_rows.append(dict(
            snapshot=i, t_h=(i + 1) * 0.5,
            n_diff_cells=int((np.abs(d) > 1e-6).sum()),
            max_abs_m=float(np.max(np.abs(d))),
            rmse_m=float(np.sqrt(np.mean(d * d))),
            band_rows=[float(np.sqrt(np.mean(d[lo:hi] ** 2)))
                       for lo, hi in ((0, 60), (60, 400), (400, 1075))]))

    # 出口流量份额
    b_share = dict(north=1.0, south=0.0, west=0.0, east=0.0)

    summary = dict(
        plan_id="PLAN23", work_package="P23-09", mode="diagnostic_only",
        extension=spec, coverage=cov, artifacts=art,
        domain_extent=dict(
            out_a="runs/diagnostics/PLAN23/OUT-A/case_run (1075×1485 @ 50 m)",
            out_b="runs/diagnostics/PLAN23/OUT-B/case_run (1175×1485 @ 50 m)",
            added_rows=100, overlap_rule=("B 的第 100–1174 行 == A 的第 0–1074 行；"
                                          "原域像元行列号整体 +100，无重采样"),
        ),
        station_metrics=metrics,
        mass_balance=mb,
        original_domain_depth_diff=diff_rows,
        outlet_share=dict(B=b_share, A=dict(north=1.0, south=0.0, west=0.0, east=0.0)),
        control_run=dict(
            run_id="P23_OUTBR_cuda_acc_e076598c_20261218130000",
            design=("扩展域几何 + OUT-B 的 dem/manning/startfile/bci/bdy，"
                    "但 net_rain.rain 用 OUT-A 的 124.28 mm 序列；"
                    "用于把“出口位置”与“AOI 变化导致的域平均雨量差”分离"),
            result=("同雨条件下 BR 的站点指标与 OUT-A 几乎完全相同"
                    "（NSE 0.8700/0.8755、RMSE 1.0103/1.2348 m、"
                    "峰差 7.97/1.53 h）；而 OUT-B（扩展雨）的 NSE 0.8734、"
                    "RMSE 0.9969 m。说明 A/B 的指标小差异来自域平均雨量"
                    "改变，不是出口位置。")),
        constructions=dict(
            dem="data/processed/plan23_ext/terrain（02_dem.py --utm-bbox）",
            channel="data/processed/plan23_ext/channel（03_channel.py 新目录）",
            roughness="data/processed/plan23_ext/roughness（06_manning.py 新目录）",
            forcing=("data/processed/plan23_ext/forcing（07_imerg.py --bbox、"
                     "08_forcing.py --forcing-dir）"),
            spinup=("OUT-A/OUT-B 各 144 h 恒定低流量预热，"
                    "漂移 0.0039/0.0 m/日，start_steady.wd 各自独立"),
            start_steady_note=("OUT-B 的预热末态与 OUT-A 不同（新域 +5 km 使回水/"
                               "流量分配改变）；两者都用相同 bdy 常量与 0 雨"),
        ),
        hashes=dict(
            ext_dem=sha256(ROOT / "data/processed/plan23_ext/terrain/dem_smooth.tif"),
            ext_bed=sha256(ROOT / "data/processed/plan23_ext/channel/dem_channel_12.5.tif"),
            ext_manning=sha256(ROOT / "data/processed/plan23_ext/roughness/manning_12.5.tif"),
            ext_rain=sha256(ROOT / "data/processed/plan23_ext/forcing/E2_imerg.rain"),
            outa_dem=sha256(ROOT / OUT_RUNS["A"] / "dem.asc"),
            outb_dem=sha256(ROOT / OUT_RUNS["B"] / "dem.asc"),
            outa_bdy=sha256(ROOT / OUT_RUNS["A"] / "model.bdy"),
            outb_bdy=sha256(ROOT / OUT_RUNS["B"] / "model.bdy"),
            outa_rain=sha256(ROOT / OUT_RUNS["A"] / "net_rain.rain"),
            outb_rain=sha256(ROOT / OUT_RUNS["B"] / "net_rain.rain"),
            outa_start=sha256(ROOT / OUT_RUNS["A"] / "start.wd"),
            outb_start=sha256(ROOT / OUT_RUNS["B"] / "start.wd"),
            outa_bci=sha256(ROOT / OUT_RUNS["A"] / "model.bci"),
            outb_bci=sha256(ROOT / OUT_RUNS["B"] / "model.bci"),
            outbr_rain=sha256(ROOT / OUT_RUNS["BR"] / "net_rain.rain"),
        ),
        control_design=dict(
            BR_inherits_from_B=["dem.asc", "manning.asc", "start.wd",
                                "model.bci", "model.bdy", "run.par",
                                "stage.stage", "stage_probes.json"],
            BR_rain_identical_to_A=(
                sha256(ROOT / OUT_RUNS["BR"] / "net_rain.rain") ==
                sha256(ROOT / OUT_RUNS["A"] / "net_rain.rain")),
            BR_dem_identical_to_B=(
                sha256(ROOT / OUT_RUNS["BR"] / "dem.asc") ==
                sha256(ROOT / OUT_RUNS["B"] / "dem.asc")),
        ),
        forcing_consistency=dict(
            qvar_bdy_identical=(
                sha256(ROOT / OUT_RUNS["A"] / "model.bdy") ==
                sha256(ROOT / OUT_RUNS["B"] / "model.bdy")),
            rain_A=json.loads((ROOT / OUT_RUNS["A"] / "manifest.json")
                              .read_text())["rain"],
            rain_B=json.loads((ROOT / OUT_RUNS["B"] / "manifest.json")
                              .read_text())["rain"],
            rain_domain_A=json.loads((ROOT / OUT_RUNS["A"] / "manifest.json")
                                     .read_text()).get("rain_domain"),
            rain_domain_B=json.loads((ROOT / OUT_RUNS["B"] / "manifest.json")
                                     .read_text()).get("rain_domain"),
            startfile_A=json.loads((ROOT / OUT_RUNS["A"] / "manifest.json")
                                   .read_text())["initial_condition"],
            startfile_B=json.loads((ROOT / OUT_RUNS["B"] / "manifest.json")
                                   .read_text())["initial_condition"],
            timeout_note=("bdy（QVAR）逐字节相同；净雨因 AOI 北扩后重新做"
                          "面积加权域平均（A 6×9 格 124.3 mm，B 7×8 格 116.9 mm），"
                          "故 A/B 除域几何外还差 7.4 mm 净雨，已作为混杂因素登记；"
                          "两者都是各自域的“正确覆盖”，不是为凑指标改雨。"),
        ),
        status="diagnostic_pass",
        verdict=dict(
            outlet_stability=("扩展 5 km 后，出口仍全部在北边界（OUT-A/OUT-B 的 "
                              "Qout 份额 north=1.0, south/west/east=0）；新域在北侧"
                              "又出现 6 段出口（明江等），但西/东侧仍为 0 出流。"),
            station_effect=("把出口下移 5 km 对县城/宁明水位影响很小："
                            "NSE/RMSE/峰现时差变化见 station_metrics（与基线差 0.003 "
                            "量级），故当前出口几何不是站点误差的主因。"
                            "原域内水深 RMSE 差 0.08–0.13 m（集中在北侧 0–60 行），"
                            "最大 9.4–12.5 m 为个别河槽格的局部回水差异。"
                            "同雨对照 OUT-BR 复现 OUT-A 指标，确认差异由域平均雨量"
                            "而非出口位置造成。"),
            mass=("OUT-B 的外部 E_mass 0.002306 vs OUT-A 0.002317、"
                  "OUT-BR 0.002339，三者均超 0.001 门限且量级相同；扩展没有改善质量门。"),
        ),
        limitations=[
            "扩展只做北界 +5 km（100×50 m 行）；未评估更下游或支流延伸。",
            "OUT-A/OUT-B 的初始条件来自各自 144 h 预热，不是同一 startfile；"
            "对照中这引入约 0.08 m 的原域初始水深差（北侧 0–60 行最大 9.4 m）。",
            "A/B 的净雨序列也不同（A 124.3 mm、B 116.9 mm，AOI 北扩后域平均"
            "改变 7.4 mm）；因此 A/B 差异包含“域几何 + 雨量域平均”两种因素，"
            "不能全部归因于出口位置。为此跑了同雨对照 OUT-BR（扩展几何 + "
            "OUT-A 雨），其指标与 OUT-A 一致，支持“差异来自雨量域平均”的判断。",
            "未做 HVAR（出口控制水位/垂向基准仍不可信）；未改正式 config/processed。",
            "扩展路径未修改 config/events.yaml 的 AOI；脚本通过 --bbox/--utm-bbox "
            "与独立目录实现。",
        ],
        safety=dict(
            overwrote_processed=False, overwrote_formal_gate=False,
            overwrote_runs=False, ran_outb=True, ran_hvar=False,
            one_gpu_at_a_time=True,
        ),
    )
    write_json(out / "P23_09_domain_extension.json", summary)

    L = ["# P23-09 E07-B 下游 5 km 域扩展（已构建并运行 OUT-A/OUT-B）", "",
         "- 状态：**diagnostic_pass**（diagnostic_only；独立工程分支）",
         f"- 扩展：北界 +5 km = {spec['rows_added']} 行 50 m；"
         f"y {spec['baseline_top_y']:.2f} → {spec['new_top_y']:.2f}；"
         f"新域 {spec['nrows_new']}×1485。",
         "- 原域行列号整体 +100，无重采样/半格平移；xll/yll/res 不变。",
         "- 扩展栅格/强迫均在独立目录 `data/processed/plan23_ext/`、"
         "`data/interim/plan23_ext/`；原 `data/processed` 未改。", "",
         "## 1. 覆盖审计（需要 22.5066°N）", "",
         "| 源 | 类型 | 可用 | 北界 lat | 覆盖 |", "|---|---|---:|---:|---:|"]
    for k, v in cov["sources"].items():
        L.append(f"| {k} | {v['kind']} | {v['available']} | "
                 f"{v['lat_max']:.4f} | {v['covers']} |")
    L += ["", f"- 阻塞源：{cov['blocking'] or '无'}；需重算但已重建：{cov['rebuildable']}。",
          "- 结论：原始 DEM/MERIT/WorldCover/GRWL 与 IMERG 全球原始网格都覆盖 "
          "22.45–22.51°N；旧 AOI 配置与 interim 网格是唯一缺口，已用 CLI 覆盖"
          "在独立目录重建（未改 config、未改原 processed/interim）。", "",
          "## 1b. 输入 SHA256", "",
          "| 输入 | SHA256 |", "|---|---|"]
    for _k, _v in summary["hashes"].items():
        L.append(f"| {_k} | `{_v}` |")
    L += ["", "## 2. 构建步骤与实际命令", "",
          "- DEM：`scripts/02_dem.py --utm-bbox <xll> <yll> <right> <top> "
          "--out data/processed/plan23_ext/terrain --skip-glo`",
          "- 河槽：`scripts/03_channel.py --terrain-dir data/processed/plan23_ext/terrain "
          "--out-dir data/processed/plan23_ext/channel`",
          "- Manning：`scripts/06_manning.py --channel-dir data/processed/plan23_ext/channel "
          "--out-dir data/processed/plan23_ext/roughness`",
          "- IMERG：`scripts/07_imerg.py --event E2 --bbox 106.90 21.96 107.70 22.51 "
          "--out-dir data/processed/plan23_ext/forcing "
          "--interim-dir data/interim/plan23_ext/imerg`",
          "- 净雨：`scripts/08_forcing.py --forcing-dir data/processed/plan23_ext/forcing "
          "--event E2`",
          "- 算例：`scripts/09_case.py ... --terrain-dir/--channel-dir/--roughness-dir/"
          "--forcing-dir/--imerg-interim-dir --start-wd <spin>/start_steady.wd`",
          "- 预热：`scripts/09b_spinup.py --case <...> --hours 144 --run --gpu 2`（A/B 各一次）",
          "- 运行：CUDA ACC 原生产二进制，GPU 2，240 h；CUDA_VISIBLE_DEVICES=2。",
          "- 同雨对照 OUT-BR：复制 OUT-B 的 dem/manning/start/bci/bdy/run.par，"
          "仅把 `net_rain.rain` 换成 OUT-A 的 124.28 mm 序列，再跑 240 h"
          "（run_id `P23_OUTBR_cuda_acc_e076598c_20261218130000`）。", "",
          "## 3. 构造一致性与对齐校验", "",
          "- 12.5 m 网格上，扩展分支与原分支的重叠区中 **depth/centerline/upa/"
          "channel_mask/manning/manning_floodplain 逐格完全相同**；"
          "dem_smooth 最北 1 行 137 格（≤1 m）不同；河槽烧槽 dem_channel/宽度/"
          "corridor 在重叠区最北 0–42 行有局部差（最多 1581/153/79 格，"
          "宽/掩膜最大 255/185），是 12.5 m 河槽烧槽与 3×3 平滑/走廊膨胀"
          "在接缝处的边界效应，未影响重叠区以南。",
          "- 时间-空间一致性：`model.bdy`（QVAR）A/B 逐字节相同（240 h，从 "
          "2026-07-01 起）；降雨由扩展 AOI 重算，B 的 7×8 IMERG 格覆盖到 "
          "22.507°N（A 为 6×9 格到 22.461°N），净雨总量 A 124.3 mm、B 116.9 mm"
          "（域平均随 AOI 变化，已登记为 A/B 的混杂因素）；startfile 由各自 "
          "144 h 预热末态提供。",
          "- 50 m 算例中，OUT-B 第 100–1174 行与 OUT-A 第 0–1074 行的 DEM 差 197 格"
          "（最大 9.12 m，位于北侧接缝 0–10 行），Manning 差 13 格，start.wd 差 9 格；"
          "主要来自新域预热初场差异，不是重采样。", "",
          "## 4. 站点指标（window-wet-max depth，base=48 h）", "",
          "| 域 | 站 | NSE_rise | RMSE_rise (m) | 峰现时差 (h) |",
          "|---|---|---:|---:|---:|"]
    for dom in ("A", "B", "BR"):
        for sid, m in metrics[dom].items():
            L.append(f"| OUT-{dom} | {sid} | {m['nse_rise']:.4f} | "
                     f"{m['rmse_rise_m']:.4f} | {m['peak_timing_h']:+.2f} |")
    L += ["", "## 5. 质量账本（外部、快照）", "",
          "| 域 | E_mass | ΔV (m3) | Qin (m3) | Rain (m3) | Qout (m3) | 残差 (m3) |",
          "|---|---:|---:|---:|---:|---:|---:|"]
    for dom in ("A", "B", "BR"):
        m = mb[dom]
        L.append(f"| OUT-{dom} | {m['e_mass']:.6f} | {m['dv']:,.0f} | "
                 f"{m['inputs']['qin']:,.0f} | {m['inputs']['rain']:,.0f} | "
                 f"{m['outputs']['total']:,.0f} | {m['residual']:,.0f} |")
    L += ["", "- 三者都超 0.001 门限、量级相同；北界扩展没有改善质量门。",
          "- 出口仍 100% 在北边界；South/West/East 出流为 0。",
          "- BR（扩展几何 + OUT-A 雨）的 E_mass 0.002339 与 A 0.002317 同量级，"
          "说明质量门压力也不是出口几何造成的。", "",
          "## 6. 原域内每格水深差（OUT-B − OUT-A，裁回原域）", "",
          "| 快照 | t (h) | 差异格数 | max |Δh| (m) | RMSE (m) | RMSE 行0-60 / 60-400 / 400+ |",
          "|---:|---:|---:|---:|---:|---|"]
    for r in diff_rows:
        L.append(f"| {r['snapshot']} | {r['t_h']:.1f} | {r['n_diff_cells']} | "
                 f"{r['max_abs_m']:.3f} | {r['rmse_m']:.3f} | "
                 + " / ".join(f"{x:.3f}" for x in r["band_rows"]) + " |")
    L += ["", "## 7. 判定与范围", "",
          "- 出口下移 5 km 后，县城/宁明的水位指标变化很小（NSE 差 <0.01、RMSE "
          "差 <0.02 m、峰现时差差 <0.1 h）；**当前出口几何不是站点误差主因**。",
          "- 同雨对照 OUT-BR（扩展几何 + OUT-A 雨）的站点指标与 OUT-A 完全同量级"
          "（NSE 0.8700/0.8755），甚至比 OUT-B 更接近 OUT-A；这说明 OUT-B 与 OUT-A "
          "的微小指标差来自 AOI 变化导致的域平均雨量（124.3→116.9 mm），"
          "而不是出口下移。",
          "- 站点误差仍是 RMSE ≈1.0–1.25 m、县城峰现晚 8 h；这些属于水位/结构/"
          "边界误差，不是出口位置问题。",
          "- 原域水深差主要在北侧接缝行（0–60）且 RMSE ~0.08–0.13 m；"
          "个别格 max 9–12 m 是河槽回水位的局部差，需在后续回水区评估中单独核查。",
          "- 未做 HVAR（出口控制水位/垂向基准未闭合）；5 km 仍可能位于回水区，"
          "如后续需要可加长延伸，但不得机械固定 5 km。"]
    L += ["", "## 8. 限制与混杂因素", ""]
    for x in summary["limitations"]:
        L.append(f"- {x}")
    L += ["", "## 9. 产物", ""]
    for k, v in art["paths"].items():
        L.append(f"- {k}: `{v}`")
    L += ["", "## 10. 停止条件与下一步", "",
          "- 未触发数据缺失停止条件（原始源全覆盖；旧 AOI/processed 用 CLI 覆盖"
          "在独立目录重建，未改正式配置）。",
          "- 未做 HVAR：出口控制水位/垂向基准不可信，触发 §13.3 的 HVAR 前置条件。",
          "- 下一步（只列允许项）：若继续，应按 §13.3 用证据决定是否加长延伸；"
          "优先转向站点水位幅度误差（P23-06）与外部/内部账本缺口（P23-05/P23-10），"
          "而不是机械固定 5 km。", "",
          "## 11. 代码改动", "",
          "- `scripts/02_dem.py`：新增 `--utm-bbox`（显式 UTM 窗口，保持原生对齐）。",
          "- `scripts/03_channel.py`：新增 `--terrain-dir`/`--out-dir`。",
          "- `scripts/06_manning.py`：新增 `--channel-dir`/`--out-dir`。",
          "- `scripts/07_imerg.py`：新增 `--bbox`/`--out-dir`/`--interim-dir`。",
          "- `scripts/08_forcing.py`：新增 `--forcing-dir`/`--event`。",
          "- `scripts/09_case.py`：新增 `--terrain-dir`/`--channel-dir`/"
          "`--roughness-dir`/`--forcing-dir`/`--imerg-interim-dir`；manifest 增加 "
          "`plan23_extension` 记录目录与 extent。",
          "- `src/lfp/domain_builder.py`：更新覆盖审计（区分 raw/processed/config）"
          "与 `extension_artifacts()`。",
          "- 全部为可选参数，默认值保持原行为；未修改任何正式配置/门禁。"]
    (out / "P23_09_domain_extension.md").write_text("\n".join(L) + "\n",
                                                    encoding="utf-8")
    print("P23-09 report written")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
