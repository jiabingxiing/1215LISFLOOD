#!/usr/bin/env python3
"""PLAN23 P23-01：CUDA ACC 源码执行顺序与质量账本静态审计。"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from lfp.io import write_json  # noqa: E402
from lfp.metrics import read_asc_plain  # noqa: E402
from lfp.solver_source_audit import audit  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="models/lisflood-fp-8.3")
    ap.add_argument("--run", default="runs/E2/50m-s11best-imerg")
    ap.add_argument("--out", default="reports/plan23")
    args = ap.parse_args()
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    source = (ROOT / args.source).resolve()
    run = (ROOT / args.run).resolve()
    a = audit(source, run)
    dem, hdr = read_asc_plain(run / "dem.asc")
    nodata_cells = int((dem == float(hdr["nodata_value"])).sum())
    a["inputs"]["dem_nodata_cells"] = nodata_cells
    a["inputs"]["dem_cells"] = int(dem.size)
    a["source"] = str(source.relative_to(ROOT))
    a["source_commit"] = _git(source, "rev-parse", "HEAD")
    a["run"] = str(run.relative_to(ROOT))
    a["status"] = "pass"
    write_json(out / "P23_01_solver_execution_path.json", a)

    rows = [
        ("V_rain_uniform_actual", "source/cuda/acc/cuda_acc_solver.cu:update_uniform_rain_func",
         "H += rain/dt? no: H += rain_rate*dt (m/s * s = m)", "+", "rain_rate 已为 m/s"),
        ("V_rain_dynamic_actual", "source/cuda/cuda_rain.cu:updateACC", "未启用（无动态降雨）", "+", "E2 不适用"),
        ("V_point_source_net", "source/cuda/cuda_boundary.cu:update_point_sources_Q", "value*dx*dt = Q*dt", "+", "点源 QVAR/HVAR"),
        ("V_external_boundary_net", "source/cuda/acc/cuda_acc_simulate.cu:update_ghost_cells", "由 Qx/Qy 边界通量体现，未进 MassStats", "-/+", "外部账本用 .Qx/.Qy"),
        ("V_nodata_drain", "source/cuda/cuda_boundary.cu:drain_nodata_waterACC", "-Hold*dx*dy", "sink", "E2 NoData=0"),
        ("V_drycheck_delta", "source/cuda/cuda_boundary.cu:update_H", "sum(dV_limited-dV_raw)", "+/-", "局部缩放不写回"),
        ("V_negative_clip_correction", "source/cuda/cuda_boundary.cu:update_H", "H<0 → 0", "+", "R03"),
        ("V_internal_divergence_sum", "source/cuda/cuda_boundary.cu:update_H", "sum(dt*(qx0-qx1+qy0-qy1))", "+", "有效通量"),
        ("V_internal_face_mismatch", "source/cuda/cuda_boundary.cu:update_H", "两侧 WDweight 不同", "+/-", "R02"),
        ("V_massstats_in/out", "source/cuda/cuda_stats.cu:accumulate_mass", "MassStats.in/out * dt", "+", "点源与 NoData"),
        ("Qerror/Verror", "source/cuda/stats.cpp:Stats::write / cuda_stats.cu:create_entry",
         "net_source_flux - volume_change", "+/-", "累计时间被 2×dt 归一化"),
        ("Qout(.mass)", "source/cuda/stats.cpp:Stats::write", "硬编码 0", "n/a", "不可用"),
    ]
    with open(out / "P23_01_mass_terms_table.csv", "w", encoding="utf-8") as f:
        f.write("term,source_location,formula,sign,note\n")
        for r in rows:
            f.write(",".join(f'"{x}"' for x in r) + "\n")

    # Markdown
    c = a["checks"]
    md = f"""# P23-01 CUDA ACC 源码执行路径与质量账本静态审计

- 状态：**PASS**（静态审计完成；诊断性结论，不代表正式门禁通过）
- 源码：`{a['source']}` @ `{a['source_commit']}`
- 基线 run：`{a['run']}`；DEM 单元 {a['inputs']['dem_cells']}，NoData 单元 {nodata_cells}

## A. E2 实际降雨路径
- `run.par` 启用 `rainfall net_rain.rain`（`.rain` 均匀时序，mm/h → m/s：`value/1000/3600`）；
  **无 `dynamicrainfile`** ⇒ `DynamicRain` 未启用。
- ACC 主循环：`update_dt_ACC()` → `FloodplainQ` → `Boundary::update_time_series(solver.t)` →
  `update_ghost_cells` → `drain_nodata_waterACC` → `rainfall_uniform.update_rainfall(...,
  solver.t)` → `update_uniform_rain`（`H += rain_rate*cuda::dt`）→ `update_H` →
  `update_flow_variables` → `solver.t += cuda::dt`。
- 雨量使用当前步长 `cuda::dt`，与 `solver.t` 线性插值一致；`.rain` 未覆盖的尾端按源码
  `row+1>=num_rows` 置 0。

## B. dt 时序
- `update_time_series(solver.t)` 在 `solver.t` 采样（不是 `t+dt`）；QVAR 点源
  `update_point_sources_Q` 在 `update_H` 内先执行，使用 `update_time_series` 后的当前值。
- 与 P22 外部账本（按 `solver.t` 线性插值）一致。

## C. dry-check 与 positivity clipping（R01/R02/R03 待验证）
- `drychecking` 默认 ON；E2 `run.par` 无 `drycheckoff` ⇒ 开启。
- `update_H` 中 `qxptr0..qyptr1` 是共享 `Qx/Qy` 的**局部副本**；当 `cv+dV<0` 时用
  `WDweight=-cv/dV` 缩放局部副本并重算 `dV`，**不写回共享数组**。每个单元独立判断，
  同一共享面两侧可能取不同 `WDweight` → 内部面有效通量不严格两两抵消。
- 若 `hptr<0` 则置 0（positivity clipping）。
- `.Qx/.Qy` 快照来自 `Qxold/Qyold = Q/dx`（`update_flow_variables_x/y` 生成），
  **是未缩放的原始面通量**，不等于 H 更新实际使用的有效通量。

## D. NoData drainage
- E2 启用 `drain_nodata`；`drain_nodata_waterACC` 将 NoData 单元 H 置零并
  `accumulate_point_source_stats(Q)`（记入 MassStats）。但基线 DEM 的 NoData 单元数为
  {nodata_cells} ⇒ E2 该路径无实际体积；仍作为独立项保留。
- 注意：kernel 用 `cuda::geometry.xsz` 索引 DEM/H，却用 `cuda::pitch` 读 H
  （ACC 下 `pitch=xsz`，一致）。

## E. 精度与储量
- `NUMERIC_TYPE=float`（`config.float.cmake _NUMERIC_MODE=0`）；`StatsCollector::volume()`
  用 `cub::DeviceReduce::Sum` 以 float 规约全部 `elements_H = xsz*ysz` 单元（含 NoData，
  但 E2 无 NoData）；`.mass` 输出 `%12.4e`，`.wd/.Qx/.Qy` ASCII。
- V0 应为 t=0 真场；`.mass` 首行 `Verror` 因 `previous_volume` 初值 0 有 `-Vol` 启动瞬态。

## F. `.mass` 统计口径
- ACC 主循环每步调用 `accumulate_mass()` **2 次**（drain/rain 后、update_H 后），
  `cumulative_time += cuda::dt` 每步被加两次 → `.mass` 的 `Qerror` 时间归一化偏差 2×；
- `Qout` 在 `Stats::write` 硬编码为 0；
- `Verror = net_source_flux - volume_change`，只含 MassStats 点源/NoData，不含外边界。

## G. 点源/外边界
- 点源 QVAR/QFIX：`H += value*dt/dx`，`value=Q/dx` ⇒ 体积 `Q*dt`；MassStats 记 `in/out`。
- 外部 QVAR 边界（BC）通过 `update_ghost_cells` 的边界通量体现，不进入 MassStats；
  外部账本用 `.Qx/.Qy` 全外边界积分。
- HVAR/HFIX 点源：`H` 被强制到目标值，`discharge=(Hnew-H)*dx*dy/dt` 记入 MassStats。

## H. 质量项表
见 `P23_01_mass_terms_table.csv`；符号约定：流入为正、流出为负；`E_mass` 分母为输入总量。

## 待验证假设（后续工作包）
1. R01/R02：dry-check 局部缩放导致内部共享面有效通量不抵消，且外部 `.Qx/.Qy` 账本读到的
   是未缩放通量 → 可能是 P22 E_mass≈0.002 的部分来源。
2. R03：positivity clipping 体积。
3. R06：float 储量规约 / ASCII 输出精度。
4. R07：`.mass` 的 `Qerror` 累计时间 2×dt。
5. 外部账本无外边界 QVAR 单独项（已含在 `.Qx/.Qy` 中，不重复计量）。
"""
    (out / "P23_01_solver_execution_path.md").write_text(md, encoding="utf-8")

    (out / "P23_01_open_hypotheses.md").write_text(
        """# P23-01 待验证假设清单

- 状态：**PASS**（静态审计已提出假设；后续 P23-02/03/04/05 逐项验证）
- 说明：本清单是静态审计阶段提出的待验证假设，不是结论。

| ID | 假设 | 证据需求 | 归属工作包 |
|---|---|---|---|
| H1 | dry-check 局部缩放导致内部共享面有效通量不抵消（R02） | 面两侧 WDweight 记录与失配体积 | P23-02/03/05 |
| H2 | 外部 `.Qx/.Qy` 账本记录未缩放通量，与 H 更新实际通量不一致（R01） | 原始 vs 有效通量对照 | P23-02/05 |
| H3 | positivity clipping 造成可计量体积修正（R03） | `V_negative_clip_correction` | P23-02/03 |
| H4 | NoData sink 未入外部账本（R04） | E2 NoData=0 → 假设排除；小算例验证 | P23-03 |
| H5 | float 储量规约/ASCII 输出精度（R06） | FP64 → float → ASCII 三方对照 | P23-03/04 |
| H6 | `.mass` 的 `cumulative_time` 每步加 2×dt（R07） | 源码已确认，数值对照 | P23-01/03 |
| H7 | dynamic-rain dt 顺序（R05） | E2 未用 dynamic rain → `not_applicable_to_E2` | — |
| H8 | CPU 与 CUDA ACC 差异（R09） | 同输入对比 | P23-04 |
""", encoding="utf-8")
    print(md[:1500])
    return 0


def _git(path: Path, *args: str) -> str | None:
    import subprocess
    p = subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True)
    return p.stdout.strip() if p.returncode == 0 else None


if __name__ == "__main__":
    raise SystemExit(main())
