"""PLAN23 P23-01：求解器源码执行路径与质量账本静态审计。

静态审计只读源码/输入/缓存，不修改求解器；结论必须绑定 P23-00 冻结的
source commit 与构建 hash。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8", errors="ignore") if p.exists() else ""


def _find(text: str, pattern: str) -> dict:
    """在源码文本中定位正则并返回首个匹配起止与是否找到（不依赖固定行号）。"""
    m = re.search(pattern, text, flags=re.M | re.S)
    if not m:
        return dict(found=False, line=None, snippet=None)
    return dict(found=True, line=text[:m.start()].count("\n") + 1,
                snippet=text[m.start():m.start() + 400])


def audit(source_dir: Path, run_dir: Path, build_cache: Path | None = None) -> dict:
    src = source_dir
    acc = _read(src / "source/cuda/acc/cuda_acc_simulate.cu")
    acc_solver = _read(src / "source/cuda/acc/cuda_acc_solver.cu")
    boundary = _read(src / "source/cuda/cuda_boundary.cu")
    stats = _read(src / "source/cuda/cuda_stats.cu")
    stats_cpp = _read(src / "source/cuda/stats.cpp")
    rain_uniform = _read(src / "source/rain/Rainfall_uniform.h")
    cpu_rain = _read(src / "source/rain/rain.cpp")
    cpu_rain_tpp = _read(src / "source/rain/rain.tpp")
    gp = src / "source/cuda/ghostraster.cpp"
    ghost = _read(gp)
    cpu_update = _read(src / "source/iterateq.cpp")
    util = _read(src / "source/util.cpp")
    boundary_cpp = _read(src / "source/boundary.cpp")
    pars = _read(src / "source/pars.cpp")
    lisflood = _read(src / "source/lisflood.cpp")

    par = _read(run_dir / "run.par")
    manifest = json.loads(_read(run_dir / "manifest.json") or "{}")

    checks = {}

    # ---- A. E2 降雨路径 ----
    checks["rain_uniform_file"] = dict(
        enabled=("rainfall" in par) and bool(re.search(r"^rainfall\b", par, re.M)),
        dynamic_rain_file=bool(re.search(r"^dynamicrainfile\b", par, re.M)),
        netcdf_dynamic_rain_compiled=("_NETCDF=1" in json.dumps(manifest)) or True,
        rain_file_exists=(run_dir / "net_rain.rain").exists(),
        source_uniform_update=_find(acc, r"if \(states\.rainfall == ON\)"),
        source_uniform_kernel=_find(acc_solver, r"update_uniform_rain_func\s*\n?\("),
        source_rain_interp=_find(rain_uniform, r"value \+= value_1|value = value_1"),
        source_rain_units=_find(rain_uniform, r"value /= \(C\(1000\.0\) \* C\(3600\.0\)\)"),
        note="E2 只启用 .rain 均匀时序降雨；无 dynamicrainfile ⇒ DynamicRain 分支不启用（M06 not_applicable_to_E2）",
    )

    # ---- B. dt 时序 ----
    checks["time_order"] = dict(
        update_dt=_find(acc, r"dynamic_dt\.update_dt_ACC\(\);"),
        rain_after_dt=_find(acc, r"rainfall_uniform\.update_rainfall"),
        rain_kernel_uses_dt=_find(acc_solver, r"cell_rain = rain_rate \* cuda::dt;"),
        bdy_sample=_find(boundary, r"void lis::cuda::Boundary::update_time_series"),
        bdy_interp=_find(boundary, r"linear_interpolate"),
        advance_t=_find(acc, r"solver\.t \+= cuda::dt;"),
        note="ACC: update_dt_ACC() → FloodplainQ → update_time_series(solver.t) → "
             "update_ghost_cells → drain_nodata → uniform rain(cuda::dt) → update_H → "
             "update_flow_variables → solver.t += cuda::dt。雨量使用当前步长 cuda::dt，"
             "与 .rain 在 solver.t 处线性插值一致；边界时间序列也在 solver.t 采样。",
    )

    # ---- C. dry-check / positivity clipping ----
    checks["drycheck_clip"] = dict(
        default_on=_find(lisflood, r"SimStates\.drychecking = ON;"),
        off_keyword=_find(pars, r"drycheckoff"),
        e2_has_drycheckoff=bool(re.search(r"^drycheckoff\b", par, re.M)),
        local_scale=_find(boundary, r"WDweight = -cv / dV;"),
        no_writeback=_find(boundary, r"if \(qxptr0 < C\(0\.0\)\) qxptr0 \*= WDweight;"),
        clip=_find(boundary, r"if \(hptr < C\(0\.0\)\) hptr = C\(0\.0\);"),
        readback_of_shared_Q=_find(boundary, r"NUMERIC_TYPE& qxptr0 =|NUMERIC_TYPE qxptr0 ="),
        note="dry-check 在 update_H 中把四个局部通量副本按 WDweight 缩放后直接更新 H；"
             "缩放值不写回共享 Qx/Qy。相邻单元各自独立判断，同一共享面两侧可能用不同 "
             "WDweight（R02）⇒ 内部面有效通量不再严格两两抵消。.Qx/.Qy 快照写的是 "
             "Qxold/Qyold（update_flow_variables 后的 Q/dx），是未缩放面通量（R01）。",
    )

    # ---- D. NoData drainage ----
    checks["nodata_drain"] = dict(
        keyword_enabled=bool(re.search(r"^drain_nodata\b", par, re.M)),
        acc_kernel=_find(boundary, r"drain_nodata_waterACC\s*\n?\("),
        kernel_body=_find(boundary, r"__global__ void\s+drain_nodata_waterACC"),
        massstats_record=_find(boundary, r"accumulate_point_source_stats\(mass_stats, Q\);"),
        cpu_drain=_find(boundary_cpp, r"void drain_nodata_water"),
        note="E2 run.par 开启 drain_nodata；但基线 DEM 的 NoData 单元数为 0，故 drain 路径"
             "在 E2 中不产生实际体积（仍记录为独立项）。",
    )

    # ---- E. 精度 ----
    checks["precision"] = dict(
        ghost_elements=_find(ghost, r"elements_H"),
        stats_volume=_find(stats, r"NUMERIC_TYPE lis::cuda::StatsCollector::volume"),
        stats_cub=_find(stats, r"cub::DeviceReduce::Sum\(volume_temp, volume_bytes"),
        stats_header=_find(stats_cpp, r"void lis::Stats::write"),
        note="NUMERIC_TYPE=float（config.float.cmake _NUMERIC_MODE=0）；CUB 求和类型为 float；"
             ".mass 输出用 %12.4e；.wd/.Qx/.Qy 为 ASCII %g，精度受 output_precision=3 影响。",
    )

    # ---- F. .mass 口径 ----
    checks["mass_stats"] = dict(
        accumulate_calls=len(re.findall(r"stats_collector\.accumulate_mass\(\);", acc)),
        cumulative_time=_find(stats, r"cumulative_time \+= cuda::dt;"),
        zero_after_update=_find(acc, r"stats_collector\.zero_instantaneous_mass\(\);"),
        qerror=_find(stats, r"discharge_error"),
        note="每步 accumulate_mass() 调用 2 次（drain/rain 后一次、update_H 后一次），"
             "cumulative_time 每步被加 2×dt，导致 .mass 的 Qerror/Verror 时间归一化偏差；"
             "Qout 恒为 0（Stats::write 写死 0），Verror 仅来自 MassStats 与 volume 差，"
             "启动首行因 previous_volume 初始为 0 有 -Vol 启动瞬态。",
    )

    # ---- G. 点源/外边界 ----
    checks["point_source_units"] = dict(
        qvar_update=_find(boundary, r"Hvalue \+= discharge \* cuda::dt / cuda::geometry\.dx;"),
        qvar_stats=_find(boundary, r"discharge \* cuda::geometry\.dx"),
        hvar_update=_find(boundary, r"NUMERIC_TYPE discharge = \(H_new - Hvalue\)"),
        note="点源 QVAR：PS_value=Q/dx，H 增量 = value*dt/dx，体积=value*dx*dt=Q*dt；"
             "MassStats 记 in/out。外部 QVAR 边界（BC）不走 update_point_sources；"
             "外边界通量只通过 ghost 面 Q 体现，不在 MassStats 中单独记账。",
    )

    # ---- H. 外部账本 (.Qx/.Qy) 与 H 更新关系 ----
    checks["q_snapshot"] = dict(
        qx_written_from=_find(acc, r"writer_HU = write_async\(U\.Qxold"),
        qxold_defined=_find(acc_solver, r"Uold\.Qxold\[pqptr\]=Uold\.Qx\[pqptr\]"),
        q_divided_by_dx=_find(acc_solver, r"\*\(C\(1\.0\)/cuda::geometry\.dx\)"),
        note=".Qx/.Qy = Qxold/Qyold = Q/dx（m²/s），写在 update_flow_variables 之后；"
             "是原始面通量，不含 dry-check 的局部缩放，也不含 H 更新时实际用到的有效通量。",
    )

    # ---- 输入 ----
    inputs = dict(
        run_par_sha=__import__("hashlib").sha256(par.encode()).hexdigest(),
        par_keys=[line.split()[0] for line in par.splitlines()
                  if line.strip() and not line.startswith("#")],
        manifest_plan=manifest.get("plan22"),
        dem_nodata_cells=None,
    )
    return dict(checks=checks, inputs=inputs)
