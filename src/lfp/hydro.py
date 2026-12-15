"""水文站数据解析与质检。"""
from __future__ import annotations

import numpy as np
import pandas as pd

TZ = "Asia/Shanghai"
EXCEL_EPOCH = pd.Timestamp("1899-12-30")

STATION_META = {
    # station_id: (name, river, lon, lat)
    "80703300": ("上思", "明江", 107.98331, 22.14793),
    "80703400": ("在妙", "明江", 107.67952, 22.09619),
    "80703500": ("那堪", "明江", 107.60000, 22.08333),
    "80704000": ("宁明", "明江", 107.20000, 22.116667),
    "80704100": ("宁明县城", "明江", 107.07190, 22.14030),
    "80704400": ("那派", "明江", 107.70870, 22.053433),
    "80702800": ("平江", "明江", 107.99070, 21.984160),
    "807F6505": ("桐棉", "明江", 107.30550, 21.818890),
    # 左江（宁明/县城下游汇入左江，E2 用于回水与 E1 边界核对）
    "80702400": ("崇左", "左江", 107.333333, 22.416667),
    "80702200": ("龙州", "左江", 106.866667, 22.350000),
    "80702600": ("扶绥", "左江", 107.900000, 22.650000),
}

# 站点流域面积（km²，ST_STBPRP_B 的 DRNA 字段；空格缺失）
DRAINAGE_AREA_KM2 = {
    "80704000": 4281.0, "80702400": 26823.0, "80702600": 30942.0,
    "80702200": 12465.0,
}

BAD_HOUR_STEP = 3.0   # 单步跳变阈值 m/h
MAX_GAP_H = 2         # 最大插补缺口（小时）


def to_local_time(col: pd.Series) -> pd.Series:
    """Excel 序列值或字符串 -> Asia/Shanghai 带时区时间。"""
    if np.issubdtype(col.dtype, np.datetime64):
        ts = pd.to_datetime(col)
    else:
        ts = pd.to_datetime(col, errors="coerce")
    if ts.dt.tz is None:
        ts = ts.dt.tz_localize(TZ)
    return ts


def load_e2(path: str) -> pd.DataFrame:
    """2026-07 明江数据：宽表列 站码/站名/河流名称/经度/纬度/时间/水位_m/流量_m3_s。"""
    df = pd.read_excel(path)
    df = df.rename(columns={"站码": "station_id", "站名": "name", "河流名称": "river",
                            "经度": "lon", "纬度": "lat", "水位_m": "Z",
                            "流量_m3_s": "Q"})
    df["time"] = to_local_time(df["时间"])
    out = df[["station_id", "name", "river", "lon", "lat", "time", "Z", "Q"]].copy()
    out["station_id"] = out["station_id"].astype(str).str.strip()
    return out


def load_e1(path: str) -> pd.DataFrame:
    """2026-08 紫檀期间数据：列 测站编码/站名/时间(Excel序列值)/水位/流量。"""
    df = pd.read_excel(path)
    df = df.rename(columns={"测站编码": "station_id", "站名": "name",
                            "水位": "Z", "流量": "Q"})
    col = df["时间"]
    if not np.issubdtype(col.dtype, np.datetime64):
        # Excel 序列值
        ts = EXCEL_EPOCH + pd.to_timedelta(col.astype(float), unit="D")
    else:
        ts = pd.to_datetime(col)
    df["time"] = ts.dt.tz_localize(TZ) if ts.dt.tz is None else ts
    df["station_id"] = df["station_id"].astype(str).str.strip()
    df["river"] = df["station_id"].map(lambda s: STATION_META.get(s, (None, None, 0, 0))[1])
    df["lon"] = df["station_id"].map(lambda s: STATION_META.get(s, (None, None, np.nan, np.nan))[2])
    df["lat"] = df["station_id"].map(lambda s: STATION_META.get(s, (None, None, np.nan, np.nan))[3])
    return df[["station_id", "name", "river", "lon", "lat", "time", "Z", "Q"]].copy()


def qc_station(g: pd.DataFrame) -> pd.DataFrame:
    """逐站质检：排序、缺测、恒值、跳变、插补。"""
    g = g.sort_values("time").drop_duplicates("time").reset_index(drop=True)
    full = pd.date_range(g["time"].min(), g["time"].max(), freq="h", tz=TZ)
    # reindex 会新增缺测行，元数据列必须补齐，否则新的插补行 station_id 为空，
    # 下游按站点筛选时会被丢掉（2026-12-15 发现：宁明 E2 的 8 个插补行因此从长表消失）。
    meta = {c: g[c].dropna().iloc[0] for c in ("station_id", "name", "river", "lon", "lat")
            if c in g.columns and g[c].notna().any()}
    g = g.set_index("time").reindex(full).rename_axis("time").reset_index()
    for c, v in meta.items():
        g[c] = g[c].fillna(v)
    g["qc_flag"] = ""
    g["interpolated"] = False
    # 恒值（Z 连续 6 h 以上不变）
    z = g["Z"]
    run = (z.diff().abs() < 1e-6).astype(int)
    # 缺测
    missing = g["Z"].isna() & g["Q"].isna()
    # 短缺口线性插补
    for col in ("Z", "Q"):
        s = g[col].copy()
        s_interp = s.interpolate(limit=MAX_GAP_H, limit_area="inside")
        changed = s.isna() & s_interp.notna()
        g.loc[changed, "interpolated"] = True
        if col == "Z":
            g["Z"] = s_interp
        else:
            g["Q"] = s_interp
    # 跳变
    jump = g["Z"].diff().abs() > BAD_HOUR_STEP
    flag = np.where(missing, "missing", "")
    flag = np.where(g["interpolated"].to_numpy(), "interpolated", flag)
    flag = np.where(jump.to_numpy(), "jump", flag)
    long_const = run.rolling(6, min_periods=6).sum() >= 5
    flag = np.where(long_const.to_numpy(), "constant", flag)
    g["qc_flag"] = flag
    return g


def qc_summary(g: pd.DataFrame) -> dict:
    return {
        "n_rows": int(len(g)),
        "n_missing": int((g["qc_flag"] == "missing").sum()),
        "n_interpolated": int((g["qc_flag"] == "interpolated").sum()),
        "n_jump": int((g["qc_flag"] == "jump").sum()),
        "n_constant": int((g["qc_flag"] == "constant").sum()),
        "Z_min": float(g["Z"].min()), "Z_max": float(g["Z"].max()),
        "Q_min": float(g["Q"].min()), "Q_max": float(g["Q"].max()),
    }
