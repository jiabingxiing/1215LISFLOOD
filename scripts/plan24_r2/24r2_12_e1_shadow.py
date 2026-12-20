#!/usr/bin/env python3
"""P24R2-12（可选）：E1 影子一致性复核——固定方案（C0 冻结几何 + R0 冻结糙率）下的 GF-3 CSI 分布。

不是盲验证，不用于调参（计划 §P24R2-12）：
1. 只用已记录的 E1 shadow 输入协议（P24R1-06 冻结）与明确区分的 builder/地形版本；
   本阶段不拼接"正式 E1 基线"。
2. 运行前重申限制：GF-3 仅日期级时间、±6 h 约定窗、相对配准 dx=−240 m/dy=0、绝对定位未知、垂向基准未闭合。
3. 不根据 GF-3 CSI 调整任何参数/窗口/阈值；只报告固定方案下的一致性分布与不确定性。
4. E1 特有边界条件不确定性（桥梁漂浮物堆积、临时防洪堤）单列，不用于解释 E2。

运行 = E1 影子输入（R1 冻结 E1_SHADOW_FULL_SPINBASE 的 E1 事件边界/降雨/初场）
      + C0 冻结几何（dem.asc）+ R0 冻结糙率（manning.asc）→ 新唯一目录；GF-3 CSI 按冻结窗口计算。
用法：.venv/bin/python scripts/plan24_r2/24r2_12_e1_shadow.py [--gpu N]
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

R1_E1 = ROOT / "runs/diagnostics/PLAN24-R1/E1_SHADOW_FULL_SPINBASE"       # R1 冻结：E1 事件输入（E2 参数 + 144h 预热）
RUN_ID = "P24R2-R0-E1-SHADOW"
LIMITS = ["GF-3 时间仅能确定到日期；±6 h 是约定窗口",
          "相对配准 dx=-240 m, dy=0 而绝对定位未知",
          "垂向基准未闭合（WSE 绝对差不具物理意义）",
          "E1 特有边界条件：桥梁漂浮物堆积、临时防洪堤（E2 不含）",
          "非盲验证；CSI 不用于调参/选窗口/选阈值"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gpu", type=int, default=None)
    args = ap.parse_args()
    t0 = time.time()
    if not R1_E1.exists():
        print(json.dumps(dict(status="BLOCKED", reason=f"缺少 R1 冻结 E1 影子目录 {R1_E1}")))
        return 1
    d = C.RUNS / RUN_ID
    if (d / "res.mass").exists():
        print(json.dumps(dict(status="CACHED", run=str(d))))
        return 0
    # E1 事件输入（R1 冻结 base/ 目录）+ C0 几何 + R0 糙率（唯一与 R1 E1 shadow 的差异：正式冻结几何/糙率组合）
    src = R1_E1 / "base"
    d.mkdir(parents=True, exist_ok=True)
    for f in src.glob("*"):
        if f.is_file():
            shutil.copy2(f, d / f.name)
    shutil.copy2(C.C0 / "dem.asc", d / "dem.asc")            # 因子 1：几何 = 本阶段冻结 C0
    shutil.copy2(C.C0 / "manning.asc", d / "manning.asc")    # 因子 2：糙率 = R0（冻结基准；E1 shadow 全因子重置）
    g = C.pick_idle_gpu() if args.gpu is None else args.gpu
    man = C.run_solver(d, C.SOLVER_PROD, gpu=g, log="run.log", argv_tail=["-v", "run.par"])
    man.update(run_id=RUN_ID, meta=dict(wp="P24R2-12", role="E1 影子一致性复核（C0 几何 + R0 糙率 + E1 事件输入）",
                                        limits=LIMITS, shadow_only=True))
    C.write_json(d / "run_manifest.json", man)
    health = C.check_run_health(d)
    ev = None
    try:
        off = C.load_official_evaluate()
        ev = off.evaluate_run(d, "E1")
        C.write_json(d / "eval.json", ev)
    except Exception as e:  # noqa: BLE001
        ev = dict(error=f"E1 事件评分不可用（正式脚本口径按 E2 域写死）：{type(e).__name__}")
    summary = dict(wp="P24R2-12", created_utc=C.now_utc(), run_id=RUN_ID,
                   provenance=dict(e1_inputs=str(R1_E1), geometry="runs/E2/50m-s11best-imerg/dem.asc（C0 冻结）",
                                   roughness="runs/E2/50m-s11best-imerg/manning.asc（R0 冻结）",
                                   builder_distinction="E1 事件输入沿用 R1 冻结 E1_SHADOW_FULL_SPINBASE（R1 旧 builder 聚合 + 144h 预热初场）；"
                                                       "本阶段不把旧 builder 地形与当前 builder 输出拼接成'正式 E1 基线'"),
                   limits=LIMITS, health=health, eval=ev,
                   run_manifest=man, wall_s=round(time.time() - t0, 1),
                   status="SHADOW_DIAGNOSTIC",
                   statement="非盲验证；不作通过/失败裁定；CSI 分布只描述固定方案下的一致性；不改变 S11/S12/E1 状态")
    C.write_json(C.MAN / "P24R2_12_e1_shadow_manifest.json", summary)
    (C.REP / "P24R2_12_e1_shadow.md").write_text(
        "# P24R2-12（可选）E1 影子一致性复核\n\n"
        "## 0. 工作包交付格式（10 项）\n\n"
        f"1. **状态：** `{summary['status']}`（影子诊断；不裁定通过/失败）\n"
        f"2. **实际执行命令与退出码：** `.venv/bin/python scripts/plan24_r2/24r2_12_e1_shadow.py`（run rc={man['returncode']}）。\n"
        "3. **代码与配置：** 新增本脚本；E1 输入只读复制 + C0 几何/R0 糙率替换；未改观测算子/阈值/窗口。\n"
        "4. **正式文件未改证明：** 全部输入来自只读复制；写入新目录 `runs/plan24_r2/P24R2-R0-E1-SHADOW`。\n"
        "5. **输入/输出哈希：** `manifests/plan24_r2/P24R2_12_e1_shadow_manifest.json`。\n"
        "6. **测试：** 见 `tests/plan24_r2/test_e1_shadow.py`。\n"
        "7. **量化结果：** E_mass/E1 事件评分与 GF-3 一致性分布见 manifest（CSI 不用于选优）。\n"
        "8. **证据等级：** `DIAGNOSTIC`（影子诊断；非盲验证）。\n"
        "9. **未解决问题：** " + "；".join(LIMITS) + "。\n"
        "10. **下一步允许性：** P24-R2 全部完成；E3 才能作为未来真正未暴露的独立验证事件。\n\n"
        "## 1. 固定方案与限制\n\n- 方案：C0 冻结几何 + R0 冻结糙率 + R1 冻结 E1 事件输入（144h 预热初场）。\n"
        + "".join(f"- {l}\n" for l in LIMITS) +
        "\n## 2. 不确定性与 E1 特有条件\n\n- 桥梁漂浮物堆积、临时防洪堤为 E1 特有边界条件，只作为 E1 不确定性记录，不用于解释 E2。\n"
        "- E1 的 GF-3 一致性只能给出分布与不确定性，不得按 CSI 最大值选择过境窗口或调整任何参数。\n")
    print(json.dumps(dict(status=summary["status"], rc=man["returncode"], health=health["pass"],
                          wall_s=summary["wall_s"]), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
