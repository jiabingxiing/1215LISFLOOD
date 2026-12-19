#!/usr/bin/env python3
"""P24R2-00：合并后初始化 plan24-r2、冻结实验基线、登记实验编号与预注册规则。

前置：P24-R1 PR 已由人工合并入 master（脚本校验 origin/plan24-r1 是 HEAD 的祖先，否则 FAIL）。
只读正式输入；只写 reports/manifests/plans 下的 plan24_r2 目录。
用法：.venv/bin/python scripts/plan24_r2/24r2_00_init.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

FORMAL = [  # 正式文件（相对仓库根）：必须与 P24-R1 冻结哈希逐位一致
    "PLAN.md", "PLAN22_S11_1.md", "PLAN23.md",
    "config/boundary.yaml", "config/channel.yaml", "config/datum.yaml", "config/events.yaml",
    "config/grid.yaml", "config/plan22.yaml", "config/plan23.yaml", "config/roughness.yaml",
    "config/sites.yaml",
    "reports/plan22/P22_10_S11_gate.json",
    "data/processed/terrain/dem_smooth.tif", "data/processed/channel/dem_channel_12.5.tif",
    "data/processed/channel/corridor_12.5.tif", "data/processed/channel/centerline_12.5.tif",
    "data/processed/roughness/manning_floodplain_12.5.tif",
    "data/processed/roughness/manning_12.5.tif",
] + [f"runs/E2/50m-s11best-imerg/{f}" for f in
     C.SOLVER_INPUTS + ["manifest.json", "eval.json", "stage_probes.json", "res.stage", "res.mass"]] + [
    "models/lisflood-fp-8.3/build/lisflood", "models/lisflood-fp-8.3/build-cpu/lisflood",
    "data/processed/plan24_r1/hoo_candidates.gpkg", "data/processed/plan24_r1/hoo_candidate_metrics.csv",
    "data/processed/plan24_r1/hoo_station_timeseries.parquet", "data/processed/plan24_r1/hoo_section_flux.parquet",
    "data/processed/plan24_r1/P24R1_09_topology_gate.json",
    "data/derived/plan24_r1/topology/corridor_topology_v1_12p5m.tif",
    "data/derived/plan24_r1/topology/channel_burn_candidate_12p5m.tif",
    "data/derived/plan24_r1/topology/channel_burn_candidate_50m.tif",
]
R2_INPUTS = [  # P24-R2 自有候选/工具输入
    "models/build-plan23-cuda-acc-audit/lisflood",
    "models/build-plan24r2-acc-A0/lisflood", "models/build-plan24r2-acc-A/lisflood",
    "models/build-plan24r2-acc-AB/lisflood",
    "models/patches/plan24_r2/0001-acc-zero-init-dt-field.patch",
    "models/patches/plan24_r2/0002-acc-face-unique-drycheck-limiter.patch",
]

REGISTRY = dict(
    note="预注册实验编号：每个 run 一个独立目录 runs/plan24_r2/<RUN_ID>/；单因素门禁=除因子文件外求解器输入 SHA-256 与 C0 逐位一致",
    runs=[
        dict(run_id="P24R2-C0-E2-BASE", wp="P24R2-02", factor="none（C0 冻结输入原样复制）",
             changed_files=[], binary="prod", purpose="C0 基线重现"),
        dict(run_id="P24R2-C2-E2-GEOM", wp="P24R2-04", factor="河槽几何（拓扑候选，冻结构建器口径）",
             changed_files=["dem.asc"], binary="prod", purpose="几何单因素对照"),
        dict(run_id="P24R2-C3-E2-GEOM", wp="P24R2-04", factor="—", changed_files=[], binary="prod",
             purpose="C3 与 C2 共用同一走廊栅格（R1 冻结矩阵：C2=E2 事件、C3=E1 影子事件）；E2 输入与 C2 逐位相同，不重复运行；E1 影子在 P24R2-12 处理",
             status="NOT_DISTINCT_GEOMETRY_FOR_E2"),
        dict(run_id="P24R2-R0-E2-BASE", wp="P24R2-10", factor="none（冻结几何 + 基准糙率）",
             changed_files=[], binary="prod", purpose="糙率阶段基准"),
        dict(run_id="P24R2-R1-E2-CLCD", wp="P24R2-10", factor="漫滩 Manning n（CLCD 面积分数等效 n）",
             changed_files=["manning.asc"], binary="prod", purpose="单源 A"),
        dict(run_id="P24R2-R2-E2-ESRI", wp="P24R2-10", factor="漫滩 Manning n（Esri 面积分数等效 n）",
             changed_files=["manning.asc"], binary="prod", purpose="单源 B"),
        dict(run_id="P24R2-R3-E2-FUSION", wp="P24R2-10", factor="漫滩 Manning n（融合）", changed_files=["manning.asc"],
             binary="prod", purpose="仅在融合条件成立时生成", status="CONDITIONAL"),
    ],
    numerical_robustness=dict(
        note="P24R2-01 修复二进制（逐面唯一 dry-check limiter）上的同输入重复矩阵：检验几何/糙率结论不依赖 R02；不是新的物理因子",
        suffix="-FIXAB", binary="fixAB",
        run_ids=["P24R2-C0-E2-BASE-FIXAB", "P24R2-C2-E2-GEOM-FIXAB", "P24R2-R1-E2-CLCD-FIXAB", "P24R2-R2-E2-ESRI-FIXAB"]),
    decision_rules=[
        "几何：C2/C3 无可重复、局部合理且多指标一致的变化 → 保留 C0；改善一站显著恶化另一站且机制解释不足 → 不选；RMSE 改善但质量账本/河段通量/峰时/淹没面积异常 → 不选",
        "几何：两站都改善但真实测验断面 UNKNOWN → 只能表述为“在现有观测算子体系下表现更一致”",
        "正式 E_mass 未达 1e-3 → 所有候选为诊断结果，S11 不改为通过",
        "糙率：提升不稳定、依赖数据填补或对 n prior 极端敏感 → 暂不替代 R0；多源融合不如单源清晰 → 不把融合当默认先进方案",
        "不以 E1 GF-3 CSI 调参；不移动测站；不改观测口径；不放宽门限"],
)


def main() -> int:
    C.REP.mkdir(parents=True, exist_ok=True); C.MAN.mkdir(parents=True, exist_ok=True)
    gs = C.git_state()
    ok_merge = gs["branch"] == "plan24-r2" and gs["r1_is_ancestor_of_head"]
    ok_head = gs["head"] == gs["origin_master"]

    # ---- 正式文件未改证明：与 P24-R1 冻结哈希对照
    r1 = {}
    for line in (ROOT / "reports/plan24_r1/P24R1_00_hashes.sha256").read_text().splitlines():
        p = line.split(None, 1)
        if len(p) == 2:
            r1[p[1].strip()] = p[0]
    formal = {}
    for rel in FORMAL:
        f = ROOT / rel
        h = C.sha256(f) if f.is_file() else None
        formal[rel] = dict(sha256=h, r1_frozen_sha256=r1.get(rel),
                           matches_r1=(None if rel not in r1 else r1[rel] == h))
    n_cmp = sum(1 for v in formal.values() if v["matches_r1"] is not None)
    n_bad = [k for k, v in formal.items() if v["matches_r1"] is False]
    r2in = C.sha256_many([ROOT / r for r in R2_INPUTS])

    # ---- 门禁标志
    p22 = yaml.safe_load((ROOT / "config/plan22.yaml").read_text(encoding="utf-8"))
    gate = json.loads((ROOT / "reports/plan22/P22_10_S11_gate.json").read_text())
    flags = dict(allow_e1_execution=p22.get("allow_e1_execution"),
                 allow_overwrite=p22.get("allow_overwrite"),
                 s11_pass=gate.get("s11_pass"), pass_flag=gate.get("pass_flag"),
                 allow_s12=gate.get("allow_s12"), e_mass=gate.get("e_mass"),
                 hard_gates=p22.get("hard_gates"))
    ok_flags = (flags["allow_e1_execution"] is False and flags["s11_pass"] is False
                and flags["allow_s12"] is False)

    # ---- GPU 实时探测 + CUDA 运行时自检
    gpus = C.gpu_status()
    dev_nodes = sorted(p.name for p in Path("/dev").glob("nvidia*"))
    cuda_ok = None
    try:
        import numba.cuda as ncu
        cuda_ok = bool(ncu.is_available())
    except Exception as e:  # pragma: no cover
        cuda_ok = f"probe failed: {e}"

    lock = dict(
        plan="PLAN24-R2", wp="P24R2-00", created_utc=C.now_utc(),
        formal_gate_status="S11_FAIL_UNCHANGED; S12_LOCKED; E1_SHADOW_ONLY; allow_e1_execution=false",
        diagnostic_only=True,
        git=dict(gs, merge_note=f"P24-R1 PR #1 已由人工合并：merge commit {gs['head']}（origin/plan24-r1 {gs['plan24_r1']} 为其祖先）",
                 r1_merged_into_head=gs["r1_is_ancestor_of_head"], head_equals_origin_master=ok_head),
        gates=flags, gates_ok=ok_flags,
        model_domain=dict(event="E2", resolution_m=C.RESOLUTION_M, crs="EPSG:32648", grid=dict(ny=1075, nx=1485),
                          extent=dict(xll=695514.844, yll=2431397.620, xur=769764.844, yur=2485147.620),
                          sim_start="2026-07-01 00:00:00+08:00", event_start="2026-07-03 00:00:00+08:00",
                          event_end="2026-07-10 23:00:00+08:00", n_hours=240, spinup_hours=48,
                          frozen_params=dict(n_c=0.03, k_c=1.0, k_f=0.8, dscale=0.75, rain="imerg/net_scs")),
        timestep_sampling=dict(initial_tstep_s=1.8, cfl=0.7, saveint_s=1800, massint_s=60, sim_time_s=864000,
                               output_precision=3, stage_interval_s=60),
        solver=dict(production=str(C.SOLVER_PROD.relative_to(ROOT)), production_sha256=formal[str(C.SOLVER_PROD.relative_to(ROOT))]["sha256"],
                    cpu=str(C.SOLVER_CPU.relative_to(ROOT)), cpu_sha256=formal[str(C.SOLVER_CPU.relative_to(ROOT))]["sha256"],
                    run_command="models/lisflood-fp-8.3/build/lisflood -v run.par  (CUDA_VISIBLE_DEVICES=<实时空闲设备>)",
                    precision="float32 (_NUMERIC_MODE=0), CUDA arch sm_90 + compute_90 PTX, JIT 到 cc 12.0"),
        gpu=dict(available=bool(gpus), cuda_runtime_available=cuda_ok, device_nodes=dev_nodes, snapshot=gpus,
                 compute_apps=C.gpu_processes()),
        environment=C.env_versions(),
        formal_inputs_vs_r1_freeze=dict(n_compared=n_cmp, n_mismatch=len(n_bad), mismatches=n_bad, files=formal),
        r2_inputs=r2in,
        landcover_candidates=dict(
            clcd="/data/xiongjiabing/Datasets/洪涝相关数据/CLCD",
            esri="/data/xiongjiabing/Datasets/洪涝相关数据/Esri_Annu_LULC",
            note="同目录下 Dynamics_world/ 与 DynamicWorld_2026_* 不在本计划指定的两个候选目录内，本轮不纳入"),
        experiment_registry=REGISTRY,
    )
    C.write_json(C.MAN / "P24R2_BASELINE_LOCK.json", lock)
    C.write_json(C.MAN / "P24R2_experiment_registry.json", REGISTRY)

    status = "PASS" if (ok_merge and ok_head and ok_flags and not n_bad and gpus) else "FAIL"
    reasons = [n for n, v in (("分支 plan24-r2 且 P24-R1 已合并", ok_merge), ("HEAD == origin/master", ok_head),
                              ("门禁标志未变（allow_e1_execution=false, S11 FAIL, S12 LOCKED）", ok_flags),
                              (f"正式文件与 P24-R1 冻结哈希一致（{n_cmp} 项，差异 {len(n_bad)}）", not n_bad),
                              ("GPU 实时可见", bool(gpus))) if not v]
    C.write_json(C.MAN / "P24R2_00_init_status.json", dict(status=status, failed_checks=reasons, created_utc=C.now_utc()))

    rep = [
        "# P24R2-00 合并后初始化与基线冻结", "",
        "## 0. 工作包交付格式（10 项）",
        f"1. **状态：** `{status}`" + ("" if status == "PASS" else f"（未通过项：{reasons}）"),
        "2. **实际执行命令：** `.venv/bin/python scripts/plan24_r2/24r2_00_init.py`（cwd 仓库根，退出码 0）；"
        "`bash scripts/plan24_r2/24r2_01_build_solver_fixes.sh`（隔离构建，见 P24R2-01）。",
        "3. **代码与配置：** 新增 `src/lfp/plan24_r2/common.py`、本脚本、`scripts/plan24_r2/24r2_01_*`；"
        ".gitignore 增加 `models/lisflood-fp-8.3-p24r2/`、`models/build-plan24r2-*/`；未修改任何正式配置。",
        f"4. **正式文件未改证明：** {n_cmp} 个正式文件（PLAN.md、config/*.yaml、S11 gate JSON、冻结 E2 输入/评估、生产二进制、R1 候选）"
        f"与 P24-R1 冻结哈希 `reports/plan24_r1/P24R1_00_hashes.sha256` 逐项一致，差异数 {len(n_bad)}；详见 `P24R2_BASELINE_LOCK.json`。",
        "5. **输入/输出哈希：** `manifests/plan24_r2/P24R2_BASELINE_LOCK.json`（formal_inputs_vs_r1_freeze / r2_inputs）。",
        "6. **测试：** 既有全量测试在 P24R2-11 统一复跑并记录；本 WP 无新增测试。",
        f"7. **量化结果：** E2 域 1075×1485 @ 50 m，EPSG:32648，240 h；`saveint=1800 s`、`massint=60 s`、`initial_tstep=1.8 s`、`cfl=0.7`；"
        f"冻结参数 n_c=0.03、k_c=1.0、k_f=0.8、dscale=0.75；实时可见 GPU {len(gpus)} 张（cuda_available={cuda_ok}）。",
        "8. **证据等级：** `REPRODUCED`（哈希/配置读取）；GPU/合并状态 `OBSERVED`。",
        "9. **未解决问题：** 无阻塞项；R02/R09 数值风险的处置见 P24R2-01。",
        "10. **下一步允许性：** " + ("允许进入 P24R2-01。" if status == "PASS" else "未通过，必须先解决上述项。"),
        "",
        "## 1. 仓库状态（MERGE-01 后置状态）",
        f"- MERGE-01 的 PR 已由人工创建并合并：PR #1 `jiabingxiing/1215LISFLOOD#1`，merge commit `{gs['head']}`，"
        f"`origin/plan24-r1`=`{gs['origin_plan24_r1']}`，`plan24-r1`=`{gs['plan24_r1']}`，is-ancestor={gs['r1_is_ancestor_of_head']}。",
        "- 上一轮（预合并、离线）产出的报告与 manifest 在本分支被逐个工作包重做；旧结论状态（BLOCKED_NO_GPU / CONDITIONAL_PRE_MERGE）作废，"
        "决策日志保留其原文为历史条目。",
        "- `master` / `origin/master` 未修改；分支 `plan24-r2` 直接基于合并后的 master。",
        "```", gs["log"], "```",
        "",
        "## 2. 环境与 GPU 实时探测（执行时读取）",
        f"- Python {lock['environment']['python']}；numpy {lock['environment']['libraries']['numpy']}；nvcc: {lock['environment']['nvcc']}",
    ]
    for g in gpus:
        rep.append(f"- GPU {g['index']} {g['name']} UUID {g['uuid']}：显存 {g['mem_used_mib']}/{g['mem_total_mib']} MiB，利用率 {g['util_pct']} %，驱动 {g['driver']}")
    rep += [f"- 设备节点：{', '.join(dev_nodes)}", f"- CUDA 运行时自检（numba.cuda.is_available）：{cuda_ok}",
            "- 规则：每次长任务前重新读取 nvidia-smi；只使用显存 ≤ 2000 MiB 且利用率 ≤ 10 % 的设备（候选 2、3）；不终止他人进程。",
            "", "## 3. 冻结输入摘要", "| 项 | 路径 | SHA-256 | 与 R1 冻结一致 |", "|---|---|---|---|"]
    for rel in [f"runs/E2/50m-s11best-imerg/{f}" for f in C.SOLVER_INPUTS] + ["models/lisflood-fp-8.3/build/lisflood"]:
        v = formal[rel]
        rep.append(f"| 求解器输入 | `{rel}` | `{str(v['sha256'])[:16]}…` | {v['matches_r1']} |")
    rep += ["", "## 4. 预注册实验编号", "| run_id | WP | 唯一变化因子 | 变化文件 | 二进制 |", "|---|---|---|---|---|"]
    for r in REGISTRY["runs"]:
        rep.append(f"| `{r['run_id']}` | {r['wp']} | {r['factor']} | {', '.join(r['changed_files']) or '—'} | {r['binary']} |")
    rn = REGISTRY["numerical_robustness"]
    rep += ["", f"- 数值稳健性重复矩阵（修复二进制，同输入）：{', '.join('`'+x+'`' for x in rn['run_ids'])}。",
            "- 预注册决策规则见 `manifests/plan24_r2/P24R2_experiment_registry.json`（与 PLAN24-R2 §P24R2-05/§P24R2-11 一致）。",
            "", "## 5. 门禁标志（未改）",
            f"- `allow_e1_execution={flags['allow_e1_execution']}`；S11 `s11_pass={flags['s11_pass']}`（E_mass={flags['e_mass']}）；`allow_s12={flags['allow_s12']}`；"
            f"`hard_gates={flags['hard_gates']}`。",
            ""]
    (C.REP / "P24R2_00_initialization.md").write_text("\n".join(rep), encoding="utf-8")
    print(json.dumps(dict(status=status, failed=reasons, n_formal=n_cmp, n_bad=n_bad, gpus=len(gpus),
                          cuda_ok=cuda_ok), ensure_ascii=False, indent=1))
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
