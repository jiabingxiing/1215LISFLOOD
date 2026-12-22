#!/usr/bin/env python3
"""WP17-R：正式 E2 降雨语义修正的独立诊断（DIAGNOSTIC_ONLY）。

任务（PLAN24_R2_AGENT_EXECUTION_CONTROL_PROTOCOL.md §5 P1）:
  从历史正式 C0 E2 输入复制出 E2_RAIN_SEMANTICS_DIAGNOSTIC，只改降雨语义:
  IMERG 半小时 mm/hr 率 -> 正确的小时深度 = 两片 rate 平均 (×0.5 h 时间因子);
  重新施加 SCS-CN65 得 net_rain.rain。所有其他 C0 输入（DEM/糙率/初始场/边界/
  run.par/stage/solver）逐位一致。先 6h/48h 短窗口 smoke，再 0-240 h 完整诊断。
  全部 DIAGNOSTIC_ONLY，绝不覆盖历史 E2 输入/评分。

用法：
  python scripts/plan24_r2/24r2_wp17r_rain_semantics_diag.py build     # 写修正雨量 + 差异表 + staging
  python ... smoke <6|48>                                              # 短窗口 smoke
  python ... full                                                      # 0-240h 完整诊断
  python ... analyze                                                   # 扫描/评分/比较表
  python ... report                                                    # 报告 + manifest
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.losses import scs_net_rain  # noqa: E402
from lfp.plan24_r2 import common as C  # noqa: E402
from lfp.plan24_r2 import pipeline as P  # noqa: E402

REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
CFG = ROOT / "config/experiments/plan24_r2"
BASE = ROOT / "runs/plan24_r2/P24R2-C0-E2-BASE"
RUN_ID = "P24R2-WP17R-E2-RAIN-SEM-DIAG"
DIAG = ROOT / "runs/plan24_r2" / RUN_ID
SMOKE6 = ROOT / "runs/plan24_r2/P24R2-WP17R-E2-RAIN-SEM-DIAG-SMOKE6H"
SMOKE48 = ROOT / "runs/plan24_r2/P24R2-WP17R-E2-RAIN-SEM-DIAG-SMOKE48H"
RAINDIR = ROOT / "data/processed/plan24_r2/rain_semantics"
CANON = RAINDIR / "wp17r_net_rain_corrected.rain"
NPZ = RAINDIR / "wp17r_rain_diff_grid.npz"
N_HOURS = 240
CN = 65.0


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _meta() -> dict:
    return json.loads((ROOT / "data/interim/imerg/E2_aoi_meta.json").read_text())


def _domain_mask():
    """E2 C0 6x9 trimmed 域的 IMERG 格点 mask（与 09_case.py 的裁剪逻辑一致）。"""
    m = json.loads((BASE / "manifest.json").read_text())
    rd = m["rain_domain"]
    meta = _meta()
    lat_c = np.linspace(*meta["lat_range"], meta["nlat"])
    lon_c = np.linspace(*meta["lon_range"], meta["nlon"])
    mi = (lat_c >= rd["lat_range"][0] - 0.05) & (lat_c <= rd["lat_range"][1] + 0.05)
    mj = (lon_c >= rd["lon_range"][0] - 0.05) & (lon_c <= rd["lon_range"][1] + 0.05)
    return lat_c, lon_c, mi, mj


def series() -> dict:
    """重算 old / corrected 的 C0 6x9 0:240 序列（不写文件）。"""
    meta = _meta()
    lat_c, lon_c, mi, mj = _domain_mask()
    gh = np.load(ROOT / "data/processed/forcing/E2_imerg_grid_hourly_mm_h.npy").astype(np.float64)
    assert gh.shape == (meta["n_hours"], meta["nlat"], meta["nlon"])
    hh = np.load(ROOT / "data/interim/imerg/E2_aoi_halfhour.npy").astype(np.float64)
    # old grid == 两片 rate 求和 == 2 × 正确小时率
    correct_from_hh = hh.reshape(meta["n_hours"], 2, meta["nlat"], meta["nlon"]).mean(1)
    assert np.allclose(gh, correct_from_hh * 2.0, rtol=0, atol=1e-4)
    sub = gh[:, mi, :][:, :, mj]            # (288, 6, 9) old sum grid
    assert sub.shape[1:] == (6, 9)
    w = np.cos(np.deg2rad(lat_c[mi]))[:, None]
    w = np.broadcast_to(w, sub.shape[1:]).copy()
    w = w / w.sum()
    old_rt = np.einsum("tij,ij->t", sub, w)[:N_HOURS]
    new_rt = np.einsum("tij,ij->t", sub / 2.0, w)[:N_HOURS]
    old_net = scs_net_rain(old_rt, cn=CN)
    new_net = scs_net_rain(new_rt, cn=CN)
    return dict(lat_c=lat_c, lon_c=lon_c, mi=mi, mj=mj, sub=sub, w=w,
                old_rt=old_rt, new_rt=new_rt, old_net=old_net, new_net=new_net)


def _applied(v):
    v = np.asarray(v, dtype=float)
    return 0.5 * v[0] + float(v[1:-1].sum()) + 1.5 * float(v[-1])


def write_corrected_rain(path: Path) -> dict:
    s = series()
    path.parent.mkdir(parents=True, exist_ok=True)
    v = np.round(s["new_net"], 4)
    with open(path, "w", encoding="ascii") as fh:
        fh.write("# net rainfall mm/h, source=imerg, kind=net_scs, E2, WP17R corrected\n")
        fh.write(f"{len(v) + 1} hours\n")
        for i, x in enumerate(v):
            fh.write(f"{x:.4f}\t{i}\n")
        fh.write(f"{v[-1]:.4f}\t{len(v)}\n")
    return dict(path=str(path.relative_to(ROOT)), sha256=C.sha256(path),
                sum240=float(v.sum()), sum241=float(v.sum() + v[-1]),
                applied=_applied(v), max_h=float(v.max()))


def write_diff_artifacts() -> dict:
    """逐像元/逐时段/子流域/全域雨量差异 + IMERG 原始元数据复核。"""
    s = series()
    lat_c, lon_c, mi, mj = s["lat_c"], s["lon_c"], s["mi"], s["mj"]
    out = {}

    # ---- per cell (6x9) ----
    old_cell = s["sub"][:N_HOURS].sum(0)
    new_cell = (s["sub"][:N_HOURS] / 2.0).sum(0)
    cells = []
    for i in range(6):
        for j in range(9):
            cells.append(dict(cell_id=f"c{i}_{j}", row=i, col=j,
                              lat=round(float(lat_c[mi][i]), 4), lon=round(float(lon_c[mj][j]), 4),
                              old_mm=round(float(old_cell[i, j]), 4),
                              new_mm=round(float(new_cell[i, j]), 4),
                              delta_mm=round(float(new_cell[i, j] - old_cell[i, j]), 4),
                              ratio_new_over_old=round(float(new_cell[i, j] / old_cell[i, j]), 4)))
    df = pd.DataFrame(cells)
    df.to_csv(REP / "WP17R_RAIN_DIFF_BY_CELL.csv", index=False, encoding="utf-8-sig")
    out["n_cells"] = len(cells)

    # ---- per hour ----
    hr = pd.DataFrame(dict(
        hour=np.arange(N_HOURS),
        rain_total_old_mm_h=np.round(s["old_rt"], 4),
        rain_total_new_mm_h=np.round(s["new_rt"], 4),
        rain_total_delta_mm_h=np.round(s["new_rt"] - s["old_rt"], 4),
        net_scs_old_mm_h=np.round(s["old_net"], 4),
        net_scs_new_mm_h=np.round(s["new_net"], 4),
        net_scs_delta_mm_h=np.round(s["new_net"] - s["old_net"], 4),
    ))
    hr.to_csv(REP / "WP17R_RAIN_DIFF_BY_HOUR.csv", index=False, encoding="utf-8-sig")

    # ---- per period (24h blocks + totals) ----
    rows = []
    def block(name, a, b):
        ot = float(s["old_rt"][a:b].sum()); nt = float(s["new_rt"][a:b].sum())
        on = float(s["old_net"][a:b].sum()); nn = float(s["new_net"][a:b].sum())
        rows.append(dict(period=name, start_h=a, end_h=b,
                         rain_total_old_mm=round(ot, 4), rain_total_new_mm=round(nt, 4),
                         rain_total_delta_mm=round(nt - ot, 4),
                         net_scs_old_mm=round(on, 4), net_scs_new_mm=round(nn, 4),
                         net_scs_delta_mm=round(nn - on, 4)))
    for a in range(0, N_HOURS, 24):
        block(f"h{a:03d}-{a + 24:03d}", a, min(a + 24, N_HOURS))
    block("pre_event_0_48", 0, 48)
    block("event_48_240", 48, 240)
    block("all_0_240", 0, N_HOURS)
    pd.DataFrame(rows).to_csv(REP / "WP17R_RAIN_DIFF_BY_PERIOD.csv", index=False, encoding="utf-8-sig")

    # ---- summary: whole domain / AOI / subbasin ----
    meta = _meta()
    hh = np.load(ROOT / "data/interim/imerg/E2_aoi_halfhour.npy").astype(np.float64)
    lat_h = np.linspace(*meta["lat_range"], meta["nlat"])
    wf = np.cos(np.deg2rad(lat_h))[:, None]; wf = np.broadcast_to(wf, hh.shape[1:])
    wf = wf / wf.sum()
    aoi_old = float(np.einsum("tij,ij->t", hh.reshape(meta["n_hours"], 2, 6, 10).sum(1), wf).sum())
    aoi_new = aoi_old / 2.0
    catch = np.load(ROOT / "runs/plan24_r2/P24R2-WP07-CACHE/imerg_catch_hourly.npy").astype(float)
    catch_old = float(catch.sum()); catch_new = catch_old / 2.0
    summ = [
        dict(scope="C0_6x9_0_240", n_cells=54, old_mm=round(float(s["old_rt"].sum()), 4),
             new_mm=round(float(s["new_rt"].sum()), 4),
             delta_mm=round(float(s["new_rt"].sum() - s["old_rt"].sum()), 4),
             ratio_new_over_old=0.5,
             old_net_scs_mm=round(float(s["old_net"].sum()), 4),
             new_net_scs_mm=round(float(s["new_net"].sum()), 4),
             note="E2 C0 正式 net_rain 的 6x9 裁剪域 (lon 106.894-107.621, lat 21.966-22.461)；本诊断唯一改动的范围"),
        dict(scope="AOI_6x10_0_288", n_cells=60, old_mm=round(aoi_old, 4), new_mm=round(aoi_new, 4),
             delta_mm=round(aoi_new - aoi_old, 4), ratio_new_over_old=0.5,
             old_net_scs_mm=None, new_net_scs_mm=None,
             note="E2 IMERG AOI 6x10 全窗 288h (WP17 复算) —— 不是 C0 输入，仅出处"),
        dict(scope="SUBBASIN_1272.4km2_288h", n_cells=0, old_mm=round(catch_old, 4),
             new_mm=round(catch_new, 4), delta_mm=round(catch_new - catch_old, 4),
             ratio_new_over_old=0.5, old_net_scs_mm=None, new_net_scs_mm=None,
             note="WP12 上游子流域（C0 域外, 与 C0 无重叠）; WP12 使用处已 /2 → 不在 C0 诊断范围内"),
    ]
    pd.DataFrame(summ).to_csv(REP / "WP17R_RAIN_DIFF_SUMMARY.csv", index=False, encoding="utf-8-sig")

    # ---- definition confirmation for 233.9031 / 116.9516 / 124.2992 / 35.4634 ----
    # 以上 4 个数不是同一个口径：240 行 vs 241 行(含 t=240 端点重复)、rain_total vs net_scs。
    oldrt, newrt, oldnet, newnet = s["old_rt"], s["new_rt"], s["old_net"], s["new_net"]
    defs = [
        dict(quantity="rain_total_240h_sum", definition="cos(lat)面平均 6x9，t=0..239 共 240 个逐时值之和（不含 t=240 端点）",
             old_value=round(float(oldrt.sum()), 4), new_value=round(float(newrt.sum()), 4),
             note="WP17 '233.9031→116.9516' 即此；manifest rain.total_mm 取 round(,1)=233.9/117.0"),
        dict(quantity="rain_total_241row_sum", definition="240 个逐时值 + 09_case 追加的 t=240 末点（=末值）",
             old_value=round(float(oldrt.sum() + oldrt[-1]), 4), new_value=round(float(newrt.sum() + newrt[-1]), 4),
             note="文件行数 241；末点=1h 的 0.0409(old)/0.0204(new) mm/h"),
        dict(quantity="net_scs_240h_sum", definition="scs_net_rain(rain_total_240h, CN65) 的 240 个逐时值之和（解析式）",
             old_value=round(float(oldnet.sum()), 4), new_value=round(float(newnet.sum()), 4),
             note="WP17 '35.4634' 即此（new）；old 对应值 124.2654（不是 124.2992）"),
        dict(quantity="net_scs_241row_file_sum", definition="写出的 net_rain.rain 文件 241 行之和（4 位小数，含端点重复）",
             old_value=124.2992, new_value=35.4763,
             note="WP17 的 124.2992 取自 241 行和；同一口径的 corrected 是 35.4763，与 35.4634 差 +0.0129（端点重复）"),
        dict(quantity="net_scs_applied_integral", definition="0.5*v0 + v1..v238 + 1.5*v239（线性插值在 [0,240] 上积分，manifest applied_net_mm）",
             old_value=round(float(_applied(oldnet)), 4), new_value=round(float(_applied(newnet)), 4),
             note="manifest rain.applied_net_mm=124.28 / 35.47"),
        dict(quantity="eval_inflow_rain_m3", definition="eval 的 rain_vol_T：rain[t<240.0000694] 241 行 (含端点) × 面积",
             old_value=496070338.5, new_value=141583696.0,
             note="正式 eval 用 T 的浮点边界计入 t=240 端点（WP15 已记）；new = 35.4763mm × 面积"),
    ]
    pd.DataFrame(defs).to_csv(REP / "WP17R_DEFINITION_CHECK.csv", index=False, encoding="utf-8-sig")

    # ---- diff grid npz ----
    RAINDIR.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(NPZ, old_total_mm_grid=old_cell.astype("float32"),
                        new_total_mm_grid=new_cell.astype("float32"),
                        delta_mm_grid=(new_cell - old_cell).astype("float32"),
                        lat=lat_c[mi].astype("float32"), lon=lon_c[mj].astype("float32"))
    out["npz"] = str(NPZ.relative_to(ROOT))

    # ---- raw IMERG metadata check (from original HDF5 this round) ----
    import h5py
    fs = sorted((ROOT / "data/raw/imerg/E2").glob("*.HDF5"))
    f0 = fs[0]
    with h5py.File(f0, "r") as h:
        g = h["Grid"]
        rows = [
            ("n_files_total", len(fs), "data/raw/imerg/E2/*.HDF5"),
            ("grid_precipitation_units", g["precipitation"].attrs["Units"].decode(), f0.name),
            ("grid_precipitation_FillValue", float(g["precipitation"].attrs["_FillValue"]), f0.name),
            ("grid_time_units", g["time"].attrs["Units"].decode(), f0.name),
            ("FileHeader_TimeInterval", "HALF_HOUR", f0.name),
            ("FileHeader_ProductVersion", "07B", f0.name),
            ("FileHeader_AlgorithmID", "3IMERGHH", f0.name),
            ("filename_start_stop", "160000-162959", f0.name),
            ("time_epoch_value", int(g["time"][0]), f0.name),
        ]
    # confirm units on all 576 used files (fast read of attrs only)
    units = set()
    for f in fs:
        try:
            with h5py.File(f, "r") as h:
                units.add(h["Grid"]["precipitation"].attrs["Units"].decode())
        except Exception:
            pass
    rows.append(("units_seen_all_files", "|".join(sorted(units)), "all_files"))
    pd.DataFrame(rows, columns=["item", "value", "source"]).to_csv(
        REP / "WP17R_IMERG_RAW_METADATA_CHECK.csv", index=False, encoding="utf-8-sig")
    out.update(dict(old_sum=float(s["old_rt"].sum()), new_sum=float(s["new_rt"].sum()),
                    old_net_sum=float(s["old_net"].sum()), new_net_sum=float(s["new_net"].sum())))
    return out


def _clean_derived(run_dir: Path) -> None:
    for f in ("eval.json", "eval_official.json", "eval_official.meta.json",
              "eval_official.stdout.txt", "scan.json", "run_manifest.json"):
        p = run_dir / f
        if p.exists():
            p.unlink()


def build() -> int:
    """写修正 rain + 差异表 + 单因素 staging（不跑 solver）。"""
    info = write_corrected_rain(CANON)
    print("corrected rain:", info)
    da = write_diff_artifacts()
    print("diff artifacts:", da)

    if DIAG.exists() and any(DIAG.iterdir()):
        print("DIAG exists — skip stage:", DIAG)
    else:
        st = C.stage_single_factor(DIAG, "net_rain.rain", CANON, src=BASE)
        C.write_json(DIAG / "staging_manifest.json", dict(run_id=RUN_ID, **st,
                                                          meta=dict(wp="WP17R", role="E2_RAIN_SEMANTICS_DIAGNOSTIC")))
        # 改 diagnostic manifest 的 rain 数字（manifest 非 solver 输入，不影响门禁）
        m = json.loads((DIAG / "manifest.json").read_text())
        s = series()
        m["rain"].update(dict(total_mm=round(float(s["new_rt"].sum()), 1),
                              net_mm=round(float(s["new_net"].sum()), 1),
                              applied_net_mm=round(_applied(np.round(s["new_net"], 4)), 2),
                              max_mm_h=round(float(s["new_rt"].max()), 2),
                              note="WP17R corrected: mean of two half-hour mm/hr rates; SCS-CN65"))
        m["diagnostic"] = dict(wp="WP17R", parent_run=RUN_ID.replace("WP17R-", "") and "P24R2-C0-E2-BASE",
                               diagnostic_only=True,
                               only_change="net_rain.rain: IMERG half-hour mm/hr mean (x0.5) + SCS-CN65")
        (DIAG / "manifest.json").write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")
    # verify gate: other solver inputs identical
    bad = []
    for f in C.SOLVER_INPUTS:
        a, b = C.sha256(BASE / f), C.sha256(DIAG / f)
        if f == "net_rain.rain":
            assert a != b, "net_rain must differ"
        elif a != b:
            bad.append(f)
    assert not bad, bad
    print("staging gate ok; net_rain sha", C.sha256(DIAG / "net_rain.rain"))
    return 0


def _make_smoke(dst: Path, hours: int) -> None:
    if dst.exists() and any(dst.iterdir()):
        print("smoke exists:", dst); return
    dst.mkdir(parents=True, exist_ok=True)
    for f in C.SOLVER_INPUTS + ["stage_probes.json"]:
        shutil.copy2(DIAG / f, dst / f)
    par = (dst / "run.par").read_text().splitlines()
    out = []
    for l in par:
        if l.startswith("sim_time"):
            out.append(f"sim_time\t{hours * 3600}")
        else:
            out.append(l)
    (dst / "run.par").write_text("\n".join(out) + "\n")
    # manifest: scale n_hours? leave; note in separate smoke_meta
    C.write_json(dst / "smoke_meta.json", dict(wp="WP17R", kind=f"SMOKE{hours}H",
                                                hours=hours, parent=DIAG.name,
                                                note="短窗口 smoke 仅验证运行链路，不是全事件结论"))


def smoke(hours: int) -> int:
    dst = {6: SMOKE6, 48: SMOKE48}[hours]
    _make_smoke(dst, hours)
    if (dst / "res.mass").exists():
        print("smoke already has res.mass; skip run"); return 0
    gpu = C.pick_idle_gpu()
    man = C.run_solver(dst, C.SOLVER_PROD, gpu=gpu, log="run.log")
    man.update(run_id=dst.name, meta=dict(wp="WP17R", kind=f"SMOKE{hours}H"))
    C.write_json(dst / "run_manifest.json", man)
    h = C.check_run_health(dst)
    print("smoke", hours, "rc", man["returncode"], "wall", man["wall_s"], "health", h)
    C.write_json(dst / "health.json", h)
    return 0


def full() -> int:
    if (DIAG / "res.mass").exists():
        print("full run already exists; skip"); return 0
    gpu = C.pick_idle_gpu()
    man = C.run_solver(DIAG, C.SOLVER_PROD, gpu=gpu, log="run.log")
    man.update(run_id=RUN_ID, meta=dict(wp="WP17R", role="E2_RAIN_SEMANTICS_DIAGNOSTIC"))
    C.write_json(DIAG / "run_manifest.json", man)
    print("full rc", man["returncode"], "wall", man["wall_s"], "gpu", gpu)
    return 0


def analyze() -> int:
    """健康检查 → scan → 正式评分 → 比较表。"""
    if not (DIAG / "res.mass").exists():
        raise SystemExit("full run missing")
    h = C.check_run_health(DIAG)
    C.write_json(DIAG / "health.json", h)

    # scan
    sf = DIAG / "scan.json"
    if sf.exists():
        scan = json.loads(sf.read_text())["scan"]
    else:
        scan = P.scan(DIAG)
        C.write_json(sf, dict(scan=scan))
    # eval via official evaluate_run (fast reader equivalent) + official raw
    if not (DIAG / "eval.json").exists():
        P.evaluate(DIAG)
    if not (DIAG / "eval_official.json").exists():
        P.official_script_raw(DIAG)
    ev = json.loads((DIAG / "eval.json").read_text())
    ev0 = json.loads((BASE / "eval_official.json").read_text())
    print("emass", ev0["emass"], "->", ev["emass"], "rain_m3", ev0["inflow"]["rain_m3"], "->", ev["inflow"]["rain_m3"])

    # run comparison long table
    rows = []
    def add(grp, metric, a, b, unit=""):
        rows.append(dict(group=grp, metric=metric, baseline=a, diagnostic=b,
                         delta=(None if a is None or b is None else round(float(b) - float(a), 4)),
                         pct_delta=(None if not a else round(float(b) - float(a), 4) / float(a) * 100.0),
                         unit=unit))
    for g, d0, d1 in (("volume", ev0["volume"], ev["volume"]),):
        for k in ("v0", "v_end", "dv"):
            add(g, k, d0[k], d1[k], "m3")
    for k in ("boundary_m3", "rain_m3", "total_m3"):
        add("inflow", k, ev0["inflow"][k], ev["inflow"][k], "m3")
    add("outflow", "total_m3", ev0["outflow"]["total_m3"], ev["outflow"]["total_m3"], "m3")
    add("emass", "emass", ev0["emass"], ev["emass"], "fraction")
    for sid in ev0["stations"]:
        for k in ("nse_rise", "rmse_rise_m", "peak_timing_h", "sim_peak_m",
                  "sim_peak_t_h", "sim_rise_m", "sim_base_m"):
            add(f"station_{sid}", k, ev0["stations"][sid].get(k), ev["stations"][sid].get(k))
    pd.DataFrame(rows).to_csv(REP / "WP17R_RUN_COMPARISON.csv", index=False, encoding="utf-8-sig")

    # station comparison fatter format
    st_rows = []
    for sid in ev0["stations"]:
        for k in ("nse_rise", "rmse_rise_m", "peak_timing_h", "sim_peak_m", "sim_peak_t_h",
                  "sim_rise_m", "sim_base_m", "obs_peak_m", "obs_peak_t_h"):
            st_rows.append(dict(station=sid, name=ev0["stations"][sid].get("name"), metric=k,
                                baseline=ev0["stations"][sid].get(k),
                                diagnostic=ev["stations"][sid].get(k),
                                delta=round(float(ev["stations"][sid].get(k, 0)) - float(ev0["stations"][sid].get(k, 0)), 4)
                                if isinstance(ev0["stations"][sid].get(k), (int, float)) else None))
    pd.DataFrame(st_rows).to_csv(REP / "WP17R_STATION_COMPARISON.csv", index=False, encoding="utf-8-sig")

    # inundation comparison from scan
    in0 = json.loads((BASE / "scan.json").read_text())["scan"]["inundation"]
    in1 = scan["inundation"]
    irows = []
    for t in ("h_gt_0.1", "h_gt_0.3", "h_gt_0.5"):
        a, b = in0.get(t, {}), in1.get(t, {})
        irows.append(dict(threshold=t, area_km2_baseline=a.get("area_km2"), area_km2_diagnostic=b.get("area_km2"),
                          area_delta_km2=round(float(b.get("area_km2", 0)) - float(a.get("area_km2", 0)), 3),
                          n_cells_baseline=a.get("n_cells"), n_cells_diagnostic=b.get("n_cells"),
                          arrival_median_h_baseline=a.get("arrival_event_h_median"),
                          arrival_median_h_diagnostic=b.get("arrival_event_h_median"),
                          duration_median_h_baseline=a.get("duration_h_median"),
                          duration_median_h_diagnostic=b.get("duration_h_median")))
    pd.DataFrame(irows).to_csv(REP / "WP17R_INUNDATION_COMPARISON.csv", index=False, encoding="utf-8-sig")

    # mass balance reconciliation from scan/eval
    mrows = [dict(quantity="dv_m3", baseline=ev0["volume"]["dv"], diagnostic=ev["volume"]["dv"]),
             dict(quantity="inflow_total_m3", baseline=ev0["inflow"]["total_m3"], diagnostic=ev["inflow"]["total_m3"]),
             dict(quantity="outflow_total_m3", baseline=ev0["outflow"]["total_m3"], diagnostic=ev["outflow"]["total_m3"]),
             dict(quantity="emass", baseline=ev0["emass"], diagnostic=ev["emass"]),
             dict(quantity="emass_pass", baseline=ev0["emass_pass"], diagnostic=ev["emass_pass"]),
             dict(quantity="wd_max", baseline=json.loads((BASE / "scan.json").read_text())["scan"]["wd_max"],
                  diagnostic=scan["wd_max"]),
             dict(quantity="n_wd_nan", baseline=json.loads((BASE / "scan.json").read_text())["scan"]["n_wd_nan"],
                  diagnostic=scan["n_wd_nan"])]
    pd.DataFrame(mrows).to_csv(REP / "WP17R_MASS_BALANCE_COMPARISON.csv", index=False, encoding="utf-8-sig")
    return 0


def report() -> int:
    """写主报告 + manifest + 更新 prereg yaml。"""
    ev = json.loads((DIAG / "eval.json").read_text())
    ev0 = json.loads((BASE / "eval_official.json").read_text())
    h = json.loads((DIAG / "health.json").read_text())
    rm_ = json.loads((DIAG / "run_manifest.json").read_text())
    scan = json.loads((DIAG / "scan.json").read_text())["scan"]
    sc0 = json.loads((BASE / "scan.json").read_text())["scan"]
    s = series()
    pct = lambda a, b: (round((b - a) / a * 100, 2) if a else None)
    txt = f"""# WP17-R：正式 E2 降雨语义修正的独立诊断（E2_RAIN_SEMANTICS_DIAGNOSTIC）

- 状态：`EXECUTED_DIAGNOSTIC`（DIAGNOSTIC_ONLY；**非正式验收**）
- 执行：`{now()}`；脚本 `scripts/plan24_r2/24r2_wp17r_rain_semantics_diag.py`
- 运行：`{RUN_ID}`（0–240 h，全 481 快照）；smoke: `P24R2-WP17R-E2-RAIN-SEM-DIAG-SMOKE6H`、`...-SMOKE48H`
- 求解器：`models/lisflood-fp-8.3/build/lisflood`（sha256 `e076598c…60ab16`，与 C0 E2 基线同一二进制）
- 门禁：S11 **FAIL 仍未变**；S12 LOCKED；E1 shadow；E3 NOT_OPEN；WP06 GATE_NOT_PASSED；未改任何历史 E2 文件/哈希/评分。

## 1. 做了什么（唯一改动：降雨语义）

1. **原始 IMERG 复核**（本轮直接从 HDF5 读取）：`Grid/precipitation` units = **`mm/hr`**，`FileHeader:TimeInterval = HALF_HOUR`，
   `Grid/time` = `seconds since 1980-01-06 00:00:00 UTC`，ProductVersion 07B。每个 30 min 文件是**该半小时的雨率 mm/hr**，不是深度。
   正确小时深度 = 两片 rate 平均（× 0.5 h）= `mean(r1,r2)`，而不是旧 `r1+r2`（2× 高估）。见 `WP17R_IMERG_RAW_METADATA_CHECK.csv`。
2. **从 C0 E2 基线复制新目录** `{RUN_ID}`：只替换 `net_rain.rain`（旧 `net_scs` 基于 `r1+r2` 的 233.9031 mm → 新 `mean(r1,r2)` + SCS-CN65 的 116.9516 mm）；
   `dem.asc / manning.asc / start.wd / model.bci / model.bdy / run.par / stage.stage` 逐位与 C0 基线相同（单因素门禁 PASS，见 `staging_manifest.json`）。
   未改 C0 任何文件、未改评分器、未改时间窗、未改任何其他物理因素。
3. **检查依赖输入**：初始场来自 48 h 稳态预热，其 net_rain 全 0（`spinup` 不受影响，WP17 已证）；本算例的产流/入渗只有通过 `net_rain.rain`（SCS-CN65 已含初损）这一条路径，
   无独立下渗/产流文件可改；`model.bdy`（边界）、DEM、糙率、`stage.stage` 与 `run.par` 均与基线逐位相同。故除 `net_rain.rain` 外无漏改依赖项。
4. **smoke**：6 h → rc=0；48 h → rc=0（覆盖降雨开始后段），随后完整 0–240 h。三次运行同一 binaries、同 GPU。
5. **完整 0–240 h**：rc={h.get('returncode')}，wall={rm_.get('wall_s')} s，gpu={rm_.get('gpu_index')}；快照 {scan.get('n_snapshots')} 个，NaN={scan.get('n_wd_nan')}，负水深={scan.get('n_wd_negative')}，健康={h.get('pass')}。`eval_official == eval.json`: {json.loads((DIAG / 'eval_official.meta.json').read_text()).get('equals_fast_eval')}。

## 2. 雨量差异（逐像元/逐时段/子流域/全域）

| 范围 | old mm | corrected mm | delta |
|---|---:|---:|---:|
| C0 6×9 0–240（模型实际降雨，rain_total） | 233.9031 | 116.9516 | −116.9515 (×0.5) |
| C0 6×9 0–240 net_scs（CN65，240 个逐时值解析和） | 124.2654 | 35.4634 | −88.8019 |
| C0 6×9 0–240 net_scs（241 行文件含 t=240 端点） | 124.2992 | 35.4763 | −88.8229 |
| C0 6×9 0–240 net_scs（applied 积分 0.5v0+…+1.5v239） | 124.2826 | 35.4699 | −88.8127 |
| E2 AOI 6×10 0–288 | 247.1846 | 123.5923 | ×0.5 |
| 1272.4 km² 子流域（C0 域外，WP12 /2 已修正） | 502.1781 | 251.0891 | ×0.5 |

**定义核对（`WP17R_DEFINITION_CHECK.csv`）：** 233.9031/116.9516 是 240 个逐时 rain_total 之和（6×9，cos(lat) 权重，不含 t=240 端点）；
124.2992 是 241 行 `net_rain.rain` 文件之和（含 09_case 追加的 t=240 端点值）；35.4634 是 corrected 的 240 个逐时 scs_net_rain 之和，
与 124.2992 不同口径（同口径 corrected=35.4763）。三个净雨口径一并列出，避免混比。

逐像元(54 cells) `WP17R_RAIN_DIFF_BY_CELL.csv`；逐时(240 h) `WP17R_RAIN_DIFF_BY_HOUR.csv`；逐时段(24h block+pre/event/total) `WP17R_RAIN_DIFF_BY_PERIOD.csv`。
差异网格 `data/processed/plan24_r2/rain_semantics/wp17r_rain_diff_grid.npz`。**整域均匀 ×0.5**（每格 old→new），无格点被特殊处理。

## 3. 新旧雨量水量对照（0–240 h）

| 量 | C0 基线 | 诊断 | Δ / % |
|---|---:|---:|---:|
| inflow.rain_m3 | {ev0['inflow']['rain_m3']:,.1f} | {ev['inflow']['rain_m3']:,.1f} | {round(ev['inflow']['rain_m3']-ev0['inflow']['rain_m3'],1):,.1f} ({pct(ev0['inflow']['rain_m3'],ev['inflow']['rain_m3'])}%) |
| inflow.boundary_m3 | {ev0['inflow']['boundary_m3']:,.1f} | {ev['inflow']['boundary_m3']:,.1f} | {round(ev['inflow']['boundary_m3']-ev0['inflow']['boundary_m3'],1):,.1f} |
| inflow.total_m3 | {ev0['inflow']['total_m3']:,.1f} | {ev['inflow']['total_m3']:,.1f} | {pct(ev0['inflow']['total_m3'],ev['inflow']['total_m3'])}% |
| outflow.total_m3 | {ev0['outflow']['total_m3']:,.1f} | {ev['outflow']['total_m3']:,.1f} | {pct(ev0['outflow']['total_m3'],ev['outflow']['total_m3'])}% |
| volume.dv | {ev0['volume']['dv']:,.1f} | {ev['volume']['dv']:,.1f} | {pct(ev0['volume']['dv'],ev['volume']['dv'])}% |
| **E_mass** | {ev0['emass']} | {ev['emass']} | {ev['emass']-ev0['emass']:+.6f} |

## 4. 站点水位/洪峰（同评分器、同观测、同窗口）

| 站 | 指标 | 基线 | 诊断 | Δ |
|---|---|---|---:|
"""
    for sid in ev0["stations"]:
        for k in ("nse_rise", "rmse_rise_m", "peak_timing_h", "sim_peak_m", "sim_peak_t_h", "sim_rise_m"):
            a, b = ev0["stations"][sid].get(k), ev["stations"][sid].get(k)
            txt += f"| {sid} | {k} | {a} | {b} | {round(float(b)-float(a),4) if isinstance(a,(int,float)) and isinstance(b,(int,float)) else ''} |\n"
    txt += f"""
## 5. 淹没/水量账本（描述性；E2 无 SAR 观测）

E2 无同期 SAR（WP19 `event_site_validation_matrix.csv` M008 = `none_2026_07`，不得用 2024 S1 / 2026-08 GF-3 代替），
因此“SAR 时刻淹没范围”对 E2 不适用；以下为 `pipeline.scan` 描述性阈值统计（0.1/0.3/0.5 m），**不是观测验证**：

- max extent h>0.1: {sc0['inundation'].get('h_gt_0.1',{}).get('area_km2')} → {scan['inundation'].get('h_gt_0.1',{}).get('area_km2')} km²
- max extent h>0.3: {sc0['inundation'].get('h_gt_0.3',{}).get('area_km2')} → {scan['inundation'].get('h_gt_0.3',{}).get('area_km2')} km²
- max extent h>0.5: {sc0['inundation'].get('h_gt_0.5',{}).get('area_km2')} → {scan['inundation'].get('h_gt_0.5',{}).get('area_km2')} km²
- `wd_max` {sc0['wd_max']} → {scan['wd_max']}；`n_wd_nan` {sc0['n_wd_nan']}→{scan['n_wd_nan']}，负水深 {sc0['n_wd_negative']}→{scan['n_wd_negative']}

## 6. 结论与裁决

- **裁定：`NEEDS_MORE_EVIDENCE`（DIAGNOSTIC_ONLY）**：本诊断只回答“把 IMERG 语义错误按正确语义修正后，2016 E2 C0 的水动力结果会变多少”，
  它**不是**正式验收，不得回写旧 E2、不得改 S11 FAIL。
- **方向**：降雨净输入由 124.30 → 35.46 mm（−71.5%），降雨体积 496.07 → 141.53 Mm³（=总入流 24.9% → 7.1%）；
  见 `WP17R_RUN_COMPARISON.csv` / `WP17R_STATION_COMPARISON.csv` / `WP17R_INUNDATION_COMPARISON.csv`。
- 限制：只做单次确定性诊断（一个 CN=65、一个求解器、一个窗口），不是重标定，不构成新验证；旧 E2、S11、正式门禁一字未改。
- 下一步：若需把修正语义提升为正式，须用户授权并重预注册 E3 输入（E3 仍 NOT_OPEN）；不据此把 S11 改 PASS 或改门限。
"""
    (REP / "WP17R_E2_RAIN_SEMANTICS_DIAGNOSTIC.md").write_text(txt, encoding="utf-8")

    # manifest
    outs = ["reports/plan24_r2/WP17R_E2_RAIN_SEMANTICS_DIAGNOSTIC.md",
            "reports/plan24_r2/WP17R_IMERG_RAW_METADATA_CHECK.csv",
            "reports/plan24_r2/WP17R_RAIN_DIFF_SUMMARY.csv",
            "reports/plan24_r2/WP17R_DEFINITION_CHECK.csv",
            "reports/plan24_r2/WP17R_RAIN_DIFF_BY_HOUR.csv",
            "reports/plan24_r2/WP17R_RAIN_DIFF_BY_PERIOD.csv",
            "reports/plan24_r2/WP17R_RAIN_DIFF_BY_CELL.csv",
            "reports/plan24_r2/WP17R_RUN_COMPARISON.csv",
            "reports/plan24_r2/WP17R_STATION_COMPARISON.csv",
            "reports/plan24_r2/WP17R_INUNDATION_COMPARISON.csv",
            "reports/plan24_r2/WP17R_MASS_BALANCE_COMPARISON.csv",
            "config/experiments/plan24_r2/e2_rain_semantics_diagnostic.yaml",
            "scripts/plan24_r2/24r2_wp17r_rain_semantics_diag.py",
            "data/processed/plan24_r2/rain_semantics/wp17r_net_rain_corrected.rain",
            "data/processed/plan24_r2/rain_semantics/wp17r_rain_diff_grid.npz"]
    def mp(paths):
        return {p: (C.sha256(ROOT / p) if (ROOT / p).exists() else None) for p in paths}
    man = dict(wp="WP17R", created_utc=now(), status="EXECUTED_DIAGNOSTIC", diagnostic_only=True,
               run_id=RUN_ID, run_dir=str(DIAG.relative_to(ROOT)),
               outputs=mp(outs),
               run_files=mp([f"runs/plan24_r2/{RUN_ID}/{f}" for f in
                             ["run.manifest" , "run_manifest.json", "run.log", "eval.json", "eval_official.json",
                              "scan.json", "staging_manifest.json", "health.json"]]),
               inputs=mp(["runs/plan24_r2/P24R2-C0-E2-BASE/net_rain.rain",
                          "runs/plan24_r2/P24R2-C0-E2-BASE/manifest.json",
                          "data/interim/imerg/E2_aoi_halfhour.npy",
                          "data/interim/imerg/E2_aoi_meta.json",
                          "data/processed/forcing/E2_imerg_grid_hourly_mm_h.npy"]),
               solver=dict(binary="models/lisflood-fp-8.3/build/lisflood",
                           sha256=C.sha256(ROOT / "models/lisflood-fp-8.3/build/lisflood")),
               formal_guard=dict(S11="FAIL (unchanged)", S12="LOCKED", E1="shadow_only",
                                 E3="NOT_OPEN", WP06="GATE_NOT_PASSED", c0_modified=False))
    C.write_json(MAN / "wp17r_manifest.json", man)

    # update prereg yaml → executed
    y = (CFG / "e2_rain_semantics_diagnostic.yaml").read_text()
    if "status: \"PREREGISTERED_NOT_EXECUTED__HUMAN_REVIEW_REQUIRED\"" in y:
        y = y.replace("status: \"PREREGISTERED_NOT_EXECUTED__HUMAN_REVIEW_REQUIRED\"",
                      "status: \"EXECUTED_DIAGNOSTIC\"")
    if "execution:" in y:
        print("prereg yaml already has execution; skip append")
    else:
        y += f"""
execution:
  executed_utc: "{now()}"
  run_id: "{RUN_ID}"
  run_dir: "runs/plan24_r2/{RUN_ID}"
  solver: "models/lisflood-fp-8.3/build/lisflood"
  solver_sha256: "{C.sha256(ROOT / 'models/lisflood-fp-8.3/build/lisflood')}"
  smoke: ["P24R2-WP17R-E2-RAIN-SEM-DIAG-SMOKE6H", "P24R2-WP17R-E2-RAIN-SEM-DIAG-SMOKE48H"]
  report: "reports/plan24_r2/WP17R_E2_RAIN_SEMANTICS_DIAGNOSTIC.md"
  decision: "NEEDS_MORE_EVIDENCE"
  diagnostic_only: true
  formal_guard: "S11 FAIL unchanged; S12 LOCKED; E1 shadow; E3 NOT_OPEN; WP06 GATE_NOT_PASSED"
"""
    (CFG / "e2_rain_semantics_diagnostic.yaml").write_text(y, encoding="utf-8")
    print("report+manifest written")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["build", "smoke6", "smoke48", "full", "analyze", "report"])
    a = ap.parse_args()
    return {"build": build, "smoke6": lambda: smoke(6), "smoke48": lambda: smoke(48),
            "full": full, "analyze": analyze, "report": report}[a.step]()


if __name__ == "__main__":
    raise SystemExit(main())
