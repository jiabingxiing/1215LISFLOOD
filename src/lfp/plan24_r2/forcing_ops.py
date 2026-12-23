"""PLAN24-R2 WP44–WP46：强迫版本构建、边界一致变换、观测提取与 Pareto/归因工具。

纯离线 / 只读历史 run；所有新生成的强迫写入新目录，不改 C0。
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
import numpy as np
import pandas as pd

from . import common as C
from .. import runoff as R
from .. import rainfall as RF
from ..metrics import read_bdy

ROOT = C.ROOT
C0 = C.RUNS / "P24R2-C0-E2-BASE"
WP43_LIB = ROOT / "data/processed/plan24_r2/wp43_rain/forcing_library"
OUT_FORCING = ROOT / "data/processed/plan24_r2/wp44_forcing"

# 强迫版本清单（路线图 WP44 F0–F5 + WP46 补充诊断成员）
VERSION_SPECS = {
    # tag: (forcing_version, rain_source_key, runoff_mode, description)
    "F0_LEGACY_E2": ("F0_LEGACY_E2", "legacy_2x", "CN65_LEGACY", "历史 E2 C0（2× 雨量错误）只读基线"),
    "F1_CN65": ("F1_IMERG_RATE_CORRECTED", "imerg_corrected_6x9", "CN65_INCREMENTAL", "F1 修正率 + 累计 CN65（=WP17R R1 口径）"),
    "F1_CN65_EXACT": ("F1_IMERG_RATE_CORRECTED", "imerg_corrected_6x9", "CN65_INCREMENTAL_ROUND6", "F1 未做 4 位小数截断的精确 CN65（检验与 WP17R 舍入差）"),
    "F2_CN_EVENT_K6": ("F2_RUNOFF_CN_EVENT", "imerg_corrected_6x9", "CN_EVENT_K6_CN65", "F2 F1 + 事件 CN65 总量 Nash(k=6,n=2) 路由"),
    "F2_CN_EVENT_K12": ("F2_RUNOFF_CN_EVENT", "imerg_corrected_6x9", "CN_EVENT_K12_CN65", "F2 事件 CN65 + Nash(k=12,n=2)"),
    "F2_CN_EVENT_CN80": ("F2_RUNOFF_CN_EVENT", "imerg_corrected_6x9", "CN_EVENT_K6_CN80", "F2 事件 CN80 + Nash(k=6,n=2)"),
    "F2_CN_EVENT_CN95": ("F2_RUNOFF_CN_EVENT", "imerg_corrected_6x9", "CN_EVENT_K6_CN95", "F2 事件 CN95 + Nash(k=6,n=2)"),
    "F3_CN_INC_CN65": ("F3_RUNOFF_CN_INCREMENTAL", "imerg_corrected_6x9", "CN65_INCREMENTAL", "F3 F1 + 累计 CN 增量 CN65（与 F1_CN65 等价，作跨版本命名一致性对照）"),
    "F3_CN_INC_CN75": ("F3_RUNOFF_CN_INCREMENTAL", "imerg_corrected_6x9", "CN75_INCREMENTAL", "F3 累计 CN75 增量"),
    "F3_CN_INC_CN85": ("F3_RUNOFF_CN_INCREMENTAL", "imerg_corrected_6x9", "CN85_INCREMENTAL", "F3 累计 CN85 增量"),
    "F3_CN_INC_CN95": ("F3_RUNOFF_CN_INCREMENTAL", "imerg_corrected_6x9", "CN95_INCREMENTAL", "F3 累计 CN95 增量"),
    "F3_CN_INC_CN100": ("F3_RUNOFF_CN_INCREMENTAL", "imerg_corrected_6x9", "CN100_INCREMENTAL", "F3 无损失上界对照 CN100（含预热期产流）"),
    "F3_CN_INC_CN80_EVONLY": ("F3_RUNOFF_CN_INCREMENTAL", "imerg_corrected_6x9", "CN80_INCREMENTAL_EVONLY", "F3 CN80 预热期(0–48h)不计入事件 P"),
    "F4_GA_CLAY": ("F4_GREEN_AMPT_ENSEMBLE", "imerg_corrected_6x9", "GA_CLAY", "F4 Green-Ampt 黏土低渗透情景 (Ksat=0.5 mm/h)"),
    "F4_GA_COMPACTED": ("F4_GREEN_AMPT_ENSEMBLE", "imerg_corrected_6x9", "GA_COMPACTED", "F4 Green-Ampt 压实土壤情景 (Ksat=1.0 mm/h)"),
    "F4_GA_SILTLOAM": ("F4_GREEN_AMPT_ENSEMBLE", "imerg_corrected_6x9", "GA_SILTLOAM", "F4 Green-Ampt 粉壤土中央情景 (Ksat=2.0 mm/h，极端低净雨负面样本)"),
    "F5_ERA5_CN80": ("F5_RAIN_PRODUCT_ENSEMBLE", "era5_12pt_window_aligned", "CN80_INCREMENTAL", "F5 产品集合：Open-Meteo ERA5 再分析（同窗对齐 12 点均值）+ CN80，不与 IMERG 求平均"),
    "F5_IMERG_ENSEMBLE_U05": ("F5_RAIN_PRODUCT_ENSEMBLE", "imerg_corrected_6x9", "CN80_INCREMENTAL_SCALE_U05", "F5 IMERG 误差集合下界 -10%（乘 0.9 后 CN80）"),
    "F5_IMERG_ENSEMBLE_P15": ("F5_RAIN_PRODUCT_ENSEMBLE", "imerg_corrected_6x9", "CN80_INCREMENTAL_SCALE_P15", "F5 IMERG 误差集合上界 +20%（乘 1.2 后 CN80）"),
    "F5_HALF_RESAMPLE_PIECEWISE": ("F5_RAIN_PRODUCT_ENSEMBLE", "imerg_corrected_6x9", "CN80_HALF_PIECEWISE", "F5 半小时步长 CN80 净雨直接用 piecewise-constant 双 knot 写入（免 1h 峰值平滑）"),
}

LEGACY_RAIN_SHASUM = C.sha256(C0 / "net_rain.rain")


def gross_series(domain: str = "6x9", source: str = "imerg", aligned_to_spinup48: bool = True) -> np.ndarray:
    """返回 mm/h 小时平均毛雨率 [0..240)。

    IMERG: hh[:480] 两片取均值（时刻从本地 07-01 00:00 起，即 C0 sim t=0）。
    ERA5: `data/raw/era5/E2/E2_hourly.npz` 的 `time` 是本地时间（utc_offset=8, Asia/Shanghai），
    t=0 为本地 07-01 00:00 → 直接取前 240 小时（**修正 WP35 直接抄旧 `E2_era5_net_scs.rain` 造成的口径模糊**）。
    """
    if source == "imerg":
        meta = __import__("json").loads((ROOT / "data/interim/imerg/E2_aoi_meta.json").read_text())
        hh = np.load(ROOT / "data/interim/imerg/E2_aoi_halfhour.npy").astype(float)
        lat_c = np.linspace(*meta["lat_range"], meta["nlat"])
        lon_c = np.linspace(*meta["lon_range"], meta["nlon"])
        hh_hr = hh.reshape(-1, 2, meta["nlat"], meta["nlon"]).mean(axis=1)
        if domain == "6x9":
            man = __import__("json").loads((C0 / "manifest.json").read_text())
            rd = man["rain_domain"]
            mi = (lat_c >= rd["lat_range"][0] - 0.05) & (lat_c <= rd["lat_range"][1] + 0.05)
            mj = (lon_c >= rd["lon_range"][0] - 0.05) & (lon_c <= rd["lon_range"][1] + 0.05)
            sub = hh_hr[:, mi, :][:, :, mj]
            w = np.cos(np.deg2rad(lat_c[mi]))[:, None]
            w = np.broadcast_to(w, sub.shape[1:]).copy(); w /= w.sum()
            return np.einsum("tij,ij->t", sub, w)[:240]
        w = np.cos(np.deg2rad(lat_c))[:, None]
        w = np.broadcast_to(w, (meta["nlat"], meta["nlon"])).copy(); w /= w.sum()
        return np.einsum("tij,ij->t", hh_hr, w)[:240]
    if source == "era5":
        z = np.load(ROOT / "data/raw/era5/E2/E2_hourly.npz")
        return z["p_mean"][:240].astype(float)
    raise ValueError(source)


def compute_net_rate(rate_kind: str) -> tuple[np.ndarray, dict, float]:
    """返回 (写入 net_rain.rain 的 mm/h 率数组[240 个时段], 产流账本, 半小时dt或1h)。"""
    g = gross_series()
    if rate_kind == "CN65_LEGACY":
        from lfp.losses import scs_net_rain
        return scs_net_rain(g, cn=65.0), dict(method=rate_kind), 1.0
    if rate_kind in ("CN65_INCREMENTAL", "CN65_INCREMENTAL_ROUND6"):
        o = R.cn_cumulative_incremental(g, 1.0, 65.0)
        v = o["net_rate_mm_h"] if rate_kind.endswith("ROUND6") else np.round(o["net_rate_mm_h"], 4)
        return v, o["ledger"], 1.0
    if rate_kind.startswith("CN_EVENT_K"):
        # CN_EVENT_K6_CN65 / K12_CN65
        k_h = float(rate_kind.split("_K")[1].split("_")[0])
        cn = float(rate_kind.split("CN")[-1])
        o = R.cn_event_total_routed(g, 1.0, cn=cn, nash_k_h=k_h, nash_n=2)
        # 将尾部超窗净雨平摊/顺延不可超过 240；如实保留窗口内部分，账本另记 tail_mm
        return o["net_rate_mm_h"], o["ledger"], 1.0
    if rate_kind.startswith("CN") and rate_kind.endswith("_INCREMENTAL"):
        cn = float(rate_kind.split("_")[0][2:])
        o = R.cn_cumulative_incremental(g, 1.0, cn=cn)
        return o["net_rate_mm_h"], o["ledger"], 1.0
    if rate_kind == "CN80_INCREMENTAL_EVONLY":
        ge = g.copy(); ge[:48] = 0.0
        o = R.cn_cumulative_incremental(ge, 1.0, 80.0)
        return o["net_rate_mm_h"], o["ledger"], 1.0
    if rate_kind.startswith("GA_"):
        key = rate_kind[3:]
        smap = {"CLAY": R.SOIL_SCENARIO_ENSEMBLE[0], "COMPACTED": R.SOIL_SCENARIO_ENSEMBLE[4],
                "SILTLOAM": R.SOIL_SCENARIO_ENSEMBLE[1]}
        o = R.green_ampt_series(g, 1.0, soil=smap[key], exact_implicit=True)
        return o["net_rate_mm_h"], o["ledger"], 1.0
    if rate_kind.startswith("CN80_INCREMENTAL_SCALE_"):
        scale = 0.9 if rate_kind.endswith("U05") else 1.2
        o = R.cn_cumulative_incremental(g * scale, 1.0, 80.0)
        return o["net_rate_mm_h"], o["ledger"], 1.0
    if rate_kind == "CN80_HALF_PIECEWISE":
        # 半小时净率展开为 240 个小时率（每小时 = 两片均值），或直接 piecewise 写入（由 write_variant_rain 特判）
        o_hh = R.cn_cumulative_incremental(gross_series_halfhour(), 0.5, 80.0)
        return o_hh["net_rate_mm_h"].reshape(240, 2).mean(axis=1), o_hh["ledger"], 0.5
    if rate_kind.startswith("ERA5_CN"):
        cn = float(rate_kind.split("CN")[-1]) if "CN" in rate_kind else 80.0
        ge = gross_series(source="era5")
        o = R.cn_cumulative_incremental(ge, 1.0, cn=cn)
        return o["net_rate_mm_h"], o["ledger"], 1.0
    raise ValueError(rate_kind)


def gross_series_halfhour() -> np.ndarray:
    meta = __import__("json").loads((ROOT / "data/interim/imerg/E2_aoi_meta.json").read_text())
    hh = np.load(ROOT / "data/interim/imerg/E2_aoi_halfhour.npy").astype(float)[:480]
    lat_c = np.linspace(*meta["lat_range"], meta["nlat"])
    man = __import__("json").loads((C0 / "manifest.json").read_text())
    rd = man["rain_domain"]
    lon_c = np.linspace(*meta["lon_range"], meta["nlon"])
    mi = (lat_c >= rd["lat_range"][0] - 0.05) & (lat_c <= rd["lat_range"][1] + 0.05)
    mj = (lon_c >= rd["lon_range"][0] - 0.05) & (lon_c <= rd["lon_range"][1] + 0.05)
    sub = hh[:, mi, :][:, :, mj]
    w = np.cos(np.deg2rad(lat_c[mi]))[:, None]
    w = np.broadcast_to(w, sub.shape[1:]).copy(); w /= w.sum()
    return np.einsum("tij,ij->t", sub, w)


def net_rate_for_tag(tag: str) -> tuple[np.ndarray, dict, dict]:
    ver, src, rmode, desc = VERSION_SPECS[tag]
    if tag == "F0_LEGACY_E2":
        v = read_rain_values(C0 / "net_rain.rain")
        gross = gross_series()
        return v, dict(method=rmode, gross_depth_mm=float(gross.sum()),
                       net_depth_mm=float(v[:240].sum()),
                       runoff_coefficient=float(v[:240].sum() / gross.sum())), dict(dt_h=1.0, piecewise=False)
    if tag == "F5_ERA5_CN80":
        ge = gross_series(source="era5")
        o = R.cn_cumulative_incremental(ge, 1.0, 80.0)
        return o["net_rate_mm_h"], dict(**o["ledger"], method="ERA5_CN80"), dict(dt_h=1.0, piecewise=False)
    if tag == "F5_HALF_RESAMPLE_PIECEWISE":
        o = R.cn_cumulative_incremental(gross_series_halfhour(), 0.5, 80.0)
        return o["net_rate_mm_h"], o["ledger"], dict(dt_h=0.5, piecewise=True)
    v, led, dt_h = compute_net_rate(rmode)
    led["method"] = rmode
    return np.asarray(v, dtype=float), led, dict(dt_h=dt_h, piecewise=False)


def read_rain_values(p: Path) -> np.ndarray:
    ls = Path(p).read_text().splitlines()
    n = int(ls[1].split()[0])
    return np.array([float(ls[i + 2].split()[0]) for i in range(n)])


def write_variant_rain(tag: str, dst: Path) -> dict:
    """写模型用 net_rain.rain。

    - 常规 F 版本：保持与 C0/WP17R 完全相同的 241-knot 约定（v_0..v_239, v_239@240h），保证与 R1/WP17R 逐字节可比；
    - F5_HALF_RESAMPLE_PIECEWISE：使用 piecewise-constant 双 knot 写半小时净率，保持半小时脉冲不被平滑。
    """
    OUT_FORCING.mkdir(parents=True, exist_ok=True)
    v, led, meta = net_rate_for_tag(tag)
    if meta["piecewise"]:
        info = R.write_lisflood_rain(dst, v, dt_h := meta["dt_h"], mode="knot_left_constant",
                                     header_note=f"{tag} piecewise-constant half-hour net rain")
    else:
        vv = np.round(v[:240], 4)
        with open(dst, "w", encoding="ascii") as fh:
            fh.write(f"# net rainfall mm/h, version={meta and VERSION_SPECS[tag][0]}, tag={tag}, WP44\n")
            fh.write(f"{len(vv) + 1} hours\n")
            for i, x in enumerate(vv):
                fh.write(f"{x:.4f}\t{i}\n")
            fh.write(f"{vv[-1]:.4f}\t{len(vv)}\n")
        info = dict(mode="legacy_241knot", n_knots=len(vv) + 1, sim_h=240.0)
    applied_mm = float(np.sum(v[:240]))
    net_m3_trapz_0_240 = float((0.5 * v[0] + v[1:].sum()) * (meta["dt_h"] if meta["piecewise"] else 1.0))
    return dict(path=str(dst), sha256=C.sha256(dst), writer=info,
                gross_depth_mm=float(gross_series().sum()),
                net_file_240sum_mm=float(applied_mm), ledger=led, **meta)


# ---------------- 上游 Q(t) 一致变换（WP44/WP45：Q_member 与 net_rain 同源） ----------------
def member_q_consistent(tag: str, member_name: str = "A_CN65_k9") -> tuple[np.ndarray, dict]:
    """当 2D 降雨产品/损失改变时，WP12 A 族 Q_member(t) 同步使用同一降雨源与产流模型，
    避免 WP35 中 B_alpha 系列 2D 雨与 Q(t) 降雨来源不一致的问题。
    T(t) = Q_obs_Nakan(t) − Q_ref_1272(t) + Q_member_new(t)，其中
    Q_ref_1272(t) = α_ref·Q_Zaimiao(t)（实测参照扣除项保持实测，仅替换模式分量 Q_member 以与模式降雨一致）。
    注意保留 WP12 原 T(t) 成员作为对照（标记 Q_MODE=FIXED_WP12 vs CONSISTENT_RAINFALL）。
    """
    import importlib.util
    from scipy.stats import gamma
    spec = importlib.util.spec_from_file_location("wp12", ROOT / "scripts/plan24_r2/24r2_wp12_full_transit.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    qzm, qnk = m._hourly_obs()
    qobs = m._c0_upstream()
    ref = qzm * m.ALPHA_REF
    b0 = float(ref[48])
    # 构造与 tag 产流对应的**子流域**净雨（同一 runoff 模型族，降雨换为 1272.4 km² 子流域序列）
    catch_im = np.load(ROOT / "runs/plan24_r2/P24R2-WP07-CACHE/imerg_catch_hourly.npy")[:240].astype(float) / 2.0
    catch_er = np.load(ROOT / "runs/plan24_r2/P24R2-WP07-CACHE/era5_catch_hourly.npy")[:240].astype(float)
    is_era5 = tag.startswith("F5_ERA5")
    p_rain = catch_er if is_era5 else catch_im
    if "CN_EVENT" in tag or "F2_" in tag:
        cn = 80.0 if "CN80" in tag else (95.0 if "CN95" in tag else 65.0)
        k_h = 12.0 if "K12" in tag else 6.0
        o = R.cn_event_total_routed(p_rain, 1.0, cn=cn, nash_k_h=k_h, nash_n=2)
        e = o["net_rate_mm_h"]
    elif tag.startswith("F4_GA"):
        smap = {"F4_GA_CLAY": R.SOIL_SCENARIO_ENSEMBLE[0], "F4_GA_COMPACTED": R.SOIL_SCENARIO_ENSEMBLE[4],
                "F4_GA_SILTLOAM": R.SOIL_SCENARIO_ENSEMBLE[1]}
        e = R.green_ampt_series(p_rain, 1.0, soil=smap[tag])["net_rate_mm_h"]
    else:
        cn = 65.0
        for c in (60, 65, 75, 80, 85, 95, 100):
            if f"CN{c}_" in tag or tag.endswith(f"CN{c}"):
                cn = float(c)
        o = R.cn_cumulative_incremental(p_rain, 1.0, cn=cn)
        e = o["net_rate_mm_h"]
    # 与原 WP12 相同：预热期产流平差锚定在 t=48h，事件异常响应由 Nash 路由并扣除预热贡献
    ep = e.copy(); ep[48:] = 0.0
    k_def = 6.0 if "K6" in tag else 9.0
    t_arr = np.arange(200)
    hh = gamma.pdf(t_arr, a=2, scale=k_def); hh /= hh.sum()
    resp = np.convolve(e, hh)[:240] - np.convolve(ep, hh)[:240]
    F = 1269.4 / 3.6
    q_member = b0 + resp * F
    T = qobs[:240] - ref[:240] + q_member
    T = np.asarray(T, dtype=float)
    return T, dict(member_base=member_name, rain_source=("ERA5" if is_era5 else "IMERG_corrected"),
                   effective_rain_mm_event48_240=float(e[48:].sum()), nash_k_h=k_def,
                   t48_anchor=float(T[48]), q_member_peak_m3s=float(q_member[48:].max()),
                   q_member_peak_h=int(np.argmax(q_member[48:]) + 48),
                   q_member_volume_48_240_m3=float(q_member[48:].sum() * 3600.0))


def replace_upstream_bdy(src_bdy: Path, T_q: np.ndarray, dst_bdy: Path) -> dict:
    """只替换 upstream QVAR 段，zuojiang 段逐字节保留。T_q 单位 m³/s，长度 240。"""
    ls = Path(src_bdy).read_text().splitlines()
    # 解析找 upstream 起止
    assert ls[1].strip() == "upstream"
    n = int(ls[2].split()[0])
    zuo_start = 3 + n
    body = [f"{float(T_q[i]) / 50.0:.4f}\t{3600.0 * i:.1f}" for i in range(240)]
    out = ls[:1] + ["upstream", "240 seconds"] + body + ls[zuo_start:]
    Path(dst_bdy).write_text("\n".join(out) + "\n")
    qin_m3 = float(np.trapezoid(T_q, np.arange(240) * 3600.0)) if len(T_q) == 240 else 0.0
    return dict(path=str(dst_bdy), sha256=C.sha256(dst_bdy), qin_trapz_0_239_m3=qin_m3,
                q_min_m3s=float(np.min(T_q)), q_max_m3s=float(np.max(T_q)))
