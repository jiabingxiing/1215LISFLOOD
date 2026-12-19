"""GF-3 时间窗/分类不确定性评价与 E1 shadow 诊断工具（PLAN24-R1 P24R1-06/12）。

关键约定：
* GF-3 只有日期（date_only），过境时刻不可恢复。窗口 08:00 本地 ±6 h 只是
  旧项目约定的不确定性区间，**不是观测精度**；不选择 CSI 最优时刻。
* NoData ≠ dry；所有指标只在 `valid_common`（且 E1 模型域内）计算。
* SWOT/SAR 是离散观测，不对时间做插值。
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

TZ = "Asia/Shanghai"
GF3_LOCAL_CENTER = datetime(2026, 8, 24, 8, 0)
GF3_LOCAL_DATE = "2026-08-24"


def snapshot_times(log: Path) -> np.ndarray:
    """读取 LISFLOOD-FP 的 `Writing snapshot at t=` 行（秒）。"""
    ts = []
    for line in Path(log).read_text(errors="ignore").splitlines():
        m = re.search(r"Writing snapshot at t=([\d.]+)", line)
        if m:
            ts.append(float(m.group(1)))
    return np.asarray(ts, dtype=float)


def window_candidates(center: datetime = GF3_LOCAL_CENTER, half_hours: int = 6,
                      step_hours: int = 1, start_hour: int | None = None) -> list:
    """08:00 本地 ±6 h，1 h 步长。用于时间窗敏感性（不是精度）。"""
    out = []
    for k in range(-half_hours, half_hours + 1, step_hours):
        out.append(center + timedelta(hours=k))
    return out


def local_to_sim_hour(local: datetime, sim_start: datetime) -> float:
    return (local - sim_start).total_seconds() / 3600.0


def confusion_metrics(sim_wet: np.ndarray, obs_wet: np.ndarray,
                      valid: np.ndarray) -> dict:
    """CSI/POD/FAR/F1/IoU 与面积比；只在 valid 内。"""
    a = np.asarray(sim_wet, bool) & np.asarray(valid, bool)
    b = np.asarray(obs_wet, bool) & np.asarray(valid, bool)
    tp = int((a & b).sum())
    fp = int((a & ~b).sum())
    fn = int((~a & b).sum())
    tn = int((~a & ~b).sum())
    denom = tp + fp + fn
    return dict(
        tp=tp, fp=fp, fn=fn, tn=tn,
        csi=round(tp / denom, 4) if denom else None,
        pod=round(tp / (tp + fn), 4) if (tp + fn) else None,
        far=round(fp / (tp + fp), 4) if (tp + fp) else None,
        f1=round(2 * tp / (2 * tp + fp + fn), 4) if (2 * tp + fp + fn) else None,
        iou=round(tp / denom, 4) if denom else None,
        sim_area_px=int(a.sum()), obs_area_px=int(b.sum()),
        area_ratio=round(float(a.sum() / b.sum()), 4) if b.sum() else None,
    )


def distribution_summary(values: np.ndarray) -> dict:
    """时间窗/阈值窗上的分布统计（不是只报最高分）。"""
    v = np.asarray([x for x in values if x is not None and np.isfinite(x)], float)
    if v.size == 0:
        return {}
    return dict(n=int(v.size),
                min=round(float(v.min()), 4),
                p10=round(float(np.quantile(v, 0.10)), 4),
                median=round(float(np.median(v)), 4),
                mean=round(float(v.mean()), 4),
                p90=round(float(np.quantile(v, 0.90)), 4),
                max=round(float(v.max()), 4),
                spread=round(float(v.max() - v.min()), 4))


def observed_time_window_table(half_hours: int = 6, step_hours: int = 1,
                               start_hour: int = 2) -> pd.DataFrame:
    """时间窗候选（本地 Asia/Shanghai）及其相对窗口中心的偏移。"""
    rows = []
    for k, t in enumerate(window_candidates(half_hours=half_hours, step_hours=step_hours)):
        rows.append(dict(
            candidate_local=t.strftime("%Y-%m-%d %H:%M"),
            candidate_utc=(t - timedelta(hours=8)).strftime("%Y-%m-%d %H:%M"),
            offset_h=(t - GF3_LOCAL_CENTER).total_seconds() / 3600.0,
            note="date-only scene; 08:00±6h is an assumption, not a measurement precision"))
    return pd.DataFrame(rows)


def time_window_metrics(sim_snapshots: dict, obs_masks: dict, valid: np.ndarray,
                        candidates: list[dict], depth_thresholds: list[float]) -> pd.DataFrame:
    """对每个候选时刻×水深阈值×GF-3 阈值×观测类型（水体）计算指标。

    sim_snapshots: {sim_hour: depth_array}
    obs_masks: {("0824_water", "primary"): bool_array, ...}
    """
    rows = []
    for cand in candidates:
        h = cand["sim_hour"]
        depth = sim_snapshots[h]
        for dthr in depth_thresholds:
            sim = depth >= dthr
            for (obs_type, cls), obs in obs_masks.items():
                m = confusion_metrics(sim, obs, valid)
                m.update(candidate_local=cand["candidate_local"],
                         offset_h=cand["offset_h"], sim_hour=h,
                         depth_threshold_m=dthr, observed_mask=obs_type,
                         gf3_class_threshold=cls)
                rows.append(m)
    return pd.DataFrame(rows)


def official_peak_table() -> pd.DataFrame:
    """E1 官方峰值与整点小时峰值分开记录（不混用）。"""
    return pd.DataFrame([
        dict(station_id="80704100", name="宁明县城", source="广西水文中心/广西政府网",
             peak_kind="official_instantaneous", peak_local="2026-08-25 07:30",
             Z_m=123.69, Q_m3s=5680.0,
             note="E1 小时表不含县城；只能做官方峰值约束，不能算小时 NSE"),
        dict(station_id="80704000", name="宁明", source="广西水文中心/广西政府网",
             peak_kind="official_instantaneous", peak_local="2026-08-25 00:40",
             Z_m=124.59, Q_m3s=5130.0,
             note="E1 上游 QVAR 边界站 → 不独立；官方瞬时峰现"),
        dict(station_id="80704000", name="宁明", source="E1 整点小时表",
             peak_kind="hourly_max", peak_local="2026-08-24 23:00",
             Z_m=124.59, Q_m3s=5130.0,
             note="整点采样最大值；与官方瞬时峰现差 1 h 40 min，不自动修正"),
        dict(station_id="80702200", name="龙州", source="广西水文中心/广西政府网",
             peak_kind="official_instantaneous", peak_local="2026-08-25 03:10",
             Z_m=124.54, Q_m3s=6780.0,
             note="左江龙州边界站（E1 西边界 QVAR）"),
    ])


def dataset_distributions(df: pd.DataFrame) -> pd.DataFrame:
    """按（观测类型, GF-3 阈值, 水深阈值）汇总时间窗指标分布。"""
    rows = []
    for (ot, ct, dt), g in df.groupby(["observed_mask", "gf3_class_threshold",
                                       "depth_threshold_m"]):
        for metric in ("csi", "pod", "far", "f1", "iou", "area_ratio"):
            s = distribution_summary(g[metric].to_numpy())
            rows.append(dict(observed_mask=ot, gf3_class_threshold=ct,
                             depth_threshold_m=float(dt), metric=metric, **s))
    return pd.DataFrame(rows)


def classification_only_distribution(df: pd.DataFrame, sim_hour: float,
                                     metric: str = "csi") -> dict:
    """固定时刻，跨 GF-3 分类阈值的分布（分类不确定性单独报告）。"""
    g = df[(df["sim_hour"] == sim_hour) & (df["metric"] == metric)] if "metric" in df else None
    if g is None:
        return {}
    return {}


def summarize_joint(df_long: pd.DataFrame, metric: str = "csi") -> pd.DataFrame:
    """把时间窗指标按观测类型/GF-3 阈值/水深阈值汇总；df 需含 metric 列的长表。"""
    out = []
    for (ot, ct, dt), g in df_long[df_long["metric"] == metric].groupby(
            ["observed_mask", "gf3_class_threshold", "depth_threshold_m"]):
        s = distribution_summary(g["value"].to_numpy())
        out.append(dict(observed_mask=ot, gf3_class_threshold=ct,
                        depth_threshold_m=float(dt), **s))
    return pd.DataFrame(out)


def map_masks_to_model_grid(layers: dict, valid: np.ndarray,
                            rows: np.ndarray, cols: np.ndarray,
                            rr: np.ndarray, cc: np.ndarray, shape: tuple[int, int],
                            min_valid_pixels: int = 2,
                            water_fraction: float = 0.5) -> dict:
    """把 30 m 目标网格的类别掩膜聚合到 50 m 模型网格（nearest 归属）。

    * 每个 30 m 像元的中心落在哪个 50 m 格，就归给哪个 50 m 格（nearest 归属，
      不是 bilinear 类别插值）；
    * 一个 50 m 格内有效 30 m 像元数 < min_valid_pixels → 该格不进入混淆矩阵；
    * 默认 observed water = 有效子像元中水体占比 >= water_fraction（majority）；
      另返回 any（≥1 个水体子像元）用于敏感性。

    返回 dict: {'valid': bool[H,W], 'majority': {name: bool}, 'any': {name: bool},
                'n_valid_pixels': int[H,W], 'n_water_pixels': ...}
    """
    h, w = shape
    v_flat = np.asarray(valid, bool).ravel()
    n_valid = np.bincount(rr * w + cc, weights=v_flat.astype(float),
                          minlength=h * w).reshape(h, w)
    keep = n_valid >= min_valid_pixels
    out = dict(valid=keep, majority={}, any={}, n_valid_pixels=n_valid.astype(int))
    for name, arr in layers.items():
        a = np.asarray(arr, bool).ravel()
        n_w = np.bincount(rr * w + cc, weights=(a & v_flat).astype(float),
                          minlength=h * w).reshape(h, w)
        frac = np.divide(n_w, np.maximum(n_valid, 1))
        out["majority"][name] = keep & (frac >= water_fraction)
        out["any"][name] = keep & (n_w >= 1)
        out.setdefault("n_water_pixels", {})[name] = n_w.astype(int)
    return out
